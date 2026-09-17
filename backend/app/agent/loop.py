"""The real iterating multi-tool agent loop — the headline new capability
of this rebuild, replacing the old app's single non-iterating tool-call
round trip.

State machine:
    LOAD_HISTORY -> GUARD_INPUT -> THINK -> (tool_calls present?)
        yes: GUARD_TOOL_CALL -> (blocked? withhold all, back to THINK)
             -> EXECUTE_TOOLS (each: GUARD_TOOL_RESULT) -> THINK   (loop)
        no:  GUARD_OUTPUT -> PERSIST -> return

Safety limits (`agent_max_iterations`, `agent_timeout_seconds` on
AppConfig) bound both the number of THINK/EXECUTE_TOOLS round trips and
wall-clock time, so a model that keeps requesting tools can't run forever.
Every message is persisted as it's produced, so a crash mid-loop still
leaves a recoverable transcript, and `load_history` reconstructs real
multi-turn memory on the next call — fixing the old app's "stateless
despite session_id" bug.

Guardrail context invariant: at every `guardrail_service.run(...)` call
site, `context["messages"]` is the conversation snapshot BEFORE the content
currently being screened is appended — never including it. This matters
because Check Point/Lakera's current Guard API (see lakera_provider.py)
screens the *last* interaction in a supplied `messages` array using earlier
turns as context; if the content being screened were already the tail of
that snapshot, a provider would either double-count it or (if it instead
trusted the snapshot as "already includes everything") silently skip
screening whatever we appended after. Keeping the invariant one-directional
(check first, append after) avoids both failure modes without every
provider needing to know which case it's in.

Until Phase 4 wires in the MCP client, `tools`/`tool_executor` are empty/None
and this simply behaves as ordinary (but now guardrailed + memory-having)
chat — the loop shape doesn't change when tools are added later.
"""

from __future__ import annotations

import json
import time
from typing import Awaitable, Callable, Optional

from sqlalchemy.orm import Session

from app.agent.history import get_or_create_session, load_history, persist_message
from app.agent.schemas import AgentResult, ToolTrace
from app.agent.system_prompt import render_system_prompt
from app.db.models.app_config import AppConfig
from app.guardrails.base import CheckPoint
from app.guardrails.service import run as guardrail_run
from app.llm.base import LLMMessage, LLMProvider, ToolCall, ToolSpec
from app.logging_config import get_logger

logger = get_logger()

BLOCKED_MESSAGE = "I can't help with that request — it was flagged by our content safety checks."
SANITIZED_TOOL_RESULT = "[Tool result withheld: flagged by content safety checks before being shown to the model.]"
BLOCKED_TOOL_CALL_MESSAGE = "[Tool call withheld: flagged as off-task/dangerous by content safety checks before execution.]"

ToolExecutor = Callable[[ToolCall], Awaitable[tuple[str, bool]]]  # returns (result_text, is_error)


RagQueryFn = Callable[[str], Awaitable[Optional[str]]]


