/**
 * Single source of truth for guardrail checkpoint naming, shared between
 * the Security admin tab (which configures block/monitor per checkpoint)
 * and the chat trace overlay (which reports what happened per checkpoint).
 * Previously the overlay used its own invented phrasing ("Your message",
 * "Assistant response") that didn't match the checkpoint terms used
 * anywhere else in the app — this keeps both screens using the same
 * vocabulary as the backend's CheckPoint enum (input/output/tool_result/
 * rag_ingestion).
 */
export const CHECKPOINTS = ['input', 'output', 'tool_result', 'rag_ingestion'] as const

export function formatCheckpoint(checkpoint: string): string {
  return checkpoint
    .split('_')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}
