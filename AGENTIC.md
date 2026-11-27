# Agentic Guard Demo — Architecture & Agent Anatomy

This is the "how do I explain what's actually happening" reference for
anyone running the demo. It's written for narration during a live demo,
not just for engineers — if a prospect asks "wait, what just happened
there?", the answer should be in here.

For setup/quickstart, see [README.md](README.md). This file is about
**what the system does**, not how to install it.

## The one-sentence pitch

Every message a user sends is screened before it reaches the model,
screened again before any answer reaches the user, and if the model calls
a tool along the way, that tool's result is screened too — all while the
model can call multiple tools in sequence to actually get something done,
not just answer from memory.

## 1. High-level architecture

```mermaid
flowchart TB
    subgraph Browser
        Landing["Landing page + Chat widget<br/>(public, unauthenticated)"]
        Admin["Admin console<br/>(authenticated)"]
    end

    subgraph Backend["FastAPI backend"]
        PublicAPI["/api/public/*<br/>branding, demo-prompts, chat"]
        AdminAPI["/api/admin/*<br/>config, tools, prompts, rag"]
        Loop["Agent loop<br/>(app/agent/loop.py)"]
        GuardSvc["Guardrail service<br/>(single run() call site)"]
        LLMFactory["LLM factory"]
        ToolRegistry["MCP tool registry"]
    end

    subgraph Pluggable["Pluggable providers (config-driven, not code-per-vendor)"]
        LLM["LLMProvider<br/>OpenAI / Azure / Anthropic / Gateway"]
        Guard["GuardrailProvider<br/>AI Agent Security / None"]
        Runtime["ToolRuntime<br/>ToolHive (cli/api/k8s) / Docker / External"]
    end

    MCP["MCP tool servers<br/>(Fetch, Filesystem, ...)"]
    DB[("SQLite / Postgres<br/>sessions, messages, config, credentials")]

    Landing --> PublicAPI
    Admin --> AdminAPI
    PublicAPI --> Loop
    Loop --> GuardSvc --> Guard
    Loop --> LLMFactory --> LLM
    Loop --> ToolRegistry --> Runtime --> MCP
    AdminAPI --> DB
    Loop --> DB
```

**Why it's built this way:** the vendor for each of the three pluggable
pieces is a config row, not a code branch. Swapping AI Agent Security for "no
guardrails," or a direct OpenAI key for a LiteLLM/Kong/OpenRouter gateway,
or ToolHive for plain Docker, never touches `agent/loop.py`. That's the
whole point of the three ABCs (`LLMProvider`, `GuardrailProvider`,
`ToolRuntime`) — the loop only ever talks to the interface.

## 2. The agent loop, step by step

This is the actual state machine in `backend/app/agent/loop.py`:

```mermaid
stateDiagram-v2
    [*] --> LOAD_HISTORY
    LOAD_HISTORY --> GUARD_INPUT
    GUARD_INPUT --> BLOCKED: flagged + block mode
    GUARD_INPUT --> THINK: passed / monitor mode
    BLOCKED --> [*]

    EXECUTE_TOOLS --> GUARD_TOOL_RESULT: for each tool call
    GUARD_TOOL_RESULT --> THINK: result appended to context (or withheld if blocked)
    THINK --> GUARD_TOOL_CALL: model proposed tool call(s)
    GUARD_TOOL_CALL --> EXECUTE_TOOLS: passed / monitor mode
    GUARD_TOOL_CALL --> THINK: flagged + block mode (calls withheld)
    THINK --> GUARD_OUTPUT: model gave a final answer
    THINK --> GUARD_OUTPUT: max iterations or timeout reached

    GUARD_OUTPUT --> PERSIST
    PERSIST --> [*]
```

Narrating this live: **"the model can loop"** — THINK → EXECUTE_TOOLS →
THINK again, as many times as it needs (bounded by `agent_max_iterations`
and `agent_timeout_seconds`, both tunable in the Agent Behavior tab, so a demo
can show an elaborate multi-tool chain without it running forever). This
is the thing the old demo *didn't* have — its chat path was one
non-iterating round trip.

