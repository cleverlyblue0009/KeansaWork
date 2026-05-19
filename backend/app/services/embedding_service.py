"""
Embedding service.
Generates semantic embeddings using sentence-transformers (all-mpnet-base-v2, 768 dims).
Stores vectors in pgvector for cosine similarity search.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from app.models.chart_of_accounts import ChartOfAccounts
from app.models.embedding import EmbeddingVector
from app.config import settings

_MODEL = None  # lazy-loaded singleton
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="embed")

# Keywords for inferring account type when it is absent/unknown.
# Using only universal accounting vocabulary — no domain-specific hardcoding.
_PL_KEYWORDS = frozenset([
    "revenue", "income", "sales", "expense", "expenses", "cost", "costs",
    "profit", "loss", "gain", "interest", "depreciation", "amortisation",
    "amortization", "turnover", "fee", "fees", "charges", "tax",
])
_BS_KEYWORDS = frozenset([
    "asset", "assets", "liability", "liabilities", "equity", "payable",
    "receivable", "cash", "bank", "investment", "reserve", "capital",
    "goodwill", "inventory", "stock", "property", "plant", "equipment",
    "loan", "debt", "overdraft", "deposit",
])


def _get_model():
    global _MODEL
    if _MODEL is None:
        from sentence_transformers import SentenceTransformer
        model_name = settings.EMBEDDING_MODEL
        try:
            _MODEL = SentenceTransformer(model_name, local_files_only=True)
        except Exception:
            _MODEL = SentenceTransformer(model_name)
    return _MODEL


def _encode_sync(texts: List[str]) -> List[List[float]]:
    """CPU-bound encode — runs in a thread pool, never on the event loop."""
    model = _get_model()
    vectors = model.encode(texts, show_progress_bar=False, batch_size=settings.EMBEDDING_BATCH_SIZE)
    return [v.tolist() for v in vectors]


async def embed_text(text: str) -> List[float]:
    """Encode a single string with the singleton model. Module-level so RAGService can import it."""
    loop = asyncio.get_running_loop()
    results = await loop.run_in_executor(_EXECUTOR, _encode_sync, [text])
    return results[0]


class EmbeddingService:
    def __init__(self, db: AsyncSession):
        self.db = db

    def _build_semantic_document(
        self,
        account: ChartOfAccounts,
        parent: ChartOfAccounts | None = None,
        grandparent: ChartOfAccounts | None = None,
    ) -> str:
        parts = []
        if account.account_code:
            parts.append(account.account_code)
        if account.description:
            parts.append(account.description)

        type_label = self._resolve_type_label(account)
        if type_label:
            parts.append(type_label)

        # Include ancestry for richer embeddings — children of known parents get
        # contextual signal even when their own description is brief.
        if parent and parent.description:
            parts.append(f"Parent: {parent.description}")
        elif account.parent_code:
            parts.append(f"Parent: {account.parent_code}")

        if grandparent and grandparent.description:
            parts.append(f"Grandparent: {grandparent.description}")

        depth = getattr(account, "hierarchy_level", 0) or 0
        if depth > 0:
            parts.append(f"Depth: {depth}")

        if account.metadata_json:
            for k, v in account.metadata_json.items():
                if v and str(v).strip():
                    parts.append(f"{k}: {v}")
        return " | ".join(parts)

    @staticmethod
    def _resolve_type_label(account: ChartOfAccounts) -> str:
        """
        Return an expanded type label for the embedding document.
        Order of precedence:
          1. Explicit account_type that is not a placeholder → expand abbreviations
          2. Infer from numeric account code range (universal double-entry ranges)
          3. Infer from description keywords (universal accounting vocabulary)
          4. Return empty string if no signal available
        """
        _PLACEHOLDER_TYPES = {"N/A", "UNKNOWN", "NONE", "NAN", ""}
        raw = (account.account_type or "").strip()

        # 1. Explicit type — expand known abbreviations for richer embedding text
        if raw and raw.upper() not in _PLACEHOLDER_TYPES:
            return {
                "BS": "Balance Sheet",
                "PL": "Profit & Loss",
            }.get(raw, raw)  # Direct / Indirect / Capex / R&D etc. pass through as-is

        # 2. Infer from numeric account code range (standard double-entry convention)
        code = (account.account_code or "").strip()
        numeric = ""
        for ch in code:
            if ch.isdigit():
                numeric += ch
            elif numeric:
                break  # stop at first non-digit after digits started
        if numeric:
            n = int(numeric[:4].ljust(4, "0"))
            if 1000 <= n <= 3999:
                return "Balance Sheet"
            if 4000 <= n <= 9999:
                return "Profit & Loss"

        # 3. Infer from description keywords (language-agnostic accounting terms)
        desc_lower = (account.description or "").lower()
        desc_words = set(desc_lower.split())
        if desc_words & _PL_KEYWORDS:
            return "Profit & Loss"
        if desc_words & _BS_KEYWORDS:
            return "Balance Sheet"

        return ""

    async def _embed(self, texts: List[str]) -> List[List[float]]:
        """Offload CPU-bound encoding to a thread pool so the event loop stays free."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(_EXECUTOR, _encode_sync, texts)

    async def embed_accounts(self, accounts: List[ChartOfAccounts]) -> Dict[str, Any]:
        """Generate and store embeddings for a list of accounts, including hierarchy context."""
        if not accounts:
            return {"count": 0, "model": settings.EMBEDDING_MODEL}

        # Build a code→account map for O(1) parent lookups
        code_map: Dict[str, ChartOfAccounts] = {a.account_code: a for a in accounts}

        def _parent(a: ChartOfAccounts) -> ChartOfAccounts | None:
            return code_map.get(a.parent_code or "") if a.parent_code else None

        def _grandparent(a: ChartOfAccounts) -> ChartOfAccounts | None:
            p = _parent(a)
            return _parent(p) if p else None

        documents = [
            self._build_semantic_document(a, _parent(a), _grandparent(a))
            for a in accounts
        ]
        vectors = await self._embed(documents)

        # Pre-fetch ALL existing embedding rows in one batch query before the write loop.
        # Per-row SELECTs inside the loop trigger SQLAlchemy autoflush which tries to INSERT
        # pending ORM objects mid-loop — if the column dimension is wrong that crashes everything.
        account_ids = [a.id for a in accounts]
        existing_rows = (await self.db.execute(
            select(EmbeddingVector).where(EmbeddingVector.account_id.in_(account_ids))
        )).scalars().all()
        existing_map: Dict[str, EmbeddingVector] = {str(r.account_id): r for r in existing_rows}

        count = 0
        for account, vector, doc in zip(accounts, vectors, documents):
            existing = existing_map.get(str(account.id))
            if existing:
                existing.embedding = vector
                existing.model_name = settings.EMBEDDING_MODEL
                existing.semantic_document = doc[:2000]
                existing.dimensions = len(vector)
            else:
                self.db.add(EmbeddingVector(
                    account_id=account.id,
                    embedding=vector,
                    model_name=settings.EMBEDDING_MODEL,
                    semantic_document=doc[:2000],
                    dimensions=len(vector),
                ))
            count += 1

        await self.db.commit()
        return {"count": count, "model": settings.EMBEDDING_MODEL}

    async def search_similar(self, query: str, file_id: str, top_k: int = 5) -> List[Dict]:
        """Search for similar accounts using cosine similarity."""
        query_vector = (await self._embed([query]))[0]
        vector_str = "[" + ",".join(str(v) for v in query_vector) + "]"

        sql = text("""
            SELECT ev.account_id, ev.semantic_document,
                1 - (ev.embedding <=> CAST(:vec AS vector)) AS similarity,
                coa.account_code, coa.description, coa.account_type
            FROM embedding_vectors ev
            JOIN chart_of_accounts coa ON coa.id = ev.account_id
            WHERE coa.file_id = :file_id
            ORDER BY ev.embedding <=> CAST(:vec AS vector)
            LIMIT :top_k
        """)
        result = await self.db.execute(sql, {"vec": vector_str, "file_id": file_id, "top_k": top_k * 3})
        # Deduplicate by account_code — the same GCOA may have been indexed multiple times
        # (e.g. file uploaded twice). Keep the highest-similarity entry per code.
        seen: Dict[str, Dict[str, Any]] = {}
        for r in result.fetchall():
            code = r[3]
            entry = {
                "account_id": r[0], "semantic_document": r[1], "similarity": float(r[2]),
                "account_code": r[3], "description": r[4], "account_type": r[5],
            }
            if code not in seen or entry["similarity"] > seen[code]["similarity"]:
                seen[code] = entry
        # Sort by similarity descending and return top_k
        return sorted(seen.values(), key=lambda x: x["similarity"], reverse=True)[:top_k]

    async def get_top_candidates(self, account: ChartOfAccounts, target_file_id: str, top_k: int = 5) -> List[Dict]:
        doc = self._build_semantic_document(account)
        return await self.search_similar(doc, target_file_id, top_k)
