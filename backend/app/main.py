"""
AI Chart of Accounts & Semantic Account Mapping Platform
Main FastAPI application entry point with Socket.IO integration.
"""
import socketio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from app.config import settings
from app.database import init_db, close_db
from app.socket_instance import sio

# Rate limiter
limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"])


async def _seed_default_workspace():
    from app.database import async_session_maker
    from sqlalchemy import text
    async with async_session_maker() as s:
        try:
            row = (await s.execute(text("SELECT id FROM workspaces WHERE id='default' LIMIT 1"))).scalar()
            if row is None:
                await s.execute(text(
                    "INSERT INTO workspaces (id, name, slug, created_at, updated_at) "
                    "VALUES ('default','Default Workspace','default',NOW(),NOW()) "
                    "ON CONFLICT (id) DO NOTHING"
                ))
                await s.commit()
        except Exception:
            await s.rollback()


async def _ensure_embedding_dim_768():
    """Guarantee embedding_vectors.embedding is vector(768) using raw asyncpg with explicit transaction.

    SQLAlchemy + asyncpg wraps DDL in an implicit transaction that rolls back on connection
    close unless explicitly committed. This function bypasses that by issuing raw BEGIN/COMMIT.
    Runs on every startup; it's a no-op when the column is already correct.
    """
    import asyncpg
    raw_dsn = (
        settings.DATABASE_URL
        .replace("postgresql+asyncpg://", "postgresql://")
        .replace("asyncpg://", "postgresql://")
    )
    try:
        conn = await asyncpg.connect(raw_dsn)
    except Exception as e:
        print(f"[STARTUP] Could not connect for embedding dim check: {e}")
        return
    try:
        col_type = await conn.fetchval("""
            SELECT pg_catalog.format_type(a.atttypid, a.atttypmod)
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            WHERE c.relname = 'embedding_vectors'
              AND a.attname = 'embedding'
              AND a.attnum > 0
              AND NOT a.attisdropped
        """)
        if col_type is None:
            print("[STARTUP] embedding_vectors.embedding column not found — init_db will create it")
            return
        if col_type == "vector(768)":
            print("[STARTUP] Embedding column already vector(768) ✓")
            return
        # Wrong dimension — drop and recreate inside an explicit transaction
        await conn.execute("BEGIN")
        await conn.execute("DROP INDEX IF EXISTS ix_embedding_vectors_embedding")
        await conn.execute("DROP INDEX IF EXISTS embedding_vectors_embedding_idx")
        await conn.execute("DELETE FROM embedding_vectors")
        await conn.execute("ALTER TABLE embedding_vectors DROP COLUMN IF EXISTS embedding")
        await conn.execute("ALTER TABLE embedding_vectors ADD COLUMN embedding vector(768)")
        await conn.execute("COMMIT")
        # HNSW index build outside the transaction (expensive but idempotent)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS ix_embedding_vectors_embedding "
            "ON embedding_vectors USING hnsw (embedding vector_cosine_ops)"
        )
        print(f"[STARTUP] Fixed embedding column: {col_type!r} → vector(768). All existing vectors cleared.")
    except Exception as e:
        try:
            await conn.execute("ROLLBACK")
        except Exception:
            pass
        print(f"[STARTUP] Warning: Could not fix embedding column: {e}")
    finally:
        await conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    print("Starting COA Platform...")
    await init_db()
    print("Database initialized")
    await _seed_default_workspace()
    await _ensure_embedding_dim_768()
    yield
    await close_db()
    print("Application shutdown complete")


# FastAPI application
app = FastAPI(
    title="AI Chart of Accounts & Semantic Account Mapping Platform",
    description="Enterprise platform for COA management and AI-powered semantic account mapping",
    version="1.0.0",
    lifespan=lifespan,
)

# Rate limiting
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Request logging middleware
@app.middleware("http")
async def log_requests(request: Request, call_next):
    import time
    start = time.time()
    response = await call_next(request)
    duration = (time.time() - start) * 1000
    if request.url.path not in ("/api/health",):
        print(f"[{response.status_code}] {request.method} {request.url.path} — {duration:.0f}ms")
    return response

# Register API routers
from app.routers import files, coa, mappings, ai, auth, integrations

app.include_router(files.router)
app.include_router(coa.router)
app.include_router(mappings.router)
app.include_router(ai.router)
app.include_router(auth.router)
app.include_router(integrations.router)


# Health check
@app.get("/api/health")
async def health_check():
    return {"status": "healthy", "version": "1.0.0"}


# --- Socket.IO Event Handlers ---

@sio.event
async def connect(sid, environ):
    print(f"🔌 Client connected: {sid}")
    await sio.emit("connected", {"message": "Connected to COA Platform"}, room=sid)


@sio.event
async def disconnect(sid):
    print(f"🔌 Client disconnected: {sid}")


@sio.on("join_workspace")
async def join_workspace(sid, data):
    workspace_id = data.get("workspace_id", "default")
    sio.enter_room(sid, f"workspace_{workspace_id}")
    await sio.emit("joined", {"workspace_id": workspace_id}, room=sid)


@sio.on("account_updated")
async def handle_account_update(sid, data):
    """Broadcast account update to all clients in the workspace."""
    workspace_id = data.get("workspace_id", "default")
    await sio.emit("account:changed", data, room=f"workspace_{workspace_id}", skip_sid=sid)
    # Notify mapping module of potential stale mappings
    await sio.emit("mapping:stale", {
        "account_id": data.get("account_id"),
        "field": data.get("field_name"),
    }, room=f"workspace_{workspace_id}")


@sio.on("file_uploaded")
async def handle_file_upload(sid, data):
    """Broadcast new file upload to all clients."""
    workspace_id = data.get("workspace_id", "default")
    await sio.emit("file:uploaded", data, room=f"workspace_{workspace_id}")


@sio.on("mapping_completed")
async def handle_mapping_complete(sid, data):
    """Broadcast mapping completion."""
    workspace_id = data.get("workspace_id", "default")
    await sio.emit("mapping:updated", data, room=f"workspace_{workspace_id}")


# Mount Socket.IO as ASGI app
socket_app = socketio.ASGIApp(sio, other_asgi_app=app)

# Override the app to use socket_app when running with uvicorn
app = socket_app
