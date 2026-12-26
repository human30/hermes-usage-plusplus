import { SummaryData, AccountsData, OfficialRateItem, PeriodDays, ModelUsage } from '../types';

export const OFFICIAL_RATES: OfficialRateItem[] = [
  {
    provider: 'anthropic',
    model: 'claude-3-7-sonnet',
    input_cost_per_million: 3.0,
    output_cost_per_million: 15.0,
    cache_read_cost_per_million: 0.3,
    cache_write_cost_per_million: 3.75,
    request_cost: null,
    source_name: 'Anthropic Docs Official Pricing',
    source_url: 'https://platform.claude.com/docs/en/about-claude/pricing',
    updated_at: '2026-10-27T06:15:00Z',
    notes: 'Standard 200k context. Cache 5m TTL included.'
  },
  {
    provider: 'anthropic',
    model: 'claude-3-5-sonnet',
    input_cost_per_million: 3.0,
    output_cost_per_million: 15.0,
    cache_read_cost_per_million: 0.3,
    cache_write_cost_per_million: 3.75,
    request_cost: null,
    source_name: 'Anthropic Docs Official Pricing',
    source_url: 'https://platform.claude.com/docs/en/about-claude/pricing',
    updated_at: '2026-10-27T06:15:00Z'
  },
  {
    provider: 'openai',
    model: 'gpt-4o',
    input_cost_per_million: 2.5,
    output_cost_per_million: 10.0,
    cache_read_cost_per_million: 1.25,
    cache_write_cost_per_million: 2.5,
    request_cost: null,
    source_name: 'OpenAI Developers Official Pricing',
    source_url: 'https://developers.openai.com/api/docs/pricing',
    updated_at: '2026-10-27T06:15:00Z'
  },
  {
    provider: 'openai',
    model: 'o3-mini',
    input_cost_per_million: 1.1,
    output_cost_per_million: 4.4,
    cache_read_cost_per_million: 0.55,
    cache_write_cost_per_million: 1.1,
    request_cost: null,
    source_name: 'OpenAI Developers Official Pricing',
    source_url: 'https://developers.openai.com/api/docs/pricing',
    updated_at: '2026-10-27T06:15:00Z',
    notes: 'Reasoning tokens billed as output tokens.'
  },
  {
    provider: 'google',
    model: 'gemini-2.5-pro',
    input_cost_per_million: 1.25,
    output_cost_per_million: 5.0,
    cache_read_cost_per_million: 0.3125,
    cache_write_cost_per_million: 1.25,
    request_cost: null,
    source_name: 'Google Gemini Official Pricing',
    source_url: 'https://ai.google.dev/gemini-api/docs/pricing',
    updated_at: '2026-10-27T06:15:00Z',
    notes: 'Prompts <= 128k context tier.'
  },
  {
    provider: 'google',
    model: 'gemini-2.5-flash',
    input_cost_per_million: 0.075,
    output_cost_per_million: 0.3,
    cache_read_cost_per_million: 0.01875,
    cache_write_cost_per_million: 0.075,
    request_cost: null,
    source_name: 'Google Gemini Official Pricing',
    source_url: 'https://ai.google.dev/gemini-api/docs/pricing',
    updated_at: '2026-10-27T06:15:00Z'
  },
  {
    provider: 'deepseek',
    model: 'deepseek-chat',
    input_cost_per_million: 0.27,
    output_cost_per_million: 1.1,
    cache_read_cost_per_million: 0.07,
    cache_write_cost_per_million: 0.27,
    request_cost: null,
    source_name: 'DeepSeek Official Pricing (Peak Base)',
    source_url: 'https://api-docs.deepseek.com/quick_start/pricing/',
    updated_at: '2026-10-27T06:15:00Z',
    notes: 'Peak reference tier benchmark without holiday discount.'
  },
  {
    provider: 'nous',
    model: 'hermes-3-llama-3.1-405b',
    input_cost_per_million: 2.0,
    output_cost_per_million: 2.0,
    cache_read_cost_per_million: null,
    cache_write_cost_per_million: null,
    request_cost: null,
    source_name: 'Nous Research Models API',
    source_url: 'https://inference-api.nousresearch.com/v1/models',
    updated_at: '2026-10-27T06:15:00Z'
  },
  {
    provider: 'meta',
    model: 'llama-3.3-70b-instruct',
    input_cost_per_million: 0.4,
    output_cost_per_million: 0.9,
    cache_read_cost_per_million: 0.1,
    cache_write_cost_per_million: 0.4,
    request_cost: null,
    source_name: 'Meta Developer Pricing',
    source_url: 'https://dev.meta.ai/docs/pricing-rate-limits',
    updated_at: '2026-10-27T06:15:00Z'
  }
];

