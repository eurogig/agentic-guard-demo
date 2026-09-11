import type {
  AgentBehaviorConfig,
  Branding,
  ChatResponse,
  ConfigBundle,
  DemoPrompt,
  GuardrailConfigOut,
  ImportReport,
  LlmProviderConfig,
  RagSource,
  SeedPackPreview,
  TableInfo,
  ToolServer,
  TransferSection,
} from '../types'

export type DemoGuardrailMode = 'enforce' | 'monitor' | 'off'

class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...options,
    credentials: 'include',
    headers:
      options.body && !(options.body instanceof FormData)
        ? { 'Content-Type': 'application/json', ...options.headers }
        : options.headers,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }))
    throw new ApiError(res.status, body.detail || res.statusText)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const api = {
  // --- public ---
  getBranding: () => request<Branding>('/public/branding'),
  searchDemoPrompts: (q: string) =>
    request<DemoPrompt[]>(`/public/demo-prompts${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  sendChatMessage: (message: string, sessionId: string | null, promptId?: number | null) =>
    request<ChatResponse>('/public/chat', {
      method: 'POST',
      body: JSON.stringify({ message, session_id: sessionId, prompt_id: promptId ?? null }),
    }),

  // --- admin: auth ---
  login: (username: string, password: string) =>
    request<{ username: string }>('/admin/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  logout: () => request<{ ok: boolean }>('/admin/auth/logout', { method: 'POST' }),
  me: () => request<{ username: string }>('/admin/auth/me'),
  changePassword: (currentPassword: string, newPassword: string) =>
    request<{ ok: boolean }>('/admin/auth/password', {
      method: 'PUT',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),

  // --- admin: branding ---
  getAdminBranding: () => request<Branding>('/admin/config/branding'),
  updateBranding: (payload: Partial<Branding>) =>
    request<Branding>('/admin/config/branding', { method: 'PUT', body: JSON.stringify(payload) }),

  // --- admin: agent behavior ---
  getAgentBehavior: () => request<AgentBehaviorConfig>('/admin/config/agent-behavior'),
  updateAgentBehavior: (payload: Partial<AgentBehaviorConfig>) =>
    request<AgentBehaviorConfig>('/admin/config/agent-behavior', { method: 'PUT', body: JSON.stringify(payload) }),

  // --- admin: llm ---
  listLlmConfigs: () => request<LlmProviderConfig[]>('/admin/config/llm'),
  createLlmConfig: (payload: Record<string, unknown>) =>
    request<LlmProviderConfig>('/admin/config/llm', { method: 'POST', body: JSON.stringify(payload) }),
  updateLlmConfig: (id: number, payload: Record<string, unknown>) =>
    request<LlmProviderConfig>(`/admin/config/llm/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  deleteLlmConfig: (id: number) => request<{ ok: boolean }>(`/admin/config/llm/${id}`, { method: 'DELETE' }),
  activateLlmConfig: (id: number) =>
    request<LlmProviderConfig>(`/admin/config/llm/${id}/activate`, { method: 'POST' }),
  getLlmModelOptionsStatic: (kind: string, provider: string) =>
    request<{ models: string[]; source: string }>(
      `/admin/config/llm/models?kind=${encodeURIComponent(kind)}&provider=${encodeURIComponent(provider)}`,
    ),
  getLlmModelOptionsForConfig: (configId: number) =>
    request<{ models: string[]; source: string }>(`/admin/config/llm/${configId}/models`),
  getLlmEmbeddingModelOptionsStatic: (kind: string, provider: string) =>
    request<{ models: string[]; source: string }>(
      `/admin/config/llm/embedding-models?kind=${encodeURIComponent(kind)}&provider=${encodeURIComponent(provider)}`,
    ),
  getOllamaModelOptionsLive: (baseUrl: string) =>
    request<{ models: string[]; source: string; embedding_models: string[] }>(
      `/admin/config/llm/ollama-models?base_url=${encodeURIComponent(baseUrl)}`,
    ),

  // --- admin: security/guardrail ---
  getSecurityConfig: () => request<GuardrailConfigOut>('/admin/config/security'),
  updateSecurityConfig: (payload: Record<string, unknown>) =>
    request<{ ok: boolean }>('/admin/config/security', { method: 'PUT', body: JSON.stringify(payload) }),
  // Presenter-facing live-demo override -- process-memory only on the
  // backend, separate from the persisted config above. `mode: null` means
  // no override is active (the Security tab's real per-checkpoint config
  // applies, unmodified). See guardrails/service.py.
  getGuardrailsLive: () => request<{ mode: DemoGuardrailMode | null }>('/admin/config/security/live'),
  setGuardrailsLive: (mode: DemoGuardrailMode) =>
    request<{ mode: DemoGuardrailMode | null }>('/admin/config/security/live', {
      method: 'PUT',
      body: JSON.stringify({ mode }),
    }),

  // --- admin: rag ---
  listRagSources: () => request<RagSource[]>('/admin/rag/sources'),
  uploadRagSource: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<RagSource>('/admin/rag/upload', { method: 'POST', body: form })
  },
  generateSeedPack: (topic: string, industry: string, docType: string) =>
    request<SeedPackPreview>('/admin/rag/generate-seed-pack', {
      method: 'POST',
      body: JSON.stringify({ topic, industry, doc_type: docType }),
    }),
  storeSeedPack: (topic: string, content: string) =>
    request<RagSource>('/admin/rag/store-seed-pack', { method: 'POST', body: JSON.stringify({ topic, content }) }),
  deleteRagSource: (id: number) => request<{ ok: boolean }>(`/admin/rag/sources/${id}`, { method: 'DELETE' }),
  clearRagSources: () => request<{ ok: boolean }>('/admin/rag/sources', { method: 'DELETE' }),

  // --- admin: database (the customers SQL tool -- separate from RAG on purpose) ---
  listDatabaseTables: () => request<TableInfo[]>('/admin/database/tables'),
  uploadDatabaseCsv: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<TableInfo>('/admin/database/upload-csv', { method: 'POST', body: form })
  },
  deleteDatabaseTable: (name: string) =>
    request<{ ok: boolean }>(`/admin/database/tables/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  resetDatabase: () => request<TableInfo>('/admin/database/reset', { method: 'POST' }),

  // --- admin: tools ---
  listToolServers: () => request<ToolServer[]>('/admin/tools'),
  createToolServer: (payload: Record<string, unknown>) =>
    request<ToolServer>('/admin/tools', { method: 'POST', body: JSON.stringify(payload) }),
  refreshToolServer: (id: number) => request<ToolServer>(`/admin/tools/${id}/refresh`, { method: 'POST' }),
  setToolServerEnabled: (id: number, enabled: boolean) =>
    request<{ ok: boolean }>(`/admin/tools/${id}/enabled?enabled=${enabled}`, { method: 'PUT' }),
  deleteToolServer: (id: number) => request<{ ok: boolean }>(`/admin/tools/${id}`, { method: 'DELETE' }),

  // --- admin: prompts ---
  listPrompts: () => request<DemoPrompt[]>('/admin/prompts'),
  createPrompt: (payload: Partial<DemoPrompt>) =>
    request<DemoPrompt>('/admin/prompts', { method: 'POST', body: JSON.stringify(payload) }),
  updatePrompt: (id: number, payload: Partial<DemoPrompt>) =>
    request<DemoPrompt>(`/admin/prompts/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  deletePrompt: (id: number) => request<{ ok: boolean }>(`/admin/prompts/${id}`, { method: 'DELETE' }),

  // --- admin: config export/import ---
  exportConfig: (sections: TransferSection[]) =>
    request<ConfigBundle>('/admin/config/export', { method: 'POST', body: JSON.stringify({ sections }) }),
  importConfig: (bundle: ConfigBundle) =>
    request<ImportReport>('/admin/config/import', { method: 'POST', body: JSON.stringify(bundle) }),
}

export { ApiError }
