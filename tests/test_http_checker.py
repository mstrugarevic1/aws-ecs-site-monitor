"""Tests for HttpChecker: responses, timeouts, DNS errors and blocked targets."""

import asyncio
import socket
from collections.abc import AsyncIterator

import httpx
import pytest

from app.worker import HttpChecker


def resolve_to(monkeypatch: pytest.MonkeyPatch, *addresses: str) -> None:
    def getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port or 0)) for address in addresses]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture(autouse=True)
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    resolve_to(monkeypatch, "93.184.215.14")


async def ok_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200)


async def test_http_checker_successful_check() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200)

    result = await HttpChecker(httpx.MockTransport(handler)).check("https://example.com/health", 5)

    assert result.http_status == 200
    assert result.latency_ms is not None
    assert result.error_type is None


async def test_http_checker_unexpected_status_code() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    result = await HttpChecker(httpx.MockTransport(handler)).check("https://example.com/health", 5)

    assert result.http_status == 500
    assert result.error_type is None


async def test_http_checker_timeout() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    result = await HttpChecker(httpx.MockTransport(handler)).check("https://example.com/health", 5)

    assert result.http_status is None
    assert result.error_type == "timeout"
    assert result.error_message == "too slow"


async def test_http_checker_connection_error() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("dns failed", request=request)

    result = await HttpChecker(httpx.MockTransport(handler)).check("https://example.com/health", 5)

    assert result.http_status is None
    assert result.error_type == "ConnectError"
    assert result.error_message == "dns failed"


async def test_http_checker_does_not_read_body() -> None:
    class UnreadableBody(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            raise AssertionError("body was read")
            yield b""

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=UnreadableBody())

    result = await HttpChecker(httpx.MockTransport(handler)).check("https://example.com/health", 5)

    assert result.http_status == 200


async def test_http_checker_timeout_covers_whole_request() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3)
        return httpx.Response(200)

    result = await HttpChecker(httpx.MockTransport(handler)).check("https://example.com/health", 1)

    assert result.error_type == "timeout"


async def test_http_checker_invalid_url() -> None:
    result = await HttpChecker(httpx.MockTransport(ok_handler)).check("http://example.com:bad/", 5)

    assert result.http_status is None
    assert result.error_type == "InvalidURL"


async def test_http_checker_dns_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def getaddrinfo(*args, **kwargs):
        raise socket.gaierror("name not known")

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)

    result = await HttpChecker(httpx.MockTransport(ok_handler)).check("https://example.com/health", 5)

    assert result.error_type == "dns_error"


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "0.0.0.0", "169.254.169.254", "224.0.0.1", "10.0.0.1", "::1", "fe80::1", "::ffff:127.0.0.1"],
)
async def test_http_checker_rejects_unsafe_resolved_address(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    resolve_to(monkeypatch, "93.184.215.14", address)

    result = await HttpChecker(httpx.MockTransport(ok_handler)).check("https://example.com/health", 5)

    assert result.http_status is None
    assert result.error_type == "blocked_target"


async def test_http_checker_rejects_integer_loopback_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()

    result = await HttpChecker(httpx.MockTransport(ok_handler)).check("http://2130706433/", 5)

    assert result.error_type == "blocked_target"


async def test_http_checker_private_target_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.models.settings.allow_private_targets", True)
    checker = HttpChecker(httpx.MockTransport(ok_handler))

    resolve_to(monkeypatch, "10.0.0.1")
    assert (await checker.check("https://example.com/health", 5)).http_status == 200
    resolve_to(monkeypatch, "127.0.0.1")
    assert (await checker.check("https://example.com/health", 5)).error_type == "blocked_target"
