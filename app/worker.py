"""Worker: takes check jobs from the queue, requests each site and stores the result.

Run with `python -m app.worker`. The API also uses WorkerService for local manual checks.
"""

import asyncio
import ipaddress
import logging
import signal
import socket
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import urlparse

import httpx

from app.backends import InMemoryQueueClient, MonitorRepository, NotificationPublisher, QueueClient, QueueMessage
from app.config import configure_logging
from app.models import CheckResult, Monitor, MonitorStatus, validate_target_address
from app.runtime import notifier, queue, repository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class HttpCheckOutcome:
    http_status: int | None
    latency_ms: int | None
    error_type: str | None = None
    error_message: str | None = None


class CheckClient(Protocol):
    async def check(self, url: str, timeout_seconds: int) -> HttpCheckOutcome: ...


class HttpChecker:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def check(self, url: str, timeout_seconds: int) -> HttpCheckOutcome:
        started = time.perf_counter()
        try:
            async with asyncio.timeout(timeout_seconds):
                await _validate_resolved_addresses(httpx.URL(url))
                async with (
                    httpx.AsyncClient(
                        follow_redirects=False,
                        timeout=timeout_seconds,
                        transport=self._transport,
                    ) as client,
                    client.stream("GET", url) as response,
                ):
                    http_status = response.status_code
                    latency_ms = max(0, round((time.perf_counter() - started) * 1000))
            return HttpCheckOutcome(http_status=http_status, latency_ms=latency_ms)
        except (TimeoutError, httpx.TimeoutException) as exc:
            return HttpCheckOutcome(None, None, "timeout", _bounded(str(exc) or "request timed out"))
        except (httpx.InvalidURL, httpx.RequestError) as exc:
            return HttpCheckOutcome(None, None, exc.__class__.__name__, _bounded(str(exc)))
        except (socket.gaierror, UnicodeError) as exc:
            return HttpCheckOutcome(None, None, "dns_error", _bounded(str(exc)))
        except ValueError as exc:
            return HttpCheckOutcome(None, None, "blocked_target", _bounded(str(exc)))


async def _validate_resolved_addresses(url: httpx.URL) -> None:
    # httpx resolves the name again when it connects, so DNS rebinding is still possible.
    host = url.raw_host.decode("ascii")
    addresses = await asyncio.get_running_loop().getaddrinfo(host, url.port, type=socket.SOCK_STREAM)
    for *_, sockaddr in addresses:
        validate_target_address(ipaddress.ip_address(sockaddr[0]))


def safe_host(url: str) -> str:
    return urlparse(url).hostname or "unknown"


def _bounded(value: str, limit: int = 200) -> str:
    return value[:limit]


class WorkerService:
    def __init__(
        self,
        repository: MonitorRepository,
        queue: QueueClient,
        checker: CheckClient,
        notifier: NotificationPublisher,
    ) -> None:
        self.repository = repository
        self.queue = queue
        self.checker = checker
        self.notifier = notifier
        self.logger = logging.getLogger(__name__)

    async def process_next(self) -> bool:
        message = await self.queue.receive_one()
        if message is None:
            return False
        try:
            permanent = await self._process(message)
        except Exception:
            await self.queue.release(message.receipt_handle)
            raise
        if permanent:
            await self.queue.delete(message.receipt_handle)
        return True

    async def _process(self, message: QueueMessage) -> bool:
        job = message.job
        monitor = await self.repository.get(job.monitor_id)
        if monitor is None or not monitor.enabled:
            return True
        if await self.repository.result_exists(job.monitor_id, job.job_id):
            return True

        outcome = await self.checker.check(monitor.url, monitor.timeout_seconds)
        status = MonitorStatus.up if outcome.http_status == monitor.expected_status else MonitorStatus.down
        now = datetime.now(UTC)
        result = CheckResult(
            monitor_id=monitor.monitor_id,
            checked_at=now,
            job_id=job.job_id,
            status=status,
            http_status=outcome.http_status,
            latency_ms=outcome.latency_ms,
            error_type=outcome.error_type,
            error_message=outcome.error_message,
        )
        await self.repository.add_result(result)
        self.logger.info(
            "check completed",
            extra={
                "component": "worker",
                "monitor_id": monitor.monitor_id,
                "job_id": job.job_id,
                "target_host": safe_host(monitor.url),
                "status": result.status,
                "latency_ms": result.latency_ms,
                "error_type": result.error_type,
            },
        )
        updated = await self._update_monitor(monitor, result, now)
        if updated is not None:
            await self._notify(monitor, updated)
        return True

    async def _update_monitor(self, monitor: Monitor, result: CheckResult, checked_at: datetime) -> Monitor | None:
        failures = 0 if result.status == MonitorStatus.up else monitor.consecutive_failures + 1
        changes = {
            "status": result.status,
            "latency_ms": result.latency_ms,
            "consecutive_failures": failures,
            "last_checked_at": checked_at,
            "last_success_at": checked_at if result.status == MonitorStatus.up else monitor.last_success_at,
        }
        return await self.repository.update(monitor.monitor_id, changes)

    async def _notify(self, before: Monitor, after: Monitor) -> None:
        alert_sent = before.consecutive_failures >= before.failure_threshold
        try:
            if not alert_sent and after.consecutive_failures >= before.failure_threshold:
                await self.notifier.alert(after)
            if alert_sent and after.status == MonitorStatus.up:
                await self.notifier.recovery(after)
        except Exception:
            # The result is already stored, so a retry would skip the job.
            self.logger.exception("notification failed", extra={"component": "worker", "monitor_id": after.monitor_id})


async def run_once() -> bool:
    configure_logging()
    return await WorkerService(repository, queue, HttpChecker(), notifier).process_next()


async def run_forever() -> None:
    configure_logging()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    worker = WorkerService(repository, queue, HttpChecker(), notifier)
    while not stop.is_set():
        try:
            processed = await worker.process_next()
        except Exception:
            logger.exception("check job failed", extra={"component": "worker"})
            await asyncio.sleep(1)
            continue
        # SQS long polling already waits for messages.
        if not processed and isinstance(queue, InMemoryQueueClient):
            await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(run_forever())
