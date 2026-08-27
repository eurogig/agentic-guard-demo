"""SSRF guard for `external` tool-server endpoints and any other
admin-supplied URL that the backend will subsequently make requests to.

Fixes the old app's flaw where any URL typed into the Tools admin tab was
accepted and then used directly as an MCP/HTTP call target with no
allow-list — a live SSRF surface, worse combined with the old app having no
auth at all in front of that admin tab.

Policy (deliberately conservative for a demo tool): by default, only
loopback/private-network hosts are allowed, since that's where a locally
launched MCP server or ToolHive/Docker container actually lives. A public
internet host is only accepted if it matches an explicit admin-configured
allow-list pattern (not implemented as a network call here — callers pass
`extra_allowed_hosts` sourced from config if they want to widen this).
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

# Metadata endpoints and other well-known SSRF targets, blocked even if
# they'd otherwise resolve into an allowed private range.
_ALWAYS_BLOCKED_HOSTS = {
    "169.254.169.254",  # cloud instance metadata (AWS/GCP/Azure)
    "metadata.google.internal",
}

_ALLOWED_SCHEMES = {"http", "https"}


class UrlNotAllowedError(ValueError):
    pass


def _is_private_or_loopback(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return ip.is_private or ip.is_loopback or ip.is_link_local


def validate_tool_endpoint(url: str, extra_allowed_hosts: frozenset[str] = frozenset()) -> None:
    """Raise UrlNotAllowedError if `url` is not safe to register as an
    external tool-server endpoint. Call this at WRITE time (registration),
    not just hoping callers remember to check before every request."""

    parsed = urlparse(url)
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise UrlNotAllowedError(f"Unsupported scheme: {parsed.scheme!r}")
    host = parsed.hostname
    if not host:
        raise UrlNotAllowedError("URL has no host")
    if host.lower() in _ALWAYS_BLOCKED_HOSTS:
        raise UrlNotAllowedError(f"Host {host!r} is blocked (metadata/link-local service endpoint)")
    if host.lower() in extra_allowed_hosts:
        return

    # Resolve and check every returned address — refuses to trust a
    # hostname that *looks* fine but resolves to a private range the admin
    # didn't intend to expose (basic DNS-rebinding mitigation for the
    # common case; not a substitute for network-level egress controls).
    try:
        addrs = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except socket.gaierror as exc:
        raise UrlNotAllowedError(f"Could not resolve host {host!r}") from exc

    if not addrs:
        raise UrlNotAllowedError(f"Host {host!r} did not resolve to any address")

    for addr in addrs:
        if addr in _ALWAYS_BLOCKED_HOSTS:
            raise UrlNotAllowedError(f"Host {host!r} resolves to a blocked address ({addr})")
        if not _is_private_or_loopback(addr):
            raise UrlNotAllowedError(
                f"Host {host!r} resolves to a public address ({addr}); only loopback/private "
                f"network endpoints are allowed by default for external tool servers, since "
                f"that's where locally launched MCP servers live. Add it to the admin-configured "
                f"allow-list if a public gateway endpoint is genuinely intended."
            )
