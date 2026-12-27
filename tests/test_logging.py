"""Tests for the JSON log formatter and logging setup."""

import json
import logging
import sys

from app.config import JsonFormatter, configure_logging


def test_json_formatter_adds_exception_and_count() -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        record = logging.LogRecord("test", logging.ERROR, __file__, 1, "failed", None, sys.exc_info())
    record.count = 0

    payload = json.loads(JsonFormatter().format(record))

    assert "Traceback" in payload["exception"]
    assert "RuntimeError: boom" in payload["exception"]
    assert payload["count"] == 0


def test_httpx_logger_does_not_log_requests(monkeypatch) -> None:
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", root.handlers)
    monkeypatch.setattr(logging.getLogger("httpx"), "level", logging.NOTSET)

    configure_logging()

    assert logging.getLogger("httpx").level == logging.WARNING
