import { useEffect, useState } from 'react'
import Spinner from '../Spinner'
import { useToast } from '../Toast'
import { ApiError, api } from '../../services/api'
import type { AgentBehaviorConfig } from '../../types'

export default function AgentBehaviorTab() {
  const [form, setForm] = useState<Partial<AgentBehaviorConfig>>({})
  const [loading, setLoading] = useState(true)
  const { showSuccess, showError } = useToast()

  useEffect(() => {
    api
      .getAgentBehavior()
      .then(setForm)
      .finally(() => setLoading(false))
  }, [])

  function set<K extends keyof AgentBehaviorConfig>(key: K, value: AgentBehaviorConfig[K]) {
    setForm((f) => ({ ...f, [key]: value }))
  }

  async function save() {
    try {
      await api.updateAgentBehavior(form)
      showSuccess('Agent behavior saved')
    } catch (err) {
      showError(err instanceof ApiError ? err.message : 'Failed to save agent behavior')
    }
  }

  if (loading) return <Spinner label="Loading agent behavior…" />

  return (
    <div className="max-w-2xl space-y-6">
      <h2 className="text-lg font-semibold">Agent Behavior</h2>

      <div>
        <label className="mb-1 block text-sm font-medium text-slate-600">System prompt</label>
        <p className="mb-1 text-xs text-slate-400">
          Sent as the first message of every conversation — defines the assistant's persona and
          instructions.
        </p>
        <textarea
          value={form.system_prompt ?? ''}
          onChange={(e) => set('system_prompt', e.target.value)}
          rows={6}
          className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
      </div>

      <div>
        <label className="mb-1 block text-sm font-medium text-slate-600">Max iterations</label>
        <p className="mb-1 text-xs text-slate-400">
          Caps how many THINK → EXECUTE_TOOLS round trips the agent loop can make answering a
          single message, so a model that keeps requesting tools can't run forever.
        </p>
        <input
          type="number"
          min={1}
          value={form.agent_max_iterations ?? ''}
          onChange={(e) => set('agent_max_iterations', Number(e.target.value))}
          className="w-32 rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
      </div>

      <div>
        <label className="mb-1 block text-sm font-medium text-slate-600">Timeout (seconds)</label>
        <p className="mb-1 text-xs text-slate-400">
          Wall-clock limit for answering a single message, independent of the iteration cap.
        </p>
        <input
          type="number"
          min={1}
          value={form.agent_timeout_seconds ?? ''}
          onChange={(e) => set('agent_timeout_seconds', Number(e.target.value))}
          className="w-32 rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
      </div>

      <div>
        <button onClick={save} className="btn-primary rounded-md px-4 py-2 text-sm text-white">
          Save
        </button>
      </div>
    </div>
  )
}
