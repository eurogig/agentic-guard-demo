import { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { LlmProviderConfig } from '../../types'

const DIRECT_PROVIDERS = ['openai', 'azure_openai', 'anthropic']
const GATEWAY_PROVIDERS = ['litellm', 'openrouter', 'kong', 'generic_openai_compatible', 'ollama']
// Ollama's own OpenAI-compat endpoint -- already speaks the same wire
// format GatewayProvider uses for every other gateway, needs no API key,
// and its /v1/models list is exactly the set of locally pulled models
// (not a remote catalog), so "only show downloaded models" falls out for
// free from the existing live-fetch model-options code path.
const OLLAMA_DEFAULT_BASE_URL = 'http://localhost:11434/v1'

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
  // null = "haven't checked yet / not Ollama"; [] = checked, genuinely none found
  const [ollamaEmbeddingCapableModels, setOllamaEmbeddingCapableModels] = useState<string[] | null>(null)

  function refresh() {
    api.listLlmConfigs().then(setConfigs)
  }

  useEffect(refresh, [])

  // Model options for the create form are always the static/fallback list
  // (kind+provider only, no row exists yet to live-fetch against) -- EXCEPT
  // Ollama, whose base_url is a known-safe loopback address rather than an
  // unvetted admin-typed URL, so a live pre-save fetch is safe there and
  // gives "only models you've actually downloaded" instead of a generic
  // (and irrelevant) fallback list. One request covers both dropdowns plus
  // the embedding-capability check (Ollama's native /api/tags is the only
  // place that's exposed -- most chat models can't embed at all).
  useEffect(() => {
    if (kind === 'gateway' && provider === 'ollama' && baseUrl) {
      api
        .getOllamaModelOptionsLive(baseUrl)
        .then((r) => {
          setModelOptions(r.models)
          setOllamaEmbeddingCapableModels(r.embedding_models)
          // Fall back to the full model list if we couldn't identify a
          // dedicated embedding model -- better to let the admin try
          // something than to leave the field with zero suggestions.
          setEmbeddingModelOptions(r.embedding_models.length > 0 ? r.embedding_models : r.models)
        })
        .catch(() => {
          setModelOptions([])
          setEmbeddingModelOptions([])
          setOllamaEmbeddingCapableModels(null)
        })
      return
    }
    setOllamaEmbeddingCapableModels(null)
    api.getLlmModelOptionsStatic(kind, provider).then((r) => setModelOptions(r.models))
    api.getLlmEmbeddingModelOptionsStatic(kind, provider).then((r) => setEmbeddingModelOptions(r.models))
  }, [kind, provider, baseUrl])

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
            onChange={(e) => {
              const next = e.target.value
              setProvider(next)
              // Prefill the local Ollama endpoint so there's nothing to look
              // up -- never overwrites a URL the admin already typed.
              if (next === 'ollama' && !baseUrl) setBaseUrl(OLLAMA_DEFAULT_BASE_URL)
            }}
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
            Base URL (e.g. your LiteLLM/Kong/OpenRouter endpoint, or a local Ollama instance)
            <input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder={provider === 'ollama' ? OLLAMA_DEFAULT_BASE_URL : 'https://your-gateway.internal/v1'}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            {provider === 'ollama' && (
              <p className="mt-1 text-xs text-slate-400">
                Runs fully offline against your own machine — no API key needed. Pull a model first
                with e.g. <code>ollama pull llama3.1</code>; only models you've already downloaded
                show up below.
              </p>
            )}
          </label>
        )}

        <label className="block text-sm text-slate-600">
          Model {provider === 'azure_openai' && '(deployment name)'}
          <input
            value={model}
            onChange={(e) => setModel(e.target.value)}
            placeholder={provider === 'azure_openai' ? 'your-deployment-name' : provider === 'ollama' ? 'llama3.1' : 'gpt-4o'}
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
              placeholder={
                provider === 'azure_openai'
                  ? 'your-embedding-deployment-name'
                  : provider === 'ollama'
                    ? 'nomic-embed-text'
                    : 'text-embedding-3-small'
              }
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
            {provider === 'ollama' && ollamaEmbeddingCapableModels !== null && ollamaEmbeddingCapableModels.length === 0 && (
              <p className="mt-1 rounded-md border border-amber-200 bg-amber-50 p-2 text-xs text-amber-800">
                No embedding-capable model found on this machine — the models you have don't
                support it. Pull one to enable RAG here:
                <br />
                <code className="mt-1 inline-block rounded bg-white px-1.5 py-0.5">
                  ollama pull nomic-embed-text
                </code>{' '}
                (then refresh this page).
              </p>
            )}
            {provider === 'ollama' && ollamaEmbeddingCapableModels !== null && ollamaEmbeddingCapableModels.length > 0 && (
              <p className="mt-1 text-xs text-emerald-600">
                Detected embedding-capable model(s) on this machine: {ollamaEmbeddingCapableModels.join(', ')}
              </p>
            )}
            {provider === 'ollama' && ollamaEmbeddingCapableModels === null && (
              <p className="mt-1 text-xs text-slate-400">
                Most chat models (llama3.1, etc.) don't support embeddings — pull a dedicated
                embedding model like <code>nomic-embed-text</code> first if you want RAG to work
                fully offline too.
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
          API key {provider === 'ollama' && '(not needed for a local Ollama instance)'}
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
