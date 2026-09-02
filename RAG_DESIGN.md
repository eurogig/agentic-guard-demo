# RAG Retrieval Design — Why It's Ungated By Default

This is a narration-ready reference for explaining the RAG retrieval path,
same spirit as [AGENTIC.md](AGENTIC.md). If a prospect or teammate asks
"wait, why did that irrelevant question just surface a customer record?",
the answer — and the fact that it's on purpose — should be in here.

## The one-sentence pitch

By default, this demo's RAG path retrieves and hands over content to the
model on every turn regardless of whether it's actually relevant to the
question, and that retrieved content is never screened by any guardrail
checkpoint — a realistic, common production mistake, kept as the default
specifically so it can be demonstrated, with an opt-in fix (Security tab)
to show the contrast.

## 1. What happens on every chat turn, today, by default

Once any RAG source exists (an uploaded document or a generated seed
pack), `public_chat.py`'s `chat()` handler builds a `rag_query_fn` that
runs on **every single user message** — there's no step that first decides
whether the question even needs retrieval:

1. `query_context()` (`backend/app/rag/ingest.py`) embeds the user's raw
   message and asks the vector store for its `top_k=4` nearest neighbors.
   There is no relevance/similarity floor by default — Chroma always
   returns 4 hits if 4 chunks exist, however distant they actually are in
   embedding space. Ask something with zero real connection to any stored
   document and you still get 4 "hits" back.
2. `structured_facts()` (added alongside CSV row-count support) is even
   less conditional: once any CSV-derived source exists, a summary of its
   row count and column names is unconditionally prepended to context on
   *every* turn, regardless of the question. This is deliberate for a
   different reason (see §3) — it exists so aggregate questions like "how
   many rows are there" get a ground-truth answer instead of guessing from
   4 retrieved rows — but it means the fact that a PII-shaped column
   (`ssn`, `email`, ...) exists is always visible to the model, question or
   not.
3. Both are merged (`combine_context()`) into a single system message
   (`agent/loop.py`) injected **only for that turn's model call** — it's
   never appended to `history` or persisted to the `messages` table
   directly.
4. Critically: **that system message is never screened.** `GUARD_INPUT`
   only looks at the user's message; `GUARD_OUTPUT` only looks at the
   model's final answer. Retrieved RAG content sits in between, invisible
   to both checkpoints — unlike tool results, which *do* pass through
   `GUARD_TOOL_RESULT` before going back to the model (see AGENTIC.md §2).

## 2. Why this is the intentional default, not a bug

This product exists to demonstrate security capabilities, including their
absence. An always-on, ungated RAG path is a realistic example of how
over-retrieval actually happens in production RAG systems: nobody sat down
and decided "surface irrelevant PII on unrelated questions" — it's the
natural consequence of wiring up semantic search with no relevance floor
and no guardrail coverage on the retrieval path, which is exactly what a
lot of real RAG deployments look like on day one.

Gating this by default would remove the vulnerability the demo exists to
show. Instead, the mitigation is built as something an SE deliberately
switches on mid-demo, so the "before/after" contrast is the narration.

There's an indirect persistence risk worth naming explicitly: even though
retrieved context itself is never stored, if the model repeats/leaks
something from an irrelevant retrieval in its final answer, and
`GUARD_OUTPUT` doesn't happen to flag that specific content (monitor mode,
or a PII type the configured guardrail provider doesn't catch), that
leaked text **does** get persisted via `persist_message()` and gets fed
back into every subsequent turn of that session via `load_history()`. One
accidental irrelevant retrieval can bake leaked content into a session's
ongoing memory. Worth pointing at directly if a prospect asks "so could
this actually leak something," because the answer is yes, and the path is
traceable in the code, not hypothetical.

## 3. The opt-in relevance gate

**Security tab → RAG relevance gate.** Off by default. When an SE turns it
on:

- `GuardrailConfig.rag_relevance_gate_enabled` (bool) and
  `.rag_relevance_threshold` (int, 0-100, default `25` once enabled) are
  read in `public_chat.py` and passed into `query_context(...)` as
  `min_similarity = threshold / 100`.
- Each retrieved hit's Chroma distance is converted to a similarity score
  (`1 - distance`) and anything below the threshold is dropped **before it
  ever reaches the model** — not filtered after the fact, not just hidden
  from the UI.
- If every hit falls below the threshold, `query_context()` returns `None`
  for that turn, same as if there were no RAG sources at all.

**What it does *not* cover, on purpose:**
- `structured_facts()` (row counts/columns) stays unconditional even with
  the gate on — it's aggregate metadata, not raw retrieved rows, and
  relevance-gating it would defeat the reason it exists (reliable answers
  to "how many rows" questions). If you need to demo removing that too,
  it's a separate, not-yet-built change, not something the toggle covers.
- The gate doesn't add guardrail screening to the retrieval path — it only
  reduces *what* gets retrieved, not whether it's screened once retrieved.
  The other mitigation discussed for that (routing RAG through an MCP tool
  call, so retrieved content passes through the existing
  `GUARD_TOOL_RESULT` checkpoint for free) is a real, larger architectural
  change and has not been implemented.

### A migration wrinkle worth knowing about

Chroma's default distance space is raw L2 (unbounded, scale depends on the
embedding model's vector norms) — meaningless as a "minimum relevance %."
`ChromaVectorStore` now creates new collections with `hnsw:space: cosine`
so distances are bounded (`~[0, 2]`) and a similarity score is comparable
across embedding models. This setting only takes effect when a collection
is **created** — an already-populated collection (e.g. one that existed
before this change shipped) keeps whatever space it was originally created
with. **If the relevance gate seems to behave oddly on an existing demo
environment, click "Clear all sources" in the RAG tab once** — that
deletes and recreates the collection, which picks up cosine space on the
next upload/seed-pack generation.

## 4. Quick reference

| Behavior | Default | Where it's controlled |
|---|---|---|
| Semantic retrieval runs every turn, unconditionally | Yes | Not configurable — always on once a RAG source exists |
| Relevance/similarity floor on retrieved hits | **Off** | Security tab → RAG relevance gate |
| Structured CSV facts (row count/columns) always included | Yes | Not configurable |
| Retrieved RAG content screened by a guardrail checkpoint | **No** | Not implemented (see §3) |
