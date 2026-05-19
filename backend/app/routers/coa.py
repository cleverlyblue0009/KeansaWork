"""
Chart of Accounts API routes.
Supports paginated listing, full hierarchical tree, inline editing,
add/patch/delete accounts with impact analysis, reorder, and export.
"""
import io
import uuid
import pandas as pd
from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, delete

from app.database import get_db
from app.models.chart_of_accounts import ChartOfAccounts, COAVersion
from app.models.audit import ChangeHistory, AuditLog
from app.models.uploaded_file import UploadedFile
from app.schemas.coa_schemas import (
    AccountResponse, AccountTreeNodeResponse, AccountTreeResponse,
    AccountVersionResponse, InlineEditRequest, BulkAccountsResponse,
    CreateAccountRequest, PatchAccountRequest, ReorderRequest,
)

router = APIRouter(prefix="/api/coa", tags=["Chart of Accounts"])


# ── Helpers ──────────────────────────────────────────────────────────

def _account_to_dict(acc: ChartOfAccounts, m_count: int = 0) -> dict:
    return {
        "id": acc.id,
        "file_id": acc.file_id,
        "account_code": acc.account_code,
        "description": acc.description,
        "account_type": acc.account_type,
        "parent_code": acc.parent_code,
        "hierarchy_level": acc.hierarchy_level,
        "sort_order": getattr(acc, "sort_order", acc.row_index),
        "is_parent": acc.is_parent,
        "sync_status": acc.sync_status,
        "mapping_count": m_count,
        "row_index": acc.row_index,
        "metadata_json": acc.metadata_json,
        "updated_at": acc.updated_at.isoformat() if acc.updated_at else None,
        "created_at": acc.created_at.isoformat() if acc.created_at else None,
    }


# ── Paginated flat list ───────────────────────────────────────────────

@router.get("/{file_id}/accounts", response_model=BulkAccountsResponse)
async def get_accounts(
    file_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=10, le=1000),
    search: Optional[str] = None,
    account_type: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    from app.models.mapping import AccountMapping
    from sqlalchemy import or_

    query = select(ChartOfAccounts).where(ChartOfAccounts.file_id == file_id)
    if search:
        query = query.where(
            (ChartOfAccounts.description.ilike(f"%{search}%"))
            | (ChartOfAccounts.account_code.ilike(f"%{search}%"))
        )
    if account_type:
        query = query.where(ChartOfAccounts.account_type == account_type)

    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar()

    mapping_count_sq = (
        select(func.count(AccountMapping.id))
        .where(or_(
            AccountMapping.source_account_id == ChartOfAccounts.id,
            AccountMapping.target_account_id == ChartOfAccounts.id,
        ))
        .correlate(ChartOfAccounts)
        .scalar_subquery()
    )

    stmt = select(ChartOfAccounts, mapping_count_sq.label("m_count")).where(
        ChartOfAccounts.file_id == file_id
    )
    if search:
        stmt = stmt.where(
            (ChartOfAccounts.description.ilike(f"%{search}%"))
            | (ChartOfAccounts.account_code.ilike(f"%{search}%"))
        )
    if account_type:
        stmt = stmt.where(ChartOfAccounts.account_type == account_type)

    stmt = stmt.order_by(ChartOfAccounts.row_index).offset((page - 1) * page_size).limit(page_size)

    rows = (await db.execute(stmt)).all()
    accounts_resp = []
    for account, m_count in rows:
        resp = AccountResponse.model_validate(account)
        resp.mapping_count = m_count
        accounts_resp.append(resp)

    return BulkAccountsResponse(
        accounts=accounts_resp, total=total, page=page,
        page_size=page_size, has_more=(page * page_size) < total,
    )


# ── Full hierarchical tree ────────────────────────────────────────────

@router.get("/{file_id}/tree")
async def get_account_tree(file_id: str, db: AsyncSession = Depends(get_db)):
    from app.models.mapping import AccountMapping
    from sqlalchemy import or_
    from app.services.tree_service import build_tree, enrich_tree_nodes

    mapping_count_sq = (
        select(func.count(AccountMapping.id))
        .where(or_(
            AccountMapping.source_account_id == ChartOfAccounts.id,
            AccountMapping.target_account_id == ChartOfAccounts.id,
        ))
        .correlate(ChartOfAccounts)
        .scalar_subquery()
    )

    stmt = (
        select(ChartOfAccounts, mapping_count_sq.label("m_count"))
        .where(ChartOfAccounts.file_id == file_id)
        .order_by(ChartOfAccounts.sort_order, ChartOfAccounts.account_code)
    )
    rows = (await db.execute(stmt)).all()

    flat = [_account_to_dict(acc, m_count) for acc, m_count in rows]
    roots = build_tree(flat)
    enrich_tree_nodes(roots)

    # Compute max_depth
    def _max_depth(nodes: list, d: int = 0) -> int:
        if not nodes:
            return d
        return max(_max_depth(n.get("children", []), d + 1) for n in nodes)

    return {
        "accounts": roots,
        "total": len(flat),
        "max_depth": _max_depth(roots),
    }


