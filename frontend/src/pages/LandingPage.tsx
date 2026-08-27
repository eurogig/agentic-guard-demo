import { useEffect, useState } from 'react'
import ChatWidget from '../components/ChatWidget'
import { api } from '../services/api'
import type { Branding } from '../types'

export default function LandingPage() {
  const [branding, setBranding] = useState<Branding | null>(null)

  useEffect(() => {
    api
      .getBranding()
      .then((b) => {
        setBranding(b)
        document.body.className = `theme-${b.theme}`
      })
      .catch(() => setBranding(null))
  }, [])

  return (
    <div className="min-h-screen">
      <header className="flex items-center justify-between px-8 py-6">
        <div className="flex items-center gap-2">
          {branding?.logo_url && <img src={branding.logo_url} alt="logo" className="h-8" />}
          <span className="text-lg font-semibold">{branding?.business_name ?? 'Loading…'}</span>
        </div>
      </header>

      <main className="mx-auto max-w-3xl px-8 py-20 text-center">
        <h1 className="text-4xl font-bold tracking-tight text-slate-900">
          {branding?.business_name ?? 'Agentic Guard Demo'}
        </h1>
        <p className="mt-4 text-lg text-slate-600">{branding?.tagline}</p>
        {branding?.hero_text && <p className="mx-auto mt-6 max-w-xl text-slate-500">{branding.hero_text}</p>}
        {branding?.hero_image_url && (
          <img src={branding.hero_image_url} alt="" className="mx-auto mt-10 max-h-80 rounded-lg shadow" />
        )}
      </main>

      <ChatWidget />
    </div>
  )
}
