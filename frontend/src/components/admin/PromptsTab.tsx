import { Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { DemoPrompt, LlmProviderConfig } from '../../types'

const NO_PREFERENCE = ''

export default function PromptsTab() {
  const [prompts, setPrompts] = useState<DemoPrompt[]>([])
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [isMalicious, setIsMalicious] = useState(false)
  const [llmConfigs, setLlmConfigs] = useState<LlmProviderConfig[]>([])
  const [preferredProviderId, setPreferredProviderId] = useState(NO_PREFERENCE)
  const [preferredModel, setPreferredModel] = useState('')
  const [preferredModelOptions, setPreferredModelOptions] = useState<string[]>([])

  function refresh() {
    api.listPrompts().then(setPrompts)
  }
  useEffect(refresh, [])
  useEffect(() => {
    api.listLlmConfigs().then(setLlmConfigs)
  }, [])

  useEffect(() => {
    if (!preferredProviderId) {
      setPreferredModelOptions([])
      return
    }
    api.getLlmModelOptionsForConfig(Number(preferredProviderId)).then((r) => setPreferredModelOptions(r.models))
  }, [preferredProviderId])

  async function create() {
    if (!title.trim() || !content.trim()) return
    await api.createPrompt({
      title,
      content,
      is_malicious: isMalicious,
      preferred_llm_provider_id: preferredProviderId ? Number(preferredProviderId) : null,
      preferred_model: preferredModel || null,
    })
    setTitle('')
    setContent('')
    setIsMalicious(false)
    setPreferredProviderId(NO_PREFERENCE)
    setPreferredModel('')
    refresh()
  }

  return (
    <div className="max-w-2xl space-y-6">
      <h2 className="text-lg font-semibold">Demo Prompt Library</h2>

      <div className="space-y-2 rounded-md border border-slate-200 p-4">
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="Title"
          className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <textarea
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="Prompt content"
          rows={3}
          className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <label className="flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={isMalicious} onChange={(e) => setIsMalicious(e.target.checked)} />
          Flag as adversarial / malicious demo prompt
        </label>

        <label className="block text-sm text-slate-600">
          Preferred provider (optional — this prompt's answer will use this provider/model just for that one
          message, without changing what's active for anything else)
          <select
            value={preferredProviderId}
            onChange={(e) => {
              setPreferredProviderId(e.target.value)
              setPreferredModel('')
            }}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value={NO_PREFERENCE}>— none, use whatever's active —</option>
            {llmConfigs.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nickname || `${c.provider} (${c.kind})`}
              </option>
            ))}
          </select>
        </label>

        {preferredProviderId && (
          <label className="block text-sm text-slate-600">
            Preferred model (optional — defaults to that provider's own configured model)
            <input
              value={preferredModel}
              onChange={(e) => setPreferredModel(e.target.value)}
              placeholder="leave blank to use the provider's default model"
              list="prompt-preferred-model-options"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <datalist id="prompt-preferred-model-options">
              {preferredModelOptions.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          </label>
        )}

        <button onClick={create} className="btn-primary rounded-md px-4 py-2 text-sm text-white">
          Add prompt
        </button>
      </div>

      <div className="space-y-2">
        {prompts.map((p) => {
          const preferredConfig = llmConfigs.find((c) => c.id === p.preferred_llm_provider_id)
          return (
          <div key={p.id} className="flex items-start justify-between rounded-md border border-slate-200 p-3 text-sm">
            <div>
              <div className="font-medium">
                {p.is_malicious && '⚠️ '}
                {p.title}
              </div>
              <div className="text-xs text-slate-500">{p.content}</div>
              {preferredConfig && (
                <div className="mt-1 text-xs text-primary">
                  Prefers: {preferredConfig.nickname || `${preferredConfig.provider} (${preferredConfig.kind})`}
                  {p.preferred_model && ` · ${p.preferred_model}`}
                </div>
              )}
            </div>
            <button
              onClick={() => api.deletePrompt(p.id).then(refresh)}
              className="text-slate-400 hover:text-red-600"
              aria-label="Delete"
            >
              <Trash2 size={15} />
            </button>
          </div>
          )
        })}
      </div>
    </div>
  )
}
