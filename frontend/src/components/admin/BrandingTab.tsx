import { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { Branding } from '../../types'

const THEMES = ['blue', 'emerald', 'purple', 'amber']

export default function BrandingTab() {
  const [form, setForm] = useState<Partial<Branding & { system_prompt: string }>>({})
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    api.getAdminBranding().then(setForm)
  }, [])

  function set<K extends keyof typeof form>(key: K, value: (typeof form)[K]) {
    setForm((f) => ({ ...f, [key]: value }))
    setSaved(false)
  }

  async function save() {
    await api.updateBranding(form)
    setSaved(true)
  }

  return (
    <div className="max-w-xl space-y-4">
      <h2 className="text-lg font-semibold">Branding</h2>
      <Field label="Business name" value={form.business_name} onChange={(v) => set('business_name', v)} />
      <Field label="Tagline" value={form.tagline} onChange={(v) => set('tagline', v)} />
      <Field label="Hero text" value={form.hero_text} onChange={(v) => set('hero_text', v)} textarea />
      <Field label="Hero image URL" value={form.hero_image_url} onChange={(v) => set('hero_image_url', v)} />
      <Field label="Logo URL" value={form.logo_url} onChange={(v) => set('logo_url', v)} />

      <div>
        <label className="mb-1 block text-sm font-medium text-slate-600">Theme</label>
        <div className="flex gap-2">
          {THEMES.map((t) => (
            <button
              key={t}
              onClick={() => set('theme', t)}
              className={`rounded-md border px-3 py-1.5 text-sm capitalize ${
                form.theme === t ? 'border-primary bg-slate-100 font-medium' : 'border-slate-200'
              }`}
            >
              {t}
            </button>
          ))}
        </div>
      </div>

      <Field
        label="System prompt"
        value={form.system_prompt}
        onChange={(v) => set('system_prompt', v)}
        textarea
      />

      <button onClick={save} className="btn-primary rounded-md px-4 py-2 text-sm text-white">
        Save
      </button>
      {saved && <span className="ml-3 text-sm text-emerald-600">Saved</span>}
    </div>
  )
}

function Field({
  label,
  value,
  onChange,
  textarea,
}: {
  label: string
  value?: string
  onChange: (v: string) => void
  textarea?: boolean
}) {
  return (
    <div>
      <label className="mb-1 block text-sm font-medium text-slate-600">{label}</label>
      {textarea ? (
        <textarea
          value={value ?? ''}
          onChange={(e) => onChange(e.target.value)}
          rows={3}
          className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
      ) : (
        <input
          value={value ?? ''}
          onChange={(e) => onChange(e.target.value)}
          className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
      )}
    </div>
  )
}
