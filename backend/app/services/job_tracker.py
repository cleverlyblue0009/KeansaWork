"""
In-memory job tracker for async mapping tasks.
Keeps a bounded dict of {session_id -> job_state} so the frontend can poll progress.
Not persisted across restarts — that's intentional for this single-instance setup.
"""
from datetime import datetime
from typing import Dict, Any

_MAX_JOBS = 200  # keep last N jobs; oldest entries are evicted

_jobs: Dict[str, Dict[str, Any]] = {}


def _evict_oldest():
    if len(_jobs) >= _MAX_JOBS:
        oldest = sorted(_jobs, key=lambda k: _jobs[k]["started_at"])[:10]
        for k in oldest:
            _jobs.pop(k, None)


def create_job(session_id: str) -> str:
    _evict_oldest()
    _jobs[session_id] = {
        "job_id": session_id,
        "session_id": session_id,
        "status": "queued",
        "progress": 0,
        "message": "Queued for processing…",
        "started_at": datetime.utcnow().isoformat(),
        "completed_at": None,
        "error": None,
        "stats": None,
    }
    return session_id


def update_job(session_id: str, **kwargs):
    if session_id in _jobs:
        _jobs[session_id].update(kwargs)


def complete_job(session_id: str, stats: dict):
    update_job(
        session_id,
        status="completed",
        progress=100,
        message="Mapping complete",
        completed_at=datetime.utcnow().isoformat(),
        stats=stats,
    )


def fail_job(session_id: str, error: str):
    update_job(
        session_id,
        status="failed",
        message=f"Failed: {error}",
        completed_at=datetime.utcnow().isoformat(),
        error=error,
    )


def get_job(session_id: str) -> Dict[str, Any]:
    return _jobs.get(session_id, {"status": "not_found", "progress": 0, "message": ""})
