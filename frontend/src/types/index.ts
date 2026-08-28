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
  session_idle_timeout_minutes: number
}

export interface RagSource {
  id: number
  name: string
  source_type: string
  original_filename: string | null
  chunks_count: number
  scan_status: string
  created_at: string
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
}
