export type PeriodDays = 7 | 30 | 90;

export interface ModelUsage {
  model_key?: string;
  model_sessions?: number;
  model: string;
  provider: string;
  billing_mode: 'subscription' | 'api' | 'included' | 'free' | string;
  billing_modes?: string[];
  model_variants?: string[];
  merged_models?: string[];
  api_calls: number;
  main_calls: number;
  aux_calls: number;
  sessions: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  prompt_tokens: number;
  cache_hit_pct: number | null;
  cache_status: 'observed' | 'unreported' | 'unknown' | string;
  actual_cost_usd: number | null;
  estimated_cost_usd: number | null;
  api_value_usd: number | null;
  pricing_source?: string | null;
  pricing_version?: string | null;
  pricing_source_url?: string | null;
  pricing_basis?: string | null;
  avg_tps: number | null;
  avg_latency_s: number | null;
  timing_samples: number;
}

export interface UsageTotals {
  unique_models?: number;
  fully_priced_models?: number;
  api_calls: number;
  input_tokens: number;
  output_tokens: number;
  prompt_tokens: number;
  cache_read_tokens: number;
  api_value_usd: number | null;
  priced_models: number;
  models: number;
}

export interface PricingSourceInfo {
  status: 'ok' | 'error' | string;
  checked_at: number;
  count: number;
  stale: boolean;
  url?: string;
}

export interface PricingMetadata {
  price_count: number;
  stale: boolean;
  notice: string;
  sources: Record<string, PricingSourceInfo>;
}

export interface SummaryData {
  status: 'ok' | 'stale' | 'error';
  error?: string;
  fetched_at: number;
  period_days: PeriodDays;
  period_basis: string;
  models: ModelUsage[];
  totals: UsageTotals;
  warnings: string[];
  pricing?: PricingMetadata;
}

export interface AccountWindow {
  label: string;
  used_percent: number | null;
  remaining_percent: number | null;
  reset_at: string | null;
  scope: 'account' | 'model' | string;
  detail: string | null;
}

export interface ProviderAccount {
  provider: string;
  /** Set only when one provider reports several accounts. */
  label?: string;
  active?: boolean;
  status: 'ok' | 'unavailable' | 'unsupported' | 'error' | string;
  source: string | null;
  fetched_at: number | null;
  plan: string | null;
  windows: AccountWindow[];
  details: string[];
  reason: string | null;
}

export interface AccountsData {
  status: 'ok' | 'stale' | 'error';
  error?: string;
  fetched_at: number;
  accounts: ProviderAccount[];
  warnings: string[];
}

export interface OfficialRateItem {
  provider: string;
  model: string;
  input_cost_per_million: number;
  output_cost_per_million: number;
  cache_read_cost_per_million: number | null;
  cache_write_cost_per_million: number | null;
  request_cost: number | null;
  source_name: string;
  source_url: string;
  updated_at: string;
  notes?: string;
}
