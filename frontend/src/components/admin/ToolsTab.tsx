import { AlertCircle, Check, RefreshCw, ShieldCheck, ShieldOff, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { ApiError, api } from '../../services/api'
import type { ToolServer } from '../../types'

const BACKENDS = ['toolhive', 'docker', 'external']

// last_scanned_at reflects when TOOL_DEFINITION last screened every
// capability's name/description (discover_capabilities() replaces the
// whole set on each refresh, so one timestamp covers all of them) --
// surfaced here so "have these descriptions actually been checked" is a
// glance, not a question.
function formatScannedAt(iso: string | null): string {
  if (!iso) return 'Not scanned yet — click refresh'
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (minutes < 1) return 'Descriptions scanned just now'
  if (minutes < 60) return `Descriptions scanned ${minutes}m ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `Descriptions scanned ${hours}h ago`
  return `Descriptions scanned ${Math.round(hours / 24)}d ago`
}

// Discovery talks to a real MCP server over the network, so it can take a
// beat -- or hang until it times out. Without per-row feedback the refresh
// icon looks inert either way, which reads as "nothing happened" rather than
// "still working" or "this server is broken".
type RefreshState = { status: 'pending' } | { status: 'ok'; toolCount: number } | { status: 'error'; message: string }

export default function ToolsTab() {
  const [servers, setServers] = useState<ToolServer[]>([])
  const [refreshStates, setRefreshStates] = useState<Record<number, RefreshState>>({})
  const okTimers = useRef<Record<number, ReturnType<typeof setTimeout>>>({})
  const [name, setName] = useState('')
  const [backend, setBackend] = useState('toolhive')
  const [image, setImage] = useState('')
  const [launchTransport, setLaunchTransport] = useState('')
  const [containerPort, setContainerPort] = useState('8080')
  const [endpoint, setEndpoint] = useState('')
  const [error, setError] = useState<string | null>(null)

  function refresh() {
    return api.listToolServers().then(setServers)
  }
  useEffect(() => {
    refresh()
    const timers = okTimers.current
    return () => Object.values(timers).forEach(clearTimeout)
  }, [])

  async function refreshCapabilities(s: ToolServer) {
    clearTimeout(okTimers.current[s.id])
    setError(null)
    setRefreshStates((prev) => ({ ...prev, [s.id]: { status: 'pending' } }))
    try {
      const updated = await api.refreshToolServer(s.id)
      await refresh()
      setRefreshStates((prev) => ({ ...prev, [s.id]: { status: 'ok', toolCount: updated.capabilities.length } }))
      // The confirmation is transient; the scanned-at line below it is the
      // durable record, so there's nothing to lose by letting this fade.
      okTimers.current[s.id] = setTimeout(() => {
        setRefreshStates((prev) => {
          const { [s.id]: _cleared, ...rest } = prev
          return rest
        })
      }, 4000)
    } catch (err) {
      // Shown on the row rather than in the page-level error slot up by the
      // register form -- an error about *this* server 400px away from the
      // button that caused it is an error most people never see.
      setRefreshStates((prev) => ({
        ...prev,
        [s.id]: { status: 'error', message: err instanceof ApiError ? err.message : 'Failed to refresh capabilities' },
      }))
    }
  }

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
        // Omitted means "let ToolHive decide from its registry" -- the right
        // answer for a registry name, and the only safe one we can guess.
        launch_transport: backend === 'toolhive' && launchTransport ? launchTransport : undefined,
        container_port:
          backend === 'toolhive' && launchTransport && launchTransport !== 'stdio'
            ? Number(containerPort)
            : undefined,
        allowed_endpoint: backend === 'external' ? endpoint : undefined,
      })
      setName('')
      setImage('')
      setLaunchTransport('')
      setContainerPort('8080')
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
          <div className="space-y-2">
            <input
              value={image}
              onChange={(e) => setImage(e.target.value)}
              placeholder="e.g. fetch, ghcr.io/example/mcp-server:latest, or uvx://mcp-server-git"
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              title="A ToolHive registry name, a full container image reference, or a protocol scheme. Run `thv registry list` to browse every name ToolHive knows, or `thv search <term>` to filter — its TRANSPORT column tells you what to pick below."
            />
            <p className="text-xs text-slate-400">
              A ToolHive registry name, a container image, or a protocol scheme (uvx://, npx://,
              go://). Browse names with{' '}
              <code className="rounded bg-slate-100 px-1">thv registry list</code> or{' '}
              <code className="rounded bg-slate-100 px-1">thv search &lt;term&gt;</code>.
            </p>
            <div className="flex gap-2">
              <select
                value={launchTransport}
                onChange={(e) => setLaunchTransport(e.target.value)}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm"
                title="How the image itself speaks MCP. Leave on Auto for a registry name — ToolHive already knows, and overriding it breaks the server. A raw image has no such metadata, so pick the transport shown in `thv search`."
              >
                <option value="">Transport: auto (registry name)</option>
                <option value="stdio">stdio</option>
                <option value="streamable-http">streamable-http</option>
                <option value="sse">sse</option>
              </select>
              {launchTransport !== '' && launchTransport !== 'stdio' && (
                <input
                  value={containerPort}
                  onChange={(e) => setContainerPort(e.target.value)}
                  inputMode="numeric"
                  className="w-32 rounded-md border border-slate-300 px-3 py-2 text-sm"
                  placeholder="Port"
                  title="The port the image serves MCP on inside the container. ToolHive passes it through as MCP_PORT and forwards its proxy there."
                />
              )}
            </div>
            <p className="text-xs text-slate-400">
              Leave transport on auto for a registry name — ToolHive knows it, and overriding it
              stops the server responding. A raw image has no registry entry, so set it yourself.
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
        <p className="text-xs text-slate-500">
          {backend === 'external' ? (
            <>
              Registers an MCP server that is already running elsewhere. Nothing is launched or
              sandboxed on its behalf — only the endpoint above is contacted.
            </>
          ) : (
            <>
              Registering saves the launch spec; it doesn&apos;t start anything yet. The container
              is pulled and started the first time you refresh the server below, which can take
              up to a minute on a cold image.
            </>
          )}
        </p>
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
                  onClick={() => refreshCapabilities(s)}
                  disabled={refreshStates[s.id]?.status === 'pending'}
                  className="text-slate-400 hover:text-slate-700 disabled:cursor-wait disabled:text-slate-300"
                  aria-label="Refresh capabilities"
                  title="Refresh capabilities"
                >
                  <RefreshCw size={15} className={refreshStates[s.id]?.status === 'pending' ? 'animate-spin' : ''} />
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
            {refreshStates[s.id] && (
              <div
                role="status"
                aria-live="polite"
                className={`mt-1 flex items-center gap-1 text-xs ${
                  refreshStates[s.id].status === 'error' ? 'text-red-600' : 'text-slate-500'
                }`}
              >
                {refreshStates[s.id].status === 'pending' && (
                  <>
                    <RefreshCw size={12} className="animate-spin" />
                    Connecting to the MCP server and discovering tools…
                  </>
                )}
                {refreshStates[s.id].status === 'ok' && (
                  <>
                    <Check size={12} className="text-emerald-600" />
                    {(refreshStates[s.id] as { toolCount: number }).toolCount === 0
                      ? 'Connected, but this server exposes no tools'
                      : `Discovered ${(refreshStates[s.id] as { toolCount: number }).toolCount} tool${
                          (refreshStates[s.id] as { toolCount: number }).toolCount === 1 ? '' : 's'
                        }`}
                  </>
                )}
                {refreshStates[s.id].status === 'error' && (
                  <>
                    <AlertCircle size={12} />
                    {(refreshStates[s.id] as { message: string }).message}
                  </>
                )}
              </div>
            )}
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
            <div
              className={`mt-1 flex items-center gap-1 text-xs ${
                s.last_scanned_at ? 'text-emerald-600' : 'text-slate-400'
              }`}
              title="TOOL_DEFINITION screens every capability's name/description at discovery time; a blocked one never appears in the list below at all"
            >
              {s.last_scanned_at ? <ShieldCheck size={12} /> : <ShieldOff size={12} />}
              {formatScannedAt(s.last_scanned_at)}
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
