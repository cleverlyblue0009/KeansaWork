"""
Celery tasks for background file processing.
Handles ingestion, embedding generation, and incremental updates.
"""
import asyncio
from app.tasks import celery_app


def run_async(coro):
    """Run async coroutine in a new event loop (for Celery worker context)."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(bind=True, max_retries=3, default_retry_delay=10, name="tasks.process_file")
def process_file_task(self, file_id: str, workspace_id: str = "default"):
    """
    Background task: parse uploaded file, extract accounts, build hierarchy.
    Triggers embedding generation after completion.
    """
    async def _run():
        from app.database import async_session_maker
        from app.models.uploaded_file import UploadedFile
        from app.services.ingestion_service import IngestionService
        from sqlalchemy import select

        async with async_session_maker() as db:
            result = await db.execute(select(UploadedFile).where(UploadedFile.id == file_id))
            file = result.scalar_one_or_none()
            if not file:
                return {"error": f"File {file_id} not found"}

            file.status = "processing"
            await db.commit()

            try:
                service = IngestionService(db)
                result_data = await service.process_file(file)
                # Queue embedding generation after successful ingestion
                generate_embeddings_task.delay(file_id)
                return {"status": "success", "row_count": result_data.get("row_count", 0)}
            except Exception as e:
                file.status = "error"
                file.processing_error = str(e)
                await db.commit()
                raise self.retry(exc=e)

    return run_async(_run())


@celery_app.task(bind=True, max_retries=2, default_retry_delay=30, name="tasks.generate_embeddings")
def generate_embeddings_task(self, file_id: str):
    """
    Background task: generate embeddings for all accounts in a file.
    Processes in batches to handle large datasets.
    """
    async def _run():
        from app.database import async_session_maker
        from app.models.chart_of_accounts import ChartOfAccounts
        from app.services.embedding_service import EmbeddingService
        from sqlalchemy import select

        async with async_session_maker() as db:
            result = await db.execute(
                select(ChartOfAccounts).where(ChartOfAccounts.file_id == file_id)
            )
            accounts = result.scalars().all()
            if not accounts:
                return {"status": "no_accounts", "file_id": file_id}

            service = EmbeddingService(db)
            batch_size = 50  # Smaller batches in background worker

            total_embedded = 0
            for i in range(0, len(accounts), batch_size):
                batch = accounts[i : i + batch_size]
                try:
                    result_data = await service.embed_accounts(batch)
                    total_embedded += result_data.get("count", 0)
                except Exception as e:
                    print(f"Embedding batch {i} failed: {e}")
                    continue

            return {"status": "success", "embedded": total_embedded, "file_id": file_id}

    return run_async(_run())


@celery_app.task(bind=True, max_retries=2, name="tasks.regenerate_account_embedding")
def regenerate_account_embedding_task(self, account_id: str):
    """
    Incremental update: re-embed a single account after inline edit.
    Triggered when description/account_code/type changes.
    """
    async def _run():
        from app.database import async_session_maker
        from app.models.chart_of_accounts import ChartOfAccounts
        from app.services.embedding_service import EmbeddingService
        from sqlalchemy import select

        async with async_session_maker() as db:
            result = await db.execute(
                select(ChartOfAccounts).where(ChartOfAccounts.id == account_id)
            )
            account = result.scalar_one_or_none()
            if not account:
                return {"error": "Account not found"}

            service = EmbeddingService(db)
            await service.embed_accounts([account])
            return {"status": "success", "account_id": account_id}

    return run_async(_run())


@celery_app.task(bind=True, name="tasks.process_chunked_file")
def process_chunked_file_task(self, file_id: str, total_chunks: int, storage_path: str):
    """
    After all chunks are assembled, trigger full processing pipeline.
    """
    async def _run():
        from app.database import async_session_maker
        from app.models.uploaded_file import UploadedFile
        from app.services.ingestion_service import IngestionService
        from sqlalchemy import select

        async with async_session_maker() as db:
            result = await db.execute(select(UploadedFile).where(UploadedFile.id == file_id))
            file = result.scalar_one_or_none()
            if not file:
                return {"error": "File not found"}

            file.status = "processing"
            file.storage_path = storage_path
            await db.commit()

            try:
                service = IngestionService(db)
                result_data = await service.process_file(file)
                generate_embeddings_task.delay(file_id)
                return {"status": "success", "row_count": result_data.get("row_count", 0)}
            except Exception as e:
                file.status = "error"
                file.processing_error = str(e)
                await db.commit()
                raise self.retry(exc=e)

    return run_async(_run())
