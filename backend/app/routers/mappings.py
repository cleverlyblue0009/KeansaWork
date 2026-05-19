"""
Mapping session and account mapping API routes.
Supports creating sessions, running AI mapping, manual overrides, reviews, and exports.
"""
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update
from datetime import datetime
from app.database import get_db
from app.models.mapping import MappingSession, AccountMapping, MappingReview
from app.models.uploaded_file import UploadedFile
from app.models.chart_of_accounts import ChartOfAccounts
from app.schemas.mapping_schemas import (
    CreateMappingSessionRequest, MappingSessionResponse, MappingResultResponse,
    ManualMappingRequest, ReviewDecisionRequest, MappingReviewResponse,
    RunAIMappingRequest, BulkMappingAction, MappingStatsResponse,
    RenameSessionRequest,
)

router = APIRouter(prefix="/api/mappings", tags=["Mappings"])


@router.post("/sessions", response_model=MappingSessionResponse)
async def create_mapping_session(
    request: CreateMappingSessionRequest, db: AsyncSession = Depends(get_db),
):
    """Create a new mapping session between source and target files."""
    # Verify files exist
    for fid in [request.source_file_id, request.target_file_id]:
        r = await db.execute(select(UploadedFile).where(UploadedFile.id == fid))
        if not r.scalar_one_or_none():
            raise HTTPException(status_code=404, detail=f"File {fid} not found")
    # Count source accounts
    count = (await db.execute(
        select(func.count()).where(ChartOfAccounts.file_id == request.source_file_id)
    )).scalar()
    session = MappingSession(
        workspace_id=request.workspace_id, source_file_id=request.source_file_id,
        target_file_id=request.target_file_id, name=request.name,
        total_accounts=count, status="draft",
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return MappingSessionResponse.model_validate(session)


@router.get("/sessions", response_model=List[MappingSessionResponse])
async def list_sessions(
    workspace_id: str = Query(default="default"), db: AsyncSession = Depends(get_db),
):
    """List all mapping sessions."""
    result = await db.execute(
        select(MappingSession).where(MappingSession.workspace_id == workspace_id)
        .order_by(MappingSession.created_at.desc())
    )
    return [MappingSessionResponse.model_validate(s) for s in result.scalars().all()]


@router.get("/sessions/{session_id}", response_model=MappingSessionResponse)
async def get_session(session_id: str, db: AsyncSession = Depends(get_db)):
    """Get mapping session details."""
    result = await db.execute(select(MappingSession).where(MappingSession.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return MappingSessionResponse.model_validate(session)


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_mapping_session(session_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a mapping session and all its associated mappings."""
    from sqlalchemy import delete as _delete
    result = await db.execute(select(MappingSession).where(MappingSession.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    await db.execute(_delete(AccountMapping).where(AccountMapping.session_id == session_id))
    await db.delete(session)
    await db.commit()


@router.patch("/sessions/{session_id}/rename", response_model=MappingSessionResponse)
async def rename_mapping_session(
    session_id: str, request: RenameSessionRequest, db: AsyncSession = Depends(get_db),
):
    """Rename (re-label) a mapping session."""
    result = await db.execute(select(MappingSession).where(MappingSession.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session.session_label = request.session_label
    session.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(session)
    return MappingSessionResponse.model_validate(session)


@router.post("/sessions/{session_id}/run-ai")
async def run_ai_mapping(
    session_id: str,
    background_tasks: BackgroundTasks,
    request: RunAIMappingRequest = RunAIMappingRequest(),
    db: AsyncSession = Depends(get_db),
):
    """Queue AI mapping as a background job and return immediately."""
    result = await db.execute(select(MappingSession).where(MappingSession.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session.status = "mapping"
    await db.commit()

    from app.services.job_tracker import create_job
    job_id = create_job(session_id)
    background_tasks.add_task(_run_mapping_background, session_id, request.force_remap, request.domain)
    return {"job_id": job_id, "status": "queued", "message": "Mapping started"}


async def _run_mapping_background(session_id: str, force_remap: bool, domain: Optional[str]):
    """Runs in FastAPI BackgroundTasks — owns its own DB session."""
    from app.database import async_session_maker
    from app.services.mapping_service import MappingService
    from app.services.domain_detector import detect_domain
    from app.models.chart_of_accounts import ChartOfAccounts as _COA
    from app.socket_instance import sio as _sio
    from app.services.job_tracker import update_job, complete_job, fail_job
    import traceback

    async with async_session_maker() as db:
        try:
            session = (await db.execute(
                select(MappingSession).where(MappingSession.id == session_id)
            )).scalar_one_or_none()
            if not session:
                fail_job(session_id, "Session not found")
                return

            update_job(session_id, status="running", progress=3, message="Detecting domain…")

            if not domain:
                sample_rows = (await db.execute(
                    select(_COA).where(_COA.file_id == session.source_file_id).limit(15)
                )).scalars().all()
                sample_dicts = [{"description": a.description, "account_code": a.account_code} for a in sample_rows]
                domain = await detect_domain(sample_dicts)

            session.detected_domain = domain

            async def on_progress(pct: int, msg: str):
                update_job(session_id, progress=pct, message=msg)
                try:
                    await _sio.emit("mapping:progress", {
                        "session_id": session_id, "progress": pct, "message": msg,
                    }, room="workspace_default")
                except Exception:
                    pass

            service = MappingService(db, progress_callback=on_progress)
            stats = await service.run_mapping(session, force_remap=force_remap, domain=domain)

            session.status = "review"
            session.mapped_count = stats.get("mapped", 0)
            session.auto_mapped_count = stats.get("auto_accepted", 0)
            session.review_count = stats.get("review", 0)
            session.unresolved_count = stats.get("unresolved", 0)
            session.completed_at = datetime.utcnow()
            await db.commit()

            complete_job(session_id, stats=stats)

            review_count = stats.get("review", 0)
            await _sio.emit("mapping:updated", {
                "session_id": session_id,
                "session_name": session.session_label or session.name,
                "stats": stats, "domain": domain, "review_count": review_count,
                "workspace_id": "default",
            }, room="workspace_default")

        except Exception as exc:
            traceback.print_exc()
            fail_job(session_id, str(exc))
            try:
                await db.rollback()
                fresh = (await db.execute(
                    select(MappingSession).where(MappingSession.id == session_id)
                )).scalar_one_or_none()
                if fresh:
                    fresh.status = "draft"
                    await db.commit()
            except Exception:
                await db.rollback()


@router.get("/sessions/{session_id}/job")
async def get_job_status(session_id: str):
    """Poll the progress of a running mapping job."""
    from app.services.job_tracker import get_job
    return get_job(session_id)


@router.get("/sessions/{session_id}/results", response_model=List[MappingResultResponse])
async def get_mapping_results(
    session_id: str, status: Optional[str] = None,
    page: int = Query(default=1, ge=1), page_size: int = Query(default=50, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Get mapping results for a session."""
    query = select(AccountMapping).where(AccountMapping.session_id == session_id)
    if status:
        query = query.where(AccountMapping.status == status)
    query = query.order_by(AccountMapping.confidence.desc()).offset((page-1)*page_size).limit(page_size)
    result = await db.execute(query)
    mappings = result.scalars().all()
    responses = []
    for m in mappings:
        # Fetch source and target account details
        src = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.source_account_id))).scalar_one_or_none()
        tgt = None
        if m.target_account_id:
            tgt = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.target_account_id))).scalar_one_or_none()
        resp = MappingResultResponse(
            id=m.id, session_id=m.session_id, source_account_id=m.source_account_id,
            target_account_id=m.target_account_id, confidence=m.confidence,
            similarity_score=m.similarity_score, status=m.status,
            ai_reasoning=m.ai_reasoning, mapped_by=m.mapped_by,
            candidate_matches=m.candidate_matches, is_stale=m.is_stale,
            source_account={"id": src.id, "account_code": src.account_code,
                "description": src.description, "account_type": src.account_type} if src else None,
            target_account={"id": tgt.id, "account_code": tgt.account_code,
                "description": tgt.description, "account_type": tgt.account_type} if tgt else None,
            created_at=m.created_at, updated_at=m.updated_at,
        )
        responses.append(resp)
    return responses


