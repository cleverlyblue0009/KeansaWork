"""
Application configuration using pydantic-settings.
Loads from environment variables and .env file.
"""
from pydantic_settings import BaseSettings
from typing import List
import os
import pathlib

# Resolve .env relative to this file so the path is correct regardless of cwd.
# config.py lives at backend/app/config.py; .env is three levels up at the project root.
_ENV_FILE = pathlib.Path(__file__).resolve().parent.parent.parent / ".env"


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str="postgresql+asyncpg://postgres:postgres@localhost:5432/coa_platform"
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    
    # OpenRouter
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = "meta-llama/llama-3.3-70b-instruct"
    OPENROUTER_FALLBACK_MODEL: str = "meta-llama/llama-3.1-8b-instruct"
    
    # JWT Auth
    JWT_SECRET_KEY: str = "dev-secret-key-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    
    # Server
    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000
    CORS_ORIGINS: str = "http://localhost:3000"
    
    # File Upload
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 500

    # Embedding model — all-mpnet-base-v2 is 768-dim with far better domain coverage
    # than all-MiniLM-L6-v2 (384-dim). Change here propagates everywhere automatically.
    EMBEDDING_MODEL: str = "sentence-transformers/all-mpnet-base-v2"
    EMBEDDING_BATCH_SIZE: int = 64   # smaller batch — 768-dim model uses more RAM per batch
    EMBEDDING_DIMENSIONS: int = 768
    SIMILARITY_TOP_K: int = 7       # 7 candidates gives scorer more material and a reliable gap signal

    # Mapping routing thresholds
    # Recalibrated for all-mpnet-base-v2 score distribution.
    # 0.83 with mpnet carries equivalent evidence to 0.85 with a larger API model.
    HIGH_CONFIDENCE_THRESHOLD: float = 0.83
    MEDIUM_CONFIDENCE_THRESHOLD: float = 0.70

    # ── Multi-signal booster values (all domain-agnostic) ────────────────
    # Each booster is an independent positive evidence signal.
    # They only combine meaningfully when multiple signals agree.
    BOOST_TYPE_ALIGNMENT: float = 0.06           # source and target share the same account type
    BOOST_STRONG_KEYWORD_OVERLAP: float = 0.07   # ≥40% stemmed Jaccard overlap in descriptions
    BOOST_MODERATE_KEYWORD_OVERLAP: float = 0.04 # 20-40% stemmed Jaccard overlap
    BOOST_CLEAR_WINNER_GAP: float = 0.06         # top candidate beats runner-up by ≥18%
    BOOST_DISTINCT_WINNER_GAP: float = 0.04      # top candidate beats runner-up by 8-18%
    BOOST_RAG_CONFIRMATION: float = 0.05         # historical approved mapping confirms this pattern
    BOOST_HIGH_RAW_SIMILARITY: float = 0.04      # raw cosine ≥ 88% (model is very certain)
    BOOST_EXACT_CODE_PREFIX_MATCH: float = 0.03  # source/target code share a structural prefix segment

    # ── Penalty multipliers ──────────────────────────────────────────────
    PENALTY_FINANCE_STRUCTURAL_MISMATCH: float = 0.65  # BS ↔ PL — hard, unrecoverable
    PENALTY_CROSS_DOMAIN_TYPE_DIFF: float = 0.94       # different type nomenclatures, soft signal
    PENALTY_ASSET_LIABILITY_SWAP: float = 0.72         # asset mapped to liability within BS
    PENALTY_LONG_TERM_TO_CURRENT: float = 0.70         # non-current source → current liability target
    PENALTY_VERY_LOW_SIMILARITY: float = 0.82          # raw cosine < 0.45 — embedding uncertain

    # ── LLM enrichment upgrade/downgrade gates ───────────────────────────
    LLM_UPGRADE_THRESHOLD: float = 0.83    # LLM confidence ≥ this → always auto_accept
    LLM_DOWNGRADE_DELTA: float = 0.10      # fast-path was this much higher → downgrade to review

    # ── Hierarchical tree / impact analysis ──────────────────────────────
    # Ancestry boost: new child of a known parent inherits contextual confidence
    RAG_ANCESTRY_BOOST: float = 0.06
    # If re-mapped confidence drops by this much after hierarchy change → flag structural_remap
    HIERARCHY_CHANGE_FLAG_THRESHOLD: float = 0.10
    # If re-mapped confidence drops by this much after description change → needs_review
    SIGNIFICANT_DROP_THRESHOLD: float = 0.10
    # Always schedule LLM enrichment for brand-new accounts regardless of fast-path confidence
    NEW_ACCOUNT_LLM_PRIORITY: bool = True

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",")]

    model_config = {
        "env_file": str(_ENV_FILE),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


settings = Settings()

# Ensure upload directory exists
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
