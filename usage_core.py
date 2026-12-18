"""Bounded, read-only Hermes usage aggregation. No network or credential access."""
from __future__ import annotations

import functools
import re
import sqlite3
import time
from collections import Counter
from contextlib import closing
from typing import Any
from pathlib import Path
from urllib.parse import urlsplit

QUERY_SECONDS = 3          # one profile database
SUMMARY_QUERY_SECONDS = 10  # all profiles of one summary
MAX_MODEL_ROWS = 1000      # rows returned for display; totals cover every group
COUNTERS = ('input_tokens', 'output_tokens', 'cache_read_tokens', 'cache_write_tokens', 'reasoning_tokens')
# Gemini exposes one priced model behind reasoning-effort route names
# (gemini-3.8-flash, -low, -high). Snapshot checkpoints (-1017, -0125, -20241022)
# and gateway wrappers are also collapsed onto the canonical model ID so
# identical models are never split into multiple rows.
GEMINI_EFFORT = re.compile(r'-(?:minimal|none|low|medium|high|xhigh|max|ultra|tiered)$', re.IGNORECASE)
CLAUDE_EFFORT = re.compile(r'-(?:thinking|minimal|none|low|medium|high|xhigh|max|ultra|tiered)$', re.IGNORECASE)
SNAPSHOT_SUFFIX = re.compile(r'-(?:(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])|20\d{6}|20\d{2}-\d{2}-\d{2}|\d{4})$')


@functools.lru_cache(maxsize=1024)
def canonical_model(model):
    """Collapse aliases, reasoning-effort route names, and dated snapshots onto the model ID."""
    if not isinstance(model, str):
        return model
    name = model.replace('\u200b', '').replace('\ufeff', '').strip()
    prefix, sep, rest = name.partition('/')
    if sep and prefix.casefold() in {'google-antigravity', 'aistudio'}:
        name = rest.strip()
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


def _route_key(url: str) -> str:
    # Only the scheme and host are case-insensitive. Path and query can
    # distinguish tenants even on the same server.
    raw = (url or '').strip()
    if not raw:
        return ''
    try:
        parts = urlsplit(raw if '://' in raw or raw.startswith('//') else '//' + raw)
    except ValueError:
        return raw
    userinfo, sep, host = parts.netloc.rpartition('@')
    return parts._replace(netloc=userinfo + sep + host.lower(),
                          path=parts.path.rstrip('/')).geturl()


def _route_provider(url: str, pool_model: bool, *, allow_pool: bool = True):
    """Provider identified by a route's host or pool endpoint, or None."""
    if not url:
        return None
    try:
        parts = urlsplit(url)
        host, port, scheme = (parts.hostname or ''), parts.port, parts.scheme
    except ValueError:
        return None
    for domain, provider in GATEWAY_HOSTS:
        if _host_matches(host, domain):
            return provider
    if allow_pool and (scheme == 'agy' or (port == ANTIGRAVITY_GATEWAY_PORT and pool_model)):
        return 'antigravity-oauth'
    return None


def _session_provider(s: str, url: str, pool_model: bool) -> str:
    if s in ANTIGRAVITY_PROVIDERS:
        return 'antigravity-oauth' if pool_model else s
    if s and s != 'custom':
        return s
    return _route_provider(url, pool_model) or s or 'custom'


@functools.lru_cache(maxsize=1024)
def canonical_provider(u_prov: str = '', s_prov: str = '', base_url: str = '', model: str = '',
                       row_url: str = '') -> str:
    """Resolve the definitive billing provider so sessions and usage records never fragment.

    ``base_url`` is the session's route, ``row_url`` the usage row's own route.
    Only recorded evidence is used; a model name alone never assigns a provider.

    * A specific recorded provider on the row wins.
    * An unrecorded (empty) row inherits its session's provider.
    * An explicit 'custom' row takes the session's provider only when its own
      route is the session's route. A different route is classified by that
      route alone, and a legacy row without a route of its own never inherits
      the session's antigravity pool (or the pool port of the session's URL).
    """
    u = (u_prov or '').strip()
    s = (s_prov or '').strip()
    m = (model or '').strip().lower()
    pool_model = any(k in m for k in ANTIGRAVITY_MODEL_HINTS)

    if u in ANTIGRAVITY_PROVIDERS:
        return 'antigravity-oauth'
    if u and u != 'custom':
        return u
    s_url = _route_key(base_url)
    r_url = _route_key(row_url)
    if not u:
        return _session_provider(s, r_url or s_url, pool_model)
    if r_url:
        if s_url and r_url == s_url:
            return _session_provider(s, s_url, pool_model)
        return _route_provider(r_url, pool_model) or 'custom'
    if s in SESSION_GATEWAYS:
        return s
    return _route_provider(s_url, pool_model, allow_pool=False) or 'custom'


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