@router.put("/{mapping_id}", response_model=MappingResultResponse)
async def manual_mapping(
    mapping_id: str, request: ManualMappingRequest, db: AsyncSession = Depends(get_db),
):
    """Manually override a mapping."""
    result = await db.execute(select(AccountMapping).where(AccountMapping.id == mapping_id))
    mapping = result.scalar_one_or_none()
    if not mapping:
        raise HTTPException(status_code=404, detail="Mapping not found")
    mapping.target_account_id = request.target_account_id
    mapping.mapped_by = "manual"
    mapping.status = "approved"
    mapping.confidence = 1.0
    mapping.is_stale = False
    mapping.updated_at = datetime.utcnow()
    # Record review
    review = MappingReview(mapping_id=mapping_id, decision="remapped",
        comment=request.comment, new_target_id=request.target_account_id)
    db.add(review)
    await db.commit()
    await db.refresh(mapping)
    src = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.source_account_id))).scalar_one_or_none()
    tgt = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.target_account_id))).scalar_one_or_none()
    return MappingResultResponse(
        id=mapping.id, session_id=mapping.session_id,
        source_account_id=mapping.source_account_id, target_account_id=mapping.target_account_id,
        confidence=mapping.confidence, similarity_score=mapping.similarity_score,
        status=mapping.status, ai_reasoning=mapping.ai_reasoning, mapped_by=mapping.mapped_by,
        candidate_matches=mapping.candidate_matches, is_stale=mapping.is_stale,
        source_account={"id": src.id, "account_code": src.account_code, "description": src.description, "account_type": src.account_type} if src else None,
        target_account={"id": tgt.id, "account_code": tgt.account_code, "description": tgt.description, "account_type": tgt.account_type} if tgt else None,
        created_at=mapping.created_at, updated_at=mapping.updated_at,
    )


