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


SUPPORTED = {'nous', 'openai-codex', 'anthropic', 'openrouter', 'opencode-go', 'antigravity-oauth'}


def fetch_one(provider, *, home=None):
    if provider in ANTIGRAVITY_ALIASES:
        # A configured pool owns the choice of account. Never mix it with
        # windows from a potentially different local CLI sign-in.
        if _pool_path().is_file():
            return fetch_antigravity_pool(home=home)
        return _fetch_antigravity_cli()
    if provider not in SUPPORTED:
        return unavailable(provider, 'unsupported', '검증된 계정 쿼터·잔액 조회 adapter가 없습니다. 로컬 사용량에서 잔액을 추정하지 않습니다.')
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
    from agent.account_usage import fetch_account_usage
    return snapshot_view(provider, fetch_account_usage(provider, read_only=True))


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
            label = '5시간' if period == '5h' else '주간'
            readings[key] = dict(label=f'{family} {label} 한도 (현재 계정)',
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
                           'Google Antigravity 한도를 읽지 못했습니다. agy usage로 로그인과 연결을 확인하세요.')
    return dict(provider='antigravity-oauth', status='ok', source='Google Antigravity CLI',
                fetched_at=time.time(), plan=None, windows=windows, details=[], reason=None)


def fetch_antigravity_pool(*, home=None) -> dict[str, Any]:
    """Read local agy-pool state.json (zero network, strictly read-only)."""
    state_path = _pool_path()
    if not state_path.is_file():
        return unavailable('antigravity-oauth', 'unavailable', '로컬 풀 상태 파일(~/.local/state/agy-pool/state.json)이 없습니다.')
    try:
        with state_path.open('r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError, RecursionError):
        return unavailable('antigravity-oauth', 'error', '풀 상태 파일을 읽을 수 없습니다.')
    if not isinstance(data, dict):
        return unavailable('antigravity-oauth', 'error', '풀 상태 파일 형식이 올바르지 않습니다.')

    raw_queue = data.get('queue')
    queue = list(dict.fromkeys(item for item in raw_queue if isinstance(item, str) and item)) if isinstance(raw_queue, list) else []
    accounts_data = _mapping(data.get('accounts'))
    if not queue and not accounts_data:
        return unavailable('antigravity-oauth', 'unavailable', '풀에 등록된 계정이 없습니다.')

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
            for period, names in (('5시간', short), ('주간', weekly)):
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
            return '미지정'
        local, sep, domain = identity.partition('@')
        return (local[:2] + ('***' if len(local) > 2 else '') + '@' + domain[:2] + '***'
                if sep else safe_text(identity))

    windows, details = [], [
        '5시간·주간 한도는 명시된 기간 버킷만 표시합니다. 모델 쿼터에서 추정하지 않습니다.',
        safe_text(f'활성 계정: {masked(current)} (풀 대기열 {len(queue)}개 계정)'),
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
                labels.append(f"{period or '기간 미확인'} {percent:.1f}%")
                if active:
                    label = f'{family} {period} 한도 (현재 계정)' if period else f'{family} 모델 쿼터 (기간 미확인)'
                    windows.append(dict(label=label, used_percent=round(100 - percent, 1),
                                        remaining_percent=percent, reset_at=reset,
                                        scope='account' if period else 'model', detail=name))
            if labels or family != 'Argon':
                parts.append(f"{family} [{' · '.join(labels) or '미확인'}]")
        tag = ' [Active]' if active else ''
        details.append(safe_text(f'{masked(identity)}{tag} · ' + ' · '.join(parts)))

    interval = q.get('intervalMinutes')
    if type(interval) in (int, float) and 0 < interval <= 1440:
        details.append(f'동기화 주기: {interval}분')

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
            details.append(safe_text(f'로컬 최근 7일 사용: 세션 {tot_cnt}개 · 입력 {tot_in:,} tokens · 출력 {tot_out:,} tokens'))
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
        source='agy-gw pool state (로컬)',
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
    fetch_func = fetch or (partial(fetch_one, home=home) if home is not None else fetch_one)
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
            result[name] = unavailable(name, 'error', '서비스 조회 실패. 인증·네트워크·서비스 상태를 확인하세요.')
    for future in pending:
        future.cancel()
        result[futures[future]] = unavailable(futures[future], 'error', '서비스 조회 시간 초과')
    executor.shutdown(wait=False, cancel_futures=True)
    # Production caller is a bounded one-shot process, which exits after serializing this result.
    return dict(status='ok', fetched_at=time.time(), accounts=[result[n] for n in names],
                warnings=['서비스가 반환한 계정 전체 값입니다. Hermes 외부 사용도 포함될 수 있습니다.',
                          '동일 provider의 여러 계정 중 현재 Hermes가 선택한 자격 증명 기준입니다.'])


def safe_text(value):
    text = str(value or '')[:500]
    # Provider text is data, not markup; still remove URLs and common credential/account forms.
    text = re.sub(r'https?://\S+', '[link omitted]', text)
    text = re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '[account]', text)
    text = re.sub(r'(?i)(bearer\s+\S+|sk-[A-Za-z0-9_-]+|eyJ[A-Za-z0-9_.-]+)', '[redacted]', text)
    return text


def unavailable(provider, status='unavailable', reason='인증 정보 또는 서비스 사용량 응답을 확인할 수 없습니다.'):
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
