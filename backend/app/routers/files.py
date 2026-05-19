"""
File upload and management API routes.
Supports chunked upload for large files, file listing, and processing triggers.
"""
import os
import uuid
import shutil
import json
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, Query, Header
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_db
from app.models.uploaded_file import UploadedFile
from app.models.chart_of_accounts import ChartOfAccounts
from app.schemas import FileUploadResponse, FileListItem, FileDetailResponse
from app.config import settings

router = APIRouter(prefix="/api/files", tags=["Files"])


@router.post("/upload", response_model=List[FileUploadResponse])
async def upload_files(
    files: List[UploadFile] = File(...),
    workspace_id: str = Query(default="default"),
    db: AsyncSession = Depends(get_db),
):
    """Upload one or more files (CSV, XLSX, XLS). Supports multiple simultaneous uploads."""
    responses = []
    
    for file in files:
        # Validate file type
        ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
        if ext not in ("csv", "xlsx", "xls"):
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type: {ext}. Supported: csv, xlsx, xls",
            )
        
        # Generate unique filename
        file_id = str(uuid.uuid4())
        safe_name = f"{file_id}_{file.filename}"
        storage_path = os.path.join(settings.UPLOAD_DIR, safe_name)
        
        # Save file to disk
        os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
        with open(storage_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)
        
        file_size = len(content)
        
        # Create database record
        db_file = UploadedFile(
            id=file_id,
            workspace_id=workspace_id,
            filename=safe_name,
            original_filename=file.filename,
            file_type=ext,
            file_size=file_size,
            storage_path=storage_path,
            status="pending",
            source_type="upload",
        )
        db.add(db_file)
        await db.flush()

        # Auto-process inline so the file goes straight to "ready"
        try:
            from app.services.ingestion_service import IngestionService
            db_file.status = "processing"
            await db.flush()
            result_data = await IngestionService(db).process_file(db_file)
            status = "ready"
        except Exception as proc_err:
            db_file.status = "error"
            db_file.processing_error = str(proc_err)[:2000]
            await db.flush()
            status = "error"

        responses.append(FileUploadResponse(
            id=file_id,
            filename=safe_name,
            original_filename=file.filename,
            file_type=ext,
            file_size=file_size,
            status=status,
            created_at=db_file.created_at,
        ))

    await db.commit()
    return responses


@router.get("", response_model=List[FileListItem])
async def list_files(
    workspace_id: str = Query(default="default"),
    db: AsyncSession = Depends(get_db),
):
    """List all uploaded files for a workspace."""
    result = await db.execute(
        select(UploadedFile)
        .where(UploadedFile.workspace_id == workspace_id)
        .order_by(UploadedFile.created_at.desc())
    )
    files = result.scalars().all()
    return [FileListItem.model_validate(f) for f in files]


@router.get("/{file_id}", response_model=FileDetailResponse)
async def get_file(file_id: str, db: AsyncSession = Depends(get_db)):
    """Get file details including schema info."""
    result = await db.execute(
        select(UploadedFile).where(UploadedFile.id == file_id)
    )
    file = result.scalar_one_or_none()
    if not file:
        raise HTTPException(status_code=404, detail="File not found")
    return FileDetailResponse.model_validate(file)


