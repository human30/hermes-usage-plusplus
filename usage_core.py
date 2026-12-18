"""Bounded, read-only Hermes usage aggregation. No network or credential access."""
from __future__ import annotations

import functools
import re
import sqlite3
import time
from contextlib import closing
from typing import Any
from pathlib import Path

COUNTERS = ('input_tokens', 'output_tokens', 'cache_read_tokens', 'cache_write_tokens', 'reasoning_tokens')
# Gemini exposes one priced model behind reasoning-effort route names
# (gemini-3.8-flash, -low, -high). Snapshot checkpoints (-1017, -0125, -20241022)
# and gateway wrappers are also collapsed onto the canonical model ID so
# identical models are never split into multiple rows.
GEMINI_EFFORT = re.compile(r'-(?:minimal|none|low|medium|high|xhigh|max|ultra|tiered)$')
CLAUDE_EFFORT = re.compile(r'-(?:thinking|minimal|none|low|medium|high|xhigh|max|ultra|tiered)$')
SNAPSHOT_SUFFIX = re.compile(r'-(?:(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])|20\d{6}|20\d{2}-\d{2}-\d{2}|\d{4})$')


@functools.lru_cache(maxsize=1024)
def canonical_model(model):
    """Collapse aliases, reasoning-effort route names, and dated snapshots onto the model ID."""
    if not isinstance(model, str):
        return model
    name = model.strip()
    if name.startswith('google-antigravity/'):
        name = name[19:]
    elif name.startswith('aistudio/'):
        name = name[9:]
    low = name.lower()
    if 'gemini-' in low:
        for _ in range(3):
            stripped = GEMINI_EFFORT.sub('', name)
            if stripped == name:
                break
            name = stripped
    if 'claude-' in low:
        for _ in range(3):
            stripped = CLAUDE_EFFORT.sub('', name)
            if stripped == name:
                break
            name = stripped
    if 'deepseek' in low or 'gpt-' in low or 'claude-' in low:
        stripped = SNAPSHOT_SUFFIX.sub('', name)
        if stripped != name:
            name = stripped
    return name


ANTIGRAVITY_PROVIDERS = frozenset({'antigravity-oauth', 'antigravity-pool', 'google-antigravity', 'agy-gw'})
ANTIGRAVITY_MODEL_HINTS = ('gemini-', 'claude-', 'argon', 'gpt-oss')
ANTIGRAVITY_GATEWAY_PORT = 18080
# Gateways identified by their API host (exact host or a subdomain of it).
SESSION_GATEWAYS = frozenset({'river', 'thehive', 'openai-codex', 'openrouter', 'nous'})
GATEWAY_HOSTS = (('deploy.com', 'thehive'), ('thehive.ai', 'thehive'),
                 ('river.ai', 'river'), ('chatgpt.com', 'openai-codex'))


def _host_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith('.' + domain)


@functools.lru_cache(maxsize=1024)
def canonical_provider(u_prov: str = '', s_prov: str = '', base_url: str = '', model: str = '') -> str:
    """Resolve the definitive billing provider so sessions and usage records never fragment.

    Only recorded evidence is used: the usage row's provider, then the session's
    provider, then the route's host/port. A model name alone never assigns a
    provider; an unidentified generic route stays 'custom'.
    """
    from urllib.parse import urlsplit
    u = (u_prov or '').strip()
    s = (s_prov or '').strip()
    url = (base_url or '').strip().lower()
    m = (model or '').strip().lower()
    pool_model = any(k in m for k in ANTIGRAVITY_MODEL_HINTS)

    if u in ANTIGRAVITY_PROVIDERS:
        return 'antigravity-oauth'
    if u and u != 'custom':
        return u
    if s in ANTIGRAVITY_PROVIDERS:
        return 'antigravity-oauth' if pool_model else s
    # An unrecorded row inherits its session's provider. An explicit 'custom' row
    # may have gone to another endpoint than the session's, so it inherits only
    # the gateways known to record 'custom' for their own traffic.
    if s and s != 'custom' and (not u or s in SESSION_GATEWAYS):
        return s
    if url:
        try:
            parts = urlsplit(url if '://' in url else '//' + url)
            host, port, scheme = (parts.hostname or ''), parts.port, parts.scheme
        except ValueError:
            host, port, scheme = '', None, ''
        for domain, provider in GATEWAY_HOSTS:
            if _host_matches(host, domain):
                return provider
        if scheme == 'agy' or (port == ANTIGRAVITY_GATEWAY_PORT and pool_model):
            return 'antigravity-oauth'
    return u or s or 'custom'


