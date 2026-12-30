"""Sends webhooks without letting them reach our own network.

Managers choose where webhooks go. Without a check, an address such as
http://169.254.169.254/ would make our worker read cloud credentials for them.
This is known as server-side request forgery (SSRF).
"""

import ipaddress
import socket
from urllib.parse import urlsplit

from django.conf import settings
from urllib3 import HTTPConnectionPool, HTTPSConnectionPool, Timeout

TIMEOUT = Timeout(connect=3, read=5)
# IPv6-only networks reach IPv4 hosts through these addresses. The last 32 bits are the
# real address.
NAT64 = ipaddress.IPv6Network("64:ff9b::/96")


class AddressNotAllowed(Exception):
    pass


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip in NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip.is_global and not ip.is_multicast


def public_address(host: str, port: int) -> str:
    """Looks up a host and refuses it if any of its addresses is internal."""
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = [str(entry[4][0]) for entry in found]
    if not all(is_public(address) for address in addresses):
        raise AddressNotAllowed(f"{host} isn't a public address")
    return addresses[0]


def post(url: str, body: bytes, headers: dict[str, str]) -> int:
    """Sends the body and returns the status code. Redirects aren't followed.

    It connects to the exact address it checked. If the HTTP library looked the
    name up again, an attacker's DNS server could answer differently the second time.
    """
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    address = host if settings.WEBHOOK_ALLOW_INTERNAL else public_address(host, port)
    pool = (
        HTTPSConnectionPool(
            address, port, timeout=TIMEOUT, server_hostname=host, assert_hostname=host
        )
        if parts.scheme == "https"
        else HTTPConnectionPool(address, port, timeout=TIMEOUT)
    )
    with pool:
        response = pool.request(
            "POST",
            (parts.path or "/") + (f"?{parts.query}" if parts.query else ""),
            body=body,
            headers=headers | {"Host": parts.netloc, "Content-Type": "application/json"},
            retries=False,
            redirect=False,
            preload_content=False,
        )
        return response.status
