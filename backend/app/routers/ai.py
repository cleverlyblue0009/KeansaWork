"""
AI-specific API routes.
Embedding generation, semantic search, and single-account mapping.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.chart_of_accounts import ChartOfAccounts
from app.models.audit import AIReasoningLog

router = APIRouter(prefix="/api/ai", tags=["AI"])


@router.post("/embed/{file_id}")
async def generate_embeddings(file_id: str, db: AsyncSession = Depends(get_db)):
    """Generate embeddings for all accounts in a file."""
    accounts = (await db.execute(
        select(ChartOfAccounts).where(ChartOfAccounts.file_id == file_id)
    )).scalars().all()
    if not accounts:
        raise HTTPException(status_code=404, detail="No accounts found for file")
    from app.services.embedding_service import EmbeddingService
    service = EmbeddingService(db)
    result = await service.embed_accounts(accounts)
    return {"message": "Embeddings generated", "count": result["count"], "model": result["model"]}


@router.post("/search")
async def semantic_search(
    query: str, file_id: str, top_k: int = Query(default=5, le=20),
    db: AsyncSession = Depends(get_db),
):
    """Search for semantically similar accounts."""
    from app.services.embedding_service import EmbeddingService
    service = EmbeddingService(db)
    results = await service.search_similar(query, file_id, top_k)
    return results


@router.post("/map-single/{account_id}")
async def map_single_account(
    account_id: str, target_file_id: str, db: AsyncSession = Depends(get_db),
):
    """Map a single account to best target match (used during live editing)."""
    account = (await db.execute(
        select(ChartOfAccounts).where(ChartOfAccounts.id == account_id)
    )).scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    from app.services.mapping_service import MappingService
    service = MappingService(db)
    result = await service.map_single_account(account, target_file_id)
    return result


@router.get("/reasoning/{mapping_id}")
async def get_reasoning(mapping_id: str, db: AsyncSession = Depends(get_db)):
    """Get AI reasoning logs for a specific mapping."""
    result = await db.execute(
        select(AIReasoningLog).where(AIReasoningLog.mapping_id == mapping_id)
        .order_by(AIReasoningLog.created_at)
    )
    logs = result.scalars().all()
    return [
        {"id": l.id, "agent_name": l.agent_name, "input": l.input_json,
         "output": l.output_json, "duration_ms": l.duration_ms,
         "model": l.model_used, "tokens": l.tokens_used,
         "created_at": l.created_at.isoformat()}
        for l in logs
    ]