@functools.lru_cache(maxsize=1024)
def group_key(model):
    """One row per provider+model: billing modes and re-cased spellings never split it."""
    return canonical_model(model).casefold()


def verified_argon_search_sql(usage_cols, session_cols):
    """Predicate for a generic billing row with a matching AIStudio2API route.

    SQL references the fixed aliases u and s; never copy URL values into output.
    """
    if 'billing_base_url' not in usage_cols or not {'billing_provider', 'billing_base_url'} <= session_cols:
        return '0'
    return ("lower(u.model)='gemini-4-argon-search' AND u.billing_provider='custom' "
            "AND s.billing_provider='aistudio2api' AND trim(u.billing_base_url)!='' "
            "AND u.billing_base_url=s.billing_base_url")


def open_readonly(path: Path):
    con = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=0.25)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA query_only=ON')
    deadline = time.monotonic() + 3
    con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
    return con


@functools.lru_cache(maxsize=256)
def reference_price(provider: str, model: str):
    """Use Hermes's bundled official rate snapshots only; never fetch on summary reads.

    Values are a base-tier reference, NOT the user's route's billing tariff.
    Unknown aliases are intentionally not guessed. The lookup is a private
    Hermes helper: when it is missing or renamed this tier is skipped (None)
    instead of failing the whole summary.
    """
    try:
        from agent.usage_pricing import BillingRoute, _lookup_official_docs_pricing
    except Exception:  # noqa: BLE001 - no runtime reference tier
        return None
    known = {'openai', 'anthropic', 'google', 'deepseek', 'xai', 'xiaomi'}
    owner = {'openai-codex': 'openai', 'xai-oauth': 'xai'}.get(provider, provider)
    if '/' in model:
        prefix, rest = model.split('/', 1)
        if prefix in known:
            owner, model = prefix, rest
    if model.startswith('gpt-') or model.startswith(('o1', 'o3', 'o4')):
        owner = 'openai'
    elif model.startswith('claude-'):
        owner = 'anthropic'
    elif model.startswith('gemini-'):
        owner = 'google'
    try:
        return _lookup_official_docs_pricing(BillingRoute(owner, model))
    except Exception:  # noqa: BLE001 - a reference failure is not a priced model
        return None


def api_value(row, entry):
    from decimal import Decimal
    if entry is None:
        return None
    amount = Decimal(0)
    fields = (('input_tokens', 'input_cost_per_million'), ('output_tokens', 'output_cost_per_million'),
              ('cache_read_tokens', 'cache_read_cost_per_million'), ('cache_write_tokens', 'cache_write_cost_per_million'))
    for field, rate_key in fields:
        tokens = int(row.get(field) or 0)
        rate = getattr(entry, rate_key)
        if tokens and rate is None:
            return None
        if rate is not None:
            amount += Decimal(tokens) * rate / Decimal(1000000)
    if entry.request_cost is not None:
        amount += Decimal(row['api_calls']) * entry.request_cost
    return float(amount) if amount.is_finite() and amount >= 0 else None


