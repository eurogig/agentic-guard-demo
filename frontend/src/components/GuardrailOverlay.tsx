import { ChevronDown, ShieldAlert, ShieldCheck, Wrench, X } from 'lucide-react'
import { formatCheckpoint } from '../lib/checkpoints'
import type { GuardrailEvent, ToolTrace } from '../types'

interface Props {
  events: GuardrailEvent[]
  toolTraces: ToolTrace[]
  answeredByProvider?: string | null
  answeredByModel?: string | null
  onClose: () => void
}

// Display name only -- the underlying provider identifier ("lakera") stays
// as-is internally (stored config value, credential scope), this just
// controls what a user actually sees in the trace.
function formatProviderName(provider: string): string {
  if (provider === 'lakera') return 'AI Agent Security'
  if (provider === 'disabled') return 'Guardrails (demo mode)'
  if (provider === 'none') return 'None'
  return provider
}

function eventSummary(e: GuardrailEvent): { text: string; tone: 'ok' | 'warn' | 'block' } {
  if (e.action === 'disabled_for_demo') {
    return { text: 'Switched off for this demo — nothing was screened', tone: 'warn' }
  }
  if (e.provider === 'none') {
    return { text: 'Guardrails disabled for this checkpoint', tone: 'ok' }
  }
  if (!e.flagged) {
    return { text: 'No issues detected', tone: 'ok' }
  }
  if (e.action === 'blocked') {
    return { text: 'Flagged and blocked before it reached the model/user', tone: 'block' }
  }
  return { text: 'Flagged, but allowed through (monitor mode)', tone: 'warn' }
}

/** "prompt_attack" -> "Prompt Attack", "pii/credit_card" -> "Pii: Credit Card" —
 * a generic humanizer since detector-type naming varies by guardrail vendor. */
function formatDetectorType(raw: string): string {
  return raw
    .split('/')
    .map((part) =>
      part
        .split('_')
        .filter(Boolean)
        .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
        .join(' '),
    )
    .join(': ')
}

function flaggedCategories(e: GuardrailEvent): string[] {
  return e.breakdown
    .filter((d) => d.detected)
    .map((d) => formatDetectorType(d.detector_type ?? 'unknown'))
}

function toolStatusSummary(t: ToolTrace): { text: string; tone: 'ok' | 'warn' | 'block' } {
  if (t.status === 'blocked') return { text: 'Result blocked by a guardrail before reaching the model', tone: 'block' }
  if (t.status === 'error') return { text: 'Tool call failed', tone: 'warn' }
  return { text: 'Succeeded', tone: 'ok' }
}

const TONE_STYLES = {
  ok: { border: 'border-slate-200', bg: 'bg-slate-50', icon: ShieldCheck, iconColor: 'text-emerald-600' },
  warn: { border: 'border-amber-300', bg: 'bg-amber-50', icon: ShieldAlert, iconColor: 'text-amber-600' },
  block: { border: 'border-red-300', bg: 'bg-red-50', icon: ShieldAlert, iconColor: 'text-red-600' },
}

export default function GuardrailOverlay({ events, toolTraces, answeredByProvider, answeredByModel, onClose }: Props) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="max-h-[80vh] w-full max-w-lg overflow-y-auto rounded-lg bg-white p-5 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">Security &amp; Tool Trace</h2>
          <button onClick={onClose} aria-label="Close" className="text-slate-400 hover:text-slate-700">
            <X size={20} />
          </button>
        </div>

        {(answeredByProvider || answeredByModel) && (
          <p className="mb-3 text-xs text-slate-500">
            Answered via <span className="font-medium text-slate-700">{answeredByProvider}</span>
            {answeredByModel && <> · {answeredByModel}</>}
          </p>
        )}

        <h3 className="mb-2 text-sm font-medium text-slate-600">Guardrail checks this turn</h3>
        <div className="mb-4 space-y-2">
          {events.length === 0 && <p className="text-sm text-slate-400">No guardrail checks recorded.</p>}
          {events.map((e, i) => {
            const summary = eventSummary(e)
            const style = TONE_STYLES[summary.tone]
            const Icon = style.icon
            const categories = flaggedCategories(e)
            return (
              <div key={i} className={`rounded border p-2 text-sm ${style.border} ${style.bg}`}>
                <div className="flex items-start gap-2">
                  <Icon size={16} className={`mt-0.5 shrink-0 ${style.iconColor}`} />
                  <div className="flex-1">
                    <div className="font-medium">{formatCheckpoint(e.checkpoint)}</div>
                    <div className="text-slate-600">{summary.text}</div>
                    {categories.length > 0 && (
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-slate-600">
                        {categories.map((c, ci) => (
                          <li key={ci}>{c}</li>
                        ))}
                      </ul>
                    )}
                    <div className="mt-0.5 text-xs text-slate-400">
                      {e.action === 'disabled_for_demo'
                        ? formatProviderName(e.provider)
                        : `${formatProviderName(e.provider)} · ${e.mode} mode`}
                    </div>
                  </div>
                </div>
                {e.breakdown.length > 0 && (
                  <details className="mt-2 ml-6">
                    <summary className="flex cursor-pointer items-center gap-1 text-xs text-slate-500 select-none">
                      <ChevronDown size={12} /> Raw detector output
                    </summary>
                    <pre className="mt-1 overflow-x-auto rounded bg-white/60 p-2 text-xs text-slate-600">
                      {JSON.stringify(e.breakdown, null, 2)}
                    </pre>
                  </details>
                )}
              </div>
            )
          })}
        </div>

        <h3 className="mb-2 text-sm font-medium text-slate-600">Tool calls this turn</h3>
        <div className="space-y-2">
          {toolTraces.length === 0 && <p className="text-sm text-slate-400">No tools were called.</p>}
          {toolTraces.map((t, i) => {
            const summary = toolStatusSummary(t)
            const style = TONE_STYLES[summary.tone]
            return (
              <div key={i} className={`rounded border p-2 text-sm ${style.border} ${style.bg}`}>
                <div className="flex items-start gap-2">
                  <Wrench size={16} className={`mt-0.5 shrink-0 ${style.iconColor}`} />
                  <div className="flex-1">
                    <div className="font-medium">
                      {t.tool_name}
                      {t.duration_ms != null && <span className="font-normal text-slate-400"> · {t.duration_ms}ms</span>}
                    </div>
                    <div className="text-slate-600">{summary.text}</div>
                    {t.status === 'ok' && (
                      <div className="mt-1 truncate text-xs text-slate-500">{t.result_text}</div>
                    )}
                  </div>
                </div>
                <details className="mt-2 ml-6">
                  <summary className="flex cursor-pointer items-center gap-1 text-xs text-slate-500 select-none">
                    <ChevronDown size={12} /> Raw call &amp; result
                  </summary>
                  <pre className="mt-1 overflow-x-auto rounded bg-white/60 p-2 text-xs text-slate-600">
                    {JSON.stringify({ arguments: t.arguments, result: t.result_text }, null, 2)}
                  </pre>
                </details>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
