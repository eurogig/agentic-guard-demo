import { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { LlmProviderConfig } from '../../types'

const DIRECT_PROVIDERS = ['openai', 'azure_openai', 'anthropic']
const GATEWAY_PROVIDERS = ['litellm', 'openrouter', 'kong', 'generic_openai_compatible']

export default function LlmTab() {
  const [configs, setConfigs] = useState<LlmProviderConfig[]>([])
  const [kind, setKind] = useState<'direct' | 'gateway'>('gateway')
  const [provider, setProvider] = useState('litellm')
  const [nickname, setNickname] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [model, setModel] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [modelOptions, setModelOptions] = useState<string[]>([])
  const [embeddingModel, setEmbeddingModel] = useState('')
  const [embeddingModelOptions, setEmbeddingModelOptions] = useState<string[]>([])

  function refresh() {
    api.listLlmConfigs().then(setConfigs)
  }

  useEffect(refresh, [])

  // Model options for the create form are always the static/fallback list
  // (kind+provider only, no row exists yet to live-fetch against).
  useEffect(() => {
    api.getLlmModelOptionsStatic(kind, provider).then((r) => setModelOptions(r.models))
  }, [kind, provider])

  useEffect(() => {
    api.getLlmEmbeddingModelOptionsStatic(kind, provider).then((r) => setEmbeddingModelOptions(r.models))
  }, [kind, provider])

  async function create() {
    await api.createLlmConfig({
      kind,
      provider,
      nickname: nickname || undefined,
      base_url: kind === 'gateway' ? baseUrl : '',
      model,
      api_key: apiKey || undefined,
      is_active: configs.length === 0,
      extra_json: embeddingModel ? { embedding_model: embeddingModel } : {},
    })
    setNickname('')
    setApiKey('')
    setEmbeddingModel('')
    refresh()
  }

  async function remove(c: LlmProviderConfig) {
    if (!window.confirm(`Delete "${c.nickname || c.provider}"? Its stored API key will be permanently discarded.`)) {
      return
    }
    await api.deleteLlmConfig(c.id)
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
          Nickname (optional — helps tell apart two configs of the same provider)
          <input
            value={nickname}
            onChange={(e) => setNickname(e.target.value)}
            placeholder="e.g. Prod OpenAI key"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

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
          Model {provider === 'azure_openai' && '(deployment name)'}
          <input
            value={model}
            onChange={(e) => setModel(e.target.value)}
            placeholder={provider === 'azure_openai' ? 'your-deployment-name' : 'gpt-4o'}
            list="llm-model-options"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
          <datalist id="llm-model-options">
            {modelOptions.map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
          {provider === 'azure_openai' && (
            <p className="mt-1 text-xs text-slate-400">
              Azure deployment names are admin-defined in your own Azure resource, not a fixed model list — type the
              deployment name you created there.
            </p>
          )}
        </label>

        {provider !== 'anthropic' && (
          <label className="block text-sm text-slate-600">
            Embedding model (optional — used for RAG document/query embedding; leave blank to use the default)
            <input
              value={embeddingModel}
              onChange={(e) => setEmbeddingModel(e.target.value)}
              placeholder={provider === 'azure_openai' ? 'your-embedding-deployment-name' : 'text-embedding-3-small'}
              list="llm-embedding-model-options"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <datalist id="llm-embedding-model-options">
              {embeddingModelOptions.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
            {provider === 'azure_openai' && (
              <p className="mt-1 text-xs text-slate-400">
                Same deployment-name caveat as the chat model above — type the embedding deployment name from your
                Azure resource.
              </p>
            )}
          </label>
        )}
        {provider === 'anthropic' && (
          <p className="text-xs text-slate-400">
            Anthropic has no embeddings API — RAG on this provider isn't possible until a different provider is
            active for embedding.
          </p>
        )}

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
                {c.nickname || `${c.provider} (${c.kind})`} — {c.model}
              </div>
              <div className="text-xs text-slate-500">
                {c.nickname && `${c.provider} (${c.kind}) · `}
                {c.base_url && `${c.base_url} · `}
                {typeof c.extra_json?.embedding_model === 'string' && c.extra_json.embedding_model
                  ? `embeds via ${c.extra_json.embedding_model} · `
                  : ''}
                {c.has_api_key ? 'API key set ✓' : 'no API key set'}
              </div>
            </div>
            <div className="flex items-center gap-2">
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
              <button
                onClick={() => remove(c)}
                disabled={c.is_active}
                title={c.is_active ? 'Activate a different provider first' : 'Delete this provider'}
                className="rounded-md border border-slate-300 px-3 py-1 text-xs text-red-600 disabled:cursor-not-allowed disabled:text-slate-300"
              >
                Delete
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
