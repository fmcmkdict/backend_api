"""Taskiq distributed task broker setup and multi-queue configuration."""

import logging
import os
from collections.abc import AsyncGenerator

import taskiq_fastapi
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from taskiq import SimpleRetryMiddleware, TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource
from taskiq_redis import ListQueueBroker, RedisAsyncResultBackend

from src.core.config import settings

logger = logging.getLogger(__name__)

# Queues this process consumes. TASKIQ_QUEUE_NAME accepts one name or a comma
# separated list, so one worker can drain several queues in development:
#   TASKIQ_QUEUE_NAME=onboarding,emails
# Publishing is unaffected: every task is sent to its own queue_name label.
QUEUE_NAMES = [
    name.strip() for name in settings.taskiq_queue_name.split(",") if name.strip()
] or ["onboarding"]

# A near-miss variable name silently left every worker on the default queue, so
# jobs piled up unconsumed. Say so instead of starting on the wrong queue.
if "TASK_QUEUE_NAME" in os.environ and "TASKIQ_QUEUE_NAME" not in os.environ:
    logger.warning(
        "TASK_QUEUE_NAME=%r is not read by this application; the variable is "
        "TASKIQ_QUEUE_NAME. Falling back to %s.",
        os.environ["TASK_QUEUE_NAME"],
        ", ".join(QUEUE_NAMES),
    )

# 1. Result Backend
result_backend = RedisAsyncResultBackend(
    redis_url=settings.redis_url,
)


class MultiQueueListBroker(ListQueueBroker):
    """ListQueueBroker that blocks on several Redis lists at once."""

    def __init__(self, url: str, queue_names: list[str], **kwargs: object) -> None:
        # queue_name is the fallback destination for a task without a
        # queue_name label; every task in this project declares one.
        super().__init__(url, queue_name=queue_names[0], **kwargs)  # type: ignore[arg-type]
        self.queue_names = queue_names

    async def startup(self) -> None:
        await super().startup()
        if self.is_worker_process:
            logger.info("Consuming Redis queues: %s", ", ".join(self.queue_names))

    async def listen(self) -> AsyncGenerator[bytes, None]:
        """Pop from any of the configured queues, oldest ready message first."""
        redis_brpop_data_position = 1
        while True:
            try:
                async with Redis(connection_pool=self.connection_pool) as redis_conn:
                    brpop_result = await redis_conn.brpop(self.queue_names)
                    if brpop_result is None:
                        continue
                    yield brpop_result[redis_brpop_data_position]
            except RedisConnectionError as exc:
                logger.warning("Redis connection error: %s", exc)
                continue


# 2. Redis ListQueue Broker with Multi-Queue support.
# This process only listens to the queues in TASKIQ_QUEUE_NAME. Publishing still
# uses each task's queue_name label (onboarding, emails, scheduled, payslips,
# payslip_uploads).
broker = (
    MultiQueueListBroker(
        url=settings.redis_url,
        queue_names=QUEUE_NAMES,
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