export const calculateModelApiValue = (row: {
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  provider: string;
  model: string;
}): number | null => {
  const rate = OFFICIAL_RATES.find(
    r => r.model.toLowerCase() === row.model.toLowerCase() ||
         (r.provider === row.provider && row.model.toLowerCase().includes(r.model.toLowerCase()))
  );
  if (!rate) return null;

  let val = (row.input_tokens * rate.input_cost_per_million) / 1000000 +
            (row.output_tokens * rate.output_cost_per_million) / 1000000;

  if (row.cache_read_tokens && rate.cache_read_cost_per_million != null) {
    val += (row.cache_read_tokens * rate.cache_read_cost_per_million) / 1000000;
  }
  if (row.cache_write_tokens && rate.cache_write_cost_per_million != null) {
    val += (row.cache_write_tokens * rate.cache_write_cost_per_million) / 1000000;
  }
  return Number(val.toFixed(4));
};

const BASE_MODELS_30D: ModelUsage[] = [
  {
    model: 'claude-3-7-sonnet',
    provider: 'anthropic',
    billing_mode: 'subscription',
    api_calls: 342,
    main_calls: 284,
    aux_calls: 58,
    sessions: 48,
    input_tokens: 1420500,
    output_tokens: 382400,
    reasoning_tokens: 95400,
    cache_read_tokens: 3850200,
    cache_write_tokens: 420000,
    prompt_tokens: 5690700,
    cache_hit_pct: 67.66,
    cache_status: 'observed',
    actual_cost_usd: 0,
    estimated_cost_usd: 11.42,
    api_value_usd: 12.56,
    pricing_source: 'Anthropic Docs Official Pricing',
    pricing_version: 'snapshot-2026-10-27',
    pricing_source_url: 'https://platform.claude.com/docs/en/about-claude/pricing',
    pricing_basis: 'native_reference',
    avg_tps: 64.2,
    avg_latency_s: 3.4,
    timing_samples: 342
  },
  {
    model: 'gemini-2.5-pro',
    provider: 'google',
    billing_mode: 'subscription',
    api_calls: 198,
    main_calls: 172,
    aux_calls: 26,
    sessions: 35,
    input_tokens: 980200,
    output_tokens: 185600,
    reasoning_tokens: 32000,
    cache_read_tokens: 2420000,
    cache_write_tokens: 310000,
    prompt_tokens: 3710200,
    cache_hit_pct: 65.23,
    cache_status: 'observed',
    actual_cost_usd: 0,
    estimated_cost_usd: 2.85,
    api_value_usd: 3.30,
    pricing_source: 'Google Gemini Official Pricing',
    pricing_version: 'snapshot-2026-10-27',
    pricing_source_url: 'https://ai.google.dev/gemini-api/docs/pricing',
    pricing_basis: 'native_reference',
    avg_tps: 82.5,
    avg_latency_s: 2.1,
    timing_samples: 198
  },
  {
    model: 'gemini-2.5-pro',
    provider: 'openrouter',
    billing_mode: 'api',
    api_calls: 74,
    main_calls: 60,
    aux_calls: 14,
    sessions: 12,
    input_tokens: 240000,
    output_tokens: 50000,
    reasoning_tokens: 9000,
    cache_read_tokens: 120000,
    cache_write_tokens: 0,
    prompt_tokens: 360000,
    cache_hit_pct: 33.33,
    cache_status: 'observed',
    actual_cost_usd: 0.83,
    estimated_cost_usd: 0.83,
    api_value_usd: 0.83,
    pricing_basis: 'route',
    avg_tps: 65.1,
    avg_latency_s: 3.2,
    timing_samples: 74
  },
  {
    model: 'gpt-4o',
    provider: 'openai',
    billing_mode: 'api',
    api_calls: 145,
    main_calls: 118,
    aux_calls: 27,
    sessions: 22,
    input_tokens: 640000,
    output_tokens: 142000,
    reasoning_tokens: 0,
    cache_read_tokens: 950000,
    cache_write_tokens: 180000,
    prompt_tokens: 1770000,
    cache_hit_pct: 53.67,
    cache_status: 'observed',
    actual_cost_usd: 4.65,
    estimated_cost_usd: 4.65,
    api_value_usd: 4.65,
    pricing_source: 'OpenAI Developers Official Pricing',
    pricing_version: 'snapshot-2026-10-27',
    pricing_source_url: 'https://developers.openai.com/api/docs/pricing',
    pricing_basis: 'native_reference',
    avg_tps: 71.0,
    avg_latency_s: 2.5,
    timing_samples: 145
  },
  {
    model: 'o3-mini',
    provider: 'openai',
    billing_mode: 'api',
    api_calls: 88,
    main_calls: 80,
    aux_calls: 8,
    sessions: 16,
    input_tokens: 320000,
    output_tokens: 110000,
    reasoning_tokens: 72000,
    cache_read_tokens: 410000,
    cache_write_tokens: 90000,
    prompt_tokens: 820000,
    cache_hit_pct: 50.00,
    cache_status: 'observed',
    actual_cost_usd: 1.16,
    estimated_cost_usd: 1.16,
    api_value_usd: 1.16,
    pricing_source: 'OpenAI Developers Official Pricing',
    pricing_version: 'snapshot-2026-10-27',
    pricing_source_url: 'https://developers.openai.com/api/docs/pricing',
    pricing_basis: 'native_reference',
    avg_tps: 95.8,
    avg_latency_s: 1.8,
    timing_samples: 88
  },
  {
    model: 'gemini-2.5-flash',
    provider: 'google',
    billing_mode: 'included',
    api_calls: 412,
    main_calls: 150,
    aux_calls: 262,
    sessions: 42,
    input_tokens: 1250000,
    output_tokens: 280000,
    reasoning_tokens: 0,
    cache_read_tokens: 1800000,
    cache_write_tokens: 220000,
    prompt_tokens: 3270000,
    cache_hit_pct: 55.05,
    cache_status: 'observed',
    actual_cost_usd: 0,
    estimated_cost_usd: 0.22,
    api_value_usd: 0.23,
    pricing_source: 'Google Gemini Official Pricing',
    pricing_version: 'snapshot-2026-10-27',
    pricing_source_url: 'https://ai.google.dev/gemini-api/docs/pricing',
    pricing_basis: 'native_reference',
    avg_tps: 135.4,
    avg_latency_s: 0.9,
    timing_samples: 412
  },
  {
    model: 'deepseek-chat',
    provider: 'deepseek',
    billing_mode: 'api',
    api_calls: 95,
    main_calls: 82,
    aux_calls: 13,
    sessions: 19,
    input_tokens: 480000,
    output_tokens: 135000,
    reasoning_tokens: 0,
    cache_read_tokens: 820000,
    cache_write_tokens: 110000,
    prompt_tokens: 1410000,
    cache_hit_pct: 58.16,
    cache_status: 'observed',
    actual_cost_usd: 0.36,
    estimated_cost_usd: 0.36,
    api_value_usd: 0.36,
    pricing_source: 'DeepSeek Official Pricing (Peak Base)',
    pricing_version: 'snapshot-2026-10-27',
    pricing_source_url: 'https://api-docs.deepseek.com/quick_start/pricing/',
    pricing_basis: 'native_reference',
    avg_tps: 58.4,
    avg_latency_s: 2.8,
    timing_samples: 95
  },
  {
    model: 'hermes-3-llama-3.1-405b',
    provider: 'nous',
    billing_mode: 'free',
    api_calls: 38,
    main_calls: 32,
    aux_calls: 6,
    sessions: 9,
    input_tokens: 190000,
    output_tokens: 45000,
    reasoning_tokens: 0,
    cache_read_tokens: 0,
    cache_write_tokens: 0,
    prompt_tokens: 190000,
    cache_hit_pct: 0,
    cache_status: 'observed',
    actual_cost_usd: 0,
    estimated_cost_usd: 0.47,
    api_value_usd: 0.47,
    pricing_source: 'Nous Research Models API',
    pricing_version: 'snapshot-2026-10-27',
    pricing_source_url: 'https://inference-api.nousresearch.com/v1/models',
    pricing_basis: 'native_reference',
    avg_tps: 42.1,
    avg_latency_s: 4.2,
    timing_samples: 38
  },
  {
    model: 'experimental-custom-local',
    provider: 'custom',
    billing_mode: 'free',
    api_calls: 14,
    main_calls: 10,
    aux_calls: 4,
    sessions: 4,
    input_tokens: 65000,
    output_tokens: 12000,
    reasoning_tokens: 0,
    cache_read_tokens: 0,
    cache_write_tokens: 0,
    prompt_tokens: 65000,
    cache_hit_pct: null,
    cache_status: 'unreported',
    actual_cost_usd: 0,
    estimated_cost_usd: null,
    api_value_usd: null,
    pricing_source: null,
    pricing_version: null,
    avg_tps: 34.0,
    avg_latency_s: 5.1,
    timing_samples: 14
  }
];

