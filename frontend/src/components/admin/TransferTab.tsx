import { Download, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { api } from '../../services/api'
import { TRANSFER_SECTIONS } from '../../types'
import type { ConfigBundle, ImportReport, TransferSection } from '../../types'

const SECTION_LABELS: Record<TransferSection, string> = {
  branding: 'Branding',
  agent_behavior: 'Agent Behavior',
  security: 'Security / Guardrails',
  llm_providers: 'LLM Providers (settings only — no API keys)',
  tool_servers: 'Tool Servers',
  demo_prompts: 'Demo Prompts',
}

export default function TransferTab() {
  const [sections, setSections] = useState<Set<TransferSection>>(new Set(TRANSFER_SECTIONS))
  const [busy, setBusy] = useState(false)
  const [report, setReport] = useState<ImportReport | null>(null)
  const [importError, setImportError] = useState<string | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  function toggleSection(s: TransferSection) {
    setSections((prev) => {
      const next = new Set(prev)
      if (next.has(s)) next.delete(s)
      else next.add(s)
      return next
    })
  }

  async function handleExport() {
    setBusy(true)
    try {
      const bundle = await api.exportConfig(Array.from(sections))
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'agentic-guard-demo-config.json'
      a.click()
      URL.revokeObjectURL(url)
    } finally {
      setBusy(false)
    }
  }

  async function handleImportFile(file: File) {
    setBusy(true)
    setReport(null)
    setImportError(null)
    try {
      const text = await file.text()
      let bundle: ConfigBundle
      try {
        bundle = JSON.parse(text)
      } catch {
        setImportError('That file is not valid JSON.')
        return
      }
      setReport(await api.importConfig(bundle))
    } catch (err) {
      setImportError(err instanceof Error ? err.message : 'Import failed.')
    } finally {
      setBusy(false)
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  return (
    <div className="max-w-2xl space-y-8">
      <h2 className="text-lg font-semibold">Import / Export</h2>
      <p className="text-sm text-slate-500">
        Move this demo's setup between machines. API keys, the AI Agent Security key, and RAG
        documents/uploads are never included — re-enter credentials and re-upload/generate RAG
        content on the target install.
      </p>

      <div className="space-y-3 rounded-md border border-slate-200 p-4">
        <h3 className="text-sm font-medium text-slate-600">Export</h3>
        <div className="space-y-1">
          {TRANSFER_SECTIONS.map((s) => (
            <label key={s} className="flex items-center gap-2 text-sm text-slate-600">
              <input type="checkbox" checked={sections.has(s)} onChange={() => toggleSection(s)} />
              {SECTION_LABELS[s]}
            </label>
          ))}
        </div>
        <button
          onClick={handleExport}
          disabled={busy || sections.size === 0}
          className="btn-primary flex items-center gap-2 rounded-md px-4 py-2 text-sm text-white disabled:opacity-50"
        >
          <Download size={16} /> Download export
        </button>
      </div>

      <div className="space-y-3 rounded-md border border-slate-200 p-4">
        <h3 className="text-sm font-medium text-slate-600">Import</h3>
        <p className="text-xs text-slate-400">
          Re-running an import updates existing rows in place (matched by title / name / provider)
          instead of duplicating them. Tool servers that already exist are skipped, never
          overwritten. Imported LLM providers always land inactive with no credential — add a key
          and activate them manually.
        </p>
        <button
          onClick={() => fileInput.current?.click()}
          disabled={busy}
          className="flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm disabled:opacity-50"
        >
          <Upload size={16} /> Choose file & import
        </button>
        <input
          ref={fileInput}
          type="file"
          accept=".json,application/json"
          className="hidden"
          onChange={(e) => e.target.files?.[0] && handleImportFile(e.target.files[0])}
        />

        {importError && <p className="text-sm text-red-600">{importError}</p>}

        {report && (
          <div className="space-y-2 text-sm">
            {TRANSFER_SECTIONS.filter((s) => report[s]).map((s) => {
              const r = report[s]!
              return (
                <div key={s} className="rounded border border-slate-200 p-2">
                  <div className="font-medium">{SECTION_LABELS[s]}</div>
                  <div className="text-slate-500">
                    {r.created} created · {r.updated} updated · {r.skipped} skipped
                  </div>
                  {r.errors.length > 0 && (
                    <ul className="mt-1 list-disc pl-4 text-amber-600">
                      {r.errors.map((e, i) => (
                        <li key={i}>{e}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
