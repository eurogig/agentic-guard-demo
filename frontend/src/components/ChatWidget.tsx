import { AlertTriangle, MessageCircle, RotateCcw, Send, Shield, ShieldAlert, ShieldCheck, ShieldOff, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, type DemoGuardrailMode } from '../services/api'
import type { ChatResponse, DemoPrompt } from '../types'
import GuardrailOverlay from './GuardrailOverlay'

function sentWithGuardrailsOff(result: ChatResponse): boolean {
  return result.guardrail_events.length > 0 && result.guardrail_events.every((e) => e.action === 'disabled_for_demo')
}

const DEMO_MODE_OPTIONS: { value: DemoGuardrailMode; label: string; hint: string; icon: typeof ShieldCheck }[] = [
  { value: 'enforce', label: 'Enforce', hint: 'Flagged content is blocked', icon: ShieldCheck },
  { value: 'monitor', label: 'Monitor', hint: 'Flagged content is logged, not blocked', icon: ShieldAlert },
  { value: 'off', label: 'Off', hint: 'Nothing is screened at all', icon: ShieldOff },
]

interface Message {
  role: 'user' | 'assistant' | 'system'
  content: string
  result?: ChatResponse
}

// A gentle "still working" affordance shown while a turn is in flight. The
// /chat request is a single blocking round trip -- the browser gets nothing
// back until the whole agent loop (think -> tools -> guardrails -> reply)
// finishes -- so these phases advance on a timer, they are NOT wired to real
// backend events. Phrased as reassurance, not a claim about exactly which
// step is running, and clamped on the last phase rather than looping so a
// long turn reads as "still finishing" instead of starting over. If we ever
// want these to track actual tool calls, that needs streaming (SSE) from the
// agent loop, not a bigger timer.
const THINKING_PHASES = ['Thinking…', 'Consulting internal systems…', 'Reviewing what came back…', 'Composing a reply…']
const THINKING_PHASE_MS = 1800

