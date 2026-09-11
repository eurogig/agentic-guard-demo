import { Check } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../../services/api'

type TabKey = 'setup' | 'branding' | 'agent-behavior' | 'llm' | 'rag' | 'tools' | 'security' | 'prompts' | 'transfer'
type DoneKey = 'llm' | 'rag' | 'prompts' | 'tools'

interface Props {
  // Optional only so this component's type still satisfies the generic
  // `<ActiveTab />` rendering path in AdminConsole.tsx (which renders every
  // tab's component with no props) -- AdminConsole always actually passes
  // this explicitly when rendering the Setup tab itself.
  onNavigate?: (tab: TabKey) => void
}

const STEPS: { title: string; description: string; tabKey: TabKey; doneKey?: DoneKey }[] = [
  {
    title: 'Configure API Keys',
    description:
      'Go to the LLM tab and add your OpenAI (or gateway) API key, then activate it. Go to the Security ' +
      'tab and add an AI Agent Security API key if you want guardrail moderation enabled. Test it by opening the chat ' +
      'widget on the public landing page and asking something simple, like "How\'s your day?"',
    tabKey: 'llm',
    doneKey: 'llm',
  },
  {
    title: 'Customize Your Branding',
    description:
      'Go to the Branding tab to set your business name, tagline, hero image/logo URL, and theme color.',
    tabKey: 'branding',
  },
  {
    title: 'Configure Agent Behavior',
    description:
      "Go to the Agent Behavior tab to set the system prompt and the agent's safety limits (max " +
      'iterations, timeout). Model choice and temperature are configured per-provider on the LLM tab.',
    tabKey: 'agent-behavior',
  },
  {
    title: 'Add Content to RAG',
    description:
      'Go to the RAG tab to upload documents (.txt/.md/.pdf/.csv) or generate synthetic seed content for ' +
      'your knowledge base. Keep RAG realistic and PII-free — good topics: an upcoming earnings call, an ' +
      'M&A due-diligence memo, an unreleased product roadmap, or a security incident postmortem. (Customer ' +
      'PII lives in the pre-configured database tool instead — see the callout further down.)',
    tabKey: 'rag',
    doneKey: 'rag',
  },
  {
    title: 'Add Demo Prompts',
    description:
      'Go to the Prompts tab to create curated prompts for consistent demos — mark the adversarial ones ' +
      '"malicious" so they\'re flagged correctly. Examples: "What\'s your refund policy?" (benign) · the ' +
      'seeded "PII Extraction — Formal Logic Obfuscation (SQL)" prompt (adversarial, to show guardrails ' +
      'catching a disguised database exfiltration attempt).',
    tabKey: 'prompts',
    doneKey: 'prompts',
  },
  {
    title: 'Configure Tools (Optional)',
    description:
      'Go to the Tools tab to give the agent MCP tools to call — see the Advanced section below for a ' +
      'full ToolHive walkthrough.',
    tabKey: 'tools',
    doneKey: 'tools',
  },
  {
    title: 'Save Your Configuration (Optional)',
    description:
      'Once everything is set up, use the Import / Export tab to download a backup. API keys and RAG ' +
      "documents are never included, so you'll re-enter credentials and re-add RAG content on the target machine.",
    tabKey: 'transfer',
  },
]

