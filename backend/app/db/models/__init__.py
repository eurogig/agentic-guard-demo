"""Import every model module so `Base.metadata` (and Alembic autogenerate)
sees the full schema regardless of which module first imports `app.db.base`."""

from app.db.models.app_config import AppConfig, Credential  # noqa: F401
from app.db.models.auth import AdminUser  # noqa: F401
from app.db.models.conversation import Message, Session, ToolCallTrace  # noqa: F401
from app.db.models.guardrail import GuardrailConfig, GuardrailEvent  # noqa: F401
from app.db.models.llm import LlmProviderConfig  # noqa: F401
from app.db.models.prompts import DemoPrompt  # noqa: F401
from app.db.models.rag import RagSource  # noqa: F401
from app.db.models.tools import ToolCapability, ToolServer  # noqa: F401

__all__ = [
    "AdminUser",
    "AppConfig",
    "Credential",
    "DemoPrompt",
    "GuardrailConfig",
    "GuardrailEvent",
    "LlmProviderConfig",
    "Message",
    "RagSource",
    "Session",
    "ToolCallTrace",
    "ToolCapability",
    "ToolServer",
]
