"""
Celery tasks for background AI mapping operations.
Handles full session mapping and re-mapping triggered by inline edits.
"""
import asyncio
from app.tasks import celery_app


def run_async(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(bind=True, max_retries=1, time_limit=3600, name="tasks.run_ai_mapping")
def run_ai_mapping_task(self, session_id: str, force_remap: bool = False, workspace_id: str = "default"):
    """
    Background task: run full AI semantic mapping for a session.
    Emits Socket.IO events for progress and completion.
    """
    async def _run():
        from app.database import async_session_maker
        from app.models.mapping import MappingSession
        from app.services.mapping_service import MappingService
        from sqlalchemy import select

        async with async_session_maker() as db:
            result = await db.execute(
                select(MappingSession).where(MappingSession.id == session_id)
            )
            session = result.scalar_one_or_none()
            if not session:
                return {"error": f"Session {session_id} not found"}

            session.status = "mapping"
            await db.commit()

            try:
                service = MappingService(db)
                stats = await service.run_mapping(session, force_remap=force_remap)
                session.status = "review"
                session.mapped_count = stats.get("mapped", 0)
                session.auto_mapped_count = stats.get("auto_accepted", 0)
                session.review_count = stats.get("review", 0)
                session.unresolved_count = stats.get("unresolved", 0)
                await db.commit()
                return {"status": "success", "stats": stats, "session_id": session_id}
            except Exception as e:
                session.status = "draft"
                await db.commit()
                raise self.retry(exc=e)

    return run_async(_run())


@celery_app.task(bind=True, max_retries=2, name="tasks.remap_stale_accounts")
def remap_stale_accounts_task(self, session_id: str):
    """
    Re-map only stale accounts in a session (triggered after inline edits).
    Much faster than full re-mapping.
    """
    async def _run():
        from app.database import async_session_maker
        from app.models.mapping import MappingSession, AccountMapping
        from app.models.chart_of_accounts import ChartOfAccounts
        from app.services.mapping_service import MappingService
        from sqlalchemy import select

        async with async_session_maker() as db:
            result = await db.execute(
                select(MappingSession).where(MappingSession.id == session_id)
            )
            session = result.scalar_one_or_none()
            if not session:
                return {"error": "Session not found"}

            # Get stale mappings
            stale = (await db.execute(
                select(AccountMapping).where(
                    AccountMapping.session_id == session_id,
                    AccountMapping.is_stale == True,
                )
            )).scalars().all()

            if not stale:
                return {"status": "no_stale_mappings"}

            service = MappingService(db)
            remapped = 0
            for mapping in stale:
                account = (await db.execute(
                    select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.source_account_id)
                )).scalar_one_or_none()
                if account:
                    await service._map_account(account, session)
                    remapped += 1

            await db.commit()
            return {"status": "success", "remapped": remapped}

    return run_async(_run())


@celery_app.task(bind=True, name="tasks.export_mapping_session")
def export_mapping_session_task(self, session_id: str, export_format: str = "xlsx"):
    """
    Background task: export a mapping session to XLSX or CSV.
    Returns the file path for download.
    """
    async def _run():
        import os
        import pandas as pd
        from app.database import async_session_maker
        from app.models.mapping import MappingSession, AccountMapping
        from app.models.chart_of_accounts import ChartOfAccounts
        from app.config import settings
        from sqlalchemy import select

        async with async_session_maker() as db:
            result = await db.execute(
                select(MappingSession).where(MappingSession.id == session_id)
            )
            session = result.scalar_one_or_none()
            if not session:
                return {"error": "Session not found"}

            mappings = (await db.execute(
                select(AccountMapping).where(AccountMapping.session_id == session_id)
                .order_by(AccountMapping.confidence.desc())
            )).scalars().all()

            rows = []
            for m in mappings:
                src = (await db.execute(
                    select(ChartOfAccounts).where(ChartOfAccounts.id == m.source_account_id)
                )).scalar_one_or_none()
                tgt = None
                if m.target_account_id:
                    tgt = (await db.execute(
                        select(ChartOfAccounts).where(ChartOfAccounts.id == m.target_account_id)
                    )).scalar_one_or_none()

                rows.append({
                    "Source Code": src.account_code if src else "",
                    "Source Description": src.description if src else "",
                    "Source Type": src.account_type if src else "",
                    "Target Code": tgt.account_code if tgt else "",
                    "Target Description": tgt.description if tgt else "",
                    "Target Type": tgt.account_type if tgt else "",
                    "Confidence": f"{m.confidence:.2%}",
                    "Status": m.status,
                    "Mapped By": m.mapped_by,
                    "AI Reasoning": m.ai_reasoning or "",
                    "Stale": "Yes" if m.is_stale else "No",
                })

            df = pd.DataFrame(rows)
            export_dir = os.path.join(settings.UPLOAD_DIR, "exports")
            os.makedirs(export_dir, exist_ok=True)
            filename = f"mapping_{session_id[:8]}_{session.name[:20].replace(' ', '_')}.{export_format}"
            filepath = os.path.join(export_dir, filename)

            if export_format == "xlsx":
                df.to_excel(filepath, index=False, engine="openpyxl")
            else:
                df.to_csv(filepath, index=False)

            return {"status": "success", "filepath": filepath, "filename": filename}

    return run_async(_run())
