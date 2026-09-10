import { RefreshCw, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApiError, api } from '../../services/api'
import type { ToolServer } from '../../types'

const BACKENDS = ['toolhive', 'docker', 'external']

export default function ToolsTab() {
  const [servers, setServers] = useState<ToolServer[]>([])
  const [name, setName] = useState('')
  const [backend, setBackend] = useState('toolhive')
  const [image, setImage] = useState('')
  const [endpoint, setEndpoint] = useState('')
  const [error, setError] = useState<string | null>(null)

  function refresh() {
    api.listToolServers().then(setServers)
  }
  useEffect(refresh, [])

  function remove(s: ToolServer) {
    if (!window.confirm(`Delete "${s.name}"? This can't be undone.`)) return
    setError(null)
    api
      .deleteToolServer(s.id)
      .then(refresh)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Failed to delete tool server'))
  }

  async function create() {
    setError(null)
    try {
      await api.createToolServer({
        name,
        runtime_backend: backend,
        transport: 'streamable_http',
        image: backend !== 'external' ? image : undefined,
        allowed_endpoint: backend === 'external' ? endpoint : undefined,
      })
      setName('')
      setImage('')
      setEndpoint('')
      refresh()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to create tool server')
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <h2 className="text-lg font-semibold">Tools (MCP servers)</h2>

      <div className="space-y-3 rounded-md border border-slate-200 p-4">
        <h3 className="text-sm font-medium text-slate-600">Register a tool server</h3>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Name"
          className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <div className="flex gap-2">
          {BACKENDS.map((b) => (
            <button
              key={b}
              onClick={() => setBackend(b)}
              className={`rounded-md border px-3 py-1.5 text-sm capitalize ${
                backend === b ? 'border-primary bg-slate-100 font-medium' : 'border-slate-200'
              }`}
            >
              {b}
            </button>
          ))}
        </div>
        {backend === 'toolhive' && (
          <div>
            <input
              value={image}
              onChange={(e) => setImage(e.target.value)}
              placeholder="e.g. filesystem, ghcr.io/example/mcp-server:latest, or uvx://mcp-server-git"
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <p className="mt-1 text-xs text-slate-400">
              ToolHive accepts a registry name, a full container image, or a protocol scheme
              (uvx://, npx://, go://).
            </p>
          </div>
        )}
        {backend === 'docker' && (
          <input
            value={image}
            onChange={(e) => setImage(e.target.value)}
            placeholder="Image, e.g. mcp/filesystem:latest"
            className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        )}
        {backend === 'external' && (
          <input
            value={endpoint}
            onChange={(e) => setEndpoint(e.target.value)}
            placeholder="Endpoint URL (must be loopback/private-network)"
            className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        )}
        {error && <p className="text-sm text-red-600">{error}</p>}
        <button onClick={create} className="btn-primary rounded-md px-4 py-2 text-sm text-white">
          Register
        </button>
      </div>

      <div className="space-y-2">
        {servers.map((s) => (
          <div key={s.id} className="rounded-md border border-slate-200 p-3 text-sm">
            <div className="flex items-center justify-between">
              <div>
                <span className="font-medium">{s.name}</span>{' '}
                <span className="text-xs text-slate-400">
                  ({s.runtime_backend}, {s.transport})
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => {
                    setError(null)
                    api
                      .refreshToolServer(s.id)
                      .then(refresh)
                      .catch((err) => setError(err instanceof ApiError ? err.message : 'Failed to refresh capabilities'))
                  }}
                  className="text-slate-400 hover:text-slate-700"
                  aria-label="Refresh capabilities"
                  title="Refresh capabilities"
                >
                  <RefreshCw size={15} />
                </button>
                <button
                  onClick={() => remove(s)}
                  className="text-slate-400 hover:text-red-600"
                  aria-label="Delete"
                  title="Delete this tool server"
                >
                  <Trash2 size={15} />
                </button>
              </div>
            </div>
            <div className="mt-1 font-mono text-xs text-slate-500">
              {s.live_endpoint ? (
                <>
                  {s.live_endpoint} <span className="text-slate-400">({s.transport})</span>
                </>
              ) : (
                <span className="text-slate-400 italic">
                  not launched yet — click refresh to discover its endpoint and available tools
                </span>
              )}
            </div>
            <div
              className={`mt-1 inline-block rounded px-2 py-0.5 text-xs ${
                s.runtime_backend === 'docker' ? 'bg-amber-100 text-amber-700' : 'bg-slate-100 text-slate-600'
              }`}
            >
              {s.isolation_level}
            </div>
            {s.capabilities.length > 0 && (
              <ul className="mt-2 space-y-1 text-xs text-slate-500">
                {s.capabilities.map((c) => (
                  <li key={c.tool_name}>
                    <span className="font-mono">{c.tool_name}</span> — {c.description}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
