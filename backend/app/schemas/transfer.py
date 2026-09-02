"""Config export/import bundle shape. Deliberately config-only: no
Credential rows (API keys, Lakera key) ever appear here, and RAG
sources/documents are out of scope entirely (that's data, not config).

Import never bypasses the validation a normal admin action would go
through -- app/routers/admin_transfer.py applies each section by calling
the exact same schema + (where one exists) the exact same router function
already used by that tab's own create/update endpoint, in-process. This is
what makes trusting an uploaded file safe: an imported bundle can't do
anything a click through the UI couldn't already do.
"""

from __future__ import annotations

from pydantic import BaseModel

from app.schemas.agent_behavior import AgentBehaviorUpdate
from app.schemas.branding import BrandingUpdate

EXPORT_VERSION = 1

ALL_SECTIONS = ["branding", "agent_behavior", "security", "llm_providers", "tool_servers", "demo_prompts"]


class SecuritySection(BaseModel):
    provider: str | None = None
    enabled_checkpoints: list[str] | None = None
    mode_per_checkpoint: dict[str, str] | None = None
    rag_relevance_gate_enabled: bool | None = None
    rag_relevance_threshold: int | None = None


class LlmProviderSection(BaseModel):
    kind: str
    provider: str
    nickname: str | None = None
    base_url: str = ""
    model: str
    temperature: float | None = None
    extra_json: dict = {}


class ToolServerSection(BaseModel):
    name: str
    runtime_backend: str
    transport: str = "streamable_http"
    enabled: bool = True
    image: str = ""
    args: list[str] = []
    volumes: list[tuple[str, str]] = []
    network_isolation: bool = True
    permission_profile: str | None = None
    container_port: int = 8000
    read_only_rootfs: bool = False
    allowed_endpoint: str | None = None


class LlmProviderRef(BaseModel):
    """Identifies an llm_provider_config row by its meaningful fields, not
    its raw id -- a numeric foreign key from the exporting install means
    nothing on the importing one."""

    kind: str
    provider: str
    nickname: str | None = None


class DemoPromptSection(BaseModel):
    title: str
    content: str
    category: str = ""
    tags: list[str] = []
    is_malicious: bool = False
    preferred_llm_provider_ref: LlmProviderRef | None = None
    preferred_model: str | None = None


class TransferSections(BaseModel):
    branding: BrandingUpdate | None = None
    agent_behavior: AgentBehaviorUpdate | None = None
    security: SecuritySection | None = None
    llm_providers: list[LlmProviderSection] | None = None
    tool_servers: list[ToolServerSection] | None = None
    demo_prompts: list[DemoPromptSection] | None = None


class ExportRequest(BaseModel):
    sections: list[str] = ALL_SECTIONS


class ConfigBundle(BaseModel):
    export_version: int = EXPORT_VERSION
    sections: TransferSections


class SectionReport(BaseModel):
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[str] = []


class ImportReport(BaseModel):
    branding: SectionReport | None = None
    agent_behavior: SectionReport | None = None
    security: SectionReport | None = None
    llm_providers: SectionReport | None = None
    tool_servers: SectionReport | None = None
    demo_prompts: SectionReport | None = None
