"""Daily official price refresh plus a coverage audit for every Hermes home.

Runs without Hermes imports so a system scheduler or a plain interpreter can
execute it: it refreshes the official price catalog, then proves that every
(provider, model) this home has actually used resolves to a published tariff.
A model without a price is a failure, never a silent blank cell.

Exit codes: 0 every observed model priced, 1 at least one model unpriced,
2 the run itself could not complete.
"""
from __future__ import annotations

from functools import partial
import argparse
import json
import os
import sqlite3
import stat
import sys
import tempfile
import time
from pathlib import Path

MAX_MODELS = 4096
MAX_REPORT_BYTES = 1024 * 1024
QUERY_BUDGET_SECONDS = 3
REPORT_SCHEMA_VERSION = 1
CACHE_SUBDIR = Path('cache') / 'usage-plus'
REPORT_NAME = 'coverage.json'

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pricing_catalog  # noqa: E402  (sibling module, stdlib-only)
from usage_core import canonical_provider, provider_sql, price_usage  # noqa: E402


def observed_models(home):
    """Read billable components per route. Only a genuinely empty DB implies no work."""
    database = Path(home) / 'state.db'
    try:
        database.lstat()
    except FileNotFoundError:
        # An existing, newly created Hermes home may not have any usage yet.
        return []
    # Follow valid symlinks, but never interpret a broken link, directory or
    # other unreadable state path as proof of a successful zero-model audit.
    if not stat.S_ISREG(database.stat().st_mode):
        raise ValueError('invalid_state_database')
    con = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True, timeout=0.5)
    try:
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA query_only=ON')
        deadline = time.monotonic() + QUERY_BUDGET_SECONDS
        con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        session_cols = {r[1] for r in con.execute('PRAGMA table_info(sessions)')}
        usage_cols = {r[1] for r in con.execute('PRAGMA table_info(session_model_usage)')}
        if not usage_cols:
            if session_cols and con.execute('SELECT 1 FROM sessions LIMIT 1').fetchone():
                raise sqlite3.DatabaseError('missing usage table')
            return []
        con.create_function('canonical_provider', 5, canonical_provider, deterministic=True)
        route = provider_sql(usage_cols, session_cols)
        join = 'LEFT JOIN sessions s ON s.id=u.session_id' if session_cols else ''
        rows = con.execute(f'''SELECT u.billing_provider AS recorded, u.model AS raw_model,
                {route} AS provider, SUM(u.api_call_count) AS api_calls,
                SUM(u.input_tokens) AS input_tokens, SUM(u.output_tokens) AS output_tokens,
                SUM(u.cache_read_tokens) AS cache_read_tokens, SUM(u.cache_write_tokens) AS cache_write_tokens
                FROM session_model_usage u {join}
                WHERE u.model IS NOT NULL AND u.model != ''
                GROUP BY 1, 2, 3 ORDER BY api_calls DESC, u.model LIMIT ?''', (MAX_MODELS + 1,)).fetchall()
        if len(rows) > MAX_MODELS:
            raise ValueError('coverage_limit_exceeded')
        return [dict(row) for row in rows]
    finally:
        con.close()


def official_reference():
    """Official-docs reference fallback from Hermes' bundled rate snapshot.

    This script must also run from a plain interpreter (systemd, cron), where
    Hermes' own package directory is not on sys.path. The runtime is added only
    when it really exists, and a missing runtime degrades the audit to the
    refreshed catalog instead of failing every home.
    """
    base = Path(os.environ.get('HERMES_HOME') or (Path.home() / '.hermes'))
    runtime = base / 'hermes-agent'
    if (runtime / 'agent' / 'usage_pricing.py').is_file() and str(runtime) not in sys.path:
        sys.path.insert(0, str(runtime))
    try:
        from agent.usage_pricing import BillingRoute  # noqa: F401  (probe only)
        from usage_core import canonical_model, reference_price
    except Exception:  # noqa: BLE001 - no runtime means no reference tier
        return None, None
    return reference_price, canonical_model


def audit(pairs, snapshot, reference=None):
    """Coverage for this home: which observed models resolve to a tariff."""
    reference_price = reference[0] if reference else None

    def runtime(provider, model):
        try:
            return reference_price(provider, model)
        except Exception:  # A changed runtime snapshot leaves this tariff unknown.
            return None

    native = partial(snapshot.lookup_price, native_only=True)
    missing = []
    for part in pairs:
        value, _, _ = price_usage(part, snapshot.lookup_price, native, runtime if reference_price else None)
        if value is None:
            missing.append({'provider': part['recorded'] or '', 'model': part['raw_model']})
    return missing


