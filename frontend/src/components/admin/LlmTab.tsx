import { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { LlmProviderConfig } from '../../types'

const DIRECT_PROVIDERS = ['openai', 'azure_openai', 'anthropic']
const GATEWAY_PROVIDERS = ['litellm', 'openrouter', 'kong', 'generic_openai_compatible']

export default function LlmTab() {
  const [configs, setConfigs] = useState<LlmProviderConfig[]>([])
  const [kind, setKind] = useState<'direct' | 'gateway'>('gateway')
  const [provider, setProvider] = useState('litellm')
  const [baseUrl, setBaseUrl] = useState('')
  const [model, setModel] = useState('')
  const [apiKey, setApiKey] = useState('')

  function refresh() {
    api.listLlmConfigs().then(setConfigs)
  }

  useEffect(refresh, [])

  async function create() {
    await api.createLlmConfig({
      kind,
      provider,
      base_url: kind === 'gateway' ? baseUrl : '',
      model,
      api_key: apiKey || undefined,
      is_active: configs.length === 0,
    })
    setApiKey('')
    refresh()
  }

  return (
    <div className="max-w-2xl space-y-6">
      <h2 className="text-lg font-semibold">LLM Provider</h2>

      <div className="space-y-3 rounded-md border border-slate-200 p-4">
        <h3 className="text-sm font-medium text-slate-600">Add a provider or gateway</h3>
        <div className="flex gap-2">
          <button
            onClick={() => {
              setKind('direct')
              setProvider('openai')
            }}
            className={`rounded-md border px-3 py-1.5 text-sm ${kind === 'direct' ? 'border-primary bg-slate-100' : 'border-slate-200'}`}
          >
            Direct provider
          </button>
          <button
            onClick={() => {
              setKind('gateway')
              setProvider('litellm')
            }}
            className={`rounded-md border px-3 py-1.5 text-sm ${kind === 'gateway' ? 'border-primary bg-slate-100' : 'border-slate-200'}`}
          >
            Gateway
          </button>
        </div>

        <label className="block text-sm text-slate-600">
          Provider
          <select
            value={provider}
            onChange={(e) => setProvider(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            {(kind === 'direct' ? DIRECT_PROVIDERS : GATEWAY_PROVIDERS).map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </label>

        {kind === 'gateway' && (
          <label className="block text-sm text-slate-600">
            Base URL (e.g. your LiteLLM/Kong/OpenRouter endpoint)
            <input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://your-gateway.internal/v1"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </label>
        )}

        <label className="block text-sm text-slate-600">
          Model
          <input
            value={model}
            onChange={(e) => setModel(e.target.value)}
            placeholder="gpt-4o"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <label className="block text-sm text-slate-600">
          API key
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <button onClick={create} className="btn-primary rounded-md px-4 py-2 text-sm text-white">
          Add
        </button>
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-medium text-slate-600">Configured providers</h3>
        {configs.map((c) => (
          <div key={c.id} className="flex items-center justify-between rounded-md border border-slate-200 p-3 text-sm">
            <div>
              <div className="font-medium">
                {c.provider} ({c.kind}) — {c.model}
              </div>
              <div className="text-xs text-slate-500">
                {c.base_url && `${c.base_url} · `}
                {c.has_api_key ? 'API key set ✓' : 'no API key set'}
              </div>
            </div>
            {c.is_active ? (
              <span className="rounded bg-emerald-100 px-2 py-1 text-xs font-medium text-emerald-700">Active</span>
            ) : (
              <button
                onClick={() => api.activateLlmConfig(c.id).then(refresh)}
                className="rounded-md border border-slate-300 px-3 py-1 text-xs"
              >
                Activate
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
