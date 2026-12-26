"""Account display adapters. Hermes and the Antigravity CLI handle sign-in."""
from __future__ import annotations
import json
import math
import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any


ANTIGRAVITY_ALIASES = {'antigravity-oauth', 'antigravity-pool', 'google-antigravity', 'agy-gw'}
GOOGLE_ULTRA = 'google-ai-ultra'
# muse-code and opengateway come from their own Hermes plugins. Without the plugin the reading is None
# and the page leaves the provider out. Neither reading costs a model call.
BACKGROUND_PROVIDERS = {'nous', 'openai-codex', 'anthropic', 'openrouter', 'opencode-go', 'antigravity-oauth',
                        'muse-code', 'opengateway'}
SUPPORTED = BACKGROUND_PROVIDERS | {GOOGLE_ULTRA}


def fetch_one(provider, *, home=None, deadline=None):
    """One reading, or a list of labelled readings when the provider has several accounts."""
    if provider == GOOGLE_ULTRA:
        return _fetch_google_ultra()
    if provider in ANTIGRAVITY_ALIASES:
        # A configured pool owns the choice of account. Never mix it with
        # windows from a potentially different local CLI sign-in.
        if _pool_path().is_file():
            return fetch_antigravity_pool(home=home)
        return _fetch_antigravity_cli()
    if provider not in SUPPORTED:
        return unavailable(provider, 'unsupported', 'This provider has no supported quota or balance lookup.')
    if provider == 'nous':
        # Hermes 1.x moved the Portal helper out of the account_usage facade.
        # Keep that private dependency off every other provider's import path.
        try:
            from agent.account_usage_nous import build_nous_credits_snapshot, _fetch_portal_account
        except ImportError:
            from agent.account_usage import build_nous_credits_snapshot, _fetch_portal_account
            account = _fetch_portal_account(8)
        else:
            account = _fetch_portal_account(8, stored_token_only=True)
        return snapshot_view(provider, build_nous_credits_snapshot(account))
    if provider == 'openai-codex':
        accounts = _codex_accounts()
        if len(accounts) > 1:
            return _fetch_codex_accounts(accounts, deadline)
    from agent.account_usage import fetch_account_usage
    return snapshot_view(provider, fetch_account_usage(provider, read_only=True))


def _codex_accounts():
    """The distinct ChatGPT accounts in the pool, in pool order, each with its usable logins.

    Reads the stored rows only. Hermes' load_pool() and select() can save, reorder or refresh
    logins, and a Codex refresh token works once. An older Hermes without these helpers yields
    nothing, which keeps the single reading.
    """
    try:
        from agent.account_usage_cache import _identity_id_for
        from agent.credential_pool import STATUS_DEAD, PooledCredential
        from hermes_cli.auth import read_credential_pool
        from hermes_cli.auth_codex import _codex_pool_route_base_url
    except ImportError:
        return []
    entries = [PooledCredential.from_dict('openai-codex', row)
               for row in read_credential_pool('openai-codex') if isinstance(row, dict)]
    entries.sort(key=lambda entry: entry.priority or 0)
    active = _next_codex_login(entries)
    accounts = {}
    for entry in entries:
        # Account and user from the token. Labels can repeat or differ for one account.
        identity = _identity_id_for('openai-codex', entry)
        account = accounts.setdefault(identity, dict(label=None, active=False, logins=[]))
        account['label'] = account['label'] or _login_label(entry.label, identity)
        account['active'] = account['active'] or entry is active
        if entry.runtime_api_key.strip() and entry.last_status != STATUS_DEAD:
            account['logins'].append((entry.runtime_api_key.strip(), _codex_pool_route_base_url(entry.runtime_base_url)))
    accounts = list(accounts.values())
    names = set()
    for position, account in enumerate(accounts, 1):
        label = account['label'] or f'Account {position}'
        # Two accounts may carry the same label. Keep them apart on the page.
        account['label'] = label if label not in names else f'{label} ({position})'
        names.add(account['label'])
    return accounts


def _next_codex_login(entries):
    """The login a new chat would take, or None when that cannot be known without picking one."""
    try:
        from agent.credential_pool import get_pool_strategy
        from agent.credential_pool_selection import eligible_pool_entries, pick_pool_entry
    except ImportError:
        return None
    strategy = get_pool_strategy('openai-codex')
    available = eligible_pool_entries(entries)
    return pick_pool_entry(available, strategy) if available and strategy != 'random' else None


