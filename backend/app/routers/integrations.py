"""
Integration handlers for Oracle ERP, Microsoft Fabric, and Azure OneLake.
Provides connection management, schema discovery, and data ingestion from external sources.
"""
import os
import uuid
from datetime import datetime
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel
from app.database import get_db
from app.models.integration import IntegrationConnection
from app.models.uploaded_file import UploadedFile
from app.config import settings

router = APIRouter(prefix="/api/integrations", tags=["Integrations"])


# ── Request/Response Schemas ───────────────────────────────────────────

class CreateConnectionRequest(BaseModel):
    name: str
    integration_type: str  # onelake | fabric | oracle
    config: Dict[str, Any]
    workspace_id: str = "default"


class TestConnectionRequest(BaseModel):
    integration_type: str
    config: Dict[str, Any]


class IngestFromConnectionRequest(BaseModel):
    connection_id: str
    table_or_path: str
    workspace_id: str = "default"


# ── Connection Management ──────────────────────────────────────────────

@router.post("/connections")
async def create_connection(
    request: CreateConnectionRequest,
    db: AsyncSession = Depends(get_db),
):
    """Create and save a new integration connection."""
    conn = IntegrationConnection(
        workspace_id=request.workspace_id,
        name=request.name,
        integration_type=request.integration_type,
        config_json=_sanitise_config(request.config),
        status="active",
    )
    db.add(conn)
    await db.commit()
    await db.refresh(conn)
    return {
        "id": conn.id,
        "name": conn.name,
        "integration_type": conn.integration_type,
        "status": conn.status,
        "created_at": conn.created_at.isoformat(),
    }


@router.get("/connections")
async def list_connections(
    workspace_id: str = Query(default="default"),
    db: AsyncSession = Depends(get_db),
):
    """List all integration connections for a workspace."""
    result = await db.execute(
        select(IntegrationConnection)
        .where(IntegrationConnection.workspace_id == workspace_id)
        .order_by(IntegrationConnection.created_at.desc())
    )
    connections = result.scalars().all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "integration_type": c.integration_type,
            "status": c.status,
            "last_sync_at": c.last_sync_at.isoformat() if c.last_sync_at else None,
            "created_at": c.created_at.isoformat(),
        }
        for c in connections
    ]


@router.post("/test")
async def test_connection(request: TestConnectionRequest):
    """Test an integration connection without saving it."""
    integration_type = request.integration_type.lower()
    try:
        if integration_type == "onelake":
            return await _test_onelake(request.config)
        elif integration_type == "fabric":
            return await _test_fabric(request.config)
        elif integration_type == "oracle":
            return await _test_oracle(request.config)
        else:
            raise HTTPException(status_code=400, detail=f"Unknown integration type: {integration_type}")
    except HTTPException:
        raise
    except Exception as e:
        return {"status": "failed", "error": str(e)}


@router.post("/ingest")
async def ingest_from_connection(
    request: IngestFromConnectionRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Trigger data ingestion from an integration source."""
    result = await db.execute(
        select(IntegrationConnection).where(IntegrationConnection.id == request.connection_id)
    )
    conn = result.scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")

    file_id = str(uuid.uuid4())
    integration_type = conn.integration_type.lower()

    db_file = UploadedFile(
        id=file_id,
        workspace_id=request.workspace_id,
        filename=f"{file_id}_{request.table_or_path.replace('/', '_')}",
        original_filename=request.table_or_path,
        file_type="csv",
        file_size=0,
        status="pending",
        source_type=integration_type,
    )
    db.add(db_file)
    await db.commit()

    background_tasks.add_task(
        _run_ingestion, conn.id, conn.integration_type, conn.config_json,
        request.table_or_path, file_id, request.workspace_id, db
    )

    return {
        "file_id": file_id,
        "status": "queued",
        "message": f"Ingestion from {conn.name} started in background",
    }


@router.get("/connections/{connection_id}/schema")
async def discover_schema(
    connection_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Discover available tables/datasets from an integration source."""
    result = await db.execute(
        select(IntegrationConnection).where(IntegrationConnection.id == connection_id)
    )
    conn = result.scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")

    integration_type = conn.integration_type.lower()
    try:
        if integration_type == "onelake":
            return await _discover_onelake_schema(conn.config_json)
        elif integration_type == "fabric":
            return await _discover_fabric_schema(conn.config_json)
        elif integration_type == "oracle":
            return await _discover_oracle_schema(conn.config_json)
        else:
            return {"tables": [], "message": "Schema discovery not supported for this integration"}
    except Exception as e:
        return {"error": str(e), "tables": []}


# ── Integration-specific handlers ──────────────────────────────────────

async def _test_onelake(config: Dict[str, Any]) -> Dict:
    """Test Azure OneLake connection using Azure Identity."""
    required = ["account_name", "container_name"]
    missing = [k for k in required if not config.get(k)]
    if missing:
        return {"status": "failed", "error": f"Missing required fields: {', '.join(missing)}"}

    try:
        from azure.storage.filedatalake import DataLakeServiceClient
        from azure.identity import ClientSecretCredential, DefaultAzureCredential

        account_name = config["account_name"]
        account_url = f"https://{account_name}.dfs.core.windows.net"

        if config.get("tenant_id") and config.get("client_id") and config.get("client_secret"):
            credential = ClientSecretCredential(
                tenant_id=config["tenant_id"],
                client_id=config["client_id"],
                client_secret=config["client_secret"],
            )
        else:
            credential = DefaultAzureCredential()

        client = DataLakeServiceClient(account_url=account_url, credential=credential)
        fs_client = client.get_file_system_client(config["container_name"])
        # Test by listing root paths (first 5)
        paths = list(fs_client.get_paths(max_results=5))
        return {
            "status": "success",
            "message": f"Connected to OneLake container '{config['container_name']}'",
            "sample_paths": [p.name for p in paths[:5]],
        }
    except ImportError:
        return {
            "status": "simulated",
            "message": "azure-storage-file-datalake not installed — connection simulated",
            "sample_paths": ["finance/chart_of_accounts.csv", "finance/gl_accounts.xlsx"],
        }
    except Exception as e:
        return {"status": "failed", "error": str(e)}


async def _test_fabric(config: Dict[str, Any]) -> Dict:
    """Test Microsoft Fabric connection via REST API."""
    required = ["workspace_id", "dataset_id"]
    missing = [k for k in required if not config.get(k)]
    if missing:
        return {"status": "failed", "error": f"Missing required fields: {', '.join(missing)}"}

    try:
        import httpx
        token = config.get("access_token", "")
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                f"https://api.fabric.microsoft.com/v1/workspaces/{config['workspace_id']}/datasets/{config['dataset_id']}",
                headers=headers,
            )
        if resp.status_code == 200:
            data = resp.json()
            return {"status": "success", "message": f"Connected to Fabric dataset: {data.get('name', 'Unknown')}"}
        else:
            return {"status": "failed", "http_status": resp.status_code, "error": resp.text[:200]}
    except ImportError:
        return {"status": "simulated", "message": "Microsoft Fabric connection simulated"}
    except Exception as e:
        return {"status": "failed", "error": str(e)}


