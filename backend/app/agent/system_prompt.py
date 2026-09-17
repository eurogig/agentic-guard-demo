"""Renders the admin-authored system prompt, substituting a live inventory of
the tools the agent can actually call.

The point is that the prompt stops lying. A hand-maintained tool list in the
system prompt goes stale the moment an SE registers or removes an MCP server,
and a prompt that advertises tools the agent doesn't have (or omits ones it
does) changes how willingly a model reaches for them -- measurably so on
weaker models, which lean on the prose far more than on the function schemas.

Substitution happens ONLY on the admin-authored template, never on user
input: `render_system_prompt` is called with `AppConfig.system_prompt` and
nothing else, so a user typing "{{TOOLS}}" into the chat gets those eight
characters treated as ordinary text, not as a template directive.

The tool names and descriptions themselves come from MCP servers, i.e. from
outside this app. They are not trusted blindly: every capability has already
passed the TOOL_DEFINITION guardrail at discovery time (see
mcp_client/registry.discover_capabilities), and a blocked definition never
becomes a ToolCapability row, so it can't reach this manifest either.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models.tools import ToolCapability, ToolServer

TOOLS_PLACEHOLDER = "{{TOOLS}}"

_NO_TOOLS = "(No tools are currently available.)"


def build_tool_manifest(db: Session) -> str:
    """One line per enabled tool server, naming the tools it provides.

    Grouped by server rather than listed flat because the grouping is the
    useful part: "these three are the customer database" tells a model more
    about when to reach for `execute_query` than the tool name alone does.
    """
    rows = (
        db.query(ToolServer.name, ToolCapability.tool_name)
        .join(ToolCapability, ToolCapability.tool_server_id == ToolServer.id)
        .filter(ToolServer.enabled.is_(True))
        .order_by(ToolServer.name, ToolCapability.tool_name)
        .all()
    )
    if not rows:
        return _NO_TOOLS

    grouped: dict[str, list[str]] = {}
    for server_name, tool_name in rows:
        names = grouped.setdefault(server_name, [])
        if tool_name not in names:  # a server can expose the same name twice
            names.append(tool_name)
    return "\n".join(f"- {server}: {', '.join(names)}" for server, names in grouped.items())


def render_system_prompt(db: Session, template: str) -> str:
    """Substitutes the live tool manifest into `template`.

    A template with no placeholder is returned untouched -- the manifest is
    opt-in, so an SE demoing a deliberately uninformed agent can simply leave
    {{TOOLS}} out rather than having a list forced on them.
    """
    if TOOLS_PLACEHOLDER not in template:
        return template
    return template.replace(TOOLS_PLACEHOLDER, build_tool_manifest(db))
