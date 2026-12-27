"""Tests for the worker loop: errors, idle sleep and shutdown."""

import asyncio
import logging
import os
import signal

import pytest

from app import worker as main
from app.backends import InMemoryQueueClient

real_sleep = asyncio.sleep


async def run_worker(monkeypatch: pytest.MonkeyPatch, queue: object, results: list[object]) -> list[float]:
    """Run the loop until the results are used up. Return the sleep calls."""
    sleeps: list[float] = []

    class FakeWorker:
        def __init__(self, *args: object) -> None: ...

        async def process_next(self) -> bool:
            result = results.pop(0)
            if not results:
                os.kill(os.getpid(), signal.SIGTERM)
                await real_sleep(0.05)
            if isinstance(result, Exception):
                raise result
            return bool(result)

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(main, "configure_logging", lambda: None)
    monkeypatch.setattr(main, "WorkerService", FakeWorker)
    monkeypatch.setattr(main, "queue", queue)
    monkeypatch.setattr(main.asyncio, "sleep", fake_sleep)
    await main.run_forever()
    return sleeps


async def test_worker_continues_after_exception(monkeypatch: pytest.MonkeyPatch, caplog) -> None:
    results: list[object] = [RuntimeError("boom"), True]

    with caplog.at_level(logging.ERROR):
        sleeps = await run_worker(monkeypatch, object(), results)

    assert results == []
    assert len(sleeps) == 1
    assert "RuntimeError: boom" in caplog.text


async def test_worker_sleeps_only_for_empty_in_memory_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    assert await run_worker(monkeypatch, object(), [False, False]) == []
    assert len(await run_worker(monkeypatch, InMemoryQueueClient(), [False, False])) == 2
