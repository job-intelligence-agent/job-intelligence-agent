from celery import Celery
from config import settings

# Note: scan pipelines are dispatched via FastAPI BackgroundTasks (see
# api/routes/scan.py), not Celery. The worker is provisioned for future
# async-task work; no task modules are registered yet, so `include` is
# intentionally empty. Add module paths here when real Celery tasks land.
celery_app = Celery(
    "jia",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=[],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
)