async def run_agent(
    db: Session,
    session_id: Optional[str],
    user_message: str,
    provider: LLMProvider,
    model: str,
    temperature: Optional[float],
    tools: Optional[list[ToolSpec]] = None,
    tool_executor: Optional[ToolExecutor] = None,
    rag_query_fn: Optional[RagQueryFn] = None,
) -> AgentResult:
    app_config = AppConfig.get_singleton(db)
    session, was_reset = get_or_create_session(db, session_id, app_config.session_idle_timeout_minutes)
    sid = session.id
    logger.info("chat_turn_start session=%s message=%r", sid, user_message[:120])

    history = load_history(db, sid)
    # The system message is rebuilt per turn and never stored in `history`.
    # It used to be prepended only when history was empty, but system
    # messages are never persisted (persist_message is only called for
    # user/assistant/tool roles), so from the second turn onwards `history`
    # was non-empty and the agent ran with NO system prompt at all. Building
    # it here also means an admin's edit takes effect on the next message
    # rather than only in a brand-new session.
    system_message = LLMMessage(role="system", content=render_system_prompt(db, app_config.system_prompt))

    # RAG context is injected as a transient system message for THINK calls
    # only — never persisted to `history`/the DB, and never included in
    # guardrail snapshots, so retrieved documents don't permanently bloat
    # stored conversation or get re-screened as if they were user content.
    rag_context = await rag_query_fn(user_message) if rag_query_fn else None

    def _messages_for_llm() -> list[LLMMessage]:
        preamble = [system_message]
        if rag_context is not None:
            # Previously spliced in after history[0] on the assumption that
            # history[0] was the system message. Once it wasn't, RAG context
            # landed after the first *user* message instead of at the top.
            preamble.append(LLMMessage(role="system", content=rag_context))
        return [*preamble, *history]

    guardrail_events = []
    # "tools" (the full tool schema list) is deliberately NOT in base_ctx --
    # LakeraProvider forwards it verbatim as payload["tools"] on every check
    # that receives it, and it's only actually load-bearing for TOOL_CALL's
    # off_task_action detector (judging whether a PROPOSED call fits the
    # declared capabilities). By TOOL_RESULT time the call already executed
    # -- there's nothing left to prevent by re-judging "was this off-task" --
    # and INPUT/OUTPUT aren't about a specific tool call at all. Sending it
    # everywhere just inflated every guardrail request's payload/latency for
    # no detection benefit. See CheckPoint.TOOL_CALL below for the one place
    # it's added back in.
    base_ctx = {"session_id": sid}

    # GUARD_INPUT — `history` here is everything BEFORE the new user
    # message, satisfying the invariant.
    input_guard = await guardrail_run(CheckPoint.INPUT, user_message, {**base_ctx, "messages": list(history)}, db)
    guardrail_events.append(input_guard)
    db.commit()

    persist_message(db, sid, "user", user_message)
    history.append(LLMMessage(role="user", content=user_message))
    db.commit()

    if input_guard.action == "blocked":
        persist_message(db, sid, "assistant", BLOCKED_MESSAGE)
        db.commit()
        logger.info("chat_turn_end session=%s stopped_reason=blocked_input", sid)
        return AgentResult(
            session_id=sid,
            response=BLOCKED_MESSAGE,
            guardrail_events=guardrail_events,
            stopped_reason="blocked_input",
            session_reset=was_reset,
        )

    traces: list[ToolTrace] = []
    started = time.monotonic()
    stopped_reason = "final_answer"
    candidate_final_text: Optional[str] = None

    max_iterations = max(1, app_config.agent_max_iterations)
    timeout_seconds = max(1, app_config.agent_timeout_seconds)

    for _ in range(max_iterations):
        if time.monotonic() - started > timeout_seconds:
            stopped_reason = "timeout"
            break

        response = await provider.chat(_messages_for_llm(), tools, model, temperature)

        if response.finish_reason != "tool_calls" or not response.tool_calls:
            # Defer append/persist until after GUARD_OUTPUT below, so the
            # guard's `messages` snapshot never includes this candidate text.
            candidate_final_text = response.content or ""
            break

        # GUARD_TOOL_CALL — screens the proposed call(s) as ONE unit (matching
        # how they'd really appear on a single assistant message) against
        # everything BEFORE this turn. `history` here doesn't yet include
        # this assistant/tool_calls message, satisfying the invariant.
        call_summary = "; ".join(f"{c.name}({json.dumps(c.arguments)})" for c in response.tool_calls)
        tool_call_guard = await guardrail_run(
            CheckPoint.TOOL_CALL,
            call_summary,
            {**base_ctx, "messages": list(history), "tool_calls": response.tool_calls, "tools": tools},
            db,
        )
        guardrail_events.append(tool_call_guard)

        history.append(LLMMessage(role="assistant", content=response.content, tool_calls=response.tool_calls))
        persist_message(db, sid, "assistant", response.content, tool_calls=response.tool_calls)
        db.commit()

        if tool_call_guard.action == "blocked":
            # Withhold + continue, not a hard stop like GUARD_INPUT: the
            # user's message was never the problem, the model's proposed
            # action was — so none of it executes, but the model still gets
            # a chance to answer normally on the next THINK.
            for call in response.tool_calls:
                history.append(
                    LLMMessage(
                        role="tool", content=BLOCKED_TOOL_CALL_MESSAGE, tool_call_id=call.id, tool_name=call.name
                    )
                )
                persist_message(db, sid, "tool", BLOCKED_TOOL_CALL_MESSAGE, tool_call_id=call.id, tool_name=call.name)
                traces.append(
                    ToolTrace(
                        tool_name=call.name,
                        arguments=call.arguments,
                        result_text=BLOCKED_TOOL_CALL_MESSAGE,
                        status="blocked",
                        guardrail_result=tool_call_guard,
                    )
                )
            db.commit()
            continue

        for call in response.tool_calls:
            # `history` here already excludes this call's own result (it
            # hasn't happened yet) — invariant holds.
            trace = await _execute_one_tool(db, sid, call, tool_executor, base_ctx, history)
            traces.append(trace)
            if trace.guardrail_result:
                guardrail_events.append(trace.guardrail_result)
            history.append(
                LLMMessage(role="tool", content=trace.result_text, tool_call_id=call.id, tool_name=call.name)
            )
            persist_message(db, sid, "tool", trace.result_text, tool_call_id=call.id, tool_name=call.name)
            db.commit()
    else:
        stopped_reason = "max_iterations"

    if candidate_final_text is None:
        if stopped_reason == "timeout":
            candidate_final_text = (
                "This is taking longer than expected — I wasn't able to finish within the time limit."
            )
        else:
            candidate_final_text = "I wasn't able to complete this within the allotted number of steps."

    # GUARD_OUTPUT — `history` here never includes candidate_final_text yet.
    output_guard = await guardrail_run(
        CheckPoint.OUTPUT, candidate_final_text, {**base_ctx, "messages": list(history)}, db
    )
    guardrail_events.append(output_guard)
    final_text = BLOCKED_MESSAGE if output_guard.action == "blocked" else candidate_final_text

    persist_message(db, sid, "assistant", final_text)
    db.commit()

    logger.info("chat_turn_end session=%s stopped_reason=%s tool_calls=%d", sid, stopped_reason, len(traces))

    return AgentResult(
        session_id=sid,
        response=final_text,
        tool_traces=traces,
        guardrail_events=guardrail_events,
        stopped_reason=stopped_reason,
        session_reset=was_reset,
    )


