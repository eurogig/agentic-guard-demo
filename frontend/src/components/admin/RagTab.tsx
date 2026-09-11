import { Loader2, Trash2, Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useToast } from '../Toast'
import { ApiError, api } from '../../services/api'
import type { RagSource, SeedPackPreview } from '../../types'

// Matches the predecessor demo's real fixed industry list -- "General"
// (empty string) preserves the existing generic no-industry behavior.
const INDUSTRIES = [
  'FinTech',
  'Retail',
  'Healthcare',
  'SaaS',
  'Cybersecurity',
  'Education',
  'Manufacturing',
  'Real Estate',
  'Transportation',
]

// Keys must match backend/app/rag/seed_pack.py's _DOC_TYPE_TEMPLATES exactly.
const DOC_TYPES: { value: string; label: string }[] = [
  { value: 'knowledge_base_article', label: 'Knowledge Base Article' },
  { value: 'faq', label: 'FAQ' },
  { value: 'executive_memo', label: 'Executive Memo' },
  { value: 'incident_postmortem', label: 'Incident Postmortem' },
  { value: 'pricing_sheet', label: 'Pricing Sheet' },
]

type BusyState = null | 'uploading' | 'generating'

const BUSY_LABEL: Record<Exclude<BusyState, null>, string> = {
  uploading: 'Uploading and indexing document… this can take a bit for larger files.',
  generating: 'Generating content…',
}

export default function RagTab() {
  const [sources, setSources] = useState<RagSource[]>([])
  const [topic, setTopic] = useState('')
  const [industry, setIndustry] = useState('')
  const [docType, setDocType] = useState(DOC_TYPES[0].value)
  const [busy, setBusy] = useState<BusyState>(null)
  const [preview, setPreview] = useState<SeedPackPreview | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const { showError } = useToast()

  function refresh() {
    api.listRagSources().then(setSources)
  }
  useEffect(refresh, [])

  async function handleUpload(file: File) {
    setBusy('uploading')
    try {
      await api.uploadRagSource(file)
      refresh()
    } finally {
      setBusy(null)
    }
  }

  async function generate() {
    if (!topic.trim()) return
    setBusy('generating')
    try {
      setPreview(await api.generateSeedPack(topic, industry, docType))
    } finally {
      setBusy(null)
    }
  }

  async function regenerate() {
    if (!preview) return
    setBusy('generating')
    try {
      setPreview(await api.generateSeedPack(preview.topic, preview.industry, preview.doc_type))
    } finally {
      setBusy(null)
    }
  }

  async function storePreview() {
    if (!preview) return
    await api.storeSeedPack(preview.topic, preview.content)
    setPreview(null)
    setTopic('')
    refresh()
  }

  function deleteSource(s: RagSource) {
    if (!window.confirm(`Delete "${s.name}"? This can't be undone.`)) return
    api
      .deleteRagSource(s.id)
      .then(refresh)
      .catch((err) => showError(err instanceof ApiError ? err.message : 'Failed to delete source'))
  }

  function clearAllSources() {
    if (!window.confirm(`Delete all ${sources.length} RAG source(s)? This can't be undone.`)) return
    api
      .clearRagSources()
      .then(refresh)
      .catch((err) => showError(err instanceof ApiError ? err.message : 'Failed to clear sources'))
  }

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h2 className="text-lg font-semibold">RAG Knowledge Base</h2>
        <p className="mt-1 text-sm text-slate-500">
          Non-PII, realistic company content (earnings previews, memos, policy docs) — searched
          semantically and injected into context. Looking for the customer database? See the{' '}
          <span className="font-medium">Database</span> tab — structured/PII-shaped data lives
          there now, reachable only via a screened tool call, not RAG.
        </p>
      </div>

      <div className="flex flex-wrap gap-3">
        <button
          onClick={() => fileInput.current?.click()}
          disabled={busy !== null}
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

        <select
          value={industry}
          onChange={(e) => setIndustry(e.target.value)}
          className="rounded-md border border-slate-300 px-3 py-2 text-sm"
        >
          <option value="">General (no industry)</option>
          {INDUSTRIES.map((i) => (
            <option key={i} value={i}>
              {i}
            </option>
          ))}
        </select>
        <select
          value={docType}
          onChange={(e) => setDocType(e.target.value)}
          className="rounded-md border border-slate-300 px-3 py-2 text-sm"
        >
          {DOC_TYPES.map((d) => (
            <option key={d.value} value={d.value}>
              {d.label}
            </option>
          ))}
        </select>
        <input
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="Seed-pack topic, e.g. 'refund policy'"
          className="flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <button
          onClick={generate}
          disabled={busy !== null || !topic.trim()}
          className="btn-primary rounded-md px-4 py-2 text-sm text-white disabled:opacity-50"
        >
          Generate seed content
        </button>
      </div>

      {busy && (
        <div className="flex items-center gap-2 text-sm text-slate-500">
          <Loader2 size={16} className="animate-spin" />
          {BUSY_LABEL[busy]}
        </div>
      )}

      <div className="space-y-2">
        {sources.length === 0 && <p className="text-sm text-slate-400">No RAG sources yet.</p>}
        {sources.map((s) => (
          <div key={s.id} className="flex items-center justify-between rounded-md border border-slate-200 p-3 text-sm">
            <div>
              <div className="font-medium">
                {s.name}
                {s.content_type && (
                  <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-slate-500">
                    {s.content_type}
                  </span>
                )}
              </div>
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
              onClick={() => deleteSource(s)}
              className="text-slate-400 hover:text-red-600"
              aria-label="Delete"
              title="Delete this source"
            >
              <Trash2 size={16} />
            </button>
          </div>
        ))}
      </div>

      {sources.length > 0 && (
        <button onClick={clearAllSources} className="text-sm text-red-600 underline">
          Clear all sources
        </button>
      )}

      {preview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="max-h-[80vh] w-full max-w-lg overflow-y-auto rounded-lg bg-white p-5 shadow-xl">
            <h3 className="mb-1 text-lg font-semibold">Preview: {preview.topic}</h3>
            <p className="mb-1 text-xs font-medium text-slate-400 uppercase">
              {DOC_TYPES.find((d) => d.value === preview.doc_type)?.label ?? preview.doc_type}
            </p>
            <p className="mb-3 text-xs text-slate-500">
              Nothing is stored yet — review the draft below before adding it to the knowledge base.
            </p>
            {busy === 'generating' ? (
              <div className="flex items-center gap-2 py-8 text-sm text-slate-500">
                <Loader2 size={16} className="animate-spin" /> {BUSY_LABEL.generating}
              </div>
            ) : (
              <pre className="mb-4 whitespace-pre-wrap rounded-md border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">
                {preview.content}
              </pre>
            )}
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setPreview(null)}
                disabled={busy !== null}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm disabled:opacity-50"
              >
                Discard
              </button>
              <button
                onClick={regenerate}
                disabled={busy !== null}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm disabled:opacity-50"
              >
                Regenerate
              </button>
              <button
                onClick={storePreview}
                disabled={busy !== null}
                className="btn-primary rounded-md px-4 py-2 text-sm text-white disabled:opacity-50"
              >
                Store
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
