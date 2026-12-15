"""Taskiq distributed task broker setup and multi-queue configuration."""

import taskiq_fastapi
from taskiq import SimpleRetryMiddleware, TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource
from taskiq_redis import ListQueueBroker, RedisAsyncResultBackend

from src.core.config import settings

# 1. Result Backend
result_backend = RedisAsyncResultBackend(
    redis_url=settings.redis_url,
)

# 2. Redis ListQueue Broker with Multi-Queue support.
# This process only listens to TASKIQ_QUEUE_NAME. Publishing still uses each
# task's queue_name label (onboarding, emails, scheduled).
broker = (
    ListQueueBroker(
        url=settings.redis_url,
        queue_name=settings.taskiq_queue_name,
        socket_timeout=None,
        socket_connect_timeout=5,
    )
    .with_result_backend(result_backend)
    .with_middlewares(
        SimpleRetryMiddleware(default_retry_count=3, default_retry_label=False)
    )
)

# 3. Integrate with FastAPI for startup lifecycle and dependencies
taskiq_fastapi.init(broker, "src.main:app")

# 4. Taskiq Scheduler for periodic / cron jobs
scheduler = TaskiqScheduler(
    broker=broker,
    sources=[LabelScheduleSource(broker)],
)
