"""One-shot isolated worker. stdout is a sanitized JSON response, never diagnostics."""
from __future__ import annotations
import argparse
import contextlib
import json
import os
import sys
import time
from functools import partial
from pathlib import Path

PRICING_NOTICE = '가격표는 매일 자동 갱신합니다. 단가 미확인 모델은 환산 합계에서 제외합니다.'


def _bind(home):
    from hermes_constants import set_hermes_home_override
    set_hermes_home_override(home)
    from agent.secret_scope import build_profile_secret_scope, set_secret_scope
    set_secret_scope(build_profile_secret_scope(home), profile_home=str(home))


def summary(home, days):
    from usage_core import build_summary, reference_price
    native_lookup = None
    try:
        from pricing_catalog import PriceSnapshot
        catalog = PriceSnapshot(home)
        lookup = catalog.lookup_price
        native_lookup = partial(catalog.lookup_price, native_only=True)
        pricing = catalog.status()
        pricing['notice'] = PRICING_NOTICE
    except ImportError:
        lookup = reference_price
        pricing = {'status':'unavailable', 'reason':'가격 자동 갱신 모듈이 없습니다.'}
    result = build_summary(home, days, price_lookup=lookup, native_price_lookup=native_lookup)
    result['pricing'] = pricing
    from telemetry import read_timing
    from usage_core import canonical_model
    try:
        timings = read_timing(home, time.time()-days*86400)
        # Build multi-tier fallback tables from timing data
        by_model, by_provider = {}, {}
        for (prov, mod), data in timings.items():
            if data.get('timing_samples', 0) > 0 and data.get('sum_dur', 0) > 0:
                s_dur = data['sum_dur']
                s_out = data['sum_out']
                samp = data['timing_samples']
                # by_model
                if mod not in by_model:
                    by_model[mod] = {'sum_out': 0.0, 'sum_dur': 0.0, 'samples': 0}
                by_model[mod]['sum_out'] += s_out
                by_model[mod]['sum_dur'] += s_dur
                by_model[mod]['samples'] += samp
                # by_provider
                if prov not in by_provider:
                    by_provider[prov] = {'sum_out': 0.0, 'sum_dur': 0.0, 'samples': 0}
                by_provider[prov]['sum_out'] += s_out
                by_provider[prov]['sum_dur'] += s_dur
                by_provider[prov]['samples'] += samp

        tot_samples = sum(d['samples'] for d in by_provider.values())
        tot_dur = sum(d['sum_dur'] for d in by_provider.values())
        tot_out = sum(d['sum_out'] for d in by_provider.values())
        global_fallback = {
            'avg_tps': (tot_out / tot_dur) if tot_dur > 0 else 25.0,
            'avg_latency_s': (tot_dur / tot_samples) if tot_samples > 0 else 5.0,
            'timing_samples': tot_samples,
            'timing_scope': 'global_reference'
        }

        for row in result['models']:
            prov = row['provider']
            mod = row['model'].casefold()
            c_mod = canonical_model(row['model']).casefold()
            timing = timings.get((prov, mod)) or timings.get((prov, c_mod))
            if not timing:
                cand = by_model.get(c_mod) or by_model.get(mod)
                if cand and cand['sum_dur'] > 0:
                    timing = {
                        'avg_tps': cand['sum_out'] / cand['sum_dur'],
                        'avg_latency_s': cand['sum_dur'] / cand['samples'],
                        'timing_samples': cand['samples'],
                        'timing_scope': 'model_reference'
                    }
                elif prov in by_provider and by_provider[prov]['sum_dur'] > 0:
                    p_cand = by_provider[prov]
                    timing = {
                        'avg_tps': p_cand['sum_out'] / p_cand['sum_dur'],
                        'avg_latency_s': p_cand['sum_dur'] / p_cand['samples'],
                        'timing_samples': p_cand['samples'],
                        'timing_scope': 'provider_reference'
                    }
                else:
                    timing = global_fallback
            if timing:
                row.update({k:timing[k] for k in ('avg_tps','avg_latency_s','timing_samples','timing_scope')})
    except Exception:
        result['warnings'].append('토큰 속도 측정 기록을 읽을 수 없습니다.')
    result['warnings'].append('속도는 설치 후 수집한 output tokens / 전체 API 요청 시간입니다. 첫 토큰 대기를 포함하며 순수 decode 속도가 아닙니다.')
    return result


def accounts(home):
    from accounts import collect_accounts
    from hermes_cli.config import load_config_readonly
    from usage_core import open_readonly
    from contextlib import closing
    config = load_config_readonly() or {}
    providers = {'nous','openai-codex','anthropic','openrouter','opencode-go'}
    providers.update((config.get('providers') or {}).keys())
    try:
        with closing(open_readonly(home/'state.db')) as con:
            providers.update(row[0] for row in con.execute('SELECT DISTINCT billing_provider FROM session_model_usage LIMIT 64') if row[0])
    except Exception:
        pass  # Existing account adapters remain useful without a session database.
    return collect_accounts(providers, home=home)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('kind',choices=['summary','accounts','prices','pricing-status'])
    parser.add_argument('--home',type=Path)
    parser.add_argument('--days',type=int,default=30)
    args=parser.parse_args()
    from hermes_constants import get_hermes_home
    home=args.home or Path(get_hermes_home())
    _bind(home)
    if args.kind=='summary': return summary(home,max(1,min(365,args.days)))
    if args.kind=='accounts': return accounts(home)
    from pricing_catalog import refresh_prices, status
    if args.kind=='prices':
        refresh_prices(home)
    current=status(home)
    current['notice']=PRICING_NOTICE
    return {'status':'ok','fetched_at':time.time(),'pricing':current}


if __name__=='__main__':
    stream=sys.stdout
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result=main()
    except Exception as exc:
        result={'status':'error','fetched_at':time.time(),'error':'조회 실패 ('+type(exc).__name__+')', 'warnings':[]}
    stream.write(json.dumps(result,ensure_ascii=True,allow_nan=False)+'\n')
    stream.flush()
    # Account futures can outlive their provider timeout. A one-shot process owns them,
    # so exit after publishing partial results instead of waiting for an SDK's stuck thread.
    os._exit(0)
