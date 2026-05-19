"""
Sync service — handles real-time synchronization between COA edits and mapping module.
Marks mappings as stale when source/target accounts are edited.
"""
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from app.models.mapping import AccountMapping
from app.models.chart_of_accounts import ChartOfAccounts


class SyncService:
    @staticmethod
    async def mark_mappings_stale(db: AsyncSession, account_id: str) -> int:
        """Mark all mappings involving this account as stale and return affected count."""
        result = await db.execute(
            update(AccountMapping)
            .where(
                (AccountMapping.source_account_id == account_id)
                | (AccountMapping.target_account_id == account_id)
            )
            .values(is_stale=True)
        )
        return result.rowcount

    @staticmethod
    async def get_affected_mappings(db: AsyncSession, account_id: str):
        """Get all mapping sessions affected by an account change."""
        result = await db.execute(
            select(AccountMapping).where(
                (AccountMapping.source_account_id == account_id)
                | (AccountMapping.target_account_id == account_id)
            )
        )
        return result.scalars().all()

    @staticmethod
    async def get_stale_mappings(db: AsyncSession, session_id: str):
        """Get all stale mappings in a session."""
        result = await db.execute(
            select(AccountMapping).where(
                AccountMapping.session_id == session_id,
                AccountMapping.is_stale == True,
            )
        )
        return result.scalars().all()
