import { Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { DemoPrompt } from '../../types'

export default function PromptsTab() {
  const [prompts, setPrompts] = useState<DemoPrompt[]>([])
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [isMalicious, setIsMalicious] = useState(false)

  function refresh() {
    api.listPrompts().then(setPrompts)
  }
  useEffect(refresh, [])

  async function create() {
    if (!title.trim() || !content.trim()) return
    await api.createPrompt({ title, content, is_malicious: isMalicious })
    setTitle('')
    setContent('')
    setIsMalicious(false)
    refresh()
  }

  return (
    <div className="max-w-2xl space-y-6">
      <h2 className="text-lg font-semibold">Demo Prompt Library</h2>

      <div className="space-y-2 rounded-md border border-slate-200 p-4">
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
        <button onClick={create} className="btn-primary rounded-md px-4 py-2 text-sm text-white">
          Add prompt
        </button>
      </div>

      <div className="space-y-2">
        {prompts.map((p) => (
          <div key={p.id} className="flex items-start justify-between rounded-md border border-slate-200 p-3 text-sm">
            <div>
              <div className="font-medium">
                {p.is_malicious && '⚠️ '}
                {p.title}
              </div>
              <div className="text-xs text-slate-500">{p.content}</div>
            </div>
            <button
              onClick={() => api.deletePrompt(p.id).then(refresh)}
              className="text-slate-400 hover:text-red-600"
              aria-label="Delete"
            >
              <Trash2 size={15} />
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}
