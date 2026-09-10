import { LogOut } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import ErrorBoundary from '../components/ErrorBoundary'
import { ToastProvider } from '../components/Toast'
import AgentBehaviorTab from '../components/admin/AgentBehaviorTab'
import BrandingTab from '../components/admin/BrandingTab'
import ChangePasswordForm from '../components/admin/ChangePasswordForm'
import LlmTab from '../components/admin/LlmTab'
import PromptsTab from '../components/admin/PromptsTab'
import RagTab from '../components/admin/RagTab'
import SecurityTab from '../components/admin/SecurityTab'
import SetupTab from '../components/admin/SetupTab'
import ToolsTab from '../components/admin/ToolsTab'
import TransferTab from '../components/admin/TransferTab'
import { api } from '../services/api'

const TABS = [
  { key: 'setup', label: 'Setup', component: SetupTab },
  { key: 'branding', label: 'Branding', component: BrandingTab },
  { key: 'agent-behavior', label: 'Agent Behavior', component: AgentBehaviorTab },
  { key: 'llm', label: 'LLM', component: LlmTab },
  { key: 'rag', label: 'RAG', component: RagTab },
  { key: 'tools', label: 'Tools', component: ToolsTab },
  { key: 'security', label: 'Security', component: SecurityTab },
  { key: 'prompts', label: 'Prompts', component: PromptsTab },
  { key: 'transfer', label: 'Import / Export', component: TransferTab },
] as const

export default function AdminConsole() {
  const [authState, setAuthState] = useState<'checking' | 'ok' | 'denied'>('checking')
  const [username, setUsername] = useState('')
  const [tab, setTab] = useState<(typeof TABS)[number]['key']>('setup')
  const navigate = useNavigate()

  useEffect(() => {
    api
      .me()
      .then((me) => {
        setUsername(me.username)
        setAuthState('ok')
      })
      .catch(() => setAuthState('denied'))
  }, [])

  useEffect(() => {
    if (authState === 'denied') navigate('/admin/login')
  }, [authState, navigate])

  if (authState !== 'ok') {
    return <div className="flex min-h-screen items-center justify-center text-slate-400">Loading…</div>
  }

  const ActiveTab = TABS.find((t) => t.key === tab)!.component

  return (
    <ToastProvider>
      <div className="flex min-h-screen bg-slate-50">
        <aside className="w-56 shrink-0 border-r border-slate-200 bg-white p-4">
          <h1 className="mb-6 text-sm font-semibold text-slate-400 uppercase">Admin Console</h1>
          <nav className="space-y-1">
            {TABS.map((t) => (
              <button
                key={t.key}
                onClick={() => setTab(t.key)}
                className={`block w-full rounded-md px-3 py-2 text-left text-sm ${
                  tab === t.key ? 'btn-primary text-white' : 'text-slate-600 hover:bg-slate-100'
                }`}
              >
                {t.label}
              </button>
            ))}
          </nav>

          <div className="mt-8 border-t border-slate-100 pt-4 text-xs text-slate-400">
            Signed in as <span className="font-medium text-slate-600">{username}</span>
            <button
              onClick={() => api.logout().then(() => navigate('/admin/login'))}
              className="mt-2 flex items-center gap-1 text-slate-500 hover:text-slate-800"
            >
              <LogOut size={14} /> Sign out
            </button>
            <ChangePasswordForm />
          </div>
        </aside>

        <main className="flex-1 p-8">
          <ErrorBoundary key={tab} label={`The "${TABS.find((t) => t.key === tab)!.label}" tab hit an error.`}>
            {tab === 'setup' ? <SetupTab onNavigate={setTab} /> : <ActiveTab />}
          </ErrorBoundary>
        </main>
      </div>
    </ToastProvider>
  )
}