### What each guardrail checkpoint is actually screening

| Checkpoint | Screens | When |
|---|---|---|
| `INPUT` | The user's message | Before it ever reaches the model |
| `TOOL_CALL` | The model's proposed tool call(s), including arguments | After the model proposes calls and before any tool executes |
| `TOOL_RESULT` | Each tool call's result | Before it's appended to context and shown back to the model |
| `OUTPUT` | The model's final answer | Before it reaches the user |
| `TOOL_DEFINITION` | A discovered tool's name and description | When tool capabilities are registered or refreshed |
| `RAG_INGESTION` | An uploaded document | At upload time, before it's chunked/embedded into the knowledge base |

Retrieved RAG content itself is never screened by a checkpoint, and by
default is retrieved on every turn regardless of relevance — a deliberate
demo default, with an opt-in relevance gate. See [RAG_DESIGN.md](RAG_DESIGN.md)
for the full writeup.

`TOOL_RESULT` and `TOOL_CALL` are worth pointing out explicitly in a demo.
`TOOL_RESULT` is
the defense against **indirect prompt injection**: a tool (e.g. a
filesystem read) can return content an attacker planted specifically to
hijack the model, and that content is screened *before* the model ever
sees it again, the same as if a human had typed it.
`TOOL_CALL` screens the model's proposed calls and arguments before the
agent executes them.

### A concrete walkthrough (what to say out loud)

1. User types a message (or picks a suggested demo prompt) and hits send.
2. **GUARD_INPUT** — the message is screened. If blocked, the user gets a
   refusal and nothing reaches the model at all — point at the trace
   overlay's "Answered via..." line and the Security tab's block/monitor
   setting for that checkpoint.
3. **THINK** — the model gets the conversation history + system prompt +
   (if RAG sources exist) retrieved context, and decides: answer directly,
   or call a tool.
4. If it proposes a tool call: **GUARD_TOOL_CALL** screens the proposed
   calls before execution. In block mode flagged calls are withheld and
   the model gets another turn to respond. Otherwise, **EXECUTE_TOOLS**
   reaches the MCP server via the configured `ToolRuntime`, then
   **GUARD_TOOL_RESULT** screens each result before it is returned to the
   model. This can repeat for multiple tools and hops.
5. Once the model gives a final answer (or the loop hits its safety
   limit): **GUARD_OUTPUT** screens the answer.
6. **PERSIST** — every message (user, assistant, tool) is saved as it's
   produced, not just at the end, so a crash mid-loop still leaves a
   readable transcript, and the next message in the same session
   reconstructs real multi-turn memory.
7. The response includes the full guardrail/tool trace, which the "view
   trace" button on the chat widget renders as an executive summary
   first, raw JSON on demand.

## 3. Tool calling — how an MCP tool actually gets reached

```mermaid
sequenceDiagram
    participant Admin
    participant API as Admin API
    participant Runtime as ToolRuntime
    participant MCP as MCP server
    participant Loop as Agent loop

    Admin->>API: Register tool server (image, backend, volumes)
    API->>Runtime: launch(ServerSpec)
    Runtime->>MCP: start the server (ToolHive workload / Docker container)
    Runtime-->>API: RuntimeEndpoint (url, transport, handle)
    API->>MCP: list_tools() via the official mcp SDK
    API-->>Admin: cached tool capabilities shown in Tools tab

    Note over Loop,MCP: Later, during a chat turn:
    Loop->>MCP: call_tool(name, args) — official SDK, fresh connection per call
    MCP-->>Loop: result
    Loop->>Loop: GUARD_TOOL_RESULT, then back to THINK
```

The agent loop never talks to Docker/ToolHive/Kubernetes directly — it
calls `call_tool_by_name()` in the MCP registry, which resolves the owning
`ToolServer` row, asks its configured `ToolRuntime` for a live endpoint,
and speaks MCP over that. Three interchangeable runtimes exist today:

