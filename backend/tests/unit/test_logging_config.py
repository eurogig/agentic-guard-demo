"""Confirms the forensic-logging wiring itself, not exact message text
(which would make this brittle) -- that configure_logging() attaches
handlers without raising, is idempotent, and that a guardrail check and a
tool execution each actually emit a record through the shared logger."""

from __future__ import annotations

import logging

from app.logging_config import configure_logging, get_logger


def test_configure_logging_attaches_console_and_file_handlers(tmp_path):
    logger = get_logger()
    logger.handlers.clear()  # isolate from any earlier test/import in this process

    configure_logging(str(tmp_path))

    assert len(logger.handlers) == 2
    assert (tmp_path / "app.log").parent.exists()


def test_configure_logging_is_idempotent(tmp_path):
    logger = get_logger()
    logger.handlers.clear()

    configure_logging(str(tmp_path))
    configure_logging(str(tmp_path))  # must not attach a second set of handlers

    assert len(logger.handlers) == 2


class _ListHandler(logging.Handler):
    """A self-contained capture handler, added/removed directly on the
    agentic_guard logger for the duration of one test -- deliberately not
    using pytest's caplog fixture here, since it captures via propagation
    to the root logger and this logger sets `propagate = False` (by
    design, see configure_logging)."""

    def __init__(self):
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def _capture_agentic_guard_logs():
    """Attaches a capture handler and guarantees the logger is actually
    enabled for the duration -- Alembic's Config/command.upgrade() calls
    Python's logging.config.fileConfig() against alembic.ini's own
    [loggers] section (confirmed: alembic.ini has [logger_alembic] etc.),
    which by default DISABLES every pre-existing logger it doesn't know
    about, including ours. Any test that triggers run_migrations() earlier
    in this same pytest process trips this. Never happens in real
    deployment -- migrations always run via a separate `python -m app.cli
    migrate` process, never in-process alongside the FastAPI app's own
    configure_logging() call -- so this is purely a shared-test-process
    artifact to guard against here, not a real bug to fix in app code."""
    logger = get_logger()
    logger.disabled = False
    capture = _ListHandler()
    logger.addHandler(capture)
    return logger, capture


async def test_guardrail_run_emits_a_log_record(app_and_client):
    from app.guardrails.base import CheckPoint
    from app.guardrails.service import run as guardrail_run

    logger, capture = _capture_agentic_guard_logs()
    try:
        _, _, session_local = app_and_client
        db = session_local()
        # session_id=None (not a fake string) -- GuardrailEvent.session_id has
        # a real FK to sessions.id; None is the nullable, valid "no session" case.
        await guardrail_run(CheckPoint.INPUT, "hello", {"session_id": None}, db)
        db.close()
    finally:
        logger.removeHandler(capture)

    assert any("guardrail" in r.getMessage() for r in capture.records)


async def test_tool_execution_emits_a_log_record():
    from app.agent.loop import _execute_one_tool
    from app.llm.base import ToolCall

    logger, capture = _capture_agentic_guard_logs()
    try:
        call = ToolCall(id="c1", name="lookup", arguments={})
        await _execute_one_tool(db=None, session_id="s1", call=call, tool_executor=None, base_ctx={}, history_before_result=[])
    finally:
        logger.removeHandler(capture)

    assert any("tool_call" in r.getMessage() for r in capture.records)
