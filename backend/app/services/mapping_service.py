"""
Mapping service — orchestrates the full AI semantic mapping pipeline.
Coordinates embedding retrieval, LLM reasoning, validation, and review routing.
"""
import asyncio
import time
from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.mapping import MappingSession, AccountMapping
from app.models.chart_of_accounts import ChartOfAccounts
from app.models.audit import AIReasoningLog
from app.config import settings


class MappingService:
    def __init__(self, db: AsyncSession, progress_callback=None):
        self.db = db
        self._progress = progress_callback  # async callable(pct: int, msg: str) | None

    async def _emit(self, pct: int, msg: str):
        if self._progress:
            try:
                await self._progress(pct, msg)
            except Exception:
                pass

    async def run_mapping(
        self, session: MappingSession, force_remap: bool = False, domain: str = "Finance"
    ) -> Dict[str, int]:
        """Run AI mapping for all source accounts in a session."""
        await self._emit(5, "Loading accounts…")

        # Get source accounts
        source_accounts = (await self.db.execute(
            select(ChartOfAccounts).where(ChartOfAccounts.file_id == session.source_file_id)
            .order_by(ChartOfAccounts.row_index)
        )).scalars().all()

        # Ensure both source and target accounts have embeddings.
        # Source embed covers accounts added after initial file processing (e.g. new child accounts).
        await self._emit(10, "Building embeddings…")
        from app.services.embedding_service import EmbeddingService
        from app.models.embedding import EmbeddingVector
        embed_service = EmbeddingService(self.db)

        target_accounts = (await self.db.execute(
            select(ChartOfAccounts).where(ChartOfAccounts.file_id == session.target_file_id)
        )).scalars().all()
        await embed_service.embed_accounts(target_accounts)

        # Only embed source accounts that are missing a vector (avoids re-embedding the whole file)
        embedded_ids = {
            row[0] for row in (await self.db.execute(
                select(EmbeddingVector.account_id)
                .where(EmbeddingVector.account_id.in_([a.id for a in source_accounts]))
            )).all()
        }
        missing_sources = [a for a in source_accounts if a.id not in embedded_ids]
        if missing_sources:
            await self._emit(15, f"Embedding {len(missing_sources)} new source account(s)…")
            await embed_service.embed_accounts(missing_sources)

        stats = {"mapped": 0, "auto_accepted": 0, "review": 0, "unresolved": 0}
        processed_codes: set = set()

        from app.services.ingestion_service import IngestionService
        from app.services.rag_service import RAGService
        from app.agents.mapping_graph import run_mapping_agent
        rag_service = RAGService(self.db)

        # ── Phase 1: sequential DB reads — dedup, skip, normalise, fetch candidates + RAG ──
        pending: List[tuple] = []  # (source, candidates, rag_examples)

        for source in source_accounts:
            if source.account_code in processed_codes:
                continue
            processed_codes.add(source.account_code)

            if not force_remap:
                existing = (await self.db.execute(
                    select(AccountMapping).where(
                        AccountMapping.session_id == session.id,
                        AccountMapping.source_account_id == source.id,
                        AccountMapping.status.in_(["auto_accepted", "approved"]),
                    )
                )).scalar_one_or_none()
                if existing:
                    stats["mapped"] += 1
                    continue

            # Normalise account_type for records stored raw at ingestion time.
            # Handles Finance (BS/PL), Supply Chain (Direct/Indirect/Capex),
            # and placeholder strings ("N/A", "UNKNOWN") which should become None
            # so the embedding omits the type field rather than including noise.
            _CLEAN_TYPES = (None, "BS", "PL", "Direct", "Indirect", "Capex")
            if source.account_type not in _CLEAN_TYPES:
                normalized = IngestionService._normalise_account_type(source.account_type)
                if normalized is not None:
                    source.account_type = normalized
                elif source.account_type.upper().strip() in ("N/A", "UNKNOWN", "NONE", "NAN", ""):
                    source.account_type = None  # omit from embedding — better than "N/A" noise

            candidates = await embed_service.get_top_candidates(
                source, session.target_file_id, settings.SIMILARITY_TOP_K
            )

            if not candidates:
                self.db.add(AccountMapping(
                    session_id=session.id, source_account_id=source.id,
                    status="unresolved", confidence=0.0, mapped_by="ai",
                    ai_reasoning="No candidate matches found in target file.",
                ))
                await self.db.flush()
                stats["mapped"] += 1
                stats["unresolved"] += 1
                continue

            rag_examples = await rag_service.retrieve_examples(
                source.description, source.account_type, top_k=5
            )
            pending.append((source, candidates, rag_examples))

        await self._emit(20, f"Instant-matching {len(pending)} accounts (embedding-only, no LLM)…")

        # ── Phase 2: FAST PATH — pure Python, zero API calls, zero rate limits ──
        # Each account: semantic_matcher → validation → review_queue = <1 ms.
        # 100 accounts = ~50ms total. LLM enrichment runs in the background later.
        from app.agents.mapping_graph import run_mapping_agent_fast
        agent_results: list = [
            run_mapping_agent_fast(
                source_code=src.account_code,
                source_description=src.description,
                source_type=src.account_type,
                candidates=cands,
                rag_examples=rag,
                source_hierarchy=src.parent_code,
                source_domain=domain,
            )
            for src, cands, rag in pending
        ]
        await self._emit(55, f"Fast-mapped {len(agent_results)} accounts — saving to DB…")
        print(f"[MAPPING] Fast path done: {len(agent_results)} accounts")

        # ── Phase 3: DB writes — batch all saves in one transaction ──
        # Collect every successfully mapped account for background LLM reasoning.
        # Unresolved accounts (no candidate found) are skipped — LLM can't help them.
        to_enrich: list = []
        total = len(pending)

        for i, ((source, candidates, rag), agent_result) in enumerate(zip(pending, agent_results)):
            if isinstance(agent_result, Exception):
                print(f"[MAPPING] Fast-path error for {source.account_code}: {agent_result}")
                stats["unresolved"] += 1
                continue

            status = await self._save_agent_result(source, session, candidates, agent_result)
            stats["mapped"] += 1
            if status == "auto_accepted":
                stats["auto_accepted"] += 1
                to_enrich.append((source, candidates, rag))  # enrich all — reasoning matters for clear matches too
            elif status == "review":
                stats["review"] += 1
                to_enrich.append((source, candidates, rag))  # ambiguous — LLM may also upgrade confidence
            elif status == "unresolved":
                stats["unresolved"] += 1

            if (i + 1) % 10 == 0 or (i + 1) == total:
                pct = 55 + int((i + 1) / total * 40)
                await self._emit(pct, f"Saved {i + 1}/{total} accounts…")

        # ── Phase 4: background LLM enrichment for ALL mapped accounts ──
        # Fast path gave instant results; LLM now writes proper expert reasoning to every row.
        # Runs as a fire-and-forget asyncio task — never blocks the user.
        if to_enrich and settings.OPENROUTER_API_KEY:
            asyncio.create_task(
                self._enrich_with_llm(session.id, to_enrich, domain)
            )
            print(f"[MAPPING] Queued LLM reasoning enrichment for {len(to_enrich)} accounts")

        return stats

    async def _map_account(self, source: ChartOfAccounts, session: MappingSession, domain: str = "Finance") -> Optional[Dict]:
        """Map a single source account using the AI pipeline."""
        start = time.time()

        # FIX-2/FIX-3: Normalize account_type for records not normalised at ingestion time
        # (e.g. OneLake uploads stored "Balance Sheet"/"Profit & Loss" raw, or left None).
        # This fixes both the type display in the UI and the enriched embedding quality.
        if source.account_type not in (None, "BS", "PL"):
            from app.services.ingestion_service import IngestionService
            normalized = IngestionService._normalise_account_type(source.account_type)
            if normalized in ("BS", "PL"):
                source.account_type = normalized

        # Step 1: Semantic Matching — get top candidates
        from app.services.embedding_service import EmbeddingService
        embed_service = EmbeddingService(self.db)
        candidates = await embed_service.get_top_candidates(
            source, session.target_file_id, settings.SIMILARITY_TOP_K
        )

        if not candidates:
            mapping = AccountMapping(
                session_id=session.id, source_account_id=source.id,
                status="unresolved", confidence=0.0, mapped_by="ai",
                ai_reasoning="No candidate matches found in target file.",
            )
            self.db.add(mapping)
            await self.db.flush()
            return {"status": "unresolved"}

        # Log semantic matcher step
        

        # Steps 2-4: Run LangGraph pipeline (LLM Reasoning → Validation → Review Queue)
        from app.agents.mapping_graph import run_mapping_agent
        from app.services.rag_service import RAGService
        rag_service = RAGService(self.db)
        rag_examples = await rag_service.retrieve_examples(
            source.description, source.account_type, top_k=5
        )

        agent_result = await run_mapping_agent(
            source_code=source.account_code,
            source_description=source.description,
            source_type=source.account_type,
            candidates=candidates,
            rag_examples=rag_examples,
            source_hierarchy=source.parent_code,
            source_domain=domain,
        )

        best_match = agent_result["best_match"] or candidates[0]
        confidence = agent_result["confidence"]
        reasoning = (agent_result["reasoning"] or "").strip()
        status = agent_result["status"]

        # Last-resort fallback: reasoning must never reach the DB as an empty string
        if not reasoning:
            reasoning = (
                f"Matched '{source.description}' ({source.account_code}) to "
                f"'{best_match.get('description', 'N/A')}' via semantic similarity "
                f"({confidence:.0%} confidence, {status})."
            )

        # Collect agent logs to persist after we have a mapping ID
        pending_agent_logs = agent_result.get("agent_logs", [])

        # Save or update mapping
        existing = (await self.db.execute(
            select(AccountMapping).where(
                AccountMapping.session_id == session.id,
                AccountMapping.source_account_id == source.id,
            )
        )).scalar_one_or_none()

        candidate_data = [
            {"account_id": c["account_id"], "account_code": c["account_code"],
             "description": c["description"], "similarity_score": c["similarity"],
             "account_type": c.get("account_type"), "rank": i + 1}
            for i, c in enumerate(candidates[:5])
        ]

        if existing:
            existing.target_account_id = best_match["account_id"]
            existing.confidence = confidence
            existing.similarity_score = best_match["similarity"]
            existing.status = status
            existing.ai_reasoning = reasoning
            existing.candidate_matches = candidate_data
            existing.is_stale = False
            mapping = existing
        else:
            mapping = AccountMapping(
                session_id=session.id, source_account_id=source.id,
                target_account_id=best_match["account_id"],
                confidence=confidence, similarity_score=best_match["similarity"],
                status=status, ai_reasoning=reasoning, mapped_by="ai",
                candidate_matches=candidate_data,
            )
            self.db.add(mapping)

        await self.db.flush()

      

        for agent_log in pending_agent_logs:
            log_entry = AIReasoningLog(
                mapping_id=mapping.id,
                agent_name=agent_log.get("agent", "unknown"),
                input_json={"source": source.description, "source_code": source.account_code},
                output_json=agent_log,
                duration_ms=agent_log.get("duration_ms", 0),
            )
            self.db.add(log_entry)

        await self.db.flush()

        return {"status": status, "confidence": confidence}

    async def _save_agent_result(
        self,
        source: ChartOfAccounts,
        session: MappingSession,
        candidates: List[Dict],
        agent_result: Dict,
    ) -> str:
        """Persist one agent result to the DB. Returns the status string."""
        best_match = agent_result["best_match"] or candidates[0]
        confidence = agent_result["confidence"]
        reasoning = (agent_result["reasoning"] or "").strip()
        status = agent_result["status"]
        pending_agent_logs = agent_result.get("agent_logs", [])

        if not reasoning:
            reasoning = (
                f"Matched '{source.description}' ({source.account_code}) to "
                f"'{best_match.get('description', 'N/A')}' via semantic similarity "
                f"({confidence:.0%} confidence, {status})."
            )

        existing = (await self.db.execute(
            select(AccountMapping).where(
                AccountMapping.session_id == session.id,
                AccountMapping.source_account_id == source.id,
            )
        )).scalar_one_or_none()

        candidate_data = [
            {"account_id": c["account_id"], "account_code": c["account_code"],
             "description": c["description"], "similarity_score": c["similarity"],
             "account_type": c.get("account_type"), "rank": i + 1}
            for i, c in enumerate(candidates[:5])
        ]

        if existing:
            existing.target_account_id = best_match["account_id"]
            existing.confidence = confidence
            existing.similarity_score = best_match["similarity"]
            existing.status = status
            existing.ai_reasoning = reasoning
            existing.candidate_matches = candidate_data
            existing.is_stale = False
            mapping = existing
            source.sync_status = "synced"
        else:
            mapping = AccountMapping(
                session_id=session.id, source_account_id=source.id,
                target_account_id=best_match["account_id"],
                confidence=confidence, similarity_score=best_match["similarity"],
                status=status, ai_reasoning=reasoning, mapped_by="ai",
                candidate_matches=candidate_data,
            )
            self.db.add(mapping)

        await self.db.flush()

        for agent_log in pending_agent_logs:
            self.db.add(AIReasoningLog(
                mapping_id=mapping.id,
                agent_name=agent_log.get("agent", "unknown"),
                input_json={"source": source.description, "source_code": source.account_code},
                output_json=agent_log,
                duration_ms=agent_log.get("duration_ms", 0),
            ))
        await self.db.flush()
        return status

    async def _llm_reason(self, source: ChartOfAccounts, candidates: List[Dict]) -> Optional[Dict]:
        """Use OpenRouter LLM to reason about the best mapping."""
        if not settings.OPENROUTER_API_KEY:
            return None
        from openai import OpenAI
        import json as _json
        client = OpenAI(
            api_key=settings.OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1",
        )

        candidates_text = "\n".join([
            f"  {i+1}. {c['account_code']} | {c['description']} | Type: {c.get('account_type', 'N/A')} | Similarity: {c['similarity']:.3f}"
            for i, c in enumerate(candidates[:5])
        ])

        prompt = f"""You are an expert financial accountant specialising in chart-of-accounts consolidation.
Given a source account and candidate target accounts, identify the best semantic match based on meaning, hierarchy, account type, and financial reporting purpose.

Source: {source.account_code} | {source.description} | Type: {source.account_type or 'N/A'}

Candidates:
{candidates_text}

Respond with JSON only:
{{"best_match_code": "...", "confidence": 0.0-1.0, "reasoning": "...", "flag_for_review": true/false}}"""

        try:
            response = client.chat.completions.create(
                model=settings.OPENROUTER_MODEL,
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=500,
            )
            return _json.loads(response.choices[0].message.content)
        except Exception:
            return None

    async def _enrich_with_llm(
        self,
        session_id: str,
        items: List[tuple],  # (source, candidates, rag_examples)
        domain: str,
    ) -> None:
        """
        Background LLM enrichment — runs AFTER fast results are already committed.
        Writes full expert reasoning to every mapped account (not just review ones).
        Batched with delays to respect OpenRouter rate limits. Emits partial socket updates
        every batch so the frontend refreshes reasoning incrementally.
        Never blocks the user — fire and forget via asyncio.create_task().
        """
        from app.database import async_session_maker
        from app.agents.mapping_graph import run_mapping_agent
        from app.socket_instance import sio as _sio

        BATCH_SIZE = 5   # 5 concurrent OpenRouter calls per batch
        BATCH_DELAY = 2.5  # seconds between batches — stays within rate limits

        batches = [items[i:i + BATCH_SIZE] for i in range(0, len(items), BATCH_SIZE)]
        print(f"[ENRICH] Starting LLM reasoning pass: {len(items)} accounts in {len(batches)} batches")

        enriched_total = 0

        async def _run_one(src, cands, rag):
            try:
                return src, await run_mapping_agent(
                    source_code=src.account_code,
                    source_description=src.description,
                    source_type=src.account_type,
                    candidates=cands,
                    rag_examples=rag,
                    source_hierarchy=src.parent_code,
                    source_domain=domain,
                )
            except Exception as exc:
                print(f"[ENRICH] LLM failed for {src.account_code}: {exc}")
                return src, None

        for batch_idx, batch in enumerate(batches):
            if batch_idx > 0:
                await asyncio.sleep(BATCH_DELAY)

            results = await asyncio.gather(*[_run_one(s, c, r) for s, c, r in batch])

            # Persist in a fresh session (request-scoped session is long closed by now)
            async with async_session_maker() as db:
                for source, result in results:
                    if not result:
                        continue
                    reasoning = (result.get("reasoning") or "").strip()
                    llm_conf = result.get("confidence", 0.0)
                    try:
                        mapping = (await db.execute(
                            select(AccountMapping).where(
                                AccountMapping.session_id == session_id,
                                AccountMapping.source_account_id == source.id,
                            )
                        )).scalar_one_or_none()
                        if not mapping:
                            continue

                        # Always update reasoning when LLM produced a meaningful string
                        if len(reasoning) >= 20:
                            mapping.ai_reasoning = reasoning

                        fast_conf = mapping.confidence

                        # Upgrade: LLM is confident enough → auto-accept regardless of fast-path status
                        if (
                            llm_conf >= settings.LLM_UPGRADE_THRESHOLD
                            and not result.get("flag_for_review")
                        ):
                            mapping.confidence = llm_conf
                            mapping.status = "auto_accepted"
                            mapping.is_stale = False

                        # Downgrade: LLM is significantly less certain → fast-path was over-confident
                        elif fast_conf - llm_conf >= settings.LLM_DOWNGRADE_DELTA:
                            mapping.confidence = llm_conf
                            if mapping.status == "auto_accepted":
                                mapping.status = "review"

                        # Neutral: just update confidence if LLM is slightly more certain
                        elif llm_conf > fast_conf:
                            mapping.confidence = llm_conf

                        enriched_total += 1
                    except Exception as exc:
                        print(f"[ENRICH] DB update failed for {source.account_code}: {exc}")
                await db.commit()

            # Emit a partial update after every batch so UI refreshes incrementally
            try:
                await _sio.emit("mapping:enriched", {
                    "session_id": session_id,
                    "batch": batch_idx + 1,
                    "total_batches": len(batches),
                    "enriched_so_far": enriched_total,
                }, room="workspace_default")
            except Exception:
                pass

            print(f"[ENRICH] Batch {batch_idx + 1}/{len(batches)} done ({enriched_total} enriched so far)")

        print(f"[ENRICH] Complete — {enriched_total}/{len(items)} accounts got LLM reasoning")

    def _validate_mapping(self, source: ChartOfAccounts, target: Dict) -> List[str]:
        """Validate mapping against business rules."""
        issues = []
        src_type = source.account_type
        tgt_type = target.get("account_type")
        if src_type and tgt_type and src_type != tgt_type:
            issues.append(f"Type mismatch: source={src_type}, target={tgt_type}")
        return issues

    async def map_single_account(self, account: ChartOfAccounts, target_file_id: str) -> Dict:
        """Map a single account (used during live editing for instant feedback)."""
        from app.services.embedding_service import EmbeddingService
        embed_service = EmbeddingService(self.db)
        # Re-embed the changed account
        await embed_service.embed_accounts([account])
        candidates = await embed_service.get_top_candidates(account, target_file_id, 5)
        if not candidates:
            return {"candidates": [], "best_match": None, "confidence": 0.0}
        best = candidates[0]
        return {
            "candidates": candidates,
            "best_match": best,
            "confidence": best["similarity"],
            "reasoning": f"Top match: {best['description']} ({best['similarity']:.3f})",
        }