export const getSummaryData = (days: PeriodDays): SummaryData => {
  const multiplier = days === 7 ? 0.28 : days === 90 ? 2.65 : 1.0;
  
  const models: ModelUsage[] = BASE_MODELS_30D.map(m => {
    const api_calls = Math.round(m.api_calls * multiplier);
    const main_calls = Math.round(m.main_calls * multiplier);
    const aux_calls = api_calls - main_calls;
    const sessions = Math.max(1, Math.round(m.sessions * multiplier));
    const input_tokens = Math.round(m.input_tokens * multiplier);
    const output_tokens = Math.round(m.output_tokens * multiplier);
    const reasoning_tokens = Math.round(m.reasoning_tokens * multiplier);
    const cache_read_tokens = Math.round(m.cache_read_tokens * multiplier);
    const cache_write_tokens = Math.round(m.cache_write_tokens * multiplier);
    const prompt_tokens = input_tokens + cache_read_tokens + cache_write_tokens;
    const cache_hit_pct = prompt_tokens > 0 && cache_read_tokens > 0
      ? Number(((cache_read_tokens / prompt_tokens) * 100).toFixed(2))
      : m.cache_hit_pct;

    const actual_cost_usd = m.actual_cost_usd != null ? Number((m.actual_cost_usd * multiplier).toFixed(4)) : null;
    const estimated_cost_usd = m.estimated_cost_usd != null ? Number((m.estimated_cost_usd * multiplier).toFixed(4)) : null;
    const api_value_usd = m.api_value_usd != null ? Number((m.api_value_usd * multiplier).toFixed(4)) : null;

    return {
      ...m,
      api_calls,
      main_calls,
      aux_calls,
      sessions,
      input_tokens,
      output_tokens,
      reasoning_tokens,
      cache_read_tokens,
      cache_write_tokens,
      prompt_tokens,
      cache_hit_pct,
      actual_cost_usd,
      estimated_cost_usd,
      api_value_usd,
      timing_samples: Math.round(m.timing_samples * multiplier)
    };
  });

  // The sample providers use disjoint sessions.
  const sessions = new Map<string, number>();
  for (const row of models) sessions.set(row.model, (sessions.get(row.model) ?? 0) + row.sessions);
  for (const row of models) row.model_sessions = sessions.get(row.model);
  const unpriced = new Set(models.filter(m => m.api_value_usd == null).map(m => m.model));
  const pricedModels = models.filter(m => m.api_value_usd != null);
  const totalApiValue = pricedModels.length > 0 
    ? Number(pricedModels.reduce((acc, m) => acc + (m.api_value_usd || 0), 0).toFixed(4))
    : null;

  const totals = {
    api_calls: models.reduce((a, m) => a + m.api_calls, 0),
    input_tokens: models.reduce((a, m) => a + m.input_tokens, 0),
    output_tokens: models.reduce((a, m) => a + m.output_tokens, 0),
    prompt_tokens: models.reduce((a, m) => a + m.prompt_tokens, 0),
    cache_read_tokens: models.reduce((a, m) => a + m.cache_read_tokens, 0),
    api_value_usd: totalApiValue,
    unique_models: sessions.size,
    fully_priced_models: sessions.size - unpriced.size,
    priced_models: pricedModels.length,
    models: models.length
  };

  return {
    status: 'ok',
    fetched_at: Math.floor(Date.now() / 1000),
    period_days: days,
    period_basis: 'session_started_at',
    models,
    totals,
    warnings: [
      'Totals cover sessions started in the selected period.',
      'Totals exclude activity outside Hermes.',
      'API value uses standard catalog rates.'
    ],
    pricing: {
      price_count: 148,
      stale: false,
      notice: 'Prices refresh daily at 6:15 AM local time. Totals exclude unpriced models.',
      sources: {
        'Nous Research': { status: 'ok', checked_at: Math.floor(Date.now() / 1000) - 3600 * 5, count: 18, stale: false, url: 'https://inference-api.nousresearch.com/v1/models' },
        'OpenRouter': { status: 'ok', checked_at: Math.floor(Date.now() / 1000) - 3600 * 5, count: 64, stale: false, url: 'https://openrouter.ai/api/v1/models' },
        'OpenAI': { status: 'ok', checked_at: Math.floor(Date.now() / 1000) - 3600 * 5, count: 24, stale: false, url: 'https://developers.openai.com/api/docs/pricing' },
        'Anthropic': { status: 'ok', checked_at: Math.floor(Date.now() / 1000) - 3600 * 5, count: 12, stale: false, url: 'https://platform.claude.com/docs/en/about-claude/pricing' },
        'Google Gemini': { status: 'ok', checked_at: Math.floor(Date.now() / 1000) - 3600 * 5, count: 16, stale: false, url: 'https://ai.google.dev/gemini-api/docs/pricing' },
        'DeepSeek': { status: 'ok', checked_at: Math.floor(Date.now() / 1000) - 3600 * 5, count: 6, stale: false, url: 'https://api-docs.deepseek.com/quick_start/pricing/' },
        'Meta': { status: 'ok', checked_at: Math.floor(Date.now() / 1000) - 3600 * 5, count: 8, stale: false, url: 'https://dev.meta.ai/docs/pricing-rate-limits' }
      }
    }
  };
};