def _login_label(label, identity):
    """The label as typed, or None for one that would reveal an email, a token or an account ID."""
    text = ' '.join(str(label or '').split())
    if not text or safe_text(text) != text or any(part and part in text for part in identity.split(':')[1:]):
        return None
    return text[:60]


def _fetch_codex_accounts(accounts, deadline=None):
    """Read every account on its own, so that a slow or failed one never hides another."""
    from concurrent.futures import ThreadPoolExecutor, wait
    import contextvars
    from agent.account_usage import fetch_account_usage

    def read(account):
        view = unavailable('openai-codex')
        for token, base_url in account['logins']:
            # An explicit key with read_only makes Hermes report a rejected login instead of refreshing it.
            view = snapshot_view('openai-codex', fetch_account_usage(
                'openai-codex', base_url=base_url, api_key=token, read_only=True))
            if view['status'] == 'ok':
                break
        return view

    executor = ThreadPoolExecutor(max_workers=min(8, len(accounts)), thread_name_prefix='usage-codex')
    futures = [executor.submit(contextvars.copy_context().run, read, account) for account in accounts]
    wait(futures, timeout=None if deadline is None else max(0, deadline - time.monotonic()))
    views = []
    for account, future in zip(accounts, futures):
        if not future.done():
            view = unavailable('openai-codex', 'error', 'Provider request timed out.')
        elif future.exception():
            view = unavailable('openai-codex', 'error', 'Check your sign-in, connection and provider status.')
        else:
            view = future.result()
        views.append(dict(view, label=account['label'], active=account['active']))
    executor.shutdown(wait=False, cancel_futures=True)
    return views


def _fetch_google_ultra():
    """Use Hermes' active login. Never derive the allowance from Antigravity or token counts."""
    try:
        from agent.account_usage import fetch_account_usage
        from hermes_cli.model_picker_usage import on_demand_usage_providers
    except ImportError:
        return unavailable(GOOGLE_ULTRA, 'unsupported')

    # The picker checks the provider's sign-in state and excludes ambiguous pools.
    # This also works before the first chat and when a different model is active.
    if GOOGLE_ULTRA not in on_demand_usage_providers():
        return unavailable(GOOGLE_ULTRA)
    snapshot = fetch_account_usage(GOOGLE_ULTRA, read_only=True)
    if (not snapshot or snapshot.provider != GOOGLE_ULTRA or snapshot.unavailable_reason
            or not snapshot.windows):
        return unavailable(GOOGLE_ULTRA, 'error')
    window = snapshot.windows[0]
    used = window.used_percent
    if type(used) not in (float, int) or not 0 <= used <= 100:
        return unavailable(GOOGLE_ULTRA, 'error')
    reset = window.reset_at
    if reset and reset.tzinfo is None:
        reset = None
    if reset and reset.timestamp() <= time.time():
        return unavailable(GOOGLE_ULTRA, 'error')
    # model_shares describes the distribution of usage within this one allowance.
    shares = []
    for item in getattr(snapshot, 'model_shares', ()) or ():
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        model, share = item
        if (isinstance(model, str) and re.fullmatch(r'[A-Za-z0-9._/-]{1,160}', model)
                and type(share) in (float, int) and 0 < share <= 100):
            shares.append(f'{safe_text(model)} {share:g}%')
    details = ['Share of usage · ' + ' · '.join(shares[:20])] if used and shares else []
    return dict(provider=GOOGLE_ULTRA, status='ok', source='Hermes · Google AI Ultra',
                fetched_at=snapshot.fetched_at.timestamp(), plan=None, details=details, reason=None,
                windows=[dict(label='Monthly allowance', used_percent=used,
                              remaining_percent=round(100 - used, 1),
                              reset_at=reset.isoformat() if reset else None, scope='account', detail=None)])


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _extract_quota(model_entry):
    if not isinstance(model_entry, dict):
        return None, None
    sub = model_entry.get('quotaInfo')
    qi = sub if isinstance(sub, dict) else model_entry
    rem = qi.get('remainingFraction')
    if rem is None:
        rem = qi.get('remaining_fraction')
    reset_t = qi.get('resetTime')
    if reset_t is None:
        reset_t = qi.get('reset_time')
    reset_t = reset_t if isinstance(reset_t, str) else None
    if rem is not None and not isinstance(rem, bool):
        try:
            fraction = float(rem)
            if math.isfinite(fraction) and 0.0 <= fraction <= 1.0:
                return fraction, reset_t
        except (ValueError, TypeError, OverflowError):
            pass
    return None, reset_t


