export interface FeatureItem {
  title: string
  description: string
}

export interface Branding {
  business_name: string
  tagline: string
  hero_text: string
  hero_image_url: string
  logo_url: string
  theme: string
  cta_text: string
  features: FeatureItem[]
}

export interface AgentBehaviorConfig {
  system_prompt: string
  agent_max_iterations: number
  agent_timeout_seconds: number
}

export interface DetectorResult {
  detector_type?: string
  detected?: boolean
  confidence?: string | null
}

export interface GuardrailEvent {
  checkpoint: string
  provider: string
  mode: string
  flagged: boolean
  action: string
  breakdown: DetectorResult[]
}

export interface ToolTrace {
  tool_name: string
  arguments: Record<string, unknown>
  result_text: string
  status: string
  duration_ms: number | null
}

export interface ChatResponse {
  session_id: string
  response: string
  stopped_reason: string
  session_reset: boolean
  guardrail_events: GuardrailEvent[]
  tool_traces: ToolTrace[]
  answered_by_provider?: string | null
  answered_by_model?: string | null
}

export interface DemoPrompt {
  id: number
  title: string
  content: string
  category: string
  tags: string[]
  is_malicious: boolean
  preferred_llm_provider_id?: number | null
  preferred_model?: string | null
  usage_count?: number
}

export interface LlmProviderConfig {
  id: number
  kind: 'direct' | 'gateway'
  provider: string
  nickname: string | null
  base_url: string
  model: string
  temperature: number | null
  extra_json: Record<string, unknown>
  is_active: boolean
  has_api_key: boolean
}

export interface GuardrailConfigOut {
  provider: string
  enabled_checkpoints: string[]
  mode_per_checkpoint: Record<string, string>
  has_lakera_key: boolean
  lakera_project_id: string
  session_idle_timeout_minutes: number
  rag_relevance_gate_enabled: boolean
  rag_relevance_threshold: number
}

export interface RagSource {
  id: number
  name: string
  source_type: string
  original_filename: string | null
  content_type: string | null
  chunks_count: number
  scan_status: string
  created_at: string
}

export interface TableInfo {
  name: string
  row_count: number
}

export interface SeedPackPreview {
  topic: string
  industry: string
  doc_type: string
  content: string
}

export interface ToolCapability {
  tool_name: string
  description: string
  input_schema_json: Record<string, unknown>
}

export interface ToolServer {
  id: number
  name: string
  transport: string
  runtime_backend: string
  enabled: boolean
  isolation_level: string
  live_endpoint: string | null
  capabilities: ToolCapability[]
  last_scanned_at: string | null
}

export const TRANSFER_SECTIONS = [
  'branding',
  'agent_behavior',
  'security',
  'llm_providers',
  'tool_servers',
  'demo_prompts',
] as const
export type TransferSection = (typeof TRANSFER_SECTIONS)[number]

export interface ConfigBundle {
  export_version: number
  sections: Record<string, unknown>
}

export interface SectionReport {
  created: number
  updated: number
  skipped: number
  errors: string[]
}

export type ImportReport = Partial<Record<TransferSection, SectionReport | null>>
