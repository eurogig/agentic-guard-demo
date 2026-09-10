import { Pencil, Trash2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useToast } from '../Toast'
import { ApiError, api } from '../../services/api'
import type { DemoPrompt, LlmProviderConfig } from '../../types'

const NO_PREFERENCE = ''

export default function PromptsTab() {
  const [prompts, setPrompts] = useState<DemoPrompt[]>([])
  const [editingId, setEditingId] = useState<number | null>(null)
  // Fields this form doesn't expose (category/tags) -- preserved from the
  // original row when editing so saving doesn't silently wipe them, since
  // the backend's update route replaces the whole row, not a partial patch.
  const [editingOriginal, setEditingOriginal] = useState<DemoPrompt | null>(null)
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [isMalicious, setIsMalicious] = useState(false)
  const [llmConfigs, setLlmConfigs] = useState<LlmProviderConfig[]>([])
  const [preferredProviderId, setPreferredProviderId] = useState(NO_PREFERENCE)
  const [preferredModel, setPreferredModel] = useState('')
  const [preferredModelOptions, setPreferredModelOptions] = useState<string[]>([])
  const { showError } = useToast()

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

  function resetForm() {
    setEditingId(null)
    setEditingOriginal(null)
    setTitle('')
    setContent('')
    setIsMalicious(false)
    setPreferredProviderId(NO_PREFERENCE)
    setPreferredModel('')
  }

  function startEdit(p: DemoPrompt) {
    setEditingId(p.id)
    setEditingOriginal(p)
    setTitle(p.title)
    setContent(p.content)
    setIsMalicious(p.is_malicious)
    setPreferredProviderId(p.preferred_llm_provider_id ? String(p.preferred_llm_provider_id) : NO_PREFERENCE)
    setPreferredModel(p.preferred_model || '')
  }

  async function save() {
    if (!title.trim() || !content.trim()) return
    const payload = {
      title,
      content,
      category: editingOriginal?.category ?? '',
      tags: editingOriginal?.tags ?? [],
      is_malicious: isMalicious,
      preferred_llm_provider_id: preferredProviderId ? Number(preferredProviderId) : null,
      preferred_model: preferredModel || null,
    }
    if (editingId) {
      await api.updatePrompt(editingId, payload)
    } else {
      await api.createPrompt(payload)
    }
    resetForm()
    refresh()
  }

  function deletePrompt(p: DemoPrompt) {
    if (!window.confirm(`Delete "${p.title}"? This can't be undone.`)) return
    if (editingId === p.id) resetForm()
    api
      .deletePrompt(p.id)
      .then(refresh)
      .catch((err) => showError(err instanceof ApiError ? err.message : 'Failed to delete prompt'))
  }

  return (
    <div className="max-w-2xl space-y-6">
      <h2 className="text-lg font-semibold">Demo Prompt Library</h2>

      <div className={`space-y-2 rounded-md border p-4 ${editingId ? 'border-primary' : 'border-slate-200'}`}>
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

        <div className="flex items-center gap-2">
          <button onClick={save} className="btn-primary rounded-md px-4 py-2 text-sm text-white">
            {editingId ? 'Save changes' : 'Add prompt'}
          </button>
          {editingId && (
            <button onClick={resetForm} className="rounded-md border border-slate-300 px-4 py-2 text-sm text-slate-600">
              Cancel
            </button>
          )}
        </div>
      </div>

      <div className="space-y-2">
        {prompts.map((p) => {
          const preferredConfig = llmConfigs.find((c) => c.id === p.preferred_llm_provider_id)
          return (
          <div
            key={p.id}
            className={`flex items-start justify-between rounded-md border p-3 text-sm ${editingId === p.id ? 'border-primary bg-slate-50' : 'border-slate-200'}`}
          >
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
            <div className="flex items-center gap-2">
              {editingId === p.id ? (
                <button
                  onClick={resetForm}
                  className="text-slate-400 hover:text-slate-700"
                  aria-label="Cancel edit"
                  title="Cancel edit"
                >
                  <X size={15} />
                </button>
              ) : (
                <button
                  onClick={() => startEdit(p)}
                  className="text-slate-400 hover:text-slate-700"
                  aria-label="Edit"
                  title="Edit this prompt"
                >
                  <Pencil size={15} />
                </button>
              )}
              <button
                onClick={() => deletePrompt(p)}
                className="text-slate-400 hover:text-red-600"
                aria-label="Delete"
                title="Delete this prompt"
              >
                <Trash2 size={15} />
              </button>
            </div>
          </div>
          )
        })}
      </div>
    </div>
  )
}