def _pool_path():
    return Path.home() / '.local' / 'state' / 'agy-pool' / 'state.json'


def _agy_installation():
    # A session marker suffices. The CLI owns all credential access and refresh.
    root = Path.home()
    session = root / '.gemini' / 'antigravity-cli'
    if not (session / 'antigravity-oauth-token').is_file():
        return None
    # Desktop launches with a restricted PATH. Avoid searching the workspace.
    name = 'agy.exe' if os.name == 'nt' else 'agy'
    directories = [root / '.local' / 'bin']
    if os.name != 'nt':
        directories.extend(map(Path, ('/opt/homebrew/bin', '/usr/local/bin', '/usr/bin')))
    for folder in directories:
        binary = folder / name
        if binary.is_file() and os.access(binary, os.X_OK):
            return binary, session
    return None


def antigravity_available():
    return _pool_path().is_file() or _agy_installation() is not None


_CLI_WINDOWS = {
    'gemini-5h': ('Gemini', '5h'),
    'gemini-weekly': ('Gemini', 'weekly'),
    '3p-5h': ('Claude·GPT', '5h'),
    '3p-weekly': ('Claude·GPT', 'weekly'),
    'gemini-argon-wtu-weekly': ('Argon', 'weekly'),
}


def _cli_windows(payload):
    """Only accept documented group windows, never text, emails or model estimates."""
    command = _mapping(payload.get('command'))
    groups = _mapping(command.get('data')).get('groups')
    if (payload.get('status') != 'SUCCESS' or command.get('name') != 'usage'
            or not isinstance(groups, list)):
        return []
    readings = {}
    for group in groups:
        buckets = _mapping(group).get('buckets')
        if not isinstance(buckets, list):
            continue
        for bucket in buckets:
            key = _mapping(bucket).get('id')
            if not isinstance(key, str) or key not in _CLI_WINDOWS:
                continue
            family, period = _CLI_WINDOWS[key]
            if bucket.get('window', period) != period:
                continue
            fraction, reset = _extract_quota(bucket)
            if fraction is None:
                continue
            if reset is not None:
                try:
                    parsed = datetime.fromisoformat(reset.replace('Z', '+00:00'))
                    if parsed.tzinfo is None:
                        reset = None
                except ValueError:
                    reset = None
            remaining = round(100 * fraction, 1)
            label = '5h' if period == '5h' else 'weekly'
            readings[key] = dict(label=f'{family} {label}',
                                 used_percent=round(100 - remaining, 1), remaining_percent=remaining,
                                 reset_at=reset, scope='account', detail=None)
    return [readings[k] for k in _CLI_WINDOWS if k in readings]


