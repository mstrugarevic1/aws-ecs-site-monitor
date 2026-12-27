import ipaddress
from urllib.parse import urlparse

from app.common.config import settings

LOCALHOST_NAMES = {"localhost", "localhost.localdomain"}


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
