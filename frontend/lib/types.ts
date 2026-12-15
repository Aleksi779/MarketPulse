export type SourceType = "api" | "html" | "rss" | "demo";
export type Severity = "low" | "medium" | "high" | "critical";

export interface User {
  id: string;
  email: string;
  full_name: string;
  telegram_chat_id?: string | null;
}

export interface Source {
  id: string;
  name: string;
  url: string;
  source_type: SourceType;
  description: string;
  configuration: Record<string, unknown>;
  monitoring_interval: number;
  is_active: boolean;
  last_checked_at?: string | null;
  last_success_at?: string | null;
  last_execution_status: string;
  last_failed_job?: Job | null;
  next_run_at?: string | null;
  created_at: string;
}

export interface SourceInspection {
  ok: boolean;
  final_url: string;
  http_status_code: number;
  content_type: string;
  mode: "listing" | "single_page";
  confidence: string;
  records_found: number;
  selectors: Record<string, string>;
  field_report: Record<string, { selector: string; found: number; matches?: number }>;
  configuration: Record<string, unknown>;
  warnings: string[];
  preview: Array<{
    product_name: string;
    price?: number | string | null;
    currency?: string;
    availability?: string;
    brand?: string;
    category?: string;
    description?: string;
    source_date?: string | null;
  }>;
}

export interface Product {
  id: string;
  source_id: string;
  source_name?: string | null;
  name: string;
  description: string;
  brand: string;
  category: string;
  product_url: string;
  image_url?: string | null;
  current_price?: number | string | null;
  currency: string;
  availability: string;
  source_published_at?: string | null;
  source_position?: number | null;
  is_active: boolean;
  is_demo: boolean;
  last_checked_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface Snapshot {
  id: string;
  product_id: string;
  price?: number | string | null;
  currency: string;
  availability: string;
  product_name: string;
  collected_at: string;
  is_demo: boolean;
}

export interface MarketEvent {
  id: string;
  product_id?: string | null;
  source_id?: string | null;
  product_name?: string | null;
  source_name?: string | null;
  event_type: string;
  title: string;
  previous_value?: unknown;
  new_value?: unknown;
  percentage_change?: number | string | null;
  severity: Severity;
  ai_status: string;
  ai_analysis?: Record<string, unknown> | null;
  ai_error?: string | null;
  is_demo: boolean;
  created_at: string;
}

export interface Job {
  id: string;
  source_id: string;
  source_name?: string;
  status: string;
  started_at: string;
  finished_at?: string | null;
  duration_ms?: number | null;
  http_status_code?: number | null;
  records_collected: number;
  retries: number;
  error_category?: string | null;
  error_message?: string | null;
}

export interface AppNotification {
  id: string;
  event_id?: string | null;
  title: string;
  message: string;
  channel: string;
  is_read: boolean;
  delivery_status: string;
  created_at: string;
}

export interface Rule {
  id: string;
  managed_key?: string | null;
  event_type: string;
  threshold: number | string;
  threshold_unit?: "percent" | "amount";
  direction?: "either" | "increase" | "decrease";
  source_ids?: string[];
  product_ids?: string[];
  fields?: string[];
  min_price?: number | string | null;
  max_price?: number | string | null;
  currency?: string | null;
  check_interval_minutes?: number;
  next_run_at?: string | null;
  last_checked_at?: string | null;
  min_severity: Severity;
  channel: "in_app" | "telegram" | "both";
  is_enabled: boolean;
}

export interface Report {
  id: string;
  title: string;
  period_start: string;
  period_end: string;
  content: Record<string, unknown>;
  data_sources: string[];
  model: string;
  is_demo: boolean;
  created_at: string;
}

export interface ChatReply {
  answer: string;
  model: string;
  products_used: number;
  events_used: number;
}

export interface Overview {
  generated_at: string;
  period_days: number;
  kpis: {
    active_sources: number;
    monitored_products: number;
    detected_changes: number;
    collection_success_rate: number;
    successful_jobs: number;
    failed_jobs: number;
  };
  recent_events: MarketEvent[];
  recent_jobs: Job[];
}

