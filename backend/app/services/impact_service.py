"""
Impact analysis service.
Re-embeds changed accounts and re-maps all affected mappings via fast-path pipeline.
Zero LLM calls in the hot path. LLM enrichment scheduled in background for degraded/critical.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_

from app.config import settings
from app.models.chart_of_accounts import ChartOfAccounts
from app.models.mapping import AccountMapping, MappingSession


# ── Impact classification ────────────────────────────────────────────

def _classify(old_conf: float, new_conf: float) -> str:
    delta = new_conf - old_conf
    if new_conf < settings.MEDIUM_CONFIDENCE_THRESHOLD:
        return "critical"
    if delta > 0.03:
        return "improved"
    if delta < -0.03:
        return "degraded"
    return "stable"


# ── Core handler ─────────────────────────────────────────────────────

async def handle_account_change(
    db: AsyncSession,
    account: ChartOfAccounts,
    change_type: str,           # "description" | "type" | "parent_code"
    old_value: str | None,
    new_value: str | None,
    all_file_accounts: list[dict] | None = None,
) -> dict[str, Any]:
    """
    Re-embed the changed account and re-map all affected mappings using the fast-path pipeline.
    Returns an impact report dict that is also emitted as a socket event.
    """
    from app.services.embedding_service import EmbeddingService
    from app.agents.mapping_graph import run_mapping_agent_fast
    from app.services.rag_service import RAGService

    # ── Step 1: Re-embed the changed account with updated context ────
    embed_svc = EmbeddingService(db)

    # Build parent context for the re-embed
    parent: ChartOfAccounts | None = None
    grandparent: ChartOfAccounts | None = None
    if account.parent_code:
        parent = (await db.execute(
            select(ChartOfAccounts)
            .where(ChartOfAccounts.file_id == account.file_id)
            .where(ChartOfAccounts.account_code == account.parent_code)
        )).scalar_one_or_none()
    if parent and parent.parent_code:
        grandparent = (await db.execute(
            select(ChartOfAccounts)
            .where(ChartOfAccounts.file_id == account.file_id)
            .where(ChartOfAccounts.account_code == parent.parent_code)
        )).scalar_one_or_none()

    new_doc = embed_svc._build_semantic_document(account, parent, grandparent)
    try:
        new_vec = (await embed_svc._embed([new_doc]))[0]
        from app.models.embedding import EmbeddingVector
        existing_ev = (await db.execute(
            select(EmbeddingVector).where(EmbeddingVector.account_id == account.id)
        )).scalar_one_or_none()
        if existing_ev:
            existing_ev.embedding = new_vec
            existing_ev.semantic_document = new_doc[:2000]
            existing_ev.dimensions = len(new_vec)
            existing_ev.model_name = settings.EMBEDDING_MODEL
        else:
            db.add(EmbeddingVector(
                account_id=account.id,
                embedding=new_vec,
                model_name=settings.EMBEDDING_MODEL,
                semantic_document=new_doc[:2000],
                dimensions=len(new_vec),
            ))
        await db.flush()
    except Exception as embed_err:
        print(f"[IMPACT] Re-embed failed for {account.account_code}: {embed_err}")
        try:
            await db.rollback()
        except Exception:
            pass

    # ── Step 2: Find all affected mappings ───────────────────────────
    mapping_rows = (await db.execute(
        select(AccountMapping, MappingSession)
        .join(MappingSession, MappingSession.id == AccountMapping.session_id)
        .where(
            or_(
                AccountMapping.source_account_id == account.id,
                AccountMapping.target_account_id == account.id,
            )
        )
        .where(AccountMapping.status.notin_(["rejected"]))
    )).all()

    if not mapping_rows:
        await db.commit()
        return {"affected": 0, "improved": 0, "stable": 0, "degraded": 0, "critical": 0, "items": []}

    # ── Step 3: Re-run fast-path for each affected mapping ───────────
    rag_svc = RAGService(db)
    impact_items: list[dict] = []
    needs_llm: list[str] = []  # mapping IDs that need LLM enrichment

    for mapping, session in mapping_rows:
        is_source = mapping.source_account_id == account.id
        old_conf = mapping.confidence or 0.0
        old_status = mapping.status

        # Determine which side is the changed account, get the other side
        if is_source:
            target_acc = (await db.execute(
                select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.target_account_id)
            )).scalar_one_or_none() if mapping.target_account_id else None

            if not target_acc:
                continue

            # Get top candidates against the target file
            from app.services.embedding_service import EmbeddingService as _ES
            candidates = await embed_svc.get_top_candidates(account, session.target_file_id, settings.SIMILARITY_TOP_K)
            if not candidates:
                continue

            rag_examples = await rag_svc.retrieve_examples(
                account.description or "", account.account_type or "", limit=4
            )
            result = run_mapping_agent_fast(
                source_code=account.account_code,
                source_description=account.description or "",
                source_type=account.account_type,
                candidates=candidates,
                rag_examples=rag_examples,
                source_hierarchy=account.parent_code,
                source_domain=session.detected_domain or "Finance",
            )
        else:
            # Account is a target — the mapping direction doesn't change, but
            # the target embedding changed, so the existing source→target match
            # may now be better or worse. Re-score by checking similarity directly.
            source_acc = (await db.execute(
                select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.source_account_id)
            )).scalar_one_or_none()
            if not source_acc:
                continue

            candidates = await embed_svc.get_top_candidates(source_acc, session.target_file_id, settings.SIMILARITY_TOP_K)
            if not candidates:
                continue

            rag_examples = await rag_svc.retrieve_examples(
                source_acc.description or "", source_acc.account_type or "", limit=4
            )
            result = run_mapping_agent_fast(
                source_code=source_acc.account_code,
                source_description=source_acc.description or "",
                source_type=source_acc.account_type,
                candidates=candidates,
                rag_examples=rag_examples,
                source_hierarchy=source_acc.parent_code,
                source_domain=session.detected_domain or "Finance",
            )

        new_conf = result.get("confidence", old_conf)
        new_status = result.get("status", old_status)
        best = result.get("best_match") or {}
        impact = _classify(old_conf, new_conf)

        # Hierarchy change detection
        structural_remap = False
        if change_type == "parent_code" and abs(new_conf - old_conf) >= settings.HIERARCHY_CHANGE_FLAG_THRESHOLD:
            structural_remap = True
            impact = "degraded" if new_conf < old_conf else impact

        # Significant drop detection
        if change_type == "description" and (old_conf - new_conf) >= settings.SIGNIFICANT_DROP_THRESHOLD:
            impact = "degraded"

        # Update the mapping
        mapping.confidence = new_conf
        mapping.status = new_status
        mapping.is_stale = False
        mapping.ai_reasoning = result.get("reasoning", mapping.ai_reasoning)
        if best.get("account_id"):
            from app.models.chart_of_accounts import ChartOfAccounts as _COA
            tgt = (await db.execute(
                select(_COA).where(_COA.id == best["account_id"])
            )).scalar_one_or_none()
            if tgt:
                mapping.target_account_id = tgt.id

        if impact in ("degraded", "critical") or structural_remap:
            needs_llm.append(mapping.id)

        impact_items.append({
            "mapping_id": mapping.id,
            "session_id": session.id,
            "session_name": getattr(session, "session_label", None) or session.name,
            "old_confidence": round(old_conf, 3),
            "new_confidence": round(new_conf, 3),
            "old_status": old_status,
            "new_status": new_status,
            "impact": impact,
            "structural_remap": structural_remap,
            "source_code": account.account_code if is_source else (source_acc.account_code if not is_source else ""),
            "target_code": best.get("account_code", ""),
        })

    # ── Step 4: Mark sessions stale/conflict ─────────────────────────
    session_ids_affected: set[str] = {row.session_id for row, _ in mapping_rows}
    for sid in session_ids_affected:
        session_obj = (await db.execute(
            select(MappingSession).where(MappingSession.id == sid)
        )).scalar_one_or_none()
        if session_obj:
            criticals = [i for i in impact_items if i["session_id"] == sid and i["impact"] == "critical"]
            degraded = [i for i in impact_items if i["session_id"] == sid and i["impact"] == "degraded"]
            if criticals:
                session_obj.sync_status = "conflict"
            elif degraded:
                session_obj.sync_status = "stale"

    await db.commit()

    # ── Step 5: Build report ─────────────────────────────────────────
    counts = {"improved": 0, "stable": 0, "degraded": 0, "critical": 0}
    for item in impact_items:
        counts[item["impact"]] = counts.get(item["impact"], 0) + 1

    report = {
        "account_id": account.id,
        "account_code": account.account_code,
        "change_type": change_type,
        "old_value": old_value,
        "new_value": new_value,
        "affected": len(impact_items),
        **counts,
        "items": impact_items[:20],
    }

    # ── Step 6: Emit socket event ────────────────────────────────────
    try:
        from app.socket_instance import sio as _sio
        await _sio.emit("mapping:impact", {**report, "workspace_id": "default"}, room="workspace_default")
    except Exception:
        pass

    # ── Step 7: Schedule LLM enrichment for degraded/critical ────────
    if needs_llm and settings.OPENROUTER_API_KEY:
        asyncio.create_task(_enrich_impact_mappings(needs_llm))

    return report


async def handle_account_added(
    db: AsyncSession,
    account: ChartOfAccounts,
    domain: str = "Finance",
) -> dict[str, Any]:
    """
    Embed the new account and run fast-path mapping against all active sessions
    that use the same file as source or target.
    """
    from app.services.embedding_service import EmbeddingService
    from app.agents.mapping_graph import run_mapping_agent_fast
    from app.services.rag_service import RAGService

    embed_svc = EmbeddingService(db)

    # Get parent context for better embedding
    parent: ChartOfAccounts | None = None
    grandparent: ChartOfAccounts | None = None
    if account.parent_code:
        parent = (await db.execute(
            select(ChartOfAccounts)
            .where(ChartOfAccounts.file_id == account.file_id)
            .where(ChartOfAccounts.account_code == account.parent_code)
        )).scalar_one_or_none()
    if parent and parent.parent_code:
        grandparent = (await db.execute(
            select(ChartOfAccounts)
            .where(ChartOfAccounts.file_id == account.file_id)
            .where(ChartOfAccounts.account_code == parent.parent_code)
        )).scalar_one_or_none()

    doc = embed_svc._build_semantic_document(account, parent, grandparent)
    embedding_ok = False
    try:
        vec = (await embed_svc._embed([doc]))[0]
        from app.models.embedding import EmbeddingVector
        db.add(EmbeddingVector(
            account_id=account.id,
            embedding=vec,
            model_name=settings.EMBEDDING_MODEL,
            semantic_document=doc[:2000],
            dimensions=len(vec),
        ))
        await db.flush()
        embedding_ok = True
    except Exception as embed_err:
        print(f"[IMPACT] Embedding failed for {account.account_code}: {embed_err}")
        try:
            await db.rollback()
        except Exception:
            pass

    # Find active sessions for this file
    sessions = (await db.execute(
        select(MappingSession).where(
            or_(
                MappingSession.source_file_id == account.file_id,
                MappingSession.target_file_id == account.file_id,
            )
        ).where(MappingSession.status.notin_(["draft"]))
    )).scalars().all()

    rag_svc = RAGService(db)
    new_mappings: list[dict] = []

    for session in sessions:
        # Only map new account if it is on the source side
        if session.source_file_id != account.file_id:
            continue

        # Skip candidate search if embedding failed — no vector to match against
        if not embedding_ok:
            continue

        candidates = await embed_svc.get_top_candidates(account, session.target_file_id, settings.SIMILARITY_TOP_K)
        if not candidates:
            continue

        rag_examples = await rag_svc.retrieve_examples(
            account.description or "", account.account_type or "", limit=4
        )

        # Apply ancestry boost: if parent has an existing mapping in this session
        # and the top candidate is in the same target category, boost confidence.
        ancestry_boost = 0.0
        if parent:
            parent_mapping = (await db.execute(
                select(AccountMapping)
                .where(AccountMapping.session_id == session.id)
                .where(AccountMapping.source_account_id == parent.id)
                .where(AccountMapping.status.notin_(["rejected", "unresolved"]))
            )).scalar_one_or_none()
            if parent_mapping and parent_mapping.target_account_id and candidates:
                # Check if top candidate shares parent prefix with mapped target
                mapped_tgt = (await db.execute(
                    select(ChartOfAccounts).where(ChartOfAccounts.id == parent_mapping.target_account_id)
                )).scalar_one_or_none()
                if mapped_tgt and candidates[0].get("account_code", "").startswith(
                    mapped_tgt.account_code[:4]
                ):
                    ancestry_boost = settings.RAG_ANCESTRY_BOOST

        result = run_mapping_agent_fast(
            source_code=account.account_code,
            source_description=account.description or "",
            source_type=account.account_type,
            candidates=candidates,
            rag_examples=rag_examples,
            source_hierarchy=account.parent_code,
            source_domain=domain,
        )

        conf = min(1.0, result["confidence"] + ancestry_boost)
        status = result["status"]
        if conf >= settings.HIGH_CONFIDENCE_THRESHOLD and ancestry_boost > 0:
            status = "auto_accepted"

        best = result.get("best_match") or {}
        target_id: str | None = None
        if best.get("account_id"):
            target_id = best["account_id"]

        mapping = AccountMapping(
            session_id=session.id,
            source_account_id=account.id,
            target_account_id=target_id,
            confidence=conf,
            status=status,
            ai_reasoning=result.get("reasoning", ""),
            mapped_by="ai",
        )
        db.add(mapping)
        new_mappings.append({
            "session_id": session.id,
            "session_name": getattr(session, "session_label", None) or session.name,
            "confidence": round(conf, 3),
            "status": status,
            "target_code": best.get("account_code", ""),
            "ancestry_boost_applied": ancestry_boost > 0,
        })

    await db.commit()

    report = {
        "account_id": account.id,
        "account_code": account.account_code,
        "sessions_mapped": len(new_mappings),
        "mappings": new_mappings,
    }

    try:
        from app.socket_instance import sio as _sio
        await _sio.emit("mapping:new_account_mapped", {**report, "workspace_id": "default"}, room="workspace_default")
    except Exception:
        pass

    # New accounts always get LLM enrichment priority
    if settings.NEW_ACCOUNT_LLM_PRIORITY and settings.OPENROUTER_API_KEY and new_mappings:
        mapping_ids = [m.id for m in (await db.execute(
            select(AccountMapping).where(AccountMapping.source_account_id == account.id)
        )).scalars().all()]
        if mapping_ids:
            asyncio.create_task(_enrich_impact_mappings(mapping_ids))

    return report


async def handle_account_deleted(
    db: AsyncSession,
    account_id: str,
    account_code: str,
    account_description: str,
) -> dict[str, Any]:
    """
    Mark all mappings involving this account as unmapped and suggest alternatives.
    """
    mapping_rows = (await db.execute(
        select(AccountMapping)
        .where(
            or_(
                AccountMapping.source_account_id == account_id,
                AccountMapping.target_account_id == account_id,
            )
        )
    )).scalars().all()

    deleted_at = datetime.utcnow().strftime("%Y-%m-%d")
    for mapping in mapping_rows:
        mapping.status = "unresolved"
        mapping.confidence = 0.0
        mapping.ai_reasoning = f"Source account {account_code} was deleted on {deleted_at}."
        mapping.is_stale = True

    # Remove embedding vector
    from app.models.embedding import EmbeddingVector
    ev = (await db.execute(
        select(EmbeddingVector).where(EmbeddingVector.account_id == account_id)
    )).scalar_one_or_none()
    if ev:
        await db.delete(ev)

    await db.commit()

    report = {
        "account_id": account_id,
        "account_code": account_code,
        "unmapped_count": len(mapping_rows),
    }

    try:
        from app.socket_instance import sio as _sio
        await _sio.emit("mapping:account_deleted", {**report, "workspace_id": "default"}, room="workspace_default")
    except Exception:
        pass

    return report


async def _enrich_impact_mappings(mapping_ids: list[str]) -> None:
    """Background LLM enrichment for mappings flagged as degraded or critical after impact analysis."""
    from app.database import async_session_maker
    from app.agents.mapping_graph import run_mapping_agent
    from app.services.embedding_service import EmbeddingService
    from app.services.rag_service import RAGService

    async with async_session_maker() as db:
        for mapping_id in mapping_ids:
            try:
                mapping = (await db.execute(
                    select(AccountMapping).where(AccountMapping.id == mapping_id)
                )).scalar_one_or_none()
                if not mapping or not mapping.source_account_id:
                    continue

                source = (await db.execute(
                    select(ChartOfAccounts).where(ChartOfAccounts.id == mapping.source_account_id)
                )).scalar_one_or_none()
                session = (await db.execute(
                    select(MappingSession).where(MappingSession.id == mapping.session_id)
                )).scalar_one_or_none()
                if not source or not session:
                    continue

                embed_svc = EmbeddingService(db)
                candidates = await embed_svc.get_top_candidates(source, session.target_file_id, settings.SIMILARITY_TOP_K)
                rag_svc = RAGService(db)
                rag_examples = await rag_svc.retrieve_examples(
                    source.description or "", source.account_type or "", limit=4
                )

                result = await run_mapping_agent(
                    source_code=source.account_code,
                    source_description=source.description or "",
                    source_type=source.account_type,
                    candidates=candidates,
                    rag_examples=rag_examples,
                    source_hierarchy=source.parent_code,
                    source_domain=session.detected_domain or "Finance",
                )

                new_conf = result.get("confidence", mapping.confidence)
                if new_conf >= settings.LLM_UPGRADE_THRESHOLD:
                    mapping.status = "auto_accepted"
                mapping.confidence = new_conf
                mapping.ai_reasoning = result.get("reasoning", mapping.ai_reasoning)
                await db.flush()
                await asyncio.sleep(1.5)

            except Exception as e:
                print(f"[IMPACT ENRICH] Error on {mapping_id}: {e}")
                continue

        await db.commit()