@router.post("/{mapping_id}/review", response_model=MappingReviewResponse)
async def review_mapping(
    mapping_id: str, request: ReviewDecisionRequest, db: AsyncSession = Depends(get_db),
):
    """Submit a review decision for a mapping."""
    result = await db.execute(select(AccountMapping).where(AccountMapping.id == mapping_id))
    mapping = result.scalar_one_or_none()
    if not mapping:
        raise HTTPException(status_code=404, detail="Mapping not found")
    review = MappingReview(mapping_id=mapping_id, decision=request.decision, comment=request.comment)
    if request.decision == "approved":
        mapping.status = "approved"
    elif request.decision == "rejected":
        mapping.status = "rejected"
    elif request.decision == "remapped" and request.new_target_id:
        mapping.target_account_id = request.new_target_id
        mapping.status = "approved"
        mapping.mapped_by = "hybrid"
        review.new_target_id = request.new_target_id
    db.add(review)
    await db.commit()

    # Broadcast review decision via socket
    from app.socket_instance import sio as _sio
    await _sio.emit("mapping:review_updated", {
        "mapping_id": mapping_id,
        "decision": request.decision,
        "session_id": mapping.session_id,
        "workspace_id": "default",
    }, room="workspace_default")

    # Human feedback loop — record approved/remapped mappings as training data
    if request.decision in ("approved", "remapped") and mapping.target_account_id:
        try:
            src = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.source_account_id))).scalar_one_or_none()
            tgt = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.target_account_id))).scalar_one_or_none()
            if src and tgt:
                from app.services.rag_service import RAGService
                rag = RAGService(db)
                await rag.record_feedback(
                    source_description=src.description, source_code=src.account_code, source_type=src.account_type,
                    target_description=tgt.description, target_code=tgt.account_code, target_type=tgt.account_type,
                    confidence=mapping.confidence, feedback_source="manual_review",
                )
        except Exception:
            pass

    await db.refresh(review)
    return MappingReviewResponse.model_validate(review)


