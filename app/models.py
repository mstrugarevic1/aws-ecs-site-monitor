"""Monitor, check result and check job models, and the target URL safety rules."""

import ipaddress
from datetime import UTC, datetime
from enum import StrEnum
from urllib.parse import urlparse
from uuid import uuid4

from pydantic import BaseModel, Field

from app.config import settings

LOCALHOST_NAMES = {"localhost", "localhost.localdomain"}


class MonitorStatus(StrEnum):
    unknown = "UNKNOWN"
    up = "UP"
    down = "DOWN"


class Monitor(BaseModel):
    monitor_id: str = Field(default_factory=lambda: str(uuid4()))
    name: str = Field(min_length=1, max_length=100)
    url: str
    expected_status: int = Field(ge=100, le=599)
    timeout_seconds: int = Field(ge=1, le=30)
    failure_threshold: int = Field(ge=1, le=10)
    enabled: bool = True
    status: MonitorStatus = MonitorStatus.unknown
    latency_ms: int | None = None
    consecutive_failures: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_checked_at: datetime | None = None
    last_success_at: datetime | None = None


class CheckResult(BaseModel):
    monitor_id: str
    checked_at: datetime
    job_id: str
    status: MonitorStatus
    http_status: int | None = None
    latency_ms: int | None = None
    error_type: str | None = None
    error_message: str | None = None


class CheckJob(BaseModel):
    job_id: str
    monitor_id: str


def validate_target_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("url scheme must be http or https")
    if not parsed.hostname:
        raise ValueError("url must include a hostname")

    host = parsed.hostname.lower().rstrip(".")
    if host in LOCALHOST_NAMES:
        raise ValueError("localhost targets are not allowed")

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return url

    validate_target_address(address)
    return url


def validate_target_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    # Connecting to 0.0.0.0 or :: reaches the local host.
    if address.is_loopback or address.is_unspecified:
        raise ValueError("loopback targets are not allowed")
    if address.is_link_local:
        raise ValueError("link-local targets are not allowed")
    if address.is_multicast:
        raise ValueError("multicast targets are not allowed")
    if address.is_private and not settings.allow_private_targets:
        raise ValueError("private IP targets require ALLOW_PRIVATE_TARGETS=true")
