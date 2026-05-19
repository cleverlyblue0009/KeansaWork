"""
RAG (Retrieval-Augmented Generation) service.
Retrieves historical approved mappings as few-shot examples for LLM reasoning.
Also handles the human feedback loop — storing manual corrections as training data.
"""
import uuid
from datetime import datetime
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text


class RAGService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def retrieve_examples(
        self,
        source_description: str,
        source_type: Optional[str] = None,
        top_k: int = 5,
        workspace_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Retrieve historical approved mappings similar to the source account.
        Uses embedding-based cosine similarity when source_embeddings are available;
        falls back to keyword search when the column doesn't exist or has no data.
        """
        # ── Attempt 1: embedding-based cosine similarity ──────────────────
        try:
            from app.services.embedding_service import embed_text
            query_vec = await embed_text(source_description)
            vec_str = "[" + ",".join(str(v) for v in query_vec) + "]"

            type_filter = f"AND source_type = '{source_type}'" if source_type else ""
            sql = text(f"""
                SELECT source_description, source_code, source_type,
                       target_description, target_code, target_type, confidence
                FROM mapping_training_data
                WHERE source_embedding IS NOT NULL
                {type_filter}
                ORDER BY source_embedding <=> CAST(:vec AS vector)
                LIMIT :limit
            """)
            result = await self.db.execute(sql, {"vec": vec_str, "limit": top_k})
            rows = result.fetchall()
            if rows:
                return [
                    {
                        "source_description": r[0], "source_code": r[1], "source_type": r[2],
                        "target_description": r[3], "target_code": r[4], "target_type": r[5],
                        "confidence": r[6],
                    }
                    for r in rows
                ]
        except Exception:
            pass  # column doesn't exist yet or embedding failed — fall through

        # ── Attempt 2: keyword search fallback ────────────────────────────
        try:
            words = [w.strip().lower() for w in source_description.split() if len(w) > 3]
            if not words:
                return []
            like_parts = " OR ".join([
                f"LOWER(source_description) LIKE '%{w}%'" for w in words[:4]
            ])
            type_filter = f"AND source_type = '{source_type}'" if source_type else ""
            sql = text(f"""
                SELECT source_description, source_code, source_type,
                       target_description, target_code, target_type, confidence
                FROM mapping_training_data
                WHERE ({like_parts})
                {type_filter}
                ORDER BY confidence DESC, created_at DESC
                LIMIT :limit
            """)
            result = await self.db.execute(sql, {"limit": top_k})
            rows = result.fetchall()
            return [
                {
                    "source_description": r[0], "source_code": r[1], "source_type": r[2],
                    "target_description": r[3], "target_code": r[4], "target_type": r[5],
                    "confidence": r[6],
                }
                for r in rows
            ]
        except Exception:
            return []

    async def record_feedback(
        self,
        source_description: str,
        source_code: Optional[str],
        source_type: Optional[str],
        target_description: str,
        target_code: Optional[str],
        target_type: Optional[str],
        confidence: float = 1.0,
        feedback_source: str = "manual",
        workspace_id: Optional[str] = None,
    ) -> None:
        """
        Record a human-approved or manually corrected mapping as training data.
        Also stores the source embedding so future RAG retrieval uses cosine similarity.
        Every correction improves future AI mappings.
        """
        try:
            # Generate embedding for semantic RAG retrieval
            source_embedding_str: Optional[str] = None
            try:
                from app.services.embedding_service import embed_text
                vec = await embed_text(source_description[:500])
                source_embedding_str = "[" + ",".join(str(v) for v in vec) + "]"
            except Exception:
                pass  # embedding failure must not block the feedback write

            sql = text("""
                INSERT INTO mapping_training_data
                    (id, source_description, source_code, source_type,
                     target_description, target_code, target_type,
                     confidence, feedback_source, workspace_id, created_at,
                     source_embedding)
                VALUES
                    (:id, :source_description, :source_code, :source_type,
                     :target_description, :target_code, :target_type,
                     :confidence, :feedback_source, :workspace_id, :created_at,
                     CAST(:source_embedding AS vector))
                ON CONFLICT DO NOTHING
            """)
            await self.db.execute(sql, {
                "id": str(uuid.uuid4()),
                "source_description": source_description[:1000],
                "source_code": source_code,
                "source_type": source_type,
                "target_description": target_description[:1000],
                "target_code": target_code,
                "target_type": target_type,
                "confidence": confidence,
                "feedback_source": feedback_source,
                "workspace_id": workspace_id,
                "created_at": datetime.utcnow(),
                "source_embedding": source_embedding_str,
            })
            await self.db.commit()
        except Exception:
            pass

    async def bulk_record_approved_mappings(
        self,
        session_id: str,
        workspace_id: Optional[str] = None,
    ) -> int:
        """
        After a session is fully approved, bulk-record all approved mappings as training data.
        Returns count of records saved.
        """
        try:
            sql = text("""
                SELECT
                    src.description, src.account_code, src.account_type,
                    tgt.description, tgt.account_code, tgt.account_type,
                    am.confidence
                FROM account_mappings am
                JOIN chart_of_accounts src ON src.id = am.source_account_id
                JOIN chart_of_accounts tgt ON tgt.id = am.target_account_id
                WHERE am.session_id = :session_id
                  AND am.status IN ('approved', 'auto_accepted')
                  AND am.target_account_id IS NOT NULL
            """)
            result = await self.db.execute(sql, {"session_id": session_id})
            rows = result.fetchall()

            count = 0
            for r in rows:
                await self.record_feedback(
                    source_description=r[0],
                    source_code=r[1],
                    source_type=r[2],
                    target_description=r[3],
                    target_code=r[4],
                    target_type=r[5],
                    confidence=float(r[6]),
                    feedback_source="approved_session",
                    workspace_id=workspace_id,
                )
                count += 1
            return count
        except Exception:
            return 0
