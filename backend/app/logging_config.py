"""Structured console + file logging for live forensics during a demo.

Deliberately mirrors what's already persisted to `messages`/
`guardrail_events` (see app/guardrails/service.py, app/agent/loop.py,
app/mcp_client/registry.py) rather than being a separate concern -- the
goal is that `tail -f data/app.log` narrates the same trail the admin
UI's trace overlay shows, for an SE who wants to watch/debug from the
terminal during a live session instead of alt-tabbing to the browser.
"""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

_LOGGER_NAME = "agentic_guard"


def get_logger() -> logging.Logger:
    return logging.getLogger(_LOGGER_NAME)


def configure_logging(data_dir: str, level: int = logging.INFO) -> None:
    """Idempotent -- safe to call more than once in the same process (e.g.
    if create_app() is ever invoked twice, such as under certain test
    setups) without attaching duplicate handlers and doubling every line."""
    logger = get_logger()
    if logger.handlers:
        return
    logger.setLevel(level)
    logger.propagate = False

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    log_path = Path(data_dir) / "app.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.RotatingFileHandler(log_path, maxBytes=5 * 1024 * 1024, backupCount=3)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