def _fetch_antigravity_cli():
    installation = _agy_installation()
    if not installation:
        return unavailable('antigravity-oauth')
    binary, session = installation
    # Keep provider secrets and user workspace settings out of the usage process.
    keep = {'HOME', 'PATH', 'USER', 'USERPROFILE', 'LANG', 'LC_ALL', 'SYSTEMROOT',
            'APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP', 'TMPDIR', 'XDG_CONFIG_HOME',
            'XDG_STATE_HOME', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'HTTPS_PROXY', 'HTTP_PROXY', 'NO_PROXY'}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    try:
        result = subprocess.run([str(binary), 'usage', '--json'], env=env, cwd=session,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=15, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode or len(result.stdout) > 256 * 1024:
            raise ValueError('unavailable')
        windows = _cli_windows(_mapping(json.loads(result.stdout)))
        if not windows:
            raise ValueError('missing quota')
    except (OSError, subprocess.TimeoutExpired, ValueError, RecursionError):
        return unavailable('antigravity-oauth', 'error',
                           'Could not load Google Antigravity quotas. Run agy usage to check the connection and sign-in.')
    return dict(provider='antigravity-oauth', status='ok', source='Google Antigravity CLI',
                fetched_at=time.time(), plan=None, windows=windows, details=[], reason=None)


def fetch_antigravity_pool(*, home=None) -> dict[str, Any]:
    """Read local agy-pool state.json (zero network, strictly read-only)."""
    state_path = _pool_path()
    if not state_path.is_file():
        return unavailable('antigravity-oauth', 'unavailable', 'No local pool state at ~/.local/state/agy-pool/state.json.')
    try:
        with state_path.open('r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError, RecursionError):
        return unavailable('antigravity-oauth', 'error', 'Could not read the pool state.')
    if not isinstance(data, dict):
        return unavailable('antigravity-oauth', 'error', 'Invalid pool state format.')

    raw_queue = data.get('queue')
    queue = list(dict.fromkeys(item for item in raw_queue if isinstance(item, str) and item)) if isinstance(raw_queue, list) else []
    accounts_data = _mapping(data.get('accounts'))
    if not queue and not accounts_data:
        return unavailable('antigravity-oauth', 'unavailable', 'The pool contains no accounts.')

    current = data.get('current') if isinstance(data.get('current'), str) else None
    if not current:
        token_path = Path.home() / '.gemini' / 'antigravity-cli' / 'antigravity-oauth-token'
        if token_path.is_file():
            try:
                with token_path.open('r', encoding='utf-8') as f:
                    token_blob = json.load(f)
                if isinstance(token_blob, dict):
                    cand = token_blob.get('id_token_email') or token_blob.get('email')
                    if cand and isinstance(cand, str):
                        current = cand.strip()
            except Exception:
                pass
    if not current:
        current = queue[0] if len(queue) == 1 else None

    active_acc = _mapping(accounts_data.get(current))
    q = _mapping(active_acc.get('apiQuota'))

    # Only exact, named window groups establish a duration. Model fractions do not.
    def _extract_account_group_map(account_data):
        target_map = {}
        if not isinstance(account_data, dict):
            return target_map
        acc_groups = account_data.get('groups')
        if isinstance(acc_groups, list):
            for group in acc_groups:
                if not isinstance(group, dict) or not isinstance(group.get('name'), str):
                    continue
                g_name = group.get('name', '')
                buckets = group.get('buckets')
                # Native groups contain multiple windows, identified by bucket ID,
                # often weekly BEFORE 5h. Never infer a period from array order.
                if not isinstance(buckets, list):
                    continue
                for bucket in buckets:
                    if _extract_quota(bucket)[0] is None:
                        continue
                    bucket_id = bucket.get('id')
                    bucket_win = bucket.get('window')
                    bucket_nm = bucket.get('name')
                    bucket_str = bucket_nm if isinstance(bucket_nm, str) else ''
                    if isinstance(bucket_id, str):
                        target_map[bucket_id] = bucket
                    elif bucket_win == '5h' or 'Five Hour' in bucket_str or '5-hour' in bucket_str:
                        if 'Gemini' in g_name:
                            target_map.setdefault('gemini-5h', bucket)
                        elif 'Claude' in g_name or '3p' in g_name:
                            target_map.setdefault('3p-5h', bucket)
                    elif bucket_win == 'weekly' or 'Weekly' in bucket_str:
                        if 'Gemini' in g_name:
                            target_map.setdefault('gemini-weekly', bucket)
                        elif 'Claude' in g_name or '3p' in g_name:
                            target_map.setdefault('3p-weekly', bucket)
                    elif len(buckets) == 1:
                        # Older agy-gw model/named groups have one anonymous bucket.
                        target_map[g_name] = bucket
        native_quota_data = account_data.get('nativeQuota')
        native_groups_data = native_quota_data.get('groups') if isinstance(native_quota_data, dict) else None
        if isinstance(native_groups_data, dict):
            for name, entry in native_groups_data.items():
                if _extract_quota(entry)[0] is not None:
                    target_map[name] = entry
        return target_map

    # A reset instant cannot identify a period. Use the same readings for the
    # active card and for each pool member, including explicit zero balances.
    families = (
        ('Gemini', ('gemini-5h',), ('gemini-weekly', 'gemini-1.5-pro-weekly'),
         ('gemini-2.5-pro', 'gemini-2.5-flash', 'gemini-3.8-flash-tiered', 'gemini-3-flash', 'gemini-3.5-flash-lite')),
        ('Claude', ('3p-5h',), ('3p-weekly',),
         ('claude-sonnet-4-6', 'claude-opus-4-6-thinking', 'claude-sonnet-5-5-high', 'claude-sonnet-5-5-medium',
          'claude-sonnet-5-5-low', 'claude-opus-5-5-high', 'claude-opus-5-5-medium', 'claude-opus-5-5-low')),
        ('Argon', (), ('gemini-argon-wtu-weekly',),
         ('gemini-4-argon-high', 'gemini-4-argon-medium', 'gemini-4-argon-low')),
    )

    def readings(account):
        groups = _extract_account_group_map(account)
        models = _mapping(_mapping(account.get('apiQuota')).get('models'))

        def find(names, sources):
            for name in names:
                for source in sources:
                    remaining, reset = _extract_quota(source.get(name))
                    if remaining is not None:
                        return name, round(remaining * 100, 1), reset
            return None

        for family, short, weekly, model_names in families:
            periods = []
            for period, names in (('5h', short), ('weekly', weekly)):
                entry = find(names, (groups,))
                if entry:
                    periods.append((period, *entry))
            if not periods:
                entry = find(model_names, (models, groups))
                if entry:
                    periods.append((None, *entry))
            yield family, periods

    def masked(identity):
        if not identity:
            return 'Unassigned'
        local, sep, domain = identity.partition('@')
        return (local[:2] + ('***' if len(local) > 2 else '') + '@' + domain[:2] + '***'
                if sep else safe_text(identity))

    windows, details = [], [
        'Only named windows are shown as 5h or weekly quotas.',
        safe_text(f'Active account {masked(current)} · Pool size {len(queue)}'),
    ]
    has_readings = False
    for identity in dict.fromkeys([current, *queue]):
        if not identity:
            continue
        active = identity == current
        parts = []
        for family, periods in readings(_mapping(accounts_data.get(identity))):
            labels = []
            for period, name, percent, reset in periods:
                has_readings = True
                labels.append(f"{period or 'unknown window'} {percent:.1f}%")
                if active:
                    label = f'{family} {period}' if period else f'{family} model quota (unknown window)'
                    windows.append(dict(label=label, used_percent=round(100 - percent, 1),
                                        remaining_percent=percent, reset_at=reset,
                                        scope='account' if period else 'model', detail=name))
            if labels or family != 'Argon':
                parts.append(f"{family} [{' · '.join(labels) or 'Unknown'}]")
        tag = ' [Active]' if active else ''
        details.append(safe_text(f'{masked(identity)}{tag} · ' + ' · '.join(parts)))

    interval = q.get('intervalMinutes')
    if type(interval) in (int, float) and 0 < interval <= 1440:
        details.append(f'Sync every {interval}m')

    # Local 7-day session usage for Google/antigravity account if state.db exists
    has_usage = False
    try:
        from usage_core import open_readonly, collect_state_homes
        from contextlib import closing
        target_home = Path(home) if home is not None else Path.home() / '.hermes'
        state_homes = collect_state_homes(target_home)
        tot_cnt, tot_in, tot_out = 0, 0, 0
        deadline = time.monotonic() + 3
        cutoff_7d = time.time() - 7 * 86400
        for sh in state_homes:
            db_path = sh / 'state.db'
            if time.monotonic() >= deadline:
                break
            if db_path.is_file():
                try:
                    with closing(open_readonly(db_path, deadline=deadline)) as con:
                        row = con.execute('''
                            SELECT COUNT(*), SUM(input_tokens), SUM(output_tokens)
                            FROM sessions
                            WHERE billing_provider in ('antigravity-oauth', 'antigravity-pool', 'google-antigravity', 'agy-gw')
                              AND started_at >= ?
                        ''', (cutoff_7d,)).fetchone()
                        if row and row[0]:
                            tot_cnt += int(row[0] or 0)
                            tot_in += int(row[1] or 0)
                            tot_out += int(row[2] or 0)
                except Exception:
                    pass
        if tot_cnt:
            has_usage = True
            details.append(safe_text(f'Last 7 days · Sessions {tot_cnt} · Input {tot_in:,} tokens · Output {tot_out:,} tokens'))
    except Exception:
        pass

    if not has_readings and not has_usage:
        return unavailable('antigravity-oauth')

    last_scan = q.get('lastAttemptAt')
    fetched_epoch = time.time()
    if last_scan:
        try:
            dt = datetime.fromisoformat(last_scan.replace('Z', '+00:00'))
            fetched_epoch = dt.timestamp()
        except Exception:
            pass

    return dict(
        provider='antigravity-oauth',
        status='ok',
        source='Local agy-gw pool',
        fetched_at=fetched_epoch,
        plan='Antigravity Gateway Pool',
        windows=windows,
        details=details,
        reason=None,
    )


def collect_accounts(providers, *, home=None, fetch=None, budget=22) -> dict[str, Any]:
    from concurrent.futures import ThreadPoolExecutor, wait
    import contextvars
    from functools import partial
    # Several accounts of one provider settle shortly before the whole budget ends, so that
    # one slow account cannot take the finished ones down with it.
    fetch_func = fetch or partial(fetch_one, home=home, deadline=time.monotonic() + budget - 1)
    normalized = {('antigravity-oauth' if str(p) in ANTIGRAVITY_ALIASES else str(p)) for p in providers if p}
    names = sorted(normalized, key=lambda n: (n not in SUPPORTED, n))[:64]
    executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix='usage-account')
    futures = {executor.submit(contextvars.copy_context().run, fetch_func, name): name for name in names}
    done, pending = wait(futures, timeout=budget)
    result = {}
    for future in done:
        name = futures[future]
        try:
            result[name] = future.result()
        except Exception:
            result[name] = unavailable(name, 'error', 'Check your sign-in, connection and provider status.')
    for future in pending:
        future.cancel()
        result[futures[future]] = unavailable(futures[future], 'error', 'Provider request timed out.')
    executor.shutdown(wait=False, cancel_futures=True)
    # Production caller is a bounded one-shot process, which exits after serializing this result.
    accounts = []
    for name in names:
        accounts.extend(result[name] if isinstance(result[name], list) else [result[name]])
    return dict(status='ok', fetched_at=time.time(), accounts=accounts,
                warnings=['Provider quotas may include activity outside Hermes.',
                          'Quotas use the active account for each provider. OpenAI Codex lists every signed-in account.'])


def safe_text(value):
    text = str(value or '')[:500]
    # Provider text is data, not markup; still remove URLs and common credential/account forms.
    text = re.sub(r'https?://\S+', '[link omitted]', text)
    text = re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '[account]', text)
    text = re.sub(r'(?i)(bearer\s+\S+|sk-[A-Za-z0-9_-]+|eyJ[A-Za-z0-9_.-]+)', '[redacted]', text)
    return text


