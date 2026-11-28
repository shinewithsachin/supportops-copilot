export type Role = "owner" | "admin" | "agent";

export interface Me {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  tenant_id: string;
  tenant_name: string;
  tenant_slug: string;
}

export interface TenantSettings {
  welcome_message: string;
  brand_color: string;
  refund_window_days: number;
  support_hours: string | null;
  whatsapp: string | null;
}

export interface Tenant {
  id: string;
  name: string;
  slug: string;
  widget_key: string;
  settings: TenantSettings;
  created_at: string;
}

export interface TeamMember {
  id: string;
  email: string;
  full_name: string;
  role: Role;
}

export interface Source {
  title: string;
  document_id?: string;
  score?: number;
}

export interface Message {
  id: string;
  role: "customer" | "assistant" | "human_agent";
  content: string;
  tools_used: string[];
  sources: Source[];
  run_id?: string | null;
  model?: string | null;
  latency_ms?: number | null;
  input_tokens?: number;
  output_tokens?: number;
  guardrail_flag?: string | null;
  feedback_score: number | null;
  feedback_comment?: string | null;
  created_at: string;
}

export type ConversationStatus = "open" | "escalated" | "resolved";

export interface Conversation {
  id: string;
  channel: string;
  status: ConversationStatus;
  customer_name: string | null;
  customer_contact: string | null;
  started_at: string;
  last_message_at: string;
  message_count: number;
  last_message: string | null;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

export interface PolicyCheck {
  check: string;
  passed: boolean;
  detail: string;
}

export interface Refund {
  id: string;
  reference: string;
  order_number: string;
  customer_name: string;
  conversation_id: string | null;
  reason: string;
  video_confirmed: boolean;
  requested_amount: string;
  approved_amount: string | null;
  status: "pending_review" | "approved" | "rejected";
  policy_check: { passed?: boolean; checks?: PolicyCheck[]; recommendation?: string };
  decision_note: string | null;
  created_at: string;
  decided_at: string | null;
}

export interface Ticket {
  id: string;
  reference: string;
  conversation_id: string | null;
  subject: string;
  summary: string;
  priority: "low" | "normal" | "high";
  status: "open" | "in_progress" | "closed";
  created_at: string;
  updated_at: string;
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  source: string;
  chunk_count: number;
  embedding_model: string;
  created_at: string;
}

export interface SearchHit {
  title: string;
  content: string;
  score: number;
  vector_rank: number | null;
  keyword_rank: number | null;
}

export interface Order {
  id: string;
  order_number: string;
  customer_name: string;
  customer_phone: string;
  items: { name: string; qty: number }[];
  total_amount: string;
  status: string;
  carrier: string | null;
  tracking_number: string | null;
  placed_at: string;
  shipped_at: string | null;
  delivered_at: string | null;
}

export interface Analytics {
  period_days: number;
  conversations: number;
  customer_messages: number;
  ai_replies: number;
  ai_resolution_rate: number;
  escalated_conversations: number;
  pending_refunds: number;
  open_tickets: number;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  helpful_rate: number | null;
  feedback_count: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  guardrail_blocks: number;
  tool_usage: Record<string, number>;
  daily: { day: string; customer_messages: number; conversations: number }[];
  tracing_enabled: boolean;
  langsmith_project: string | null;
}

export interface WidgetConfig {
  business_name: string;
  welcome_message: string;
  brand_color: string;
}

export interface Health {
  status: string;
  vector_backend: string;
  llm: string;
  embeddings: string;
  tracing: boolean;
}
