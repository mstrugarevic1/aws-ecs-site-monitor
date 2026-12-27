import asyncio
import ipaddress
import socket
import time
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse

import httpx

from app.domain.validation import validate_target_address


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