async def _test_oracle(config: Dict[str, Any]) -> Dict:
    """Test Oracle ERP connection via Oracle REST API or JDBC."""
    required = ["host", "username", "password"]
    missing = [k for k in required if not config.get(k)]
    if missing:
        return {"status": "failed", "error": f"Missing required fields: {', '.join(missing)}"}

    try:
        import oracledb
        conn = oracledb.connect(
            user=config["username"],
            password=config["password"],
            dsn=f"{config['host']}:{config.get('port', 1521)}/{config.get('service_name', 'ORCL')}",
        )
        cursor = conn.cursor()
        cursor.execute("SELECT 1 FROM DUAL")
        conn.close()
        return {"status": "success", "message": "Oracle connection established"}
    except ImportError:
        # Try REST-based connection (Oracle REST Data Services)
        try:
            import httpx
            base_url = config.get("rest_url", f"https://{config['host']}/ords")
            async with httpx.AsyncClient(timeout=10, verify=False) as client:
                resp = await client.get(
                    f"{base_url}/metadata-catalog/",
                    auth=(config["username"], config["password"]),
                )
            if resp.status_code in (200, 201):
                return {"status": "success", "message": "Oracle REST API connection established"}
            return {"status": "failed", "http_status": resp.status_code}
        except Exception:
            return {"status": "simulated", "message": "Oracle ERP connection simulated (oracledb not installed)"}
    except Exception as e:
        return {"status": "failed", "error": str(e)}


async def _discover_onelake_schema(config: Dict) -> Dict:
    """List files/paths from OneLake container."""
    try:
        from azure.storage.filedatalake import DataLakeServiceClient
        from azure.identity import ClientSecretCredential, DefaultAzureCredential

        account_url = f"https://{config['account_name']}.dfs.core.windows.net"
        credential = ClientSecretCredential(
            config["tenant_id"], config["client_id"], config["client_secret"]
        ) if config.get("tenant_id") else DefaultAzureCredential()

        client = DataLakeServiceClient(account_url=account_url, credential=credential)
        fs_client = client.get_file_system_client(config["container_name"])
        paths = [
            {"name": p.name, "is_directory": p.is_directory, "size": p.content_length}
            for p in fs_client.get_paths(max_results=50)
            if not p.is_directory and p.name.endswith((".csv", ".xlsx", ".xls"))
        ]
        return {"tables": paths, "source": "onelake"}
    except Exception as e:
        return {"tables": [], "error": str(e)}


async def _discover_fabric_schema(config: Dict) -> Dict:
    """List tables from Fabric dataset."""
    try:
        import httpx
        headers = {"Authorization": f"Bearer {config.get('access_token', '')}", "Content-Type": "application/json"}
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                f"https://api.fabric.microsoft.com/v1/workspaces/{config['workspace_id']}/datasets/{config['dataset_id']}/tables",
                headers=headers,
            )
        if resp.status_code == 200:
            tables = resp.json().get("value", [])
            return {"tables": [{"name": t["name"]} for t in tables], "source": "fabric"}
        return {"tables": [], "error": f"HTTP {resp.status_code}"}
    except Exception as e:
        return {"tables": [], "error": str(e)}


