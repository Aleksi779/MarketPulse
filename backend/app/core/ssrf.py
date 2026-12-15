from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

from app.core.config import settings


class UnsafeTarget(ValueError):
    pass


BLOCKED_HOSTS = {
    "localhost",
    "metadata",
    "metadata.google.internal",
    "metadata.azure.internal",
    "instance-data.ec2.internal",
}


def _is_public_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return False
    return address.is_global and not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


async def _resolve(host: str, port: int) -> list[str]:
    try:
        results = await asyncio.to_thread(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeTarget("Hostname could not be resolved") from exc
    return list({result[4][0] for result in results})


async def validate_public_url(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeTarget("Only HTTP and HTTPS sources are supported")
    if not parsed.hostname or parsed.username or parsed.password:
        raise UnsafeTarget("Source URL must have a hostname and may not contain credentials")
    host = parsed.hostname.rstrip(".").lower()
    if host in BLOCKED_HOSTS or host.endswith((".localhost", ".local", ".internal", ".test")):
        raise UnsafeTarget("Local and reserved hostnames cannot be monitored")
    if host.endswith(".nip.io") or host.endswith(".sslip.io"):
        raise UnsafeTarget("IP-mapping hostnames are not supported")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    addresses = [host] if _is_public_ip(host) else await _resolve(host, port)
    if not addresses or any(not _is_public_ip(address) for address in addresses):
        if not settings.allow_private_sources:
            raise UnsafeTarget("Source resolves to a private, local, or reserved IP address")
    return raw_url

