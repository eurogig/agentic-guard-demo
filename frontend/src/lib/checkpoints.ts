/**
 * Single source of truth for guardrail checkpoint naming, shared between
 * the Security admin tab (which configures block/monitor per checkpoint)
 * and the chat trace overlay (which reports what happened per checkpoint).
 * Previously the overlay used its own invented phrasing ("Your message",
 * "Assistant response") that didn't match the checkpoint terms used
 * anywhere else in the app — this keeps both screens using the same
 * vocabulary as the backend's CheckPoint enum (input/tool_call/tool_result/
 * output/rag_ingestion/tool_definition).
 */
export const CHECKPOINTS = ['input', 'tool_call', 'tool_result', 'output', 'rag_ingestion', 'tool_definition'] as const

export function formatCheckpoint(checkpoint: string): string {
  return checkpoint
    .split('_')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}
