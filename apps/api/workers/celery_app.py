from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "careeros_workers",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["workers.tasks"],
)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    beat_schedule={
        "scout-and-gatekeeper-periodic": {
            "task": "workers.tasks.run_discovery_task",
            "schedule": settings.SCOUT_INTERVAL_MINUTES * 60.0,
        },
        "gmail-sentinel-periodic": {
            "task": "workers.tasks.run_sentinel_task",
            "schedule": settings.SENTINEL_INTERVAL_MINUTES * 60.0,
        },
        "daily-priority-digest": {
            "task": "workers.tasks.run_discovery_task",
            "schedule": crontab(hour=2, minute=30),
        },
        "daily-email-digest-and-deadlines": {
            "task": "workers.tasks.run_notifications_task",
            "schedule": crontab(hour=3, minute=30),  # 09:00 IST daily
        },
    },
)
