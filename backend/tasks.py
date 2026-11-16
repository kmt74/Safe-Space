from celery import Celery

from .config import settings
from .jobs import process_job

celery = Celery("safespace", broker=settings.redis_url)
celery.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 180},
    task_soft_time_limit=70,
    task_time_limit=80,
)


@celery.task(name="generate_brief")
def generate_brief(job_id):
    process_job(job_id)
