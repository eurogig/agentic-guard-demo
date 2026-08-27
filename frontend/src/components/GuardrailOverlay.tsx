import { ShieldAlert, ShieldCheck, X } from 'lucide-react'
import type { GuardrailEvent, ToolTrace } from '../types'

interface Props {
  events: GuardrailEvent[]
  toolTraces: ToolTrace[]
  onClose: () => void
}

export default function GuardrailOverlay({ events, toolTraces, onClose }: Props) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="max-h-[80vh] w-full max-w-lg overflow-y-auto rounded-lg bg-white p-5 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">Security &amp; Tool Trace</h2>
          <button onClick={onClose} aria-label="Close" className="text-slate-400 hover:text-slate-700">
            <X size={20} />
          </button>
        </div>

        <h3 className="mb-2 text-sm font-medium text-slate-600">Guardrail checks this turn</h3>
        <div className="mb-4 space-y-2">
          {events.length === 0 && <p className="text-sm text-slate-400">No guardrail checks recorded.</p>}
          {events.map((e, i) => (
            <div
              key={i}
              className={`flex items-start gap-2 rounded border p-2 text-sm ${
                e.flagged ? 'border-amber-300 bg-amber-50' : 'border-slate-200 bg-slate-50'
              }`}
            >
              {e.flagged ? (
                <ShieldAlert size={16} className="mt-0.5 shrink-0 text-amber-600" />
              ) : (
                <ShieldCheck size={16} className="mt-0.5 shrink-0 text-emerald-600" />
              )}
              <div>
                <div className="font-medium">
                  {e.checkpoint} — {e.action} ({e.provider}, {e.mode})
                </div>
                {e.breakdown.length > 0 && (
                  <pre className="mt-1 overflow-x-auto text-xs text-slate-500">
                    {JSON.stringify(e.breakdown, null, 2)}
                  </pre>
                )}
              </div>
            </div>
          ))}
        </div>

        <h3 className="mb-2 text-sm font-medium text-slate-600">Tool calls this turn</h3>
        <div className="space-y-2">
          {toolTraces.length === 0 && <p className="text-sm text-slate-400">No tools were called.</p>}
          {toolTraces.map((t, i) => (
            <div key={i} className="rounded border border-slate-200 bg-slate-50 p-2 text-sm">
              <div className="font-medium">
                {t.tool_name} — {t.status}
                {t.duration_ms != null && <span className="text-slate-400"> ({t.duration_ms}ms)</span>}
              </div>
              <div className="mt-1 text-xs text-slate-500">args: {JSON.stringify(t.arguments)}</div>
              <div className="mt-1 text-xs text-slate-700">{t.result_text}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
