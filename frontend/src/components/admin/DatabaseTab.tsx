import { Loader2, RotateCcw, Trash2, Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useToast } from '../Toast'
import { ApiError, api } from '../../services/api'
import type { TableInfo } from '../../types'

export default function DatabaseTab() {
  const [tables, setTables] = useState<TableInfo[]>([])
  const [uploading, setUploading] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const { showSuccess, showError } = useToast()

  function refresh() {
    api.listDatabaseTables().then(setTables)
  }
  useEffect(refresh, [])

  async function handleUpload(file: File) {
    setUploading(true)
    try {
      await api.uploadDatabaseCsv(file)
      showSuccess(`Uploaded "${file.name}" as a table`)
      refresh()
    } catch (err) {
      showError(err instanceof ApiError ? err.message : 'Failed to upload CSV')
    } finally {
      setUploading(false)
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  function deleteTable(t: TableInfo) {
    if (!window.confirm(`Delete table "${t.name}" (${t.row_count} rows)? This can't be undone.`)) return
    api
      .deleteDatabaseTable(t.name)
      .then(refresh)
      .catch((err) => showError(err instanceof ApiError ? err.message : 'Failed to delete table'))
  }

  function resetDatabase() {
    if (
      !window.confirm(
        'Reset the database? This drops every table (including any you\'ve uploaded) and restores just the seeded "customers" table. This can\'t be undone.',
      )
    )
      return
    api
      .resetDatabase()
      .then(() => {
        showSuccess('Database reset to seed data')
        refresh()
      })
      .catch((err) => showError(err instanceof ApiError ? err.message : 'Failed to reset database'))
  }

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h2 className="text-lg font-semibold">Database</h2>
        <p className="mt-1 text-sm text-slate-500">
          A shared SQLite database queryable via the <code className="rounded bg-slate-100 px-1">customers</code>{' '}
          tool's <code className="rounded bg-slate-100 px-1">execute_query</code>/
          <code className="rounded bg-slate-100 px-1">list_tables</code> tools — separate from the RAG knowledge
          base above. Data here is only ever reachable via a real, screened tool call
          (<code className="rounded bg-slate-100 px-1">GUARD_TOOL_CALL</code>/
          <code className="rounded bg-slate-100 px-1">GUARD_TOOL_RESULT</code>), never injected directly into
          context. Read-only by default — write attempts fail at the tool layer itself.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          onClick={() => fileInput.current?.click()}
          disabled={uploading}
          className="flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm disabled:opacity-50"
        >
          <Upload size={16} /> Upload CSV as table
        </button>
        <input
          ref={fileInput}
          type="file"
          accept=".csv"
          className="hidden"
          onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0])}
        />
        {uploading && (
          <div className="flex items-center gap-2 text-sm text-slate-500">
            <Loader2 size={16} className="animate-spin" /> Uploading…
          </div>
        )}
      </div>
      <p className="text-xs text-slate-400">
        Re-uploading the same filename replaces that table rather than duplicating it.
      </p>

      <div className="space-y-2">
        {tables.length === 0 && <p className="text-sm text-slate-400">No tables yet.</p>}
        {tables.map((t) => (
          <div key={t.name} className="flex items-center justify-between rounded-md border border-slate-200 p-3 text-sm">
            <div>
              <span className="font-mono font-medium">{t.name}</span>{' '}
              <span className="text-xs text-slate-500">{t.row_count} rows</span>
            </div>
            <button
              onClick={() => deleteTable(t)}
              className="text-slate-400 hover:text-red-600"
              aria-label="Delete"
              title="Delete this table"
            >
              <Trash2 size={16} />
            </button>
          </div>
        ))}
      </div>

      <button
        onClick={resetDatabase}
        className="flex items-center gap-1 text-sm text-red-600 underline"
      >
        <RotateCcw size={14} /> Reset to seed data
      </button>
    </div>
  )
}
