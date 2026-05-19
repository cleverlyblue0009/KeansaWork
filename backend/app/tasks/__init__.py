# Tasks package - Celery background tasks
from app.config import settings

try:
    from celery import Celery
    celery_app = Celery(
        "coa_platform",
        broker=settings.CELERY_BROKER_URL,
        backend=settings.CELERY_RESULT_BACKEND,
        include=[
            "app.tasks.file_tasks",
            "app.tasks.mapping_tasks",
        ],
    )
    celery_app.conf.task_serializer = "json"
    celery_app.conf.result_serializer = "json"
    celery_app.conf.accept_content = ["json"]
    celery_app.conf.task_track_started = True
    celery_app.conf.task_acks_late = True
    celery_app.conf.worker_prefetch_multiplier = 1
    celery_app.conf.beat_schedule = {}
except ImportError:
    celery_app = None
