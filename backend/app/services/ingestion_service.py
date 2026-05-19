"""
File ingestion service.
Parses CSV/XLSX/XLS files, detects schema, extracts accounts with hierarchy.
"""
import os
import pandas as pd
from typing import Dict, Any, List
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.uploaded_file import UploadedFile
from app.models.chart_of_accounts import ChartOfAccounts


class IngestionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def process_file(self, file: UploadedFile) -> Dict[str, Any]:
        """Parse uploaded file and extract accounts."""
        df = self._read_file(file.storage_path, file.file_type)
        if df is None or df.empty:
            raise ValueError("File is empty or unreadable")

        # Detect and normalize schema
        schema = self._detect_schema(df)
        col_map = self._map_columns(df, schema)

        # Clear existing accounts for this file to prevent duplicates
        from sqlalchemy import delete
        await self.db.execute(delete(ChartOfAccounts).where(ChartOfAccounts.file_id == file.id))
        await self.db.flush()

        # Extract accounts
        accounts = []
        for idx, row in df.iterrows():
            account = self._extract_account(row, col_map, file.id, idx)
            if account:
                accounts.append(account)

        # Build hierarchy
        self._build_hierarchy(accounts)

        # Save to database
        for acc_data in accounts:
            acc = ChartOfAccounts(**acc_data)
            self.db.add(acc)

        # Update file record
        file.status = "ready"
        file.row_count = len(accounts)
        file.schema_info = schema

        await self.db.commit()
        return {"row_count": len(accounts), "schema": schema}

    def _read_file(self, path: str, file_type: str) -> pd.DataFrame:
        """Read file into pandas DataFrame."""
        try:
            if file_type == "csv":
                return pd.read_csv(path, encoding="utf-8", on_bad_lines="skip")
            elif file_type == "xlsx":
                return pd.read_excel(path, engine="openpyxl")
            elif file_type == "xls":
                return pd.read_excel(path, engine="xlrd")
        except Exception as e:
            raise ValueError(f"Failed to read file: {str(e)}")

    def _detect_schema(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Auto-detect column types and schema structure."""
        schema = {"columns": [], "total_rows": len(df), "total_columns": len(df.columns)}
        for col in df.columns:
            col_info = {
                "name": str(col),
                "dtype": str(df[col].dtype),
                "non_null_count": int(df[col].notna().sum()),
                "sample_values": [str(v) for v in df[col].dropna().head(3).tolist()],
            }
            schema["columns"].append(col_info)
        return schema

    # Canonical mapping for account type normalisation.
    # Finance files → BS or PL.  Supply Chain files → Direct, Indirect, or Capex.
    _TYPE_NORMALISE: Dict[str, str] = {
        # Finance — Balance Sheet
        "BS": "BS", "BALANCE SHEET": "BS", "BALANCESHEET": "BS", "B/S": "BS",
        "BALANCE_SHEET": "BS", "ASSETS": "BS", "LIABILITIES": "BS", "EQUITY": "BS",
        # Finance — Profit & Loss
        "PL": "PL", "P&L": "PL", "PROFIT & LOSS": "PL", "PROFIT AND LOSS": "PL",
        "PROFIT&LOSS": "PL", "P/L": "PL", "INCOME STATEMENT": "PL",
        "INCOME_STATEMENT": "PL", "INCOMESTATEMENT": "PL",
        "PROFIT_AND_LOSS": "PL", "REVENUE": "PL", "EXPENSE": "PL", "EXPENSES": "PL",
        # Supply Chain — Direct (raw material / COGS spend)
        "DIRECT": "Direct", "DIRECT MATERIAL": "Direct", "DIRECT MATERIALS": "Direct",
        "DIRECT SPEND": "Direct", "COGS": "Direct",
        # Supply Chain — Indirect (operating / overhead spend)
        "INDIRECT": "Indirect", "INDIRECT MATERIAL": "Indirect",
        "INDIRECT MATERIALS": "Indirect", "INDIRECT SPEND": "Indirect",
        "OPEX": "Indirect", "OPERATING EXPENSE": "Indirect",
        "OPERATING EXPENSES": "Indirect", "MRO": "Indirect",
        # Supply Chain — Capex (capital expenditure)
        "CAPEX": "Capex", "CAPITAL EXPENSE": "Capex", "CAPITAL EXPENDITURE": "Capex",
        "CAPITAL": "Capex",
    }

    @classmethod
    def _normalise_account_type(cls, raw: str) -> str | None:
        """
        Normalise any account type variant.
        Finance → 'BS' or 'PL'.  Supply Chain → 'Direct', 'Indirect', or 'Capex'.
        Returns None if unrecognised (caller keeps raw value).
        """
        if not raw:
            return None
        key = raw.strip().upper()
        return cls._TYPE_NORMALISE.get(key)

    def _map_columns(self, df: pd.DataFrame, schema: Dict) -> Dict[str, str]:
        """Map DataFrame columns to standard account fields."""
        col_map = {"account_code": None, "description": None, "account_type": None, "parent_code": None}
        columns_lower = {str(c).lower().strip(): str(c) for c in df.columns}

        # Account code detection
        for pattern in ["account_code", "account code", "acct_code", "code", "account_no", "account no", "acct", "gl_account", "gl account"]:
            if pattern in columns_lower:
                col_map["account_code"] = columns_lower[pattern]
                break
        if not col_map["account_code"] and len(df.columns) > 0:
            col_map["account_code"] = str(df.columns[0])

        # Description detection
        for pattern in ["description", "desc", "account_name", "account name", "name", "account_description", "gl_description"]:
            if pattern in columns_lower:
                col_map["description"] = columns_lower[pattern]
                break
        if not col_map["description"] and len(df.columns) > 1:
            col_map["description"] = str(df.columns[1])

        # Account type detection — finance (statement_type) and supply chain (spend_type) aliases
        for pattern in [
            "account_type", "account type", "acct_type", "statement_type",
            "statement type", "type", "bs_pl", "category", "statement",
            "account category", "financial_statement",
            # Supply Chain column names
            "spend_type", "spend type", "spend_classification", "spend classification",
            "cost_type", "cost type", "cost classification", "account_classification",
        ]:
            if pattern in columns_lower:
                col_map["account_type"] = columns_lower[pattern]
                break

        # Parent code detection
        for pattern in ["parent_code", "parent code", "parent", "parent_account", "group_code", "group"]:
            if pattern in columns_lower:
                col_map["parent_code"] = columns_lower[pattern]
                break

        return col_map

    def _extract_account(self, row, col_map: Dict, file_id: str, idx: int) -> Dict:
        """Extract a single account from a DataFrame row."""
        code_val = row.get(col_map["account_code"], "") if col_map["account_code"] else ""
        desc_val = row.get(col_map["description"], "") if col_map["description"] else ""

        if pd.isna(code_val) and pd.isna(desc_val):
            return None

        code = str(code_val).strip() if not pd.isna(code_val) else f"AUTO_{idx}"
        desc = str(desc_val).strip() if not pd.isna(desc_val) else code

        acct_type = None
        if col_map["account_type"]:
            type_val = row.get(col_map["account_type"], "")
            if not pd.isna(type_val):
                normalised = self._normalise_account_type(str(type_val))
                if normalised:
                    acct_type = normalised
                else:
                    raw_str = str(type_val).strip()
                    # Placeholder strings are not useful — store None so the embedding
                    # omits the type field instead of including "N/A" or "UNKNOWN" noise.
                    if raw_str.upper() not in ("N/A", "UNKNOWN", "NONE", "NAN", ""):
                        acct_type = raw_str[:50]

        parent = None
        if col_map["parent_code"]:
            parent_val = row.get(col_map["parent_code"], "")
            if not pd.isna(parent_val):
                parent = str(parent_val).strip()

        # Collect extra metadata from remaining columns
        metadata = {}
        mapped_cols = set(v for v in col_map.values() if v)
        for col in row.index:
            if str(col) not in mapped_cols and not pd.isna(row[col]):
                metadata[str(col)] = str(row[col])

        return {
            "file_id": file_id,
            "account_code": code,
            "description": desc,
            "account_type": acct_type,
            "parent_code": parent,
            "row_index": idx,
            "metadata_json": metadata if metadata else None,
        }

    def _build_hierarchy(self, accounts: List[Dict]):
        """Determine hierarchy levels and parent relationships from account codes."""
        code_set = {a["account_code"] for a in accounts}
        for acc in accounts:
            code = acc["account_code"]
            # Try to infer parent from code structure (e.g., 1100 -> 1000)
            if not acc.get("parent_code"):
                if len(code) >= 4 and code.isdigit():
                    potential_parent = code[:-2] + "00"
                    if potential_parent != code and potential_parent in code_set:
                        acc["parent_code"] = potential_parent
                    else:
                        potential_parent = code[0] + "000"
                        if potential_parent != code and potential_parent in code_set:
                            acc["parent_code"] = potential_parent

            # Calculate hierarchy level
            if acc.get("parent_code"):
                acc["hierarchy_level"] = 1
                parent_code = acc["parent_code"]
                for other in accounts:
                    if other["account_code"] == parent_code and other.get("parent_code"):
                        acc["hierarchy_level"] = 2
                        break
            else:
                acc["hierarchy_level"] = 0
                acc["is_parent"] = True
