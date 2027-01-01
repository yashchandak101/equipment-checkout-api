from ipaddress import ip_address

from rest_framework.request import Request
from rest_framework.throttling import BaseThrottle


def address_of_visitor(request: Request) -> str | None:
    """Visitors can claim to come from anywhere. So this only believes our own proxies, like the
    rate limits do, see TRUSTED_PROXIES."""
    try:
        return str(ip_address(BaseThrottle().get_ident(request)))
    except ValueError:
        return None