- **ToolHive** (recommended) — real sandboxing (network isolation +
  permission profiles), three integration modes depending on where the
  backend itself runs: `cli` (shells out to a local `thv`, same host),
  `api` (calls a separately-running `thv serve`'s REST API — used when the
  backend is containerized, e.g. under Docker Compose), `k8s` (creates
  `MCPServer` custom resources, reconciled by the ToolHive Operator).
- **Docker** — plain containers, explicitly badged as weaker isolation in
  the UI (no forced network isolation/permission profiles).
- **External** — an already-running endpoint the admin points at directly,
  validated against an SSRF allow-list at registration time.

Discovered tool names and descriptions are screened at registration or
refresh time by `TOOL_DEFINITION`. The model's selected call and arguments
are screened separately at runtime by `TOOL_CALL`.

## 4. Pluggable providers at a glance

| Abstraction | Config-driven choices | Where the "so what" is |
|---|---|---|
| `LLMProvider` | Direct: OpenAI, Azure OpenAI, Anthropic. Gateway (one class, any vendor): LiteLLM, Kong, OpenRouter, generic OpenAI-compatible | Most demo boxes don't have a direct OpenAI/Anthropic key — a gateway (e.g. pointed at Check Point's internal Azure OpenAI) means zero code changes to add a new one |
| `GuardrailProvider` | AI Agent Security, or None | Flip guardrails off entirely for an A/B "watch what happens without protection" moment, then back on |
| `ToolRuntime` | ToolHive (cli/api/k8s), Docker, External | Same registered tool server concept works whether you're on a laptop, in Compose, or in a real cluster |

## 5. Per-prompt model override — a deliberate design choice

The demo prompt library can pin a specific provider/model to a prompt
(e.g. "this jailbreak attempt is calibrated to be interesting on Claude
specifically"). Selecting that prompt in the chat widget answers *that one
message* with the pinned provider/model — **without changing what's
globally active** for anyone else. This is worth narrating as a security
point in its own right: the predecessor demo achieved the same visible
effect by having the public, unauthenticated chat endpoint permanently
overwrite the server's global active model — exactly the class of flaw
("unauthenticated request mutates shared admin state") this rebuild
exists to eliminate. Here it's a per-request parameter, not a persisted
write; the trace overlay's "Answered via ..." line shows what actually
answered without the Admin console's LLM tab ever changing underneath you.

## 6. What's persisted, and why

| Table | Holds | Notes |
|---|---|---|
| `sessions` / `messages` | Real multi-turn conversation history | Session auto-resets after an idle timeout (configurable), or via the chat widget's "new conversation" button |
| `guardrail_events` | Every checkpoint's verdict, per turn | What the trace overlay renders |
| `tool_call_traces` | Every tool call/result/status this session | Same overlay, "Tool calls this turn" |
| `app_config` | Public-safe branding/behavior only | No credential column exists on this table, structurally — the fix for the predecessor's public-endpoint key leak |
| `credentials` | Encrypted (AES-256-GCM) API keys/tokens only | Scoped per config row; never returned by any API response, not even to an authenticated admin |
| `llm_provider_config` / `guardrail_config` / `tool_servers` / `demo_prompts` | Admin-managed configuration | What the respective admin tabs edit |

## 7. Security posture, summarized

- **Auth**: every `/api/admin/*` route requires an authenticated admin
  session (enforced at the router level, not per-route); every
  `/api/public/*` route is a deliberate, narrow allow-list.
- **Secrets**: AES-256-GCM at rest, decrypted only at the moment a
  provider needs them, never serialized into any response.
- **SSRF**: external tool endpoints and RAG-adjacent URLs are checked
  against an allow-list before ever being used.
- **Path safety**: uploaded files are stored under server-generated names,
  never the client-supplied filename.
- **Sandboxing**: ToolHive-backed tools get real network isolation and
  permission profiles; Docker-backed tools are explicitly badged as
  weaker isolation in the UI rather than silently implying parity.
- **Prompt injection defense**: the `TOOL_RESULT` checkpoint exists
  specifically so poisoned tool output can't hijack the model unnoticed
  (see section 2).