def collect_state_homes(home: Path) -> list[Path]:
    """Collect the given home and any peer profile homes containing state.db."""
    target = Path(home).resolve()
    homes = [target] if (target / 'state.db').is_file() else []
    base = None
    if target.parent.name == 'profiles':
        base = target.parent.parent
    elif (target / 'profiles').is_dir():
        base = target
    if base and base.is_dir():
        candidates = [base]
        prof_dir = base / 'profiles'
        if prof_dir.is_dir():
            candidates.extend(sorted(p for p in prof_dir.iterdir() if p.is_dir()))
        for c in candidates:
            if (c / 'state.db').is_file() and c.resolve() not in [h.resolve() for h in homes]:
                homes.append(c)
    return homes


def build_summary(home: Path, days: int = 30, *, now=None, price_lookup=None, native_price_lookup=None) -> dict[str, Any]:
    now = time.time() if now is None else now
    days = max(1, min(365, int(days)))
    cutoff = now - days * 86400
    sums = ','.join(f'SUM(u.{key}) AS {key}' for key in COUNTERS)
    homes = collect_state_homes(home)
    models = []
    if len(homes) == 1:
        db_path = homes[0] / 'state.db'
        try:
            with closing(open_readonly(db_path)) as con:
                con.create_function('canonical_model', 1, canonical_model, deterministic=True)
                con.create_function('group_key', 1, group_key, deterministic=True)
                con.create_function('canonical_provider', 4, canonical_provider, deterministic=True)
                session_cols = {r[1] for r in con.execute('PRAGMA table_info(sessions)').fetchall()}
                usage_cols = {r[1] for r in con.execute('PRAGMA table_info(session_model_usage)')}
                s_p = "s.billing_provider" if "billing_provider" in session_cols else ("s.model_provider" if "model_provider" in session_cols else "''")
                s_url = "s.billing_base_url" if "billing_base_url" in session_cols else "''"
                verified = verified_argon_search_sql(usage_cols, session_cols)
                provider_col = (f"CASE WHEN {verified} THEN 'aistudio2api' "
                                f"ELSE canonical_provider(u.billing_provider, {s_p}, {s_url}, u.model) END")
                sql = f'''SELECT COALESCE(MAX(CASE WHEN canonical_model(u.model)=u.model THEN u.model END),
                        canonical_model(MAX(u.model))) AS model,
                    {provider_col} AS provider,
                    CASE WHEN COUNT(DISTINCT NULLIF(TRIM(u.billing_mode), ''))=0 THEN ''
                         ELSE GROUP_CONCAT(DISTINCT NULLIF(TRIM(u.billing_mode), '')) END AS billing_mode,
                    GROUP_CONCAT(u.model, char(31)) AS model_variants,
                    {sums}, SUM(u.api_call_count) AS api_calls,
                    SUM(CASE WHEN u.task='' THEN u.api_call_count ELSE 0 END) AS main_calls,
                    SUM(CASE WHEN u.task!='' THEN u.api_call_count ELSE 0 END) AS aux_calls,
                    COUNT(DISTINCT u.session_id) AS sessions,
                    CASE WHEN MIN(CASE WHEN u.cost_status='actual' AND u.actual_cost_usd IS NOT NULL THEN 1 ELSE 0 END)=1
                         THEN SUM(u.actual_cost_usd) END AS actual_cost_usd,
                    CASE WHEN MIN(CASE WHEN u.cost_status IN ('actual','estimated','included') AND u.estimated_cost_usd IS NOT NULL THEN 1 ELSE 0 END)=1
                         THEN SUM(u.estimated_cost_usd) END AS estimated_cost_usd
                    FROM session_model_usage u JOIN sessions s ON s.id=u.session_id
                    WHERE s.started_at >= ?
                    GROUP BY group_key(u.model), {provider_col}
                    ORDER BY SUM(u.input_tokens+u.cache_read_tokens+u.cache_write_tokens+u.output_tokens) DESC
                    LIMIT 1000'''
                models = [dict(row) for row in con.execute(sql, (cutoff,))]
        except sqlite3.OperationalError:
            models = []
    elif len(homes) > 1:
        try:
            with closing(sqlite3.connect('file::memory:?mode=memory&cache=shared', uri=True)) as con:
                con.create_function('canonical_model', 1, canonical_model, deterministic=True)
                con.create_function('group_key', 1, group_key, deterministic=True)
                con.create_function('canonical_provider', 4, canonical_provider, deterministic=True)
                con.row_factory = sqlite3.Row
                con.execute('PRAGMA query_only=ON')
                attached_count = 0
                subqueries = []
                for h in homes:
                    db_path = h / 'state.db'
                    alias = f'prof_{attached_count}'
                    try:
                        con.execute(f'ATTACH DATABASE ? AS {alias}', (db_path.resolve().as_uri() + '?mode=ro',))
                        cols = {r[1] for r in con.execute(f'PRAGMA {alias}.table_info(sessions)').fetchall()}
                        usage_cols = {r[1] for r in con.execute(f'PRAGMA {alias}.table_info(session_model_usage)')}
                        s_p = f"{alias}.s.billing_provider" if "billing_provider" in cols else (f"{alias}.s.model_provider" if "model_provider" in cols else "''")
                        s_url = f"{alias}.s.billing_base_url" if "billing_base_url" in cols else "''"
                        verified = verified_argon_search_sql(usage_cols, cols)
                        p_col = (f"CASE WHEN {verified} THEN 'aistudio2api' "
                                 f"ELSE canonical_provider(u.billing_provider, {s_p}, {s_url}, u.model) END")
                        subqueries.append(f'''SELECT u.model, {p_col} AS provider, u.billing_mode,
                                                     ('{alias}:' || u.session_id) AS session_id,
                                                     u.api_call_count, u.task, u.cost_status,
                                                     u.actual_cost_usd, u.estimated_cost_usd,
                                                     {','.join(f'u.{k}' for k in COUNTERS)}
                                              FROM {alias}.session_model_usage u JOIN {alias}.sessions s ON s.id=u.session_id
                                              WHERE s.started_at >= {cutoff}''')
                        attached_count += 1
                    except (sqlite3.OperationalError, sqlite3.DatabaseError):
                        continue
                if subqueries:
                    sql = f'''SELECT COALESCE(MAX(CASE WHEN canonical_model(u.model)=u.model THEN u.model END),
                                    canonical_model(MAX(u.model))) AS model,
                                u.provider,
                                CASE WHEN COUNT(DISTINCT NULLIF(TRIM(u.billing_mode), ''))=0 THEN ''
                                     ELSE GROUP_CONCAT(DISTINCT NULLIF(TRIM(u.billing_mode), '')) END AS billing_mode,
                                GROUP_CONCAT(u.model, char(31)) AS model_variants,
                                {sums}, SUM(u.api_call_count) AS api_calls,
                                SUM(CASE WHEN u.task='' THEN u.api_call_count ELSE 0 END) AS main_calls,
                                SUM(CASE WHEN u.task!='' THEN u.api_call_count ELSE 0 END) AS aux_calls,
                                COUNT(DISTINCT u.session_id) AS sessions,
                                CASE WHEN MIN(CASE WHEN u.cost_status='actual' AND u.actual_cost_usd IS NOT NULL THEN 1 ELSE 0 END)=1
                                     THEN SUM(u.actual_cost_usd) END AS actual_cost_usd,
                                CASE WHEN MIN(CASE WHEN u.cost_status IN ('actual','estimated','included') AND u.estimated_cost_usd IS NOT NULL THEN 1 ELSE 0 END)=1
                                     THEN SUM(u.estimated_cost_usd) END AS estimated_cost_usd
                                FROM ({" UNION ALL ".join(subqueries)}) u
                                GROUP BY group_key(u.model), u.provider
                                ORDER BY SUM(u.input_tokens+u.cache_read_tokens+u.cache_write_tokens+u.output_tokens) DESC
                                LIMIT 1000'''
                    models = [dict(row) for row in con.execute(sql)]
        except sqlite3.OperationalError:
            models = []
    warnings = ['선택 기간에 시작한 세션의 누적값입니다 (모든 로컬 프로필 통합 집계). Hermes 외부 사용은 제외됩니다.',
                'API 환산액은 실제 청구액이 아닙니다. 캐시 필드가 없는 과거 기록은 0%로 단정하지 않습니다.']
    warnings.append('API 환산액: 공식 가격표의 기본 구간 단가 기준. long-context·fast/batch 요율과 과거 가격 변경은 반영하지 않은 참고 추정액입니다.')
    lookup = price_lookup or reference_price
    for row in models:
        for key in (*COUNTERS, 'api_calls', 'main_calls', 'aux_calls'):
            row[key] = int(row[key] or 0)
        row['model_variants'] = sorted({name for name in (row.pop('model_variants', '') or '').split('\x1f') if name})
        row['billing_modes'] = [mode.strip() for mode in (row.get('billing_mode') or '').split(',') if mode.strip()]
        row['billing_mode'] = ', '.join(row['billing_modes'])
        row['merged_models'] = [name for name in row['model_variants'] if name != row['model']]
        row['prompt_tokens'] = row['input_tokens'] + row['cache_read_tokens'] + row['cache_write_tokens']
        observed = row['cache_read_tokens'] > 0 or row['cache_write_tokens'] > 0
        row['cache_status'] = 'observed' if observed else 'unknown'
        row['cache_hit_pct'] = row['cache_read_tokens'] / row['prompt_tokens'] * 100 if observed and row['prompt_tokens'] else None
        row.update(api_value_usd=None, pricing_source=None, pricing_version=None,
                   pricing_source_url=None, pricing_basis=None, pricing_provider=None, pricing_model=None,
                   pricing_reference_adjustments=[],
                   avg_tps=None, avg_latency_s=None, timing_samples=0)
        entry = lookup(row['provider'], row['model'])
        row['api_value_usd'] = api_value(row, entry)
        if row['api_value_usd'] is None and native_price_lookup is not None:
            native = native_price_lookup(row['provider'], row['model'])
            value = api_value(row, native)
            if value is not None:
                entry, row['api_value_usd'] = native, value
        if row['api_value_usd'] is None:
            ref = reference_price(row['provider'], row['model'])
            value = api_value(row, ref)
            if value is not None:
                entry, row['api_value_usd'] = ref, value
                row['pricing_basis'] = 'native_reference'
        if entry:
            row['pricing_source'] = entry.source
            row['pricing_version'] = getattr(entry, 'pricing_version', None)
            row['pricing_source_url'] = getattr(entry, 'source_url', None)
            if not row.get('pricing_basis'):
                row['pricing_basis'] = getattr(entry, 'pricing_basis', 'route')
            row['pricing_provider'] = getattr(entry, 'provider', None)
            row['pricing_model'] = getattr(entry, 'model', None)
            row['pricing_reference_adjustments'] = list(getattr(entry, 'reference_adjustments', []))
    if any('search_grounding' in row['pricing_reference_adjustments'] for row in models):
        warnings.append('Gemini Search API 환산액은 토큰 단가 기준이며 Google 검색 요금은 포함하지 않습니다.')
    totals: dict[str, Any] = {key: sum(m[key] for m in models) for key in ('api_calls', 'input_tokens', 'output_tokens', 'prompt_tokens', 'cache_read_tokens')}
    priced = [m['api_value_usd'] for m in models if m['api_value_usd'] is not None]
    totals.update(api_value_usd=sum(priced) if priced else None, priced_models=len(priced), models=len(models))
    if len(models) == 1000:
        warnings.append('모델 그룹 1,000개 제한에 도달했습니다. 표시 및 합계가 부분 집계일 수 있습니다.')
    return dict(status='ok', fetched_at=now, period_days=days, period_basis='session_started_at',
                models=models, totals=totals, warnings=warnings)
