import { useEffect, useState } from 'react'
import Spinner from '../Spinner'
import { useToast } from '../Toast'
import { ApiError, api } from '../../services/api'
import type { Branding, FeatureItem } from '../../types'

const THEMES = ['blue', 'emerald', 'purple', 'amber']

type FormState = Partial<Branding>

export default function BrandingTab() {
  const [form, setForm] = useState<FormState>({})
  const [loading, setLoading] = useState(true)
  const { showSuccess, showError } = useToast()

  useEffect(() => {
    api
      .getAdminBranding()
      .then(setForm)
      .finally(() => setLoading(false))
  }, [])

  function set<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((f) => ({ ...f, [key]: value }))
  }

  function setFeature(index: number, field: keyof FeatureItem, value: string) {
    setForm((f) => {
      const features = [...(f.features ?? [])]
      features[index] = { ...features[index], [field]: value }
      return { ...f, features }
    })
  }

  async function save() {
    try {
      await api.updateBranding(form)
      showSuccess('Branding saved')
    } catch (err) {
      showError(err instanceof ApiError ? err.message : 'Failed to save branding')
    }
  }

  if (loading) return <Spinner label="Loading branding…" />

  return (
    <div className="max-w-xl space-y-8">
      <div className="space-y-4">
        <h2 className="text-lg font-semibold">Branding</h2>
        <Field label="Business name" value={form.business_name} onChange={(v) => set('business_name', v)} />
        <Field label="Tagline (shown as the big hero headline)" value={form.tagline} onChange={(v) => set('tagline', v)} />
        <Field label="Hero text" value={form.hero_text} onChange={(v) => set('hero_text', v)} textarea />
        <Field label="Hero image URL" value={form.hero_image_url} onChange={(v) => set('hero_image_url', v)} />
        <Field label="Logo URL" value={form.logo_url} onChange={(v) => set('logo_url', v)} />
        <Field label="Hero call-to-action button text" value={form.cta_text} onChange={(v) => set('cta_text', v)} />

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
      </div>

      <div className="space-y-3">
        <h3 className="text-sm font-medium text-slate-600">
          Landing page feature triplet (shown below the hero)
        </h3>
        {(form.features ?? []).map((f, i) => (
          <div key={i} className="space-y-2 rounded-md border border-slate-200 p-3">
            <p className="text-xs font-medium text-slate-400">Feature {i + 1}</p>
            <input
              value={f.title}
              onChange={(e) => setFeature(i, 'title', e.target.value)}
              placeholder="Title"
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <textarea
              value={f.description}
              onChange={(e) => setFeature(i, 'description', e.target.value)}
              placeholder="Description"
              rows={2}
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
        ))}
      </div>

      <div>
        <button onClick={save} className="btn-primary rounded-md px-4 py-2 text-sm text-white">
          Save
        </button>
      </div>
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
