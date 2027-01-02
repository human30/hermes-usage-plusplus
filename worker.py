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

PRICING_NOTICE = 'Scheduled installations refresh prices daily. Totals exclude models with unknown prices.'


def _bind(home, *, credentials):
    from hermes_constants import set_hermes_home_override
    set_hermes_home_override(home)
    if not credentials:
        return
    from agent.secret_scope import build_profile_secret_scope, set_secret_scope
    set_secret_scope(build_profile_secret_scope(home), profile_home=str(home))


def summary(home, days):
    from usage_core import build_summary, reference_price
    now = time.time()
    days = max(1, min(365, int(days)))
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
        pricing = {'status':'unavailable', 'reason':'The price update module is unavailable.'}
    result = build_summary(home, days, now=now, price_lookup=lookup, native_price_lookup=native_lookup)
    result['pricing'] = pricing
    from telemetry import read_timing
    try:
        timings = read_timing(home, now-days*86400, warnings=result['warnings'])
        # Same model measured on other routes: an explicitly labelled reference only.
        # No provider-wide or global averages, and no invented defaults: an
        # unmeasured model keeps avg_tps/avg_latency_s = None.
        by_model = {}
        for (provider, mod), data in timings.items():
            if data.get('timing_samples', 0) > 0 and data.get('sum_dur', 0) > 0:
                agg = by_model.setdefault(mod, {'sum_out': 0.0, 'sum_dur': 0.0, 'samples': 0})
                agg['sum_out'] += data['sum_out']
                agg['sum_dur'] += data['sum_dur']
                agg['samples'] += data['timing_samples']
                if provider is None:
                    agg['mixed'] = True

        for row in result['models']:
            prov = row['provider']
            mod = row['model_key']
            timing = timings.get((prov, mod))
            if not timing:
                cand = by_model.get(mod)
                if cand:
                    timing = {
                        'avg_tps': cand['sum_out'] / cand['sum_dur'],
                        'avg_latency_s': cand['sum_dur'] / cand['samples'],
                        'timing_samples': cand['samples'],
                        'timing_scope': 'mixed_reference' if cand.get('mixed') else 'model_reference'
                    }
            if timing:
                row.update({k:timing[k] for k in ('avg_tps','avg_latency_s','timing_samples','timing_scope')})
    except Exception:
        result['warnings'].append('Could not load speed measurements.')
    result['warnings'].append('Speed uses output tokens divided by total API time since installation, including the wait for the first token.')
    return result


def accounts(home, *, background=False):
    from accounts import ANTIGRAVITY_ALIASES, BACKGROUND_PROVIDERS, GOOGLE_ULTRA, antigravity_available, collect_accounts
    from hermes_cli.config import load_config_readonly
    from usage_core import open_readonly
    from contextlib import closing
    config = load_config_readonly() or {}
    providers = BACKGROUND_PROVIDERS - ANTIGRAVITY_ALIASES
    # A Google CLI session does not require a Hermes provider or any previous calls.
    if antigravity_available():
        providers.add('antigravity-oauth')
    configured = config.get('providers') if isinstance(config, dict) else None
    if isinstance(configured, dict):
        providers.update(configured)
    try:
        with closing(open_readonly(home/'state.db')) as con:
            providers.update(row[0] for row in con.execute('SELECT DISTINCT billing_provider FROM session_model_usage LIMIT 64') if row[0])
    except Exception:
        pass  # Existing account adapters remain useful without a session database.
    # Unknown names have no adapter. Avoid creating futures for arbitrary route IDs.
    providers &= BACKGROUND_PROVIDERS | ANTIGRAVITY_ALIASES
    # Never let a configured alias or past usage opt this provider into polling.
    if not background:
        providers.add(GOOGLE_ULTRA)
    return collect_accounts(providers, home=home)


def parse_args():
    parser=argparse.ArgumentParser()
    parser.add_argument('kind',choices=['summary','accounts','prices','pricing-status'])
    parser.add_argument('--home',type=Path)
    parser.add_argument('--days',type=int,default=30)
    parser.add_argument('--background', action='store_true')
    return parser.parse_args()


def main(args):
    home = args.home
    if home is None:
        from hermes_constants import get_hermes_home
        home = Path(get_hermes_home())
    # Local SQL and public catalog operations also work with plain Python.
    # Account queries always require Hermes' profile and credential bindings.
    if args.kind == 'accounts':
        _bind(home, credentials=True)
    else:
        try:
            _bind(home, credentials=False)
        except ModuleNotFoundError as exc:
            if exc.name != 'hermes_constants':
                raise
    if args.kind=='summary': return summary(home,max(1,min(365,args.days)))
    if args.kind=='accounts': return accounts(home, background=args.background)
    from pricing_catalog import refresh_prices, status
    if args.kind=='prices':
        refresh_prices(home)
    current=status(home)
    current['notice']=PRICING_NOTICE
    result = {'status':'ok','fetched_at':time.time(),'pricing':current}
    # A refresh tries every source, so "healthy" here means refreshed by this run.
    # Reading the catalog (pricing-status) stays ok: the last good rates still work.
    if args.kind == 'prices' and not current['healthy_sources']:
        result.update(status='error', error='No price source could be refreshed. Last good rates retained.')
    return result


def exit_code(kind, result):
    """Only the scheduled refresh reports failure by exit code; the bridge reads the JSON status."""
    return int(kind == 'prices' and result.get('status') != 'ok')


if __name__=='__main__':
    stream=sys.stdout
    args=parse_args()
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result=main(args)
    except Exception as exc:
        result={'status':'error','fetched_at':time.time(),'error':'Request failed ('+type(exc).__name__+')', 'warnings':[]}
    try:
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    except (ValueError, TypeError, OverflowError):
        result = {'status': 'error', 'error': 'Invalid response data.'}
        payload = json.dumps(result)
    stream.buffer.write(payload.encode('utf-8', errors='backslashreplace') + b'\n')
    stream.flush()
    # Account futures can outlive their provider timeout. A one-shot process owns them,
    # so exit after publishing partial results instead of waiting for an SDK's stuck thread.
    os._exit(exit_code(args.kind, result))