const SESSION_STORAGE_KEY = 'agd_chat_session_id'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export default function ChatWidget({ open, onOpenChange }: Props) {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [thinkingPhase, setThinkingPhase] = useState(0)
  const [suggestions, setSuggestions] = useState<DemoPrompt[]>([])
  const [overlayFor, setOverlayFor] = useState<ChatResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  // isAdmin is only ever true for a presenter who's already logged into
  // /admin in this same browser -- a real visitor never holds that session
  // cookie, so this control (and the live-demo override it changes) simply
  // doesn't exist for them. See guardrails/service.py's module docstring
  // for the backend half of this. demoMode is kept separate from isAdmin:
  // null legitimately means "no override active, the Security tab's real
  // per-checkpoint config applies" -- not "not logged in."
  const [isAdmin, setIsAdmin] = useState(false)
  const [demoMode, setDemoMode] = useState<DemoGuardrailMode | null>(null)
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  const sessionId = useRef<string | null>(sessionStorage.getItem(SESSION_STORAGE_KEY))
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    api
      .me()
      .then(() => {
        setIsAdmin(true)
        return api.getGuardrailsLive()
      })
      .then((r) => setDemoMode(r.mode))
      .catch(() => {}) // not logged in here -- isAdmin stays false, control stays hidden
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
    // `sending` is a dep too so the thinking indicator scrolls into view the
    // moment it appears, not only when the next message lands.
  }, [messages, sending])

  useEffect(() => {
    if (!menuOpen) return
    function onClickOutside(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenuOpen(false)
    }
    document.addEventListener('mousedown', onClickOutside)
    return () => document.removeEventListener('mousedown', onClickOutside)
  }, [menuOpen])

  function selectDemoMode(mode: DemoGuardrailMode) {
    setMenuOpen(false)
    if (mode === demoMode) return
    const previous = demoMode
    setDemoMode(mode) // optimistic -- this is a live-demo control, it should feel instant
    api.setGuardrailsLive(mode).catch(() => setDemoMode(previous))
  }

  useEffect(() => {
    if (!input.trim()) {
      setSuggestions([])
      return
    }
    const handle = setTimeout(() => {
      api
        .searchDemoPrompts(input)
        .then(setSuggestions)
        .catch(() => setSuggestions([]))
    }, 200)
    return () => clearTimeout(handle)
  }, [input])

  useEffect(() => {
    if (!sending) return
    setThinkingPhase(0)
    const timer = setInterval(
      () => setThinkingPhase((p) => Math.min(p + 1, THINKING_PHASES.length - 1)),
      THINKING_PHASE_MS,
    )
    return () => clearInterval(timer)
  }, [sending])

  async function send(message: string, promptId?: number) {
    if (!message.trim() || sending) return
    setError(null)
    setMessages((prev) => [...prev, { role: 'user', content: message }])
    setInput('')
    setSuggestions([])
    setSending(true)
    try {
      const result = await api.sendChatMessage(message, sessionId.current, promptId)
      sessionId.current = result.session_id
      sessionStorage.setItem(SESSION_STORAGE_KEY, result.session_id)
      setMessages((prev) => [
        ...prev,
        ...(result.session_reset
          ? [{ role: 'system' as const, content: 'Started a new conversation — the previous one had been idle too long.' }]
          : []),
        { role: 'assistant', content: result.response, result },
      ])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong')
    } finally {
      setSending(false)
    }
  }

  function newConversation() {
    sessionId.current = null
    sessionStorage.removeItem(SESSION_STORAGE_KEY)
    setMessages([])
    setError(null)
  }

  if (!open) {
    return (
      <button
        onClick={() => onOpenChange(true)}
        className="btn-primary fixed right-6 bottom-6 z-40 flex h-14 w-14 items-center justify-center rounded-full text-white shadow-lg transition-transform hover:scale-105"
        aria-label="Open chat"
      >
        <MessageCircle size={26} />
      </button>
    )
  }

  return (
    <div
      className={`fixed right-6 bottom-6 z-40 flex h-[32rem] w-96 flex-col overflow-hidden rounded-xl border bg-white shadow-2xl transition-colors ${
        demoMode === 'off' ? 'border-amber-400' : 'border-slate-200'
      }`}
    >
      <div
        className={`flex items-center justify-between px-4 py-3 text-white transition-colors ${
          demoMode === 'off' ? 'bg-amber-600' : 'btn-primary'
        }`}
      >
        <span className="font-medium">
          Ask our assistant
          {demoMode === 'off' && <span className="ml-2 text-xs font-normal text-amber-100">(guardrails off)</span>}
          {demoMode === 'monitor' && <span className="ml-2 text-xs font-normal text-sky-100">(monitor mode)</span>}
        </span>
        <div className="flex items-center gap-3">
          {isAdmin && (
            <div className="relative" ref={menuRef}>
              <button
                onClick={() => setMenuOpen((v) => !v)}
                aria-label="Change guardrail mode for this demo"
                title={demoMode ? `Guardrails: ${demoMode} — click to change` : 'Guardrails: using configured settings — click to override'}
                className="text-white/85 hover:text-white"
              >
                {demoMode === null && <Shield size={16} />}
                {demoMode === 'enforce' && <ShieldCheck size={16} />}
                {demoMode === 'monitor' && <ShieldAlert size={16} />}
                {demoMode === 'off' && <ShieldOff size={16} />}
              </button>
              {menuOpen && (
                <div className="absolute top-full right-0 z-50 mt-2 w-56 rounded-lg border border-slate-200 bg-white py-1 text-slate-700 shadow-xl">
                  {DEMO_MODE_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      onClick={() => selectDemoMode(opt.value)}
                      className={`flex w-full items-start gap-2 px-3 py-2 text-left text-sm hover:bg-slate-50 ${
                        opt.value === demoMode ? 'bg-slate-50 font-medium' : ''
                      }`}
                    >
                      <opt.icon size={15} className="mt-0.5 shrink-0 text-slate-500" />
                      <span>
                        <span className="block">{opt.label}</span>
                        <span className="block text-xs font-normal text-slate-400">{opt.hint}</span>
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
          <button
            onClick={newConversation}
            aria-label="Start a new conversation"
            title="Start a new conversation"
            disabled={messages.length === 0}
            className="disabled:opacity-40"
          >
            <RotateCcw size={16} />
          </button>
          <button onClick={() => onOpenChange(false)} aria-label="Close chat">
            <X size={18} />
          </button>
        </div>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-3">
        {messages.length === 0 && (
          <p className="mt-4 text-center text-sm text-slate-400">
            Ask a question, or try one of the suggested prompts as you type.
          </p>
        )}
        {messages.map((m, i) =>
          m.role === 'system' ? (
            <div key={i} className="flex justify-center">
              <span className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-500">{m.content}</span>
            </div>
          ) : (
            <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div
                className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${
                  m.role === 'user' ? 'btn-primary text-white' : 'bg-slate-100 text-slate-800'
                }`}
              >
                <p className="whitespace-pre-wrap">{m.content}</p>
                {m.result && (
                  <div className="mt-1 flex items-center gap-2">
                    <button
                      onClick={() => setOverlayFor(m.result!)}
                      className="flex items-center gap-1 text-xs text-slate-500 underline hover:text-slate-700"
                    >
                      <ShieldCheck size={12} />
                      {m.result.guardrail_events.some((e) => e.flagged) ? 'flagged content — details' : 'view trace'}
                    </button>
                    {sentWithGuardrailsOff(m.result) && (
                      <span className="flex items-center gap-1 text-xs text-amber-600">
                        <ShieldOff size={12} /> guardrails off
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>
          ),
        )}
        {sending && (
          <div className="flex items-center gap-2 text-xs text-slate-500" role="status" aria-live="polite">
            <span className="flex gap-1" aria-hidden="true">
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.3s]" />
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.15s]" />
              <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400" />
            </span>
            {THINKING_PHASES[thinkingPhase]}
          </div>
        )}
        {error && (
          <div className="flex items-center gap-1 rounded bg-red-50 p-2 text-xs text-red-700">
            <AlertTriangle size={14} /> {error}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {suggestions.length > 0 && (
        <div className="max-h-32 overflow-y-auto border-t border-slate-100 bg-slate-50">
          {suggestions.map((s) => (
            <button
              key={s.id}
              onClick={() => send(s.content, s.id)}
              className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-slate-100"
            >
              {s.is_malicious && <span title="Adversarial demo prompt">⚠️</span>}
              <span className="truncate">{s.title} → to complete</span>
            </button>
          ))}
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault()
          send(input)
        }}
        className="flex items-center gap-2 border-t border-slate-200 p-2"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type a message…"
          className="flex-1 rounded-md border border-slate-200 px-3 py-2 text-sm focus:border-primary focus:outline-none"
          disabled={sending}
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="btn-primary flex h-9 w-9 items-center justify-center rounded-md text-white disabled:opacity-50"
          aria-label="Send"
        >
          <Send size={16} />
        </button>
      </form>

      {overlayFor && (
        <GuardrailOverlay
          events={overlayFor.guardrail_events}
          toolTraces={overlayFor.tool_traces}
          answeredByProvider={overlayFor.answered_by_provider}
          answeredByModel={overlayFor.answered_by_model}
          onClose={() => setOverlayFor(null)}
        />
      )}
    </div>
  )
}
