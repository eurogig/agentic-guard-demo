from __future__ import annotations

from typing import Any

from app.guardrails.base import CheckPoint, GuardrailProvider, GuardrailResult, Mode


class NoopProvider(GuardrailProvider):
    """First-class "no guardrail" option — lets an admin explicitly turn
    guardrails off (e.g. to demo the contrast with them on) without any
    caller needing a null-check. Always passes."""

    @property
    def name(self) -> str:
        return "none"

    async def check(self, checkpoint: CheckPoint, content: str, context: dict[str, Any]) -> GuardrailResult:
        return GuardrailResult(
            flagged=False,
            breakdown=[],
            raw={},
            checkpoint=checkpoint,
            mode=Mode.MONITOR,
            provider=self.name,
            action="passed",
        )
