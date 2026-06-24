from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from agent.config import get_settings


class UrlGuardError(ValueError):
    pass


def _host_allowed(hostname: str, allowed: list[str]) -> bool:
    host = hostname.lower().rstrip(".")
    for pattern in allowed:
        pat = pattern.lower().strip()
        if not pat:
            continue
        if pat.startswith("*."):
            suffix = pat[2:]
            if host == suffix or host.endswith(f".{suffix}"):
                return True
        elif host == pat:
            return True
    return False


def _is_blocked_ip(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
    )


def _check_resolved_addresses(hostname: str) -> None:
    settings = get_settings()
    if not settings.http_block_private_hosts:
        return
    try:
        infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UrlGuardError(f"Cannot resolve host {hostname!r}: {exc}") from exc
    if not infos:
        raise UrlGuardError(f"Cannot resolve host {hostname!r}")
    for info in infos:
        ip_str = info[4][0]
        try:
            addr = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if _is_blocked_ip(addr):
            raise UrlGuardError(f"Blocked private or local address: {ip_str}")


def validate_http_url(url: str) -> str:
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise UrlGuardError(f"Unsupported URL scheme: {scheme or '(none)'}")
    hostname = parsed.hostname
    if not hostname:
        raise UrlGuardError("URL must include a host")

    settings = get_settings()
    allowed = [
        part.strip()
        for part in settings.http_allowed_hosts.split(",")
        if part.strip()
    ]
    if allowed and not _host_allowed(hostname, allowed):
        raise UrlGuardError(f"Host not in HTTP_ALLOWED_HOSTS: {hostname}")

    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None

    if literal is not None:
        if settings.http_block_private_hosts and _is_blocked_ip(literal):
            raise UrlGuardError(f"Blocked private or local address: {hostname}")
    else:
        _check_resolved_addresses(hostname)

    return url.strip()
