"""Curated per-vendor model whitelists for direct providers, plus a small
fallback list for gateways when a live /v1/models fetch isn't possible or
fails. These lists WILL drift as vendors ship new models -- that's an
accepted, low-cost maintenance burden of any static whitelist, mitigated by
the admin UI always allowing a custom typed value: a stale list never
blocks real usage, it only affects autocomplete convenience.

`azure_openai` has no entry here -- Azure "models" are admin-defined
deployment names, not vendor model identifiers, so a whitelist doesn't
apply; that provider stays free text in the UI.
"""

from __future__ import annotations

STATIC_MODEL_CATALOG: dict[str, list[str]] = {
    "openai": [
        "gpt-5",
        "gpt-5-mini",
        "gpt-5-nano",
        "gpt-4.1",
        "gpt-4.1-mini",
        "gpt-4o",
        "gpt-4o-mini",
        "gpt-3.5-turbo",
        "o3",
        "o3-mini",
        "o4-mini",
    ],
    "anthropic": ["claude-opus-4-1-20250805", "claude-sonnet-4-5-20250929", "claude-haiku-4-5-20251001"],
}

GATEWAY_FALLBACK_MODELS: list[str] = ["gpt-4o", "gpt-4o-mini", "claude-sonnet-4-5-20250929"]
