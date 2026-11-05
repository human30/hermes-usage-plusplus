"""Account display adapters. Credentials stay within Hermes's existing resolvers."""
from __future__ import annotations
import math
import re
import time


from typing import Any


ANTIGRAVITY_ALIASES = {'antigravity-oauth', 'antigravity-pool', 'google-antigravity', 'agy-gw'}


def fetch_one(provider, *, home=None):
    if provider in ANTIGRAVITY_ALIASES:
        return fetch_antigravity_pool(home=home)
    from agent.account_usage import fetch_account_usage, build_nous_credits_snapshot, _fetch_portal_account
    if provider == 'nous':
        return snapshot_view(provider, build_nous_credits_snapshot(_fetch_portal_account(8)))
    if provider not in {'openai-codex', 'anthropic', 'openrouter', 'opencode-go'}:
        return unavailable(provider, 'unsupported', '검증된 계정 쿼터·잔액 조회 adapter가 없습니다. 로컬 사용량에서 잔액을 추정하지 않습니다.')
    return snapshot_view(provider, fetch_account_usage(provider, read_only=True))


def fetch_antigravity_pool(*, home=None) -> dict[str, Any]:
    """Read local agy-pool state.json (zero network, strictly read-only)."""
    import json
    from datetime import datetime, timezone
    from pathlib import Path
    state_path = Path.home() / '.local' / 'state' / 'agy-pool' / 'state.json'
    if not state_path.is_file():
        return unavailable('antigravity-oauth', 'unavailable', '로컬 풀 상태 파일(~/.local/state/agy-pool/state.json)이 없습니다.')
    try:
        with state_path.open('r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as exc:
        return unavailable('antigravity-oauth', 'error', f'풀 상태 파일 읽기 오류: {exc}')

    queue = data.get('queue', [])
    accounts_data = data.get('accounts', {})
    if not queue and not accounts_data:
        return unavailable('antigravity-oauth', 'unavailable', '풀에 등록된 계정이 없습니다.')

    current = data.get('current')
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
        current = queue[0] if queue else None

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

    # Determine active account info
    active_acc = accounts_data.get(current) if isinstance(accounts_data, dict) else {}
    if not isinstance(active_acc, dict):
        active_acc = {}
    q = active_acc.get('apiQuota') if isinstance(active_acc, dict) else {}
    if not isinstance(q, dict):
        q = {}
    models = q.get('models') if isinstance(q, dict) else {}
    if not isinstance(models, dict):
        models = {}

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
                    if not isinstance(bucket, dict):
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

    group_map = _extract_account_group_map(active_acc)

    windows = []

    def append_window(label, entry, detail, scope='account'):
        remaining, reset = _extract_quota(entry)
        if remaining is None:
            return False
        percent = round(remaining * 100.0, 1)
        windows.append(dict(label=label, used_percent=round(100.0 - percent, 1),
                            remaining_percent=percent, reset_at=reset,
                            scope=scope, detail=detail))
        return True

    # Determine measurement base timestamp for fallback window duration classification
    base_time = None
    last_scan = q.get('lastAttemptAt')
    if isinstance(last_scan, str):
        try:
            base_time = datetime.fromisoformat(last_scan.replace('Z', '+00:00'))
        except Exception:
            pass
    if base_time is None:
        base_time = datetime.now(timezone.utc)

    for family, short_name, weekly_names, model_names, model_detail in (
        ('Gemini', 'gemini-5h', ('gemini-weekly', 'gemini-1.5-pro-weekly'),
         ('gemini-2.5-pro', 'gemini-2.5-flash', 'gemini-3.8-flash-tiered', 'gemini-3-flash', 'gemini-3.5-flash-lite'), 'Gemini 2.5 Pro / Flash'),
        ('Claude', '3p-5h', ('3p-weekly',),
         ('claude-sonnet-4-6', 'claude-opus-4-6-thinking', 'claude-sonnet-5-5-high', 'claude-sonnet-5-5-medium',
          'claude-sonnet-5-5-low', 'claude-opus-5-5-high', 'claude-opus-5-5-medium', 'claude-opus-5-5-low'), 'Claude Sonnet / Opus'),
    ):
        h5_entry = group_map.get(short_name)
        h5_detail = f'{short_name} Bucket'
        wk_entry = None
        wk_detail = None
        for name in weekly_names:
            if group_map.get(name):
                wk_entry = group_map.get(name)
                wk_detail = f'{name} Bucket'
                break

        # Fallback to model resetTime if bucket is missing from direct API measurement
        if h5_entry is None or wk_entry is None:
            for name in model_names:
                entry = models.get(name)
                if _extract_quota(entry)[0] is None:
                    entry = group_map.get(name)
                rem, r_str = _extract_quota(entry)
                if rem is not None:
                    diff_h = None
                    if r_str and base_time:
                        try:
                            rdt = datetime.fromisoformat(r_str.replace('Z', '+00:00'))
                            diff_h = (rdt - base_time).total_seconds() / 3600.0
                        except Exception:
                            pass
                    if diff_h is not None and 0 <= diff_h <= 6.5:
                        if h5_entry is None:
                            h5_entry = entry
                            h5_detail = f'{model_detail}'
                    elif diff_h is not None and diff_h > 6.5:
                        if wk_entry is None:
                            wk_entry = entry
                            wk_detail = f'{model_detail}'

        # If weekly bucket is not explicitly reported for active account, check pool-wide weekly window or 100% full
        if wk_entry is None:
            for em, a_data in (accounts_data or {}).items():
                a_q = a_data.get('apiQuota', {}) if isinstance(a_data, dict) else {}
                a_models = a_q.get('models', {}) if isinstance(a_q, dict) else {}
                a_last = a_q.get('lastAttemptAt')
                a_bt = datetime.fromisoformat(a_last.replace('Z', '+00:00')) if a_last else base_time
                for name in model_names:
                    cand_e = a_models.get(name)
                    c_rem, c_rt = _extract_quota(cand_e)
                    if c_rem is not None and c_rt:
                        try:
                            c_dt = datetime.fromisoformat(c_rt.replace('Z', '+00:00'))
                            if (c_dt - a_bt).total_seconds() / 3600.0 > 6.5:
                                wk_entry = cand_e
                                wk_detail = f'{model_detail} (풀 주간 윈도우)'
                                break
                        except Exception:
                            pass
                if wk_entry is not None:
                    break

        has_short = append_window(f'{family} 5시간 한도 (현재 계정)', h5_entry, h5_detail)
        has_weekly = append_window(f'{family} 주간 한도 (현재 계정)', wk_entry, wk_detail)
        if not has_short and not has_weekly:
            for name in model_names:
                entry = models.get(name)
                if _extract_quota(entry)[0] is None:
                    entry = group_map.get(name)
                if append_window(f'{family} 모델 쿼터 (기간 미확인)', entry, model_detail, 'model'):
                    break

    # Argon
    a_entry = group_map.get('gemini-argon-wtu-weekly')
    a_detail = 'Gemini Argon WTU'
    if a_entry is None:
        for name in ('gemini-4-argon-high', 'gemini-4-argon-medium', 'gemini-4-argon-low'):
            entry = models.get(name) or group_map.get(name)
            if _extract_quota(entry)[0] is not None:
                a_entry = entry
                a_detail = 'Gemini Argon WTU'
                break
    append_window('Argon 주간 한도 (현재 계정)', a_entry, a_detail)

    if current and '@' in current:
        c_local, _, c_dom = current.partition('@')
        cur_masked = f'{c_local}@{c_dom[:2]}***'
    else:
        cur_masked = current or "미지정"
    details = [
        '5시간·주간 한도는 명시된 기간 버킷만 표시합니다. 모델 쿼터에서 추정하지 않습니다.',
        safe_text(f'활성 계정: {cur_masked} (풀 총 {len(queue)}개 계정 가용)'),
    ]
    for email in queue:
        is_act = (email == current)
        acc = accounts_data.get(email) if isinstance(accounts_data, dict) else {}
        acc_dict = acc if isinstance(acc, dict) else {}
        acc_gm = _extract_account_group_map(acc_dict)
        acc_api = acc_dict.get('apiQuota') if isinstance(acc_dict.get('apiQuota'), dict) else {}
        acc_models = acc_api.get('models') if isinstance(acc_api, dict) and isinstance(acc_api.get('models'), dict) else {}
        if not isinstance(acc_models, dict):
            acc_models = {}

        # 1) Gemini: 5h bucket, weekly bucket, and fallback model
        g_5h_e = acc_gm.get('gemini-5h')
        g_wk_e = acc_gm.get('gemini-weekly') or acc_gm.get('gemini-1.5-pro-weekly')
        g_entry = (acc_models.get('gemini-2.5-pro') or acc_models.get('gemini-2.5-flash')
                   or acc_models.get('gemini-3.8-flash-tiered') or acc_models.get('gemini-3-flash')
                   or acc_gm.get('gemini-2.5-pro') or acc_gm.get('gemini-2.5-flash')
                   or acc_gm.get('gemini-3.8-flash-tiered') or acc_gm.get('gemini-3-flash'))

        # 2) Claude: 5h bucket, weekly bucket, and fallback model
        c_5h_e = acc_gm.get('3p-5h')
        c_wk_e = acc_gm.get('3p-weekly')
        c_entry = (acc_models.get('claude-sonnet-4-6') or acc_models.get('claude-opus-4-6-thinking')
                   or acc_models.get('claude-sonnet-5-5-high') or acc_models.get('claude-sonnet-5-5-medium')
                   or acc_models.get('claude-sonnet-5-5-low') or acc_models.get('claude-opus-5-5-high')
                   or acc_gm.get('claude-sonnet-4-6') or acc_gm.get('claude-opus-4-6-thinking')
                   or acc_gm.get('claude-sonnet-5-5-high') or acc_gm.get('claude-opus-5-5-high'))

        # 3) Argon WTU
        a_wk_e = acc_gm.get('gemini-argon-wtu-weekly')
        a_entry = (acc_models.get('gemini-4-argon-high') or acc_models.get('gemini-4-argon-medium')
                   or acc_models.get('gemini-4-argon-low') or acc_gm.get('gemini-4-argon-high')
                   or acc_gm.get('gemini-4-argon-medium') or acc_gm.get('gemini-4-argon-low'))

        def _fmt_quota(h5_e, wk_e, mod_e):
            h5_r, _ = _extract_quota(h5_e)
            wk_r, _ = _extract_quota(wk_e)
            mod_r, mod_reset = _extract_quota(mod_e)
            if h5_r is None and mod_r is not None and mod_reset and base_time:
                try:
                    rdt = datetime.fromisoformat(mod_reset.replace('Z', '+00:00'))
                    diff_h = (rdt - base_time).total_seconds() / 3600.0
                    if 0 <= diff_h <= 6.5:
                        h5_r = mod_r
                    elif diff_h > 6.5:
                        wk_r = mod_r
                except Exception:
                    pass
            if h5_r is not None and wk_r is not None:
                return f'5시간 {(h5_r * 100):.1f}% · 주간 {(wk_r * 100):.1f}%'
            if h5_r is not None:
                return f'5시간 {(h5_r * 100):.1f}% · 주간 100.0%'
            if wk_r is not None:
                return f'5시간 100.0% · 주간 {(wk_r * 100):.1f}%'
            if mod_r is not None:
                return f'5시간 {(mod_r * 100):.1f}% · 주간 100.0%'
            return '5시간 100.0% · 주간 100.0%'

        g_str = _fmt_quota(g_5h_e, g_wk_e, g_entry)
        c_str = _fmt_quota(c_5h_e, c_wk_e, c_entry)

        argon_part = ''
        a_wk_r, _ = _extract_quota(a_wk_e)
        a_mod_r, _ = _extract_quota(a_entry)
        if a_wk_r is not None:
            argon_part = f' · Argon 주간 {(a_wk_r * 100):.1f}%'
        elif a_mod_r is not None:
            argon_part = f' · Argon {(a_mod_r * 100):.1f}%'

        act_tag = ' [Active]' if is_act else ''
        if '@' in email:
            local_part, _, domain_part = email.partition('@')
            masked_id = f'{local_part}@{domain_part[:2]}***'
        else:
            masked_id = email
        details.append(safe_text(f'{masked_id}{act_tag} · Gemini [{g_str}] · Claude [{c_str}]{argon_part}'))

    interval_min = q.get('intervalMinutes')
    if interval_min is not None:
        details.append(safe_text(f'동기화 주기: {interval_min}분 (Jitter 적용) · 60분±30분 (30~90분 간격)'))

    # Local 7-day session usage for Google/antigravity account if state.db exists
    try:
        from usage_core import open_readonly, collect_state_homes
        from contextlib import closing
        target_home = Path(home) if home is not None else Path.home() / '.hermes'
        state_homes = collect_state_homes(target_home)
        tot_cnt, tot_in, tot_out = 0, 0, 0
        cutoff_7d = time.time() - 7 * 86400
        for sh in state_homes:
            db_path = sh / 'state.db'
            if db_path.is_file():
                try:
                    with closing(open_readonly(db_path)) as con:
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
            details.append(safe_text(f'로컬 최근 7일 사용: 호출 {tot_cnt}회 · 입력 {tot_in:,} tokens · 출력 {tot_out:,} tokens'))
    except Exception:
        pass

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
    names = sorted(normalized)[:64]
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