async def _discover_oracle_schema(config: Dict) -> Dict:
    """List relevant tables from Oracle ERP (GL accounts tables)."""
    gl_tables = [
        "GL_CODE_COMBINATIONS", "GL_LEDGERS", "FND_FLEX_VALUES",
        "GL_ACCOUNTS", "XLA_TRANSACTION_ENTITIES", "GL_IMPORT_REFERENCES",
    ]
    return {"tables": [{"name": t} for t in gl_tables], "source": "oracle"}


async def _run_ingestion(
    conn_id: str, integration_type: str, config: Dict,
    table_or_path: str, file_id: str, workspace_id: str, db: AsyncSession,
):
    """Background ingestion from external source to uploaded_files + chart_of_accounts."""
    try:
        import pandas as pd
        from sqlalchemy import select
        from app.models.uploaded_file import UploadedFile
        from app.services.ingestion_service import IngestionService

        df = None
        integration_type = integration_type.lower()

        if integration_type == "onelake":
            df = await _fetch_from_onelake(config, table_or_path)
        elif integration_type == "fabric":
            df = await _fetch_from_fabric(config, table_or_path)
        elif integration_type == "oracle":
            df = await _fetch_from_oracle(config, table_or_path)

        if df is None or df.empty:
            result = await db.execute(select(UploadedFile).where(UploadedFile.id == file_id))
            file_rec = result.scalar_one_or_none()
            if file_rec:
                file_rec.status = "error"
                file_rec.processing_error = "No data returned from source"
                await db.commit()
            return

        # Save to temp CSV
        storage_path = os.path.join(settings.UPLOAD_DIR, f"{file_id}_integration.csv")
        df.to_csv(storage_path, index=False)

        result = await db.execute(select(UploadedFile).where(UploadedFile.id == file_id))
        file_rec = result.scalar_one_or_none()
        if file_rec:
            file_rec.storage_path = storage_path
            file_rec.file_size = os.path.getsize(storage_path)
            file_rec.status = "processing"
            await db.commit()
            svc = IngestionService(db)
            await svc.process_file(file_rec)

            # Update last_sync_at on the connection
            conn_result = await db.execute(
                select(IntegrationConnection).where(IntegrationConnection.id == conn_id)
            )
            conn = conn_result.scalar_one_or_none()
            if conn:
                conn.last_sync_at = datetime.utcnow()
                await db.commit()
    except Exception as e:
        print(f"Integration ingestion failed: {e}")


async def _fetch_from_onelake(config: Dict, path: str):
    try:
        from azure.storage.filedatalake import DataLakeServiceClient
        from azure.identity import ClientSecretCredential
        import pandas as pd
        import io

        credential = ClientSecretCredential(config["tenant_id"], config["client_id"], config["client_secret"])
        account_url = f"https://{config['account_name']}.dfs.core.windows.net"
        client = DataLakeServiceClient(account_url=account_url, credential=credential)
        fs_client = client.get_file_system_client(config["container_name"])
        file_client = fs_client.get_file_client(path)
        download = file_client.download_file()
        content = download.readall()

        if path.endswith(".csv"):
            return pd.read_csv(io.BytesIO(content))
        elif path.endswith((".xlsx", ".xls")):
            return pd.read_excel(io.BytesIO(content))
    except Exception as e:
        print(f"OneLake fetch failed: {e}")
        return None


async def _fetch_from_fabric(config: Dict, table: str):
    try:
        import httpx
        import pandas as pd
        import io

        headers = {"Authorization": f"Bearer {config.get('access_token', '')}", "Content-Type": "application/json"}
        body = {"query": f"EVALUATE SELECTCOLUMNS('{table}', \"Code\", [{table}[AccountCode]], \"Desc\", [{table}[Description]])"}

        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(
                f"https://api.fabric.microsoft.com/v1/workspaces/{config['workspace_id']}/datasets/{config['dataset_id']}/executeQueries",
                headers=headers,
                json=body,
            )
        if resp.status_code == 200:
            data = resp.json()
            rows = data.get("results", [{}])[0].get("tables", [{}])[0].get("rows", [])
            return pd.DataFrame(rows)
    except Exception as e:
        print(f"Fabric fetch failed: {e}")
        return None


async def _fetch_from_oracle(config: Dict, table: str):
    try:
        import oracledb
        import pandas as pd

        conn = oracledb.connect(
            user=config["username"],
            password=config["password"],
            dsn=f"{config['host']}:{config.get('port', 1521)}/{config.get('service_name', 'ORCL')}",
        )
        df = pd.read_sql(f"SELECT * FROM {table} WHERE ROWNUM <= 100000", conn)
        conn.close()
        return df
    except Exception as e:
        print(f"Oracle fetch failed: {e}")
        return None


def _sanitise_config(config: Dict) -> Dict:
    """Remove plaintext passwords from stored config; keep only connection params."""
    sensitive_keys = {"client_secret", "password", "access_token", "api_key"}
    return {
        k: ("***" if k in sensitive_keys else v)
        for k, v in config.items()
    }