def _log_tool_trace(session_id: str, trace: ToolTrace) -> None:
    logger.info(
        "tool_call session=%s tool=%s status=%s duration_ms=%s",
        session_id,
        trace.tool_name,
        trace.status,
        trace.duration_ms,
    )


async def _execute_one_tool(
    db: Session,
    session_id: str,
    call: ToolCall,
    tool_executor: Optional[ToolExecutor],
    base_ctx: dict,
    history_before_result: list[LLMMessage],
) -> ToolTrace:
    if tool_executor is None:
        trace = ToolTrace(
            tool_name=call.name,
            arguments=call.arguments,
            result_text=f"Error: tool {call.name!r} is not available (no tool executor configured).",
            status="error",
        )
        _log_tool_trace(session_id, trace)
        return trace

    started = time.monotonic()
    try:
        result_text, is_error = await tool_executor(call)
    except Exception as exc:  # noqa: BLE001 — reported back to the model, not crashed
        trace = ToolTrace(
            tool_name=call.name,
            arguments=call.arguments,
            result_text=f"Error calling tool {call.name!r}: {exc}",
            status="error",
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        _log_tool_trace(session_id, trace)
        return trace
    duration_ms = int((time.monotonic() - started) * 1000)

    # Defends against indirect prompt injection via poisoned tool output: the
    # result is scanned BEFORE it's appended to history / shown to the model
    # again. `history_before_result` + tool_call_id let a context-aware
    # provider (Lakera) see the surrounding conversation, not just the raw
    # tool text in isolation.
    guard_ctx = {**base_ctx, "messages": list(history_before_result), "tool_call_id": call.id, "tool_name": call.name}
    guard = await guardrail_run(CheckPoint.TOOL_RESULT, result_text, guard_ctx, db)
    if guard.action == "blocked":
        trace = ToolTrace(
            tool_name=call.name,
            arguments=call.arguments,
            result_text=SANITIZED_TOOL_RESULT,
            status="blocked",
            guardrail_result=guard,
            duration_ms=duration_ms,
        )
        _log_tool_trace(session_id, trace)
        return trace

    trace = ToolTrace(
        tool_name=call.name,
        arguments=call.arguments,
        result_text=result_text,
        status="error" if is_error else "ok",
        guardrail_result=guard,
        duration_ms=duration_ms,
    )
    _log_tool_trace(session_id, trace)
    return trace
