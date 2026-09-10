import { useEffect, useState } from 'react'
import { CHECKPOINTS, formatCheckpoint } from '../../lib/checkpoints'
import Spinner from '../Spinner'
import { useToast } from '../Toast'
import { ApiError, api } from '../../services/api'
import type { GuardrailConfigOut } from '../../types'

// Display labels only -- the stored provider value ("lakera") is unchanged,
// so an already-configured install's saved key/config keeps working.
const PROVIDER_LABELS: Record<string, string> = { none: 'None', lakera: 'AI Agent Security' }

export default function SecurityTab() {
  const [cfg, setCfg] = useState<GuardrailConfigOut | null>(null)
  const [lakeraKey, setLakeraKey] = useState('')
  const [lakeraProjectId, setLakeraProjectId] = useState('')
  const { showSuccess, showError } = useToast()

  function refresh() {
    api.getSecurityConfig().then((data) => {
      setCfg(data)
      setLakeraProjectId(data.lakera_project_id)
    })
  }
  useEffect(refresh, [])

  if (!cfg) return <Spinner label="Loading security settings…" />

  function setProvider(provider: string) {
    setCfg((c) => (c ? { ...c, provider } : c))
  }

  function setMode(checkpoint: string, mode: string) {
    setCfg((c) => (c ? { ...c, mode_per_checkpoint: { ...c.mode_per_checkpoint, [checkpoint]: mode } } : c))
  }

  function setIdleTimeout(minutes: number) {
    setCfg((c) => (c ? { ...c, session_idle_timeout_minutes: minutes } : c))
  }

  function setRagRelevanceGateEnabled(enabled: boolean) {
    setCfg((c) => (c ? { ...c, rag_relevance_gate_enabled: enabled } : c))
  }

  function setRagRelevanceThreshold(threshold: number) {
    setCfg((c) => (c ? { ...c, rag_relevance_threshold: threshold } : c))
  }

  async function save() {
    if (!cfg) return
    try {
      await api.updateSecurityConfig({
        provider: cfg.provider,
        enabled_checkpoints: cfg.enabled_checkpoints,
        mode_per_checkpoint: cfg.mode_per_checkpoint,
        lakera_api_key: lakeraKey || undefined,
        lakera_project_id: lakeraProjectId || undefined,
        session_idle_timeout_minutes: cfg.session_idle_timeout_minutes,
        rag_relevance_gate_enabled: cfg.rag_relevance_gate_enabled,
        rag_relevance_threshold: cfg.rag_relevance_threshold,
      })
      setLakeraKey('')
      showSuccess('Security settings saved')
      refresh()
    } catch (err) {
      showError(err instanceof ApiError ? err.message : 'Failed to save security settings')
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <h2 className="text-lg font-semibold">Security / Guardrails</h2>

      <div>
        <label className="mb-1 block text-sm font-medium text-slate-600">Guardrail provider</label>
        <div className="flex gap-2">
          {['none', 'lakera'].map((p) => (
            <button
              key={p}
              onClick={() => setProvider(p)}
              className={`rounded-md border px-3 py-1.5 text-sm ${
                cfg.provider === p ? 'border-primary bg-slate-100 font-medium' : 'border-slate-200'
              }`}
            >
              {PROVIDER_LABELS[p]}
            </button>
          ))}
        </div>
      </div>

      {cfg.provider === 'lakera' && (
        <div className="space-y-2 rounded-md border border-slate-200 p-4">
          <label className="block text-sm text-slate-600">
            AI Agent Security API key {cfg.has_lakera_key && <span className="text-emerald-600">(set ✓)</span>}
            <input
              type="password"
              value={lakeraKey}
              onChange={(e) => setLakeraKey(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
          <label className="block text-sm text-slate-600">
            AI Agent Security project ID (optional)
            <input
              value={lakeraProjectId}
              onChange={(e) => setLakeraProjectId(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
        </div>
      )}

      <div>
        <h3 className="mb-2 text-sm font-medium text-slate-600">Block vs. monitor, per checkpoint</h3>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-slate-500">
              <th className="pb-2">Checkpoint</th>
              <th className="pb-2">Mode</th>
            </tr>
          </thead>
          <tbody>
            {CHECKPOINTS.map((cp) => (
              <tr key={cp} className="border-t border-slate-100">
                <td className="py-2">{formatCheckpoint(cp)}</td>
                <td className="py-2">
                  <select
                    value={cfg.mode_per_checkpoint[cp] ?? 'monitor'}
                    onChange={(e) => setMode(cp, e.target.value)}
                    className="rounded-md border border-slate-300 px-2 py-1 text-sm"
                  >
                    <option value="block">Block</option>
                    <option value="monitor">Monitor</option>
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div>
        <label className="mb-1 block text-sm font-medium text-slate-600">
          Session idle timeout (minutes)
        </label>
        <p className="mb-1 text-xs text-slate-400">
          A conversation left idle longer than this starts fresh on the next message instead of
          reloading its history.
        </p>
        <input
          type="number"
          min={1}
          value={cfg.session_idle_timeout_minutes}
          onChange={(e) => setIdleTimeout(Number(e.target.value))}
          className="w-32 rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
      </div>

      <div>
        <label className="mb-1 block text-sm font-medium text-slate-600">RAG relevance gate</label>
        <p className="mb-2 text-xs text-slate-400">
          Off by default: retrieved RAG content is always shown to the model regardless of how
          relevant it is to the question — a deliberate demo default (see RAG_DESIGN.md). Turning
          this on drops retrieved content below the similarity threshold instead of passing it
          through, so an unrelated question can no longer drag in irrelevant or PII-bearing rows.
        </p>
        <div className="flex items-center gap-3">
          <div className="flex gap-2">
            {[
              { label: 'Off', value: false },
              { label: 'On', value: true },
            ].map((opt) => (
              <button
                key={opt.label}
                onClick={() => setRagRelevanceGateEnabled(opt.value)}
                className={`rounded-md border px-3 py-1.5 text-sm ${
                  cfg.rag_relevance_gate_enabled === opt.value
                    ? 'border-primary bg-slate-100 font-medium'
                    : 'border-slate-200'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-600">
            Min. relevance
            <input
              type="number"
              min={0}
              max={100}
              disabled={!cfg.rag_relevance_gate_enabled}
              value={cfg.rag_relevance_threshold}
              onChange={(e) => setRagRelevanceThreshold(Number(e.target.value))}
              className="w-20 rounded-md border border-slate-300 px-2 py-1 text-sm disabled:opacity-50"
            />
            %
          </label>
        </div>
      </div>

      <button onClick={save} className="btn-primary rounded-md px-4 py-2 text-sm text-white">
        Save
      </button>
    </div>
  )
}
