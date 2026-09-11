import { LogOut } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import ErrorBoundary from '../components/ErrorBoundary'
import { ToastProvider } from '../components/Toast'
import AgentBehaviorTab from '../components/admin/AgentBehaviorTab'
import BrandingTab from '../components/admin/BrandingTab'
import ChangePasswordForm from '../components/admin/ChangePasswordForm'
import DatabaseTab from '../components/admin/DatabaseTab'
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
  { key: 'database', label: 'Database', component: DatabaseTab },
  { key: 'tools', label: 'Tools', component: ToolsTab },
  { key: 'security', label: 'Security', component: SecurityTab },
  { key: 'prompts', label: 'Prompts', component: PromptsTab },
  { key: 'transfer', label: 'Import / Export', component: TransferTab },
] as const

type TabKey = (typeof TABS)[number]['key']

// Purely a rendering/grouping concern for the sidebar -- TABS above stays
// the single source of truth for key -> {label, component}. Setup and
// Import/Export are pinned outside any group: neither is a "config domain"
// so much as an entry/exit point for the whole console.
const NAV_GROUPS: { heading: string; keys: TabKey[] }[] = [
  { heading: 'Content', keys: ['branding', 'rag', 'database', 'prompts'] },
  { heading: 'Behavior & Safety', keys: ['agent-behavior', 'security'] },
  { heading: 'Infrastructure', keys: ['llm', 'tools'] },
]

interface Badges {
  llm: boolean
  rag: boolean
  prompts: boolean
  tools: boolean
  security: boolean
}

// Only tabs where "configured" is objectively knowable get a dot -- Branding
// and Agent Behavior always have valid non-empty defaults, so a dot there
// would be a fake signal rather than a real one.
const DOT_FOR: Partial<Record<TabKey, keyof Badges>> = {
  llm: 'llm',
  rag: 'rag',
  prompts: 'prompts',
  tools: 'tools',
  security: 'security',
}

function NavButton({
  tabKey,
  activeTab,
  onSelect,
  badges,
}: {
  tabKey: TabKey
  activeTab: TabKey
  onSelect: (k: TabKey) => void
  badges: Badges
}) {
  const t = TABS.find((x) => x.key === tabKey)!
  const dotKey = DOT_FOR[tabKey]
  const isActive = activeTab === tabKey
  return (
    <button
      onClick={() => onSelect(tabKey)}
      className={`flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-sm ${
        isActive ? 'btn-primary text-white' : 'text-slate-600 hover:bg-slate-100'
      }`}
    >
      <span>{t.label}</span>
      {dotKey && (
        <span
          title={badges[dotKey] ? 'Configured' : 'Not configured yet'}
          className={`h-2 w-2 shrink-0 rounded-full ${
            badges[dotKey] ? 'bg-emerald-400' : isActive ? 'bg-white/40' : 'bg-slate-200'
          }`}
        />
      )}
    </button>
  )
}

function NavGroup({
  heading,
  keys,
  activeTab,
  onSelect,
  badges,
}: {
  heading: string
  keys: TabKey[]
  activeTab: TabKey
  onSelect: (k: TabKey) => void
  badges: Badges
}) {
  return (
    <div>
      <h2 className="mb-1 px-3 text-xs font-semibold tracking-wide text-slate-400 uppercase">{heading}</h2>
      <div className="space-y-1">
        {keys.map((k) => (
          <NavButton key={k} tabKey={k} activeTab={activeTab} onSelect={onSelect} badges={badges} />
        ))}
      </div>
    </div>
  )
}

export default function AdminConsole() {
  const [authState, setAuthState] = useState<'checking' | 'ok' | 'denied'>('checking')
  const [username, setUsername] = useState('')
  const [tab, setTab] = useState<TabKey>('setup')
  const [badges, setBadges] = useState<Badges>({ llm: false, rag: false, prompts: false, tools: false, security: false })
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

  // Refetched on every tab switch too (cheap GETs) so a dot updates right
  // after e.g. adding the first LLM provider, without needing a full reload.
  useEffect(() => {
    if (authState !== 'ok') return
    api
      .listLlmConfigs()
      .then((cs) => setBadges((b) => ({ ...b, llm: cs.some((c) => c.is_active) })))
      .catch(() => {})
    api
      .listRagSources()
      .then((sources) => setBadges((b) => ({ ...b, rag: sources.length > 0 })))
      .catch(() => {})
    api
      .listPrompts()
      .then((prompts) => setBadges((b) => ({ ...b, prompts: prompts.length > 0 })))
      .catch(() => {})
    api
      .listToolServers()
      .then((servers) => setBadges((b) => ({ ...b, tools: servers.length > 0 })))
      .catch(() => {})
    api
      .getSecurityConfig()
      .then((cfg) => setBadges((b) => ({ ...b, security: cfg.provider !== 'none' })))
      .catch(() => {})
  }, [authState, tab])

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
            <NavButton tabKey="setup" activeTab={tab} onSelect={setTab} badges={badges} />
          </nav>

          <hr className="my-3 border-slate-100" />

          <nav className="space-y-4">
            {NAV_GROUPS.map((g) => (
              <NavGroup key={g.heading} heading={g.heading} keys={g.keys} activeTab={tab} onSelect={setTab} badges={badges} />
            ))}
          </nav>

          <hr className="my-3 border-slate-100" />

          <nav className="space-y-1">
            <NavButton tabKey="transfer" activeTab={tab} onSelect={setTab} badges={badges} />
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
