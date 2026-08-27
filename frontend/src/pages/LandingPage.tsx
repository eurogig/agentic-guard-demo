import { ShieldCheck } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import ChatWidget from '../components/ChatWidget'
import { api } from '../services/api'
import type { Branding } from '../types'

// Decorative-only nav items — this is a demo landing page, not a real
// marketing site, so these don't route anywhere. Unlike the hero copy and
// feature triplet (real content, configurable in the Branding admin tab),
// there's no per-customer value in making a fake nav menu editable.
const NAV_ITEMS = ['Platform', 'Solutions', 'Resources', 'Pricing']

export default function LandingPage() {
  const [branding, setBranding] = useState<Branding | null>(null)
  const [chatOpen, setChatOpen] = useState(false)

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
    <div className="min-h-screen bg-white">
      <header className="border-b border-slate-100">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-8 py-5">
          <div className="flex items-center gap-2">
            {branding?.logo_url ? (
              <img src={branding.logo_url} alt="logo" className="h-8" />
            ) : (
              <ShieldCheck className="text-primary" size={28} />
            )}
            <span className="text-lg font-semibold text-slate-900">{branding?.business_name ?? 'Loading…'}</span>
          </div>
          <nav className="hidden items-center gap-8 md:flex">
            {NAV_ITEMS.map((item) => (
              <span key={item} className="text-sm font-medium text-slate-600 hover:text-slate-900">
                {item}
              </span>
            ))}
          </nav>
          <Link
            to="/admin/login"
            className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:border-slate-400"
          >
            Sign in
          </Link>
        </div>
      </header>

      <main>
        <section className="mx-auto grid max-w-6xl grid-cols-1 items-center gap-12 px-8 py-20 md:grid-cols-2 md:py-28">
          <div>
            <h1 className="text-4xl leading-tight font-bold tracking-tight text-slate-900 md:text-5xl">
              {branding?.tagline || branding?.business_name || 'Agentic Guard Demo'}
            </h1>
            {branding?.hero_text && (
              <p className="mt-6 max-w-lg text-lg text-slate-600">{branding.hero_text}</p>
            )}
            <div className="mt-8 flex items-center gap-4">
              <button
                onClick={() => setChatOpen(true)}
                className="btn-primary rounded-md px-6 py-3 text-sm font-semibold text-white shadow-sm transition-transform hover:scale-[1.02]"
              >
                {branding?.cta_text || 'Talk to an Expert'}
              </button>
            </div>
          </div>

          <div className="flex justify-center md:justify-end">
            {branding?.hero_image_url ? (
              <img
                src={branding.hero_image_url}
                alt=""
                className="max-h-96 w-full max-w-md rounded-xl object-cover shadow-xl"
              />
            ) : (
              <div className="flex h-72 w-full max-w-md items-center justify-center rounded-xl bg-[var(--color-accent)]">
                <ShieldCheck className="text-primary" size={72} strokeWidth={1.25} />
              </div>
            )}
          </div>
        </section>

        {branding && branding.features.length > 0 && (
          <section className="border-t border-slate-100 bg-slate-50">
            <div className="mx-auto grid max-w-6xl grid-cols-1 gap-10 px-8 py-16 md:grid-cols-3">
              {branding.features.map((f) => (
                <div key={f.title}>
                  <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-[var(--color-accent)]">
                    <ShieldCheck className="text-primary" size={20} />
                  </div>
                  <h3 className="font-semibold text-slate-900">{f.title}</h3>
                  <p className="mt-2 text-sm text-slate-600">{f.description}</p>
                </div>
              ))}
            </div>
          </section>
        )}
      </main>

      <ChatWidget open={chatOpen} onOpenChange={setChatOpen} />
    </div>
  )
}
