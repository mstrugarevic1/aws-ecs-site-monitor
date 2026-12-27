"""Scheduler: puts one check job in the queue for each enabled monitor, then exits.

Run with `python -m app.scheduler`. On AWS, EventBridge starts it every five minutes.
"""

import asyncio
import logging
from uuid import uuid4

from app.backends import MonitorRepository, QueueClient
from app.config import configure_logging
from app.models import CheckJob
from app.runtime import queue, repository
from app.worker import safe_host


class SchedulerService:
    def __init__(self, repository: MonitorRepository, queue: QueueClient) -> None:
        self.repository = repository
        self.queue = queue
        self.logger = logging.getLogger(__name__)

    async def enqueue_enabled_monitors(self) -> int:
        count = 0
        for monitor in await self.repository.list_monitors():
            if not monitor.enabled:
                continue
            job = CheckJob(job_id=str(uuid4()), monitor_id=monitor.monitor_id)
            await self.queue.send_check_job(job)
            count += 1
            self.logger.info(
                "check job enqueued",
                extra={
                    "component": "scheduler",
                    "monitor_id": monitor.monitor_id,
                    "job_id": job.job_id,
                    "target_host": safe_host(monitor.url),
                },
            )
        self.logger.info("scheduler completed", extra={"component": "scheduler", "status": "ok", "count": count})
        return count


async def run() -> int:
    configure_logging()
    return await SchedulerService(repository, queue).enqueue_enabled_monitors()


if __name__ == "__main__":
    asyncio.run(run())
