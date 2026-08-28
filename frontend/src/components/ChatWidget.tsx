import { AlertTriangle, MessageCircle, RotateCcw, Send, ShieldCheck, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../services/api'
import type { ChatResponse, DemoPrompt } from '../types'
import GuardrailOverlay from './GuardrailOverlay'

interface Message {
  role: 'user' | 'assistant' | 'system'
  content: string
  result?: ChatResponse
}

const SESSION_STORAGE_KEY = 'agd_chat_session_id'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export default function ChatWidget({ open, onOpenChange }: Props) {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [suggestions, setSuggestions] = useState<DemoPrompt[]>([])
  const [overlayFor, setOverlayFor] = useState<ChatResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const sessionId = useRef<string | null>(sessionStorage.getItem(SESSION_STORAGE_KEY))
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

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
    <div className="fixed right-6 bottom-6 z-40 flex h-[32rem] w-96 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl">
      <div className="btn-primary flex items-center justify-between px-4 py-3 text-white">
        <span className="font-medium">Ask our assistant</span>
        <div className="flex items-center gap-3">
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
                  <button
                    onClick={() => setOverlayFor(m.result!)}
                    className="mt-1 flex items-center gap-1 text-xs text-slate-500 underline hover:text-slate-700"
                  >
                    <ShieldCheck size={12} />
                    {m.result.guardrail_events.some((e) => e.flagged) ? 'flagged content — details' : 'view trace'}
                  </button>
                )}
              </div>
            </div>
          ),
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