@router.get("/sessions/{session_id}/stats", response_model=MappingStatsResponse)
async def get_mapping_stats(session_id: str, db: AsyncSession = Depends(get_db)):
    """Get mapping statistics for a session."""
    mappings = (await db.execute(
        select(AccountMapping).where(AccountMapping.session_id == session_id)
    )).scalars().all()
    if not mappings:
        return MappingStatsResponse(total=0, auto_accepted=0, in_review=0,
            approved=0, rejected=0, unresolved=0, stale=0, average_confidence=0.0)
    total = len(mappings)
    return MappingStatsResponse(
        total=total,
        auto_accepted=sum(1 for m in mappings if m.status == "auto_accepted"),
        in_review=sum(1 for m in mappings if m.status == "review"),
        approved=sum(1 for m in mappings if m.status == "approved"),
        rejected=sum(1 for m in mappings if m.status == "rejected"),
        unresolved=sum(1 for m in mappings if m.status == "unresolved"),
        stale=sum(1 for m in mappings if m.is_stale),
        average_confidence=sum(m.confidence for m in mappings) / total if total > 0 else 0.0,
    )


@router.post("/sessions/{session_id}/bulk-action")
async def bulk_mapping_action(
    session_id: str, request: BulkMappingAction, db: AsyncSession = Depends(get_db),
):
    """Perform bulk action on multiple mappings."""
    status_map = {"accept_all": "approved", "reject_all": "rejected", "send_to_review": "review"}
    new_status = status_map.get(request.action)
    if not new_status:
        raise HTTPException(status_code=400, detail=f"Invalid action: {request.action}")
    await db.execute(
        update(AccountMapping)
        .where(AccountMapping.id.in_(request.mapping_ids))
        .values(status=new_status, updated_at=datetime.utcnow())
    )
    await db.commit()
    return {"message": f"Updated {len(request.mapping_ids)} mappings", "new_status": new_status}


@router.get("/export-all")
async def export_all_sessions(
    workspace_id: str = Query(default="default"),
    format: str = Query(default="xlsx", pattern="^(xlsx|csv)$"),
    db: AsyncSession = Depends(get_db),
):
    """Export every mapping session in the workspace to a single file (one sheet per session for XLSX, one CSV with session column)."""
    import pandas as pd
    import os
    from fastapi.responses import FileResponse
    from app.config import settings

    sessions = (await db.execute(
        select(MappingSession).where(MappingSession.workspace_id == workspace_id)
        .order_by(MappingSession.created_at.desc())
    )).scalars().all()

    export_dir = os.path.join(settings.UPLOAD_DIR, "exports")
    os.makedirs(export_dir, exist_ok=True)

    if format == "xlsx":
        filename = f"all_mappings_{workspace_id}.xlsx"
        filepath = os.path.join(export_dir, filename)
        writer = pd.ExcelWriter(filepath, engine="openpyxl")
        for session in sessions:
            mappings = (await db.execute(
                select(AccountMapping).where(AccountMapping.session_id == session.id)
                .order_by(AccountMapping.confidence.desc())
            )).scalars().all()
            rows = []
            for m in mappings:
                src = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.source_account_id))).scalar_one_or_none()
                tgt = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.target_account_id))).scalar_one_or_none() if m.target_account_id else None
                rows.append({
                    "Source Code": src.account_code if src else "",
                    "Source Description": src.description if src else "",
                    "Source Type": src.account_type if src else "",
                    "Target Code": tgt.account_code if tgt else "",
                    "Target Description": tgt.description if tgt else "",
                    "Target Type": tgt.account_type if tgt else "",
                    "Confidence %": f"{m.confidence * 100:.1f}%",
                    "Status": m.status,
                    "Mapped By": m.mapped_by,
                    "AI Reasoning": (m.ai_reasoning or "")[:500],
                    "Stale": "Yes" if m.is_stale else "No",
                })
            sheet_name = (session.session_label or session.name)[:31].replace("/", "_").replace("\\", "_")
            df = pd.DataFrame(rows) if rows else pd.DataFrame(columns=["Source Code", "Source Description", "Target Code", "Status"])
            df.to_excel(writer, sheet_name=sheet_name or f"Session_{session.id[:8]}", index=False)
        writer.close()
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        filename = f"all_mappings_{workspace_id}.csv"
        filepath = os.path.join(export_dir, filename)
        all_rows = []
        for session in sessions:
            session_name = session.session_label or session.name
            mappings = (await db.execute(
                select(AccountMapping).where(AccountMapping.session_id == session.id)
                .order_by(AccountMapping.confidence.desc())
            )).scalars().all()
            for m in mappings:
                src = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.source_account_id))).scalar_one_or_none()
                tgt = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.target_account_id))).scalar_one_or_none() if m.target_account_id else None
                all_rows.append({
                    "Session": session_name,
                    "Source Code": src.account_code if src else "",
                    "Source Description": src.description if src else "",
                    "Source Type": src.account_type if src else "",
                    "Target Code": tgt.account_code if tgt else "",
                    "Target Description": tgt.description if tgt else "",
                    "Target Type": tgt.account_type if tgt else "",
                    "Confidence %": f"{m.confidence * 100:.1f}%",
                    "Status": m.status,
                    "Mapped By": m.mapped_by,
                    "AI Reasoning": (m.ai_reasoning or "")[:500],
                    "Stale": "Yes" if m.is_stale else "No",
                })
        pd.DataFrame(all_rows).to_csv(filepath, index=False)
        media_type = "text/csv"

    return FileResponse(filepath, media_type=media_type, filename=filename)