export const getAccountsData = (): AccountsData => {
  const now = Date.now();
  const resetIn5h = new Date(now + 1000 * 60 * 60 * 3.4).toISOString();
  const resetInWeekly = new Date(now + 1000 * 60 * 60 * 24 * 4.2).toISOString();
  const resetInCodex = new Date(now + 1000 * 60 * 60 * 18.5).toISOString();

  return {
    status: 'ok',
    fetched_at: Math.floor(now / 1000),
    accounts: [
      {
        provider: 'antigravity-oauth',
        status: 'ok',
        source: 'Local agy-gw pool',
        fetched_at: Math.floor(now / 1000) - 120,
        plan: 'Antigravity Gateway Pool',
        windows: [
          {
            label: 'Gemini 5h',
            used_percent: 28.4,
            remaining_percent: 71.6,
            reset_at: resetIn5h,
            scope: 'account',
            detail: 'Gemini 2.5 Pro / Flash automatic rotation'
          },
          {
            label: 'Claude 5h',
            used_percent: 36.8,
            remaining_percent: 63.2,
            reset_at: resetIn5h,
            scope: 'account',
            detail: 'Claude Sonnet 3.7 / Opus'
          },
          {
            label: 'Gemini weekly',
            used_percent: 41.2,
            remaining_percent: 58.8,
            reset_at: resetInWeekly,
            scope: 'account',
            detail: 'Gemini Weekly WTU Bucket'
          },
          {
            label: 'Argon weekly',
            used_percent: 18.0,
            remaining_percent: 82.0,
            reset_at: resetInWeekly,
            scope: 'account',
            detail: 'Gemini Argon Special Quota'
          }
        ],
        details: [
          'Active account dev_master@gm*** · Pool size 4',
          'dev_master@gm*** [Active] · Gemini 71.6% · Claude 63.2%',
          'worker_node01@gm*** · Gemini 98.4% · Claude 94.0%',
          'backup_team@gm*** · Gemini 100.0% · Claude 100.0%',
          'Sync every 30m (±15m)'
        ],
        reason: null
      },
      {
        provider: 'google-ai-ultra',
        status: 'ok',
        source: 'Hermes · Google AI Ultra',
        fetched_at: Math.floor(now / 1000),
        plan: null,
        windows: [{
          label: 'Monthly allowance',
          used_percent: 18.7,
          remaining_percent: 81.3,
          reset_at: new Date(now + 12.5 * 86400000).toISOString(),
          scope: 'account',
          detail: null
        }],
        details: ['Share of usage · gemini-helium 65% · gemini-3.8-flash 35%'],
        reason: null
      },
      {
        provider: 'openai-codex',
        label: 'work',
        active: true,
        status: 'ok',
        source: 'OpenAI Developer Console',
        fetched_at: Math.floor(now / 1000) - 240,
        plan: 'Tier 4 Organization Pro',
        windows: [
          {
            label: 'Daily TPM / RPM',
            used_percent: 19.5,
            remaining_percent: 80.5,
            reset_at: resetInCodex,
            scope: 'account',
            detail: 'GPT-4o, o3-mini shared organization quota'
          }
        ],
        details: [
          'Credits balance: $84.20',
          'Monthly spending limit of $250.00'
        ],
        reason: null
      },
      {
        provider: 'openai-codex',
        label: 'personal',
        active: false,
        status: 'ok',
        source: 'usage_api',
        fetched_at: Math.floor(now / 1000) - 240,
        plan: 'Plus',
        windows: [
          { label: 'Session', used_percent: 88, remaining_percent: 12, reset_at: resetIn5h, scope: 'account', detail: null },
          { label: 'Weekly', used_percent: 35, remaining_percent: 65, reset_at: resetInWeekly, scope: 'account', detail: null }
        ],
        details: [],
        reason: null
      },
      {
        provider: 'openai-codex',
        label: 'expired login',
        active: false,
        status: 'unavailable',
        source: null,
        fetched_at: null,
        plan: null,
        windows: [],
        details: [],
        reason: 'Could not verify sign-in or retrieve usage.'
      },
      {
        provider: 'openrouter',
        status: 'ok',
        source: 'OpenRouter Account API',
        fetched_at: Math.floor(now / 1000) - 180,
        plan: 'Pay-as-you-go',
        windows: [],
        details: [
          'Credits balance: $42.50',
          'Automatic $50 top-up below $10'
        ],
        reason: null
      },
      // Note: per hermes-usage-plus business rules, unsupported or error accounts are kept in backend
      // and safely filtered out in UI so they never pollute the view!
      {
        provider: 'unsupported-gateway-legacy',
        status: 'unsupported',
        source: null,
        fetched_at: null,
        plan: null,
        windows: [],
        details: [],
        reason: 'This provider has no supported quota or balance lookup.'
      }
    ],
    warnings: [
      'Provider quotas may include activity outside Hermes.',
      'Quotas use the active account for each provider. OpenAI Codex lists every signed-in account.'
    ]
  };
};