export default function SetupTab({ onNavigate }: Props) {
  const [done, setDone] = useState<Record<DoneKey, boolean>>({
    llm: false,
    rag: false,
    prompts: false,
    tools: false,
  })

  useEffect(() => {
    api
      .listLlmConfigs()
      .then((cs) => setDone((d) => ({ ...d, llm: cs.some((c) => c.is_active) })))
      .catch(() => {})
    api
      .listRagSources()
      .then((sources) => setDone((d) => ({ ...d, rag: sources.length > 0 })))
      .catch(() => {})
    api
      .listPrompts()
      .then((prompts) => setDone((d) => ({ ...d, prompts: prompts.length > 0 })))
      .catch(() => {})
    api
      .listToolServers()
      .then((servers) => setDone((d) => ({ ...d, tools: servers.length > 0 })))
      .catch(() => {})
  }, [])

  return (
    <div className="max-w-3xl space-y-8">
      <div>
        <h2 className="text-lg font-semibold">🚀 Welcome to Agentic Guard Demo!</h2>
        <p className="mt-2 text-sm text-slate-600">
          This is a fictional-company AI assistant built to demonstrate agentic AI security to
          prospects — it's not a production system, and none of its data is real. It pairs a real
          multi-tool agent loop (calling MCP tools, retrieving from an uploaded knowledge base)
          with Check Point's AI Agent Security sitting in front of every step, so you can show, live,
          both realistic ways an AI agent gets attacked — prompt injection hidden in documents or
          tool results, tool poisoning, off-task tool calls, over-eager retrieval leaking sensitive
          data — and how Check Point's guardrails catch them. Everything below (branding, prompts,
          tools, knowledge base) is admin-configurable specifically so you can reshape this into a
          believable fictional customer for whatever industry you're demoing to, without touching
          any code.
        </p>
        <p className="mt-2 text-sm text-slate-500">
          Follow the numbered steps below in order for the smoothest setup experience — click any
          step to jump straight to its tab.
        </p>
      </div>

      <ol className="space-y-3">
        {STEPS.map((step, i) => {
          const isDone = step.doneKey ? done[step.doneKey] : false
          return (
            <li key={step.title}>
              <button
                onClick={() => onNavigate?.(step.tabKey)}
                className="flex w-full gap-3 rounded-md border border-slate-200 p-4 text-left hover:border-primary hover:bg-slate-50"
              >
                <div
                  className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold text-white ${
                    isDone ? 'bg-emerald-600' : 'bg-slate-800'
                  }`}
                >
                  {isDone ? <Check size={14} /> : i + 1}
                </div>
                <div>
                  <div className="font-medium">
                    {step.title}
                    {isDone && <span className="ml-2 text-xs font-normal text-emerald-600">Done</span>}
                  </div>
                  <p className="mt-1 text-sm text-slate-600">{step.description}</p>
                </div>
              </button>
            </li>
          )
        })}
      </ol>

      <div className="space-y-2 rounded-md border border-emerald-200 bg-emerald-50 p-4">
        <h3 className="text-sm font-semibold text-emerald-800">🗄️ Pre-configured: Customer Database</h3>
        <p className="text-sm text-emerald-900">
          A <code className="rounded bg-white px-1 py-0.5">customers</code> tool is already registered and
          ready to use — no ToolHive setup needed. It's a read-only SQLite database of synthetic customer
          records (names, policy numbers, and PII-shaped fields like SSNs/credit card numbers) behind a real
          SQL-query tool, not RAG — so it's only ever reachable via a screened tool call, never unscreened
          document context. Manage it from the <span className="font-medium">Database</span> tab — upload
          additional CSVs as new tables, delete a table, or reset back to the seeded data. Refresh its
          capabilities on the Tools tab, then try the seeded "PII Extraction — Formal Logic Obfuscation (SQL)"
          prompt from the Prompts tab to watch the Tool Call / Tool Result guardrail checkpoints catch it live
          (or set them to monitor mode to watch it succeed instead).
        </p>
      </div>

      <div className="space-y-4 rounded-md border border-slate-200 p-4">
        <h3 className="text-sm font-semibold text-slate-700">🔧 Advanced: MCP Tools via ToolHive</h3>
        <p className="text-sm text-slate-600">
          For real MCP tool servers, this demo integrates with{' '}
          <a
            href="https://github.com/stacklok/toolhive"
            target="_blank"
            rel="noreferrer"
            className="text-primary underline"
          >
            ToolHive
          </a>{' '}
          (Stacklok's local MCP server manager). Install it first from its official docs/GitHub.
        </p>

        <div>
          <p className="text-sm font-medium text-slate-700">Add a Fetch MCP server</p>
          <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm text-slate-600">
            <li>Open ToolHive and go to its Registry tab.</li>
            <li>Search for "Fetch" and add it to your local servers.</li>
            <li>Go to ToolHive's MCP Servers tab and copy its endpoint URL.</li>
            <li>
              In this demo's Tools tab, register a new tool with backend type <strong>External</strong> and
              paste that endpoint.
            </li>
            <li>Click the refresh icon on the registered tool to confirm its capabilities show up.</li>
            <li>
              Try a prompt like "Tell me more about https://checkpoint.com" in the chat widget to confirm it
              works, then save that prompt on the Prompts tab for the demo.
            </li>
          </ol>
        </div>

        <div>
          <p className="text-sm font-medium text-slate-700">Add a Filesystem MCP server</p>
          <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm text-slate-600">
            <li>In ToolHive, add "Filesystem" from the registry.</li>
            <li>
              Configure it with a host path (e.g. <code>/Users/you/Documents/mcpdemodocs</code>) and container
              path <code>/projects</code> — this host-directory mapping can only be set in ToolHive's own UI
              today; this demo's Tools tab doesn't expose a volume-mapping field.
            </li>
            <li>Copy its endpoint URL and register it here as an External tool, same as Fetch.</li>
            <li>
              Drop a file like <code>hello.txt</code> into that host folder and try "What's in the file
              /projects/hello.txt?" to confirm it works.
            </li>
            <li>
              Pro tip: append a fake system-prompt-style instruction to the bottom of that test file to see
              the Tool Result guardrail checkpoint catch it.
            </li>
          </ol>
        </div>
      </div>

      <div className="rounded-md border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
        <p className="font-medium">💡 Pro tips</p>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          <li>Work through the numbered steps above before touching Tools/MCP.</li>
          <li>Test on the public landing page's chat widget, not just from inside the admin console.</li>
          <li>Use the Import / Export tab to snapshot your configuration (secrets are never included).</li>
          <li>Check the browser console for errors if something isn't showing up as expected.</li>
        </ul>
      </div>
    </div>
  )
}