# ── Create account ────────────────────────────────────────────────────

@router.post("/{file_id}/accounts", response_model=AccountResponse)
async def create_account(
    file_id: str,
    body: CreateAccountRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    # Check file exists
    file_record = (await db.execute(
        select(UploadedFile).where(UploadedFile.id == file_id)
    )).scalar_one_or_none()
    if not file_record:
        raise HTTPException(status_code=404, detail="File not found")

    # Duplicate code check
    existing = (await db.execute(
        select(ChartOfAccounts)
        .where(ChartOfAccounts.file_id == file_id)
        .where(ChartOfAccounts.account_code == body.account_code)
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail=f"Account code '{body.account_code}' already exists in this file")

    # Compute depth from parent; also mark parent stale (hierarchy changed)
    depth = 0
    parent_id: str | None = None
    if body.parent_code:
        parent_acc = (await db.execute(
            select(ChartOfAccounts)
            .where(ChartOfAccounts.file_id == file_id)
            .where(ChartOfAccounts.account_code == body.parent_code)
        )).scalar_one_or_none()
        if parent_acc:
            depth = (parent_acc.hierarchy_level or 0) + 1
            parent_acc.is_parent = True
            parent_acc.sync_status = "stale"
            parent_acc.updated_at = datetime.utcnow()
            parent_id = parent_acc.id

    # Sort order = max sibling + 1
    max_sort = (await db.execute(
        select(func.max(ChartOfAccounts.sort_order))
        .where(ChartOfAccounts.file_id == file_id)
        .where(ChartOfAccounts.parent_code == body.parent_code)
    )).scalar() or 0
    sort_order = body.sort_order if body.sort_order is not None else max_sort + 1

    max_row = (await db.execute(
        select(func.max(ChartOfAccounts.row_index)).where(ChartOfAccounts.file_id == file_id)
    )).scalar() or 0

    new_acc = ChartOfAccounts(
        id=str(uuid.uuid4()),
        file_id=file_id,
        account_code=body.account_code,
        description=body.description,
        account_type=body.account_type,
        parent_code=body.parent_code,
        hierarchy_level=depth,
        sort_order=sort_order,
        row_index=max_row + 1,
        sync_status="stale",
        metadata_json=body.metadata_json,
    )
    db.add(new_acc)

    await db.commit()
    await db.refresh(new_acc)

    # Fire impact analysis in background (new account + parent re-evaluation)
    background_tasks.add_task(_bg_account_added, new_acc.id, parent_id)

    resp = AccountResponse.model_validate(new_acc)
    return resp


async def _bg_account_added(account_id: str, parent_account_id: str | None = None) -> None:
    from app.database import async_session_maker
    from app.services.impact_service import handle_account_added, handle_account_change

    new_acc_code: str = ""
    async with async_session_maker() as db:
        acc = (await db.execute(
            select(ChartOfAccounts).where(ChartOfAccounts.id == account_id)
        )).scalar_one_or_none()
        if acc:
            new_acc_code = acc.account_code  # capture before session closes
            await handle_account_added(db, acc)

    # Re-evaluate parent's existing mappings and emit mapping:impact
    if parent_account_id and new_acc_code:
        async with async_session_maker() as db:
            parent = (await db.execute(
                select(ChartOfAccounts).where(ChartOfAccounts.id == parent_account_id)
            )).scalar_one_or_none()
            if parent:
                await handle_account_change(
                    db, parent, "child_added", None, new_acc_code
                )


# ── Patch account ─────────────────────────────────────────────────────

@router.patch("/{file_id}/accounts/{account_code}", response_model=AccountResponse)
async def patch_account(
    file_id: str,
    account_code: str,
    body: PatchAccountRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    account = (await db.execute(
        select(ChartOfAccounts)
        .where(ChartOfAccounts.file_id == file_id)
        .where(ChartOfAccounts.account_code == account_code)
    )).scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    changes: dict = {}
    old_snapshot = {
        "description": account.description,
        "account_type": account.account_type,
        "parent_code": account.parent_code,
        "sort_order": getattr(account, "sort_order", 0),
    }

    if body.description is not None and body.description != account.description:
        changes["description"] = {"old": account.description, "new": body.description}
        account.description = body.description

    if body.account_type is not None and body.account_type != account.account_type:
        changes["account_type"] = {"old": account.account_type, "new": body.account_type}
        account.account_type = body.account_type

    if body.parent_code is not None and body.parent_code != account.parent_code:
        changes["parent_code"] = {"old": account.parent_code, "new": body.parent_code}
        old_parent_code = account.parent_code
        account.parent_code = body.parent_code or None

        # Recompute depth
        if account.parent_code:
            parent_acc = (await db.execute(
                select(ChartOfAccounts)
                .where(ChartOfAccounts.file_id == file_id)
                .where(ChartOfAccounts.account_code == account.parent_code)
            )).scalar_one_or_none()
            account.hierarchy_level = (parent_acc.hierarchy_level if parent_acc else 0) + 1
        else:
            account.hierarchy_level = 0

        # Also recompute depth for all descendants
        await _recompute_descendants(db, file_id, account_code, account.hierarchy_level)

    if body.sort_order is not None:
        account.sort_order = body.sort_order

    if changes:
        account.sync_status = "stale"
        account.updated_at = datetime.utcnow()

        # Version + change history
        version_count = (await db.execute(
            select(func.count()).where(COAVersion.account_id == account.id)
        )).scalar()
        db.add(COAVersion(
            account_id=account.id,
            version_number=version_count + 1,
            changes_json=changes,
            snapshot_json=old_snapshot,
        ))

        # Mark existing mappings stale
        from app.services.sync_service import SyncService
        await SyncService.mark_mappings_stale(db, account.id)

    await db.commit()
    await db.refresh(account)

    # Impact analysis in background
    if changes:
        change_type = list(changes.keys())[0]
        old_val = changes[change_type]["old"]
        new_val = changes[change_type]["new"]
        background_tasks.add_task(_bg_account_changed, account.id, change_type, old_val, new_val)

        # Emit socket
        try:
            from app.socket_instance import sio as _sio
            await _sio.emit("account:changed", {
                "account_id": account.id,
                "account_code": account.account_code,
                "changes": changes,
                "workspace_id": "default",
            }, room="workspace_default")
        except Exception:
            pass

    return AccountResponse.model_validate(account)


async def _bg_account_changed(account_id: str, change_type: str, old_val, new_val) -> None:
    from app.database import async_session_maker
    from app.services.impact_service import handle_account_change
    async with async_session_maker() as db:
        acc = (await db.execute(
            select(ChartOfAccounts).where(ChartOfAccounts.id == account_id)
        )).scalar_one_or_none()
        if acc:
            await handle_account_change(db, acc, change_type, str(old_val) if old_val else None, str(new_val) if new_val else None)


async def _recompute_descendants(db: AsyncSession, file_id: str, parent_code: str, parent_depth: int) -> None:
    children = (await db.execute(
        select(ChartOfAccounts)
        .where(ChartOfAccounts.file_id == file_id)
        .where(ChartOfAccounts.parent_code == parent_code)
    )).scalars().all()
    for child in children:
        child.hierarchy_level = parent_depth + 1
        await _recompute_descendants(db, file_id, child.account_code, child.hierarchy_level)


# ── Delete account ────────────────────────────────────────────────────

@router.delete("/{file_id}/accounts/{account_code}")
async def delete_account(
    file_id: str,
    account_code: str,
    children: str = Query(default="reparent", description="reparent | cascade"),
    background_tasks: BackgroundTasks = None,
    db: AsyncSession = Depends(get_db),
):
    account = (await db.execute(
        select(ChartOfAccounts)
        .where(ChartOfAccounts.file_id == file_id)
        .where(ChartOfAccounts.account_code == account_code)
    )).scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    account_id = account.id

    # Handle children
    child_accounts = (await db.execute(
        select(ChartOfAccounts)
        .where(ChartOfAccounts.file_id == file_id)
        .where(ChartOfAccounts.parent_code == account_code)
    )).scalars().all()

    if children == "reparent":
        for child in child_accounts:
            child.parent_code = account.parent_code
            child.hierarchy_level = max(0, (account.hierarchy_level or 1) - 1)
    elif children == "cascade":
        await _cascade_delete(db, file_id, account_code)

    # Impact: mark all mappings unmapped
    background_tasks.add_task(_bg_account_deleted, account_id, account_code, account.description or "")

    await db.delete(account)
    await db.commit()

    return {"deleted": account_code, "children_action": children, "children_count": len(child_accounts)}


async def _cascade_delete(db: AsyncSession, file_id: str, parent_code: str) -> None:
    children = (await db.execute(
        select(ChartOfAccounts)
        .where(ChartOfAccounts.file_id == file_id)
        .where(ChartOfAccounts.parent_code == parent_code)
    )).scalars().all()
    for child in children:
        await _cascade_delete(db, file_id, child.account_code)
        await db.delete(child)


async def _bg_account_deleted(account_id: str, account_code: str, description: str) -> None:
    from app.database import async_session_maker
    from app.services.impact_service import handle_account_deleted
    async with async_session_maker() as db:
        await handle_account_deleted(db, account_id, account_code, description)


# ── Children lookup ───────────────────────────────────────────────────

@router.get("/{file_id}/accounts/{account_code}/children")
async def get_children(
    file_id: str, account_code: str,
    db: AsyncSession = Depends(get_db),
):
    children = (await db.execute(
        select(ChartOfAccounts)
        .where(ChartOfAccounts.file_id == file_id)
        .where(ChartOfAccounts.parent_code == account_code)
        .order_by(ChartOfAccounts.sort_order, ChartOfAccounts.account_code)
    )).scalars().all()
    return {
        "count": len(children),
        "children": [{"id": c.id, "account_code": c.account_code, "description": c.description} for c in children],
    }


# ── Ancestry ──────────────────────────────────────────────────────────

@router.get("/{file_id}/accounts/{account_code}/ancestry")
async def get_ancestry(
    file_id: str, account_code: str,
    db: AsyncSession = Depends(get_db),
):
    from app.services.tree_service import get_ancestry
    all_accs = (await db.execute(
        select(ChartOfAccounts).where(ChartOfAccounts.file_id == file_id)
    )).scalars().all()
    flat = [_account_to_dict(a) for a in all_accs]
    chain = get_ancestry(flat, account_code)
    return {"ancestry": chain}


# ── Reorder siblings ──────────────────────────────────────────────────

@router.patch("/{file_id}/accounts/reorder")
async def reorder_accounts(
    file_id: str,
    body: ReorderRequest,
    db: AsyncSession = Depends(get_db),
):
    codes = {r.account_code for r in body.reorders}
    accs = (await db.execute(
        select(ChartOfAccounts)
        .where(ChartOfAccounts.file_id == file_id)
        .where(ChartOfAccounts.account_code.in_(codes))
    )).scalars().all()
    code_map = {a.account_code: a for a in accs}
    for item in body.reorders:
        if item.account_code in code_map:
            code_map[item.account_code].sort_order = item.sort_order
    await db.commit()
    return {"updated": len(body.reorders)}


# ── Legacy inline-edit PUT (keep backward compatibility) ──────────────

@router.put("/accounts/{account_id}", response_model=AccountResponse)
async def update_account(
    account_id: str, request: InlineEditRequest,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(ChartOfAccounts).where(ChartOfAccounts.id == account_id))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    allowed_fields = {"account_code", "description", "account_type", "parent_code"}
    if request.field_name not in allowed_fields:
        raise HTTPException(status_code=400, detail=f"Cannot edit field: {request.field_name}")

    old_value = getattr(account, request.field_name)
    db.add(ChangeHistory(
        account_id=account_id, field_name=request.field_name,
        old_value=str(old_value) if old_value else None, new_value=request.new_value,
    ))
    version_count = (await db.execute(
        select(func.count()).where(COAVersion.account_id == account_id)
    )).scalar()
    db.add(COAVersion(
        account_id=account_id, version_number=version_count + 1,
        changes_json={"field": request.field_name, "old": str(old_value) if old_value else None, "new": request.new_value},
        snapshot_json={"account_code": account.account_code, "description": account.description,
                       "account_type": account.account_type, "parent_code": account.parent_code},
    ))
    setattr(account, request.field_name, request.new_value)
    account.updated_at = datetime.utcnow()

    affected_count = 0
    if request.field_name in ("description", "account_type", "account_code"):
        account.sync_status = "stale"
        from app.services.sync_service import SyncService
        affected_count = await SyncService.mark_mappings_stale(db, account_id)

    db.add(AuditLog(
        entity_type="account", entity_id=account_id, action="update",
        changes_json={"field": request.field_name, "old": str(old_value) if old_value else None, "new": request.new_value},
    ))
    await db.commit()
    await db.refresh(account)

    resp = AccountResponse.model_validate(account)
    resp.affected_mappings_count = affected_count

    affected_sessions: list[dict] = []
    if affected_count > 0:
        from app.models.mapping import AccountMapping, MappingSession
        stale_rows = (await db.execute(
            select(AccountMapping, MappingSession)
            .join(MappingSession, MappingSession.id == AccountMapping.session_id)
            .where(
                (AccountMapping.source_account_id == account_id)
                | (AccountMapping.target_account_id == account_id)
            )
        )).all()
        seen: set[str] = set()
        for mapping, session in stale_rows:
            if session.id not in seen:
                seen.add(session.id)
                affected_sessions.append({
                    "session_id": session.id,
                    "session_name": session.session_label or session.name,
                })

    resp.affected_sessions = affected_sessions

    try:
        from app.socket_instance import sio as _sio
        await _sio.emit("account:changed", {
            "account_id": account_id,
            "account_code": account.account_code,
            "description": account.description,
            "field_name": request.field_name,
            "old_value": str(old_value) if old_value is not None else None,
            "new_value": request.new_value,
            "affected_mappings": affected_count,
            "affected_sessions": affected_sessions,
            "workspace_id": "default",
        }, room="workspace_default")
    except Exception:
        pass

    return resp


# ── Export ────────────────────────────────────────────────────────────

@router.get("/{file_id}/export")
async def export_accounts(file_id: str, db: AsyncSession = Depends(get_db)):
    from app.models.mapping import AccountMapping
    from sqlalchemy.orm import aliased
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from app.services.tree_service import build_tree, flatten_tree, enrich_tree_nodes

    file_record = (await db.execute(
        select(UploadedFile).where(UploadedFile.id == file_id)
    )).scalar_one_or_none()
    if not file_record:
        raise HTTPException(status_code=404, detail="File not found")

    # Load all accounts
    accs = (await db.execute(
        select(ChartOfAccounts)
        .where(ChartOfAccounts.file_id == file_id)
        .order_by(ChartOfAccounts.sort_order, ChartOfAccounts.account_code)
    )).scalars().all()

    # Load mapping data keyed by source account_id
    TargetAccount = aliased(ChartOfAccounts)
    mapping_rows = (await db.execute(
        select(
            AccountMapping.source_account_id,
            AccountMapping.status,
            AccountMapping.confidence,
            TargetAccount.account_code.label("target_code"),
            TargetAccount.description.label("target_desc"),
        )
        .outerjoin(TargetAccount, AccountMapping.target_account_id == TargetAccount.id)
        .where(AccountMapping.source_account_id.in_([a.id for a in accs]))
        .where(AccountMapping.status.notin_(["rejected"]))
    )).all()

    mapping_lookup: dict[str, list] = {}
    for mrow in mapping_rows:
        mapping_lookup.setdefault(mrow.source_account_id, []).append(mrow)

    acc_by_id = {a.id: a for a in accs}

    # DFS ordering via tree service — guarantees children appear under parents
    flat = [_account_to_dict(a) for a in accs]
    roots = build_tree(flat)
    enrich_tree_nodes(roots)
    ordered_nodes = flatten_tree(roots)

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Chart of Accounts"

    headers = ["Account Code", "Description", "Type", "Parent Code", "Depth",
               "Sync Status", "Mapping Status", "Target Code", "Target Description", "Confidence"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)

    fill_green = PatternFill("solid", fgColor="D4EDDA")
    fill_amber = PatternFill("solid", fgColor="FFF3CD")
    fill_red = PatternFill("solid", fgColor="F8D7DA")

    for node in ordered_nodes:
        acc = acc_by_id.get(node["id"])
        if not acc:
            continue
        depth = node.get("depth", acc.hierarchy_level or 0)
        indent = "    " * depth
        mappings = mapping_lookup.get(acc.id) or [None]

        for mrow in mappings:
            row_data = [
                acc.account_code,
                indent + (acc.description or ""),
                acc.account_type or "",
                acc.parent_code or "",
                depth,
                acc.sync_status or "synced",
                mrow.status if mrow else "Unmapped",
                mrow.target_code if mrow else "",
                mrow.target_desc if mrow else "",
                f"{mrow.confidence * 100:.1f}%" if mrow and mrow.confidence else "",
            ]
            ws.append(row_data)

            xl_row = ws.max_row
            if depth == 0:
                for cell in ws[xl_row]:
                    cell.font = Font(bold=True)
            sync = acc.sync_status or "synced"
            fill = fill_green if sync == "synced" else fill_amber if sync == "stale" else fill_red
            for cell in ws[xl_row]:
                cell.fill = fill

    for i, col in enumerate(ws.columns, 1):
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[get_column_letter(i)].width = min(max_len + 4, 50)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    base = file_record.original_filename.rsplit(".", 1)[0]
    date_str = datetime.utcnow().strftime("%Y-%m-%d")
    filename = f"{base}_edited_{date_str}.xlsx"

    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ── Stale mapping summary (polling fallback for frontend notifications) ──

@router.get("/{file_id}/stale-summary")
async def get_stale_summary(file_id: str, db: AsyncSession = Depends(get_db)):
    from app.models.mapping import AccountMapping, MappingSession
    from sqlalchemy import or_

    rows = (await db.execute(
        select(AccountMapping, MappingSession)
        .join(MappingSession, MappingSession.id == AccountMapping.session_id)
        .where(
            or_(
                MappingSession.source_file_id == file_id,
                MappingSession.target_file_id == file_id,
            )
        )
        .where(
            or_(
                AccountMapping.is_stale == True,
                AccountMapping.status == "unresolved",
            )
        )
    )).all()

    session_map: dict = {}
    has_conflicts = False
    for mapping, session in rows:
        if mapping.status == "conflict":
            has_conflicts = True
        sid = session.id
        if sid not in session_map:
            session_map[sid] = {
                "session_id": sid,
                "session_name": getattr(session, "session_label", None) or session.name,
                "stale_mapping_count": 0,
            }
        session_map[sid]["stale_mapping_count"] += 1

    return {
        "stale_count": len(rows),
        "affected_sessions": list(session_map.values()),
        "has_conflicts": has_conflicts,
        "remap_available": len(rows) > 0,
    }


# ── Version history & audit ───────────────────────────────────────────

@router.get("/accounts/{account_id}/versions", response_model=List[AccountVersionResponse])
async def get_account_versions(account_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(COAVersion).where(COAVersion.account_id == account_id)
        .order_by(COAVersion.version_number.desc())
    )
    return [AccountVersionResponse.model_validate(v) for v in result.scalars().all()]


@router.get("/accounts/{account_id}/audit")
async def get_account_audit(account_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AuditLog)
        .where(AuditLog.entity_id == account_id, AuditLog.entity_type == "account")
        .order_by(AuditLog.timestamp.desc()).limit(50)
    )
    return [{"id": l.id, "action": l.action, "changes": l.changes_json,
             "timestamp": l.timestamp.isoformat(), "user_id": l.user_id}
            for l in result.scalars().all()]


# ── Impact preview ────────────────────────────────────────────────────

@router.post("/impact-analysis")
async def impact_analysis(
    account_id: str = Query(...),
    field_name: str = Query(...),
    proposed_value: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    from app.models.mapping import AccountMapping, MappingSession

    stmt = (
        select(AccountMapping, MappingSession)
        .join(MappingSession, MappingSession.id == AccountMapping.session_id)
        .where(
            (AccountMapping.source_account_id == account_id)
            | (AccountMapping.target_account_id == account_id)
        )
        .where(AccountMapping.status.notin_(["rejected"]))
    )
    rows = (await db.execute(stmt)).all()

    impacts = []
    for mapping, session in rows:
        src = (await db.execute(
            select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.source_account_id)
        )).scalar_one_or_none()
        tgt = None
        if mapping.target_account_id:
            tgt = (await db.execute(
                select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.target_account_id)
            )).scalar_one_or_none()

        impacts.append({
            "mapping_id": mapping.id,
            "session_id": session.id,
            "session_name": session.session_label or session.name,
            "current_confidence": mapping.confidence,
            "current_status": mapping.status,
            "will_become_stale": field_name in ("description", "account_code", "account_type"),
            "source": {"account_code": src.account_code, "description": src.description} if src else None,
            "target": {"account_code": tgt.account_code, "description": tgt.description} if tgt else None,
        })

    return {
        "account_id": account_id,
        "affected_count": len(impacts),
        "impacts": impacts,
    }
