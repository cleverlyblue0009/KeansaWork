"""
SQLAlchemy async database engine and session management.
Includes pgvector extension initialization.
"""
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import text
from app.config import settings


# Create async engine
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True,
)

# Session factory
async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# Base class for all ORM models
class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    """Dependency that yields a database session."""
    async with async_session_maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db():
    """Initialize database: create tables and enable pgvector extension."""
    async with engine.begin() as conn:
        # pgvector must be installed in this DB before any vector column is used.
        # Wrapped in try/except so a missing binary gives a clear message, not a crash.
        try:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        except Exception as ext_err:
            raise RuntimeError(
                "pgvector extension not available. "
                "Ensure the postgres container uses the pgvector/pgvector image, "
                "then run: docker exec <container> psql -U postgres -d coa_platform "
                "-c 'CREATE EXTENSION IF NOT EXISTS vector;'\n"
                f"Original error: {ext_err}"
            ) from ext_err
        await conn.run_sync(Base.metadata.create_all)

        # Drop workspace FK constraints so uploads work without a workspace row.
        # workspace_id is kept as a plain string partition key.
        for stmt in [
            "ALTER TABLE uploaded_files DROP CONSTRAINT IF EXISTS uploaded_files_workspace_id_fkey",
            "ALTER TABLE mapping_sessions DROP CONSTRAINT IF EXISTS mapping_sessions_workspace_id_fkey",
            "ALTER TABLE integration_connections DROP CONSTRAINT IF EXISTS integration_connections_workspace_id_fkey",
        ]:
            try:
                await conn.execute(text(stmt))
            except Exception:
                pass  # constraint may not exist on first run

        # Ensure embedding column exists with correct 384 dimensions (sentence-transformers).
        # Alembic may have created it as vector(3072) from an old OpenAI run, or may have
        # skipped it entirely if create_all ran before the migration.
        try:
            r = await conn.execute(text("""
                SELECT atttypmod
                FROM pg_attribute
                JOIN pg_class ON pg_class.oid = pg_attribute.attrelid
                WHERE pg_class.relname = 'embedding_vectors'
                  AND pg_attribute.attname = 'embedding'
                  AND NOT pg_attribute.attisdropped
            """))
            row = r.fetchone()
            if row is None:
                await conn.execute(text(
                    "ALTER TABLE embedding_vectors ADD COLUMN embedding vector(384)"
                ))
                print("✅ Added embedding column (384 dims)")
            elif row[0] != 384:
                # Wrong dimension — clear cached embeddings and recreate column
                await conn.execute(text("DELETE FROM embedding_vectors"))
                await conn.execute(text("ALTER TABLE embedding_vectors DROP COLUMN embedding"))
                await conn.execute(text(
                    "ALTER TABLE embedding_vectors ADD COLUMN embedding vector(384)"
                ))
                print(f"✅ Migrated embedding column from dim={row[0]} to 384")
        except Exception as e:
            print(f"⚠️  Embedding column check failed: {e}")


async def close_db():
    """Close database connections."""
    await engine.dispose()