@router.delete("/{file_id}")
async def delete_file(file_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a file and its associated accounts."""
    result = await db.execute(
        select(UploadedFile).where(UploadedFile.id == file_id)
    )
    file = result.scalar_one_or_none()
    if not file:
        raise HTTPException(status_code=404, detail="File not found")

    # Collect affected sessions before deleting (accounts → mappings → sessions)
    from app.models.mapping import AccountMapping, MappingSession
    accounts = (await db.execute(
        select(ChartOfAccounts).where(ChartOfAccounts.file_id == file_id)
    )).scalars().all()
    account_ids = [a.id for a in accounts]
    account_codes = [a.account_code for a in accounts]

    affected_sessions: list[dict] = []
    if account_ids:
        from sqlalchemy import or_
        stale_rows = (await db.execute(
            select(AccountMapping, MappingSession)
            .join(MappingSession, MappingSession.id == AccountMapping.session_id)
            .where(or_(
                AccountMapping.source_account_id.in_(account_ids),
                AccountMapping.target_account_id.in_(account_ids),
            ))
        )).all()
        seen: set[str] = set()
        for mapping, session in stale_rows:
            if session.id not in seen:
                seen.add(session.id)
                affected_sessions.append({
                    "session_id": session.id,
                    "session_name": session.session_label or session.name,
                })

    # Delete physical file
    if os.path.exists(file.storage_path):
        os.remove(file.storage_path)

    await db.delete(file)
    await db.commit()

    # Broadcast deletion event with affected session context
    from app.socket_instance import sio as _sio
    await _sio.emit("account:deleted", {
        "file_id": file_id,
        "filename": file.original_filename,
        "account_count": len(account_ids),
        "account_codes": account_codes[:10],  # first 10 for display
        "affected_sessions": affected_sessions,
        "workspace_id": "default",
    }, room="workspace_default")

    return {"message": "File deleted successfully"}


@router.post("/chunked/init")
async def init_chunked_upload(
    filename: str = Query(...),
    total_size: int = Query(...),
    total_chunks: int = Query(...),
    workspace_id: str = Query(default="default"),
    db: AsyncSession = Depends(get_db),
):
    """
    Initialise a chunked upload session for large files (>50MB).
    Returns an upload_id to use for subsequent chunk uploads.
    """
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ("csv", "xlsx", "xls"):
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if total_size > max_bytes:
        raise HTTPException(status_code=413, detail=f"File too large. Max {settings.MAX_UPLOAD_SIZE_MB}MB")

    upload_id = str(uuid.uuid4())
    chunk_dir = os.path.join(settings.UPLOAD_DIR, "chunks", upload_id)
    os.makedirs(chunk_dir, exist_ok=True)

    # Save session metadata
    meta = {
        "upload_id": upload_id,
        "filename": filename,
        "total_size": total_size,
        "total_chunks": total_chunks,
        "workspace_id": workspace_id,
        "received_chunks": [],
        "file_type": ext,
    }
    with open(os.path.join(chunk_dir, "meta.json"), "w") as f:
        json.dump(meta, f)

    return {"upload_id": upload_id, "chunk_size": 5 * 1024 * 1024}  # 5MB suggested chunk size


@router.post("/chunked/{upload_id}/chunk/{chunk_index}")
async def upload_chunk(
    upload_id: str,
    chunk_index: int,
    chunk: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """Upload a single chunk for a chunked upload session."""
    chunk_dir = os.path.join(settings.UPLOAD_DIR, "chunks", upload_id)
    meta_path = os.path.join(chunk_dir, "meta.json")

    if not os.path.exists(meta_path):
        raise HTTPException(status_code=404, detail="Upload session not found")

    with open(meta_path) as f:
        meta = json.load(f)

    chunk_path = os.path.join(chunk_dir, f"chunk_{chunk_index:04d}")
    content = await chunk.read()
    with open(chunk_path, "wb") as f:
        f.write(content)

    meta["received_chunks"].append(chunk_index)
    with open(meta_path, "w") as f:
        json.dump(meta, f)

    received = len(meta["received_chunks"])
    total = meta["total_chunks"]
    progress = int((received / total) * 100)

    if received == total:
        # All chunks received — assemble the file
        return await _assemble_chunks(upload_id, meta, db)

    return {"upload_id": upload_id, "chunk_index": chunk_index, "progress": progress, "status": "uploading"}


async def _assemble_chunks(upload_id: str, meta: dict, db: AsyncSession):
    """Assemble all chunks into final file and create DB record."""
    chunk_dir = os.path.join(settings.UPLOAD_DIR, "chunks", upload_id)
    total_chunks = meta["total_chunks"]
    filename = meta["filename"]
    ext = meta["file_type"]

    file_id = str(uuid.uuid4())
    safe_name = f"{file_id}_{filename}"
    storage_path = os.path.join(settings.UPLOAD_DIR, safe_name)

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    with open(storage_path, "wb") as out:
        for i in range(total_chunks):
            chunk_path = os.path.join(chunk_dir, f"chunk_{i:04d}")
            with open(chunk_path, "rb") as chunk_f:
                out.write(chunk_f.read())

    file_size = os.path.getsize(storage_path)

    db_file = UploadedFile(
        id=file_id,
        workspace_id=meta["workspace_id"],
        filename=safe_name,
        original_filename=filename,
        file_type=ext,
        file_size=file_size,
        storage_path=storage_path,
        status="pending",
        source_type="upload",
    )
    db.add(db_file)
    await db.commit()

    # Clean up chunks directory
    shutil.rmtree(chunk_dir, ignore_errors=True)

    # Queue background processing
    from app.tasks.file_tasks import process_file_task
    process_file_task.delay(file_id, meta["workspace_id"])

    return {
        "upload_id": upload_id,
        "file_id": file_id,
        "status": "assembled",
        "progress": 100,
        "message": "File assembled and queued for processing",
    }


@router.get("/chunked/{upload_id}/status")
async def chunked_upload_status(upload_id: str):
    """Get the status of a chunked upload session."""
    chunk_dir = os.path.join(settings.UPLOAD_DIR, "chunks", upload_id)
    meta_path = os.path.join(chunk_dir, "meta.json")
    if not os.path.exists(meta_path):
        raise HTTPException(status_code=404, detail="Upload session not found or completed")
    with open(meta_path) as f:
        meta = json.load(f)
    received = len(meta["received_chunks"])
    total = meta["total_chunks"]
    return {
        "upload_id": upload_id,
        "progress": int((received / total) * 100),
        "received_chunks": received,
        "total_chunks": total,
    }


@router.post("/{file_id}/process")
async def process_file(file_id: str, db: AsyncSession = Depends(get_db)):
    """Trigger background file processing (parsing and account extraction)."""
    result = await db.execute(
        select(UploadedFile).where(UploadedFile.id == file_id)
    )
    file = result.scalar_one_or_none()
    if not file:
        raise HTTPException(status_code=404, detail="File not found")
    
    if file.status == "processing":
        raise HTTPException(status_code=409, detail="File is already being processed")
    
    # Import and call the ingestion service directly (or queue via Celery)
    from app.services.ingestion_service import IngestionService
    service = IngestionService(db)
    
    # Update status
    file.status = "processing"
    await db.commit()
    
    try:
        result_data = await service.process_file(file)
        return {
            "message": "File processed successfully",
            "file_id": file_id,
            "row_count": result_data.get("row_count", 0),
            "schema": result_data.get("schema", {}),
        }
    except Exception as e:
        file.status = "error"
        file.processing_error = str(e)
        await db.commit()
        raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")