@router.post("/sessions/{session_id}/export")
async def export_mapping_session(
    session_id: str,
    format: str = Query(default="xlsx", pattern="^(xlsx|csv)$"),
    db: AsyncSession = Depends(get_db),
):
    """Export a mapping session to XLSX or CSV and return download URL."""
    result = await db.execute(select(MappingSession).where(MappingSession.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    import pandas as pd
    import os
    from fastapi.responses import FileResponse
    from app.config import settings

    mappings = (await db.execute(
        select(AccountMapping).where(AccountMapping.session_id == session_id)
        .order_by(AccountMapping.confidence.desc())
    )).scalars().all()

    rows = []
    for m in mappings:
        src = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.source_account_id))).scalar_one_or_none()
        tgt = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.target_account_id))).scalar_one_or_none() if m.target_account_id else None
        rows.append({
            "Source Code": src.account_code if src else "",
            "Source Description": src.description if src else "",
            "Source Type": src.account_type if src else "",
            "Target Code": tgt.account_code if tgt else "",
            "Target Description": tgt.description if tgt else "",
            "Target Type": tgt.account_type if tgt else "",
            "Confidence %": f"{m.confidence * 100:.1f}%",
            "Status": m.status,
            "Mapped By": m.mapped_by,
            "AI Reasoning": (m.ai_reasoning or "")[:500],
            "Stale": "Yes" if m.is_stale else "No",
        })

    df = pd.DataFrame(rows)
    export_dir = os.path.join(settings.UPLOAD_DIR, "exports")
    os.makedirs(export_dir, exist_ok=True)
    safe_name = session.name[:30].replace(" ", "_").replace("/", "_")
    filename = f"mapping_{session_id[:8]}_{safe_name}.{format}"
    filepath = os.path.join(export_dir, filename)

    if format == "xlsx":
        df.to_excel(filepath, index=False, engine="openpyxl")
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        df.to_csv(filepath, index=False)
        media_type = "text/csv"

    return FileResponse(filepath, media_type=media_type, filename=filename)


@router.get("/review-queue")
async def get_review_queue(
    workspace_id: str = Query(default="default"), db: AsyncSession = Depends(get_db),
):
    """Get all mappings pending human review across sessions."""
    result = await db.execute(
        select(AccountMapping).join(MappingSession)
        .where(MappingSession.workspace_id == workspace_id, AccountMapping.status == "review")
        .order_by(AccountMapping.confidence.asc()).limit(100)
    )
    mappings = result.scalars().all()
    items = []
    for m in mappings:
        src = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.source_account_id))).scalar_one_or_none()
        tgt = (await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == m.target_account_id))).scalar_one_or_none() if m.target_account_id else None
        items.append({
            "id": m.id, "session_id": m.session_id, "confidence": m.confidence,
            "ai_reasoning": m.ai_reasoning,
            "source": {"code": src.account_code, "description": src.description, "type": src.account_type} if src else None,
            "target": {"code": tgt.account_code, "description": tgt.description, "type": tgt.account_type} if tgt else None,
        })
    return items