def _write_report(home, report):
    directory = Path(home) / CACHE_SUBDIR
    directory.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    payload = json.dumps(report, ensure_ascii=True, allow_nan=False, sort_keys=True)
    if len(payload.encode('utf-8')) > MAX_REPORT_BYTES:
        raise ValueError('report_too_large')
    temporary = None
    try:
        fd, temporary = tempfile.mkstemp(prefix='.coverage-', suffix='.tmp', dir=directory)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            if hasattr(os, 'fchmod'):
                os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, directory / REPORT_NAME)
        temporary = None
        if os.name != 'nt':  # Windows cannot open a directory with os.open.
            handle = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(handle)
            finally:
                os.close(handle)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
    return directory / REPORT_NAME


def report(home, *, refresh=True, payloads=None):
    """Refresh (optional) and audit one home. Returns the persisted report."""
    home = Path(home).resolve(strict=True)
    if not home.is_dir():
        raise NotADirectoryError(home)
    if refresh:
        pricing_catalog.refresh_prices(home, sources=payloads)
    snapshot = pricing_catalog.PriceSnapshot(home)
    status = snapshot.status()
    pairs = observed_models(home)
    reference = official_reference()
    missing = audit(pairs, snapshot, reference)
    result = {
        'schema_version': REPORT_SCHEMA_VERSION,
        'home': str(home),
        'checked_at': time.time(),
        'refreshed': bool(refresh),
        'updated_at': status.get('updated_at'),
        'stale': bool(status.get('stale')),
        'price_count': int(status.get('price_count') or 0),
        'sources': {name: {'status': info.get('status'), 'stale': bool(info.get('stale')),
                           'count': int(info.get('count') or 0),
                           'error': info.get('error')}
                    for name, info in (status.get('sources') or {}).items()},
        'models': len(pairs),
        'priced': len(pairs) - len(missing),
        'missing': missing,
        'complete': not missing,
        'reference': 'hermes_runtime' if reference[0] is not None else 'catalog_only',
    }
    result['report_path'] = str(_write_report(home, result))
    return result


def discover_homes():
    """The default home and every profile, each only if this plugin is installed there."""
    base = Path(os.environ.get('HERMES_HOME') or (Path.home() / '.hermes'))
    homes = [base] if (base / 'plugins' / 'usage-plus').is_dir() else []
    profiles = base / 'profiles'
    if profiles.is_dir():
        for entry in sorted(profiles.iterdir()):
            if entry.is_dir() and (entry / 'plugins' / 'usage-plus').is_dir():
                homes.append(entry)
    return homes


def run(homes, *, refresh=True):
    reports, errors, incomplete = [], 0, 0
    payloads = None
    if refresh and len(homes) > 1:
        # Public list prices are the same for every home: download them once.
        payloads = pricing_catalog.fetch_payloads()
    for home in homes:
        try:
            home = Path(home).resolve()
            item = report(home, refresh=refresh, payloads=payloads)
        except Exception as exc:  # noqa: BLE001 - one bad home must not hide the others
            errors += 1
            reports.append({'home': str(home), 'complete': False, 'error': type(exc).__name__})
            continue
        incomplete += 0 if item['complete'] else 1
        reports.append(item)
    if errors == len(homes):
        return reports, 2
    return reports, 1 if (errors or incomplete) else 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Refresh the official price catalog and audit model price coverage.')
    parser.add_argument('--home', type=Path, action='append', default=[],
                        help='Hermes home to refresh and audit (repeatable)')
    parser.add_argument('--all-homes', action='store_true',
                        help='the default home and every profile, each only if this plugin is installed there')
    parser.add_argument('--no-refresh', action='store_true', help='audit the cached catalog only')
    parser.add_argument('--json', action='store_true', help='print the full report as JSON')
    args = parser.parse_args(argv)
    homes = list(args.home) or (discover_homes() if args.all_homes else [])
    if not homes:
        print('no Hermes home with the usage-plus plugin was found', file=sys.stderr)
        return 2
    reports, code = run(homes, refresh=not args.no_refresh)
    if args.json:
        print(json.dumps(reports, ensure_ascii=True, allow_nan=False, indent=2))
    else:
        for item in reports:
            if 'error' in item:
                print(f"{item['home']}: audit failed ({item['error']})", file=sys.stderr)
                continue
            print(f"{item['home']}: {item['priced']}/{item['models']} models priced, "
                  f"{len(item['sources'])} sources, stale={item['stale']}")
            for miss in item['missing']:
                print(f"  MISSING {miss['provider'] or '(none)'} {miss['model']}", file=sys.stderr)
    return code


if __name__ == '__main__':
    sys.exit(main())
