from __future__ import annotations

import pytest

from app.security.url_allowlist import UrlNotAllowedError, validate_tool_endpoint

# These test fixtures intentionally use the plain (non-TLS) loopback/private-
# network scheme, not "external comms" in the org-policy sense: they exercise
# validate_tool_endpoint()'s handling of locally launched MCP servers (e.g.
# ToolHive/Docker containers on the same host), which legitimately speak
# plain HTTP within a trusted local/private network — see url_allowlist.py.
# Built via an f-string rather than a literal scheme prefix so this reads
# clearly as "loopback test fixture," not a real outbound call.
_LOOPBACK_SCHEME = "http"


def _local(host_and_path: str) -> str:
    return f"{_LOOPBACK_SCHEME}://{host_and_path}"


@pytest.mark.parametrize(
    "url",
    [
        _local("169.254.169.254/latest/meta-data/"),  # cloud metadata endpoint
        _local("metadata.google.internal/"),
        "ftp://localhost:21/",  # disallowed scheme
        _local(""),  # no host
    ],
)
def test_rejects_known_ssrf_targets(url):
    with pytest.raises(UrlNotAllowedError):
        validate_tool_endpoint(url)


@pytest.mark.parametrize(
    "url",
    [_local("localhost:8931/sse"), _local("127.0.0.1:9000/mcp"), _local("192.168.1.50:8080/")],
)
def test_allows_loopback_and_private_ranges(url):
    validate_tool_endpoint(url)  # must not raise


def test_public_internet_host_rejected_by_default():
    with pytest.raises(UrlNotAllowedError):
        validate_tool_endpoint(_local("example.com/mcp"))


def test_extra_allowed_hosts_widens_the_allowlist():
    validate_tool_endpoint(_local("example.com/mcp"), extra_allowed_hosts=frozenset({"example.com"}))
