"""Celery wiring; task bodies must delegate to application services."""
from celery import Celery
from app.core.config import get_settings

settings = get_settings()
celery_app = Celery("quantedge", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(task_acks_late=True, task_reject_on_worker_lost=True, timezone="UTC", enable_utc=True)

@celery_app.task(name="quantedge.heartbeat")
def heartbeat(bot_id: str) -> dict[str, str]:
    """Health task only; trading tasks must be explicitly wired through risk."""
    return {"bot_id": bot_id, "state": "HEARTBEAT"}
