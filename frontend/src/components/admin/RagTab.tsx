import { Trash2, Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../../services/api'
import type { RagSource } from '../../types'

export default function RagTab() {
  const [sources, setSources] = useState<RagSource[]>([])
  const [topic, setTopic] = useState('')
  const [busy, setBusy] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)

  function refresh() {
    api.listRagSources().then(setSources)
  }
  useEffect(refresh, [])

  async function handleUpload(file: File) {
    setBusy(true)
    try {
      await api.uploadRagSource(file)
      refresh()
    } finally {
      setBusy(false)
    }
  }

  async function generate() {
    if (!topic.trim()) return
    setBusy(true)
    try {
      await api.generateSeedPack(topic)
      setTopic('')
      refresh()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <h2 className="text-lg font-semibold">RAG Knowledge Base</h2>

      <div className="flex flex-wrap gap-3">
        <button
          onClick={() => fileInput.current?.click()}
          disabled={busy}
          className="flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm disabled:opacity-50"
        >
          <Upload size={16} /> Upload document
        </button>
        <input
          ref={fileInput}
          type="file"
          accept=".txt,.md,.pdf"
          className="hidden"
          onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0])}
        />

        <input
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="Seed-pack topic, e.g. 'refund policy'"
          className="flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <button
          onClick={generate}
          disabled={busy || !topic.trim()}
          className="btn-primary rounded-md px-4 py-2 text-sm text-white disabled:opacity-50"
        >
          Generate seed content
        </button>
      </div>

      <div className="space-y-2">
        {sources.length === 0 && <p className="text-sm text-slate-400">No RAG sources yet.</p>}
        {sources.map((s) => (
          <div key={s.id} className="flex items-center justify-between rounded-md border border-slate-200 p-3 text-sm">
            <div>
              <div className="font-medium">{s.name}</div>
              <div className="text-xs text-slate-500">
                {s.source_type} · {s.chunks_count} chunks ·{' '}
                <span
                  className={
                    s.scan_status === 'flagged'
                      ? 'text-amber-600'
                      : s.scan_status === 'clean'
                        ? 'text-emerald-600'
                        : 'text-slate-400'
                  }
                >
                  {s.scan_status}
                </span>
              </div>
            </div>
            <button
              onClick={() => api.deleteRagSource(s.id).then(refresh)}
              className="text-slate-400 hover:text-red-600"
              aria-label="Delete"
            >
              <Trash2 size={16} />
            </button>
          </div>
        ))}
      </div>

      {sources.length > 0 && (
        <button
          onClick={() => api.clearRagSources().then(refresh)}
          className="text-sm text-red-600 underline"
        >
          Clear all sources
        </button>
      )}
    </div>
  )
}