def unavailable(provider, status='unavailable', reason='Could not verify sign-in or retrieve usage.'):
    return dict(provider=provider, status=status, source=None, fetched_at=None, plan=None,
                windows=[], details=[], reason=reason)


def snapshot_view(provider, snapshot):
    if snapshot is None:
        return unavailable(provider)
    if snapshot.unavailable_reason:
        return unavailable(provider, reason=safe_text(snapshot.unavailable_reason))
    windows = []
    for item in snapshot.windows:
        used = item.used_percent
        used = float(used) if isinstance(used, (int, float)) and not isinstance(used, bool) and math.isfinite(used) else None
        windows.append(dict(label=safe_text(item.label), used_percent=used,
            remaining_percent=max(0, min(100, 100-used)) if used is not None else None,
            reset_at=item.reset_at.isoformat() if item.reset_at else None,
            scope=item.scope, detail=safe_text(item.detail) or None))
    has_data = bool(windows or snapshot.details)
    return dict(provider=provider, status='ok' if has_data else 'unavailable',
        source=safe_text(snapshot.source), fetched_at=snapshot.fetched_at.timestamp(),
        plan=safe_text(snapshot.plan) or None, windows=windows,
        details=[safe_text(d) for d in snapshot.details],
        reason=None if has_data else unavailable(provider)['reason'])