def open_readonly(path: Path, *, deadline=None):
    con = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=0.25)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA query_only=ON')
    deadline = time.monotonic() + QUERY_SECONDS if deadline is None else deadline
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
    seen = set(homes)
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
            resolved = c.resolve()
            if resolved not in seen and (resolved / 'state.db').is_file():
                homes.append(resolved)
                seen.add(resolved)
    return homes


def _home_groups(db_path: Path, cutoff: float, deadline: float) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Per provider+model groups of one profile database, unbounded.

    Each profile is read on its own connection: no ATTACH (and so no attach
    limit), and one bad profile cannot fail the others. A database without the
    usage tables (a fresh, empty profile) simply has no groups.
    """
    with closing(open_readonly(db_path, deadline=deadline)) as con:
        con.execute("BEGIN")  # Keep both aggregates on the same read snapshot.
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'sessions', 'session_model_usage'} <= tables:
            return [], {}
        con.create_function('canonical_model', 1, canonical_model, deterministic=True)
        con.create_function('group_key', 1, group_key, deterministic=True)
        con.create_function('canonical_provider', 5, canonical_provider, deterministic=True)
        session_cols = {r[1] for r in con.execute('PRAGMA table_info(sessions)')}
        usage_cols = {r[1] for r in con.execute('PRAGMA table_info(session_model_usage)')}
        s_p = "s.billing_provider" if "billing_provider" in session_cols else ("s.model_provider" if "model_provider" in session_cols else "''")
        s_url = "s.billing_base_url" if "billing_base_url" in session_cols else "''"
        u_url = "u.billing_base_url" if "billing_base_url" in usage_cols else "''"
        verified = verified_argon_search_sql(usage_cols, session_cols)
        provider_col = (f"CASE WHEN {verified} THEN 'aistudio2api' "
                        f"ELSE canonical_provider(u.billing_provider, {s_p}, {s_url}, u.model, {u_url}) END")
        sums = ','.join(f'SUM(u.{key}) AS {key}' for key in COUNTERS)
        source = '''FROM session_model_usage u JOIN sessions s ON s.id=u.session_id
                    WHERE s.started_at >= ?'''
        sql = f'''SELECT group_key(u.model) AS group_key, {provider_col} AS provider,
                MAX(CASE WHEN canonical_model(u.model)=u.model THEN u.model END) AS exact_model,
                MAX(u.model) AS max_model,
                GROUP_CONCAT(DISTINCT NULLIF(TRIM(u.billing_mode), '')) AS billing_mode,
                GROUP_CONCAT(u.model, char(31)) AS model_variants,
                {sums}, SUM(u.api_call_count) AS api_calls,
                SUM(CASE WHEN u.task='' THEN u.api_call_count ELSE 0 END) AS main_calls,
                SUM(CASE WHEN u.task!='' THEN u.api_call_count ELSE 0 END) AS aux_calls,
                COUNT(DISTINCT u.session_id) AS sessions,
                MIN(CASE WHEN u.cost_status='actual' AND u.actual_cost_usd IS NOT NULL THEN 1 ELSE 0 END) AS actual_ok,
                SUM(u.actual_cost_usd) AS actual_sum,
                MIN(CASE WHEN u.cost_status IN ('actual','estimated','included') AND u.estimated_cost_usd IS NOT NULL THEN 1 ELSE 0 END) AS estimated_ok,
                SUM(u.estimated_cost_usd) AS estimated_sum,
                SUM(u.input_tokens+u.cache_read_tokens+u.cache_write_tokens+u.output_tokens) AS volume
            {source}
            GROUP BY group_key(u.model), {provider_col}'''
        rows = [dict(row) for row in con.execute(sql, (cutoff,))]
        sessions = {r['group_key']: r['sessions'] for r in rows}
        if len(sessions) != len(rows):
            # Only models spanning providers can share sessions between rows.
            # Count in SQLite without materializing all usage rows or exposing IDs.
            sessions = dict(con.execute(f'''SELECT group_key(u.model), COUNT(DISTINCT u.session_id)
                                            {source} GROUP BY group_key(u.model)''', (cutoff,)))
        return rows, sessions


def _merge_groups(groups, sessions) -> list[dict[str, Any]]:
    """Combine per-profile groups into one row per provider+model, largest first."""
    merged: dict[tuple, dict[str, Any]] = {}
    for g in groups:
        key = (g['group_key'], g['provider'])
        row = merged.get(key)
        if row is None:
            row = merged[key] = dict(provider=g['provider'], exact=None, max_model=None, modes=set(),
                                     variants=[], api_calls=0, main_calls=0, aux_calls=0, sessions=0,
                                     actual_ok=True, actual_sum=0.0, estimated_ok=True, estimated_sum=0.0,
                                     volume=0, **{k: 0 for k in COUNTERS})
        if g['exact_model'] is not None and (row['exact'] is None or g['exact_model'] > row['exact']):
            row['exact'] = g['exact_model']
        if g['max_model'] is not None and (row['max_model'] is None or g['max_model'] > row['max_model']):
            row['max_model'] = g['max_model']
        row['modes'].update(m for m in (g['billing_mode'] or '').split(',') if m.strip())
        row['variants'].append(g['model_variants'] or '')
        for k in (*COUNTERS, 'api_calls', 'main_calls', 'aux_calls', 'sessions', 'volume'):
            row[k] += int(g[k] or 0)
        row['actual_ok'] = row['actual_ok'] and g['actual_ok'] == 1
        row['estimated_ok'] = row['estimated_ok'] and g['estimated_ok'] == 1
        row['actual_sum'] += g['actual_sum'] or 0.0
        row['estimated_sum'] += g['estimated_sum'] or 0.0
    rows = []
    for (model_key, _), row in merged.items():
        rows.append(dict(
            model_key=model_key, model_sessions=sessions[model_key],
            model=row['exact'] if row['exact'] is not None else canonical_model(row['max_model']),
            provider=row['provider'],
            billing_mode=','.join(sorted(row['modes'])),
            model_variants='\x1f'.join(v for v in row['variants'] if v),
            **{k: row[k] for k in (*COUNTERS, 'api_calls', 'main_calls', 'aux_calls', 'sessions')},
            actual_cost_usd=row['actual_sum'] if row['actual_ok'] else None,
            estimated_cost_usd=row['estimated_sum'] if row['estimated_ok'] else None,
            _volume=row['volume']))
    rows.sort(key=lambda r: (-r['_volume'], r['provider'] or '', r['model'] or ''))
    for row in rows:
        del row['_volume']
    return rows


def build_summary(home: Path, days: int = 30, *, now=None, price_lookup=None, native_price_lookup=None) -> dict[str, Any]:
    now = time.time() if now is None else now
    days = max(1, min(365, int(days)))
    cutoff = now - days * 86400
    homes = collect_state_homes(home)
    budget = time.monotonic() + SUMMARY_QUERY_SECONDS
    groups, unreadable = [], 0
    sessions = Counter()
    for h in homes:
        start = time.monotonic()
        if start >= budget:
            unreadable += 1
            continue
        try:
            rows, counts = _home_groups(h / 'state.db', cutoff, min(budget, start + QUERY_SECONDS))
            groups.extend(rows)
            sessions.update(counts)
        except sqlite3.Error:  # corrupt, locked, incompatible or over budget: skip this profile only
            unreadable += 1
    models = _merge_groups(groups, sessions)
    warnings = ['선택 기간에 시작한 세션의 누적값입니다 (모든 로컬 프로필 통합 집계). Hermes 외부 사용은 제외됩니다.',
                'API 환산액은 실제 청구액이 아닙니다. 캐시 필드가 없는 과거 기록은 0%로 단정하지 않습니다.']
    if unreadable:
        warnings.append(f'로컬 프로필 {unreadable}개의 사용 기록을 읽지 못해 집계에서 제외했습니다. 표시 및 합계가 부분 집계입니다.')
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
    # Totals cover every group; only the displayed rows are capped.
    totals: dict[str, Any] = {key: sum(m[key] for m in models) for key in ('api_calls', 'input_tokens', 'output_tokens', 'prompt_tokens', 'cache_read_tokens')}
    priced = [m['api_value_usd'] for m in models if m['api_value_usd'] is not None]
    totals.update(api_value_usd=sum(priced) if priced else None, priced_models=len(priced), models=len(models))
    # Keep flat provider rows for older clients, but never truncate a
    # model halfway through its breakdown or reprice combined token counts.
    by_model = {}
    for row in models:
        by_model.setdefault(row['model_key'], []).append(row)
    totals['unique_models'] = len(by_model)
    totals['fully_priced_models'] = sum(
        all(row['api_value_usd'] is not None for row in rows) for rows in by_model.values())
    if len(models) > MAX_MODEL_ROWS:
        models = []
        for rows in sorted(by_model.values(),
                           key=lambda group: sum(r['prompt_tokens'] + r['output_tokens'] for r in group),
                           reverse=True):
            if len(models) + len(rows) <= MAX_MODEL_ROWS:
                models.extend(rows)
        warnings.append(f"모델·제공자 조합 {totals['models']:,}개 중 {len(models):,}개를 모델 단위로 표시합니다. 합계는 전체 그룹 기준입니다.")
    totals['displayed_models'] = len(models)
    result = dict(status='ok', fetched_at=now, period_days=days, period_basis='session_started_at',
                  models=models, totals=totals, warnings=warnings)
    if unreadable and unreadable == len(homes):
        # Do not replace a usable cached snapshot with a false zero.
        result.update(status='error', error='읽을 수 있는 사용 기록이 없습니다. 잠시 후 다시 시도하세요.')
        del result['totals']
    return result
