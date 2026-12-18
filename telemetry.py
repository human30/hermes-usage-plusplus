"""Local timing-only telemetry: no prompts, responses, URLs or credentials persisted."""
from __future__ import annotations
import math
import queue
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

_QUEUE = queue.Queue(maxsize=256)
_LOCK = threading.Lock()
_THREAD = None


def make_record(payload):
    usage = payload.get('usage')
    duration = payload.get('api_duration')
    if payload.get('error') or not isinstance(usage, dict) or 'output_tokens' not in usage:
        return None
    if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
        return None
    session = str(payload.get('session_id') or '')[:160]
    request = str(payload.get('api_request_id') or '')[:160]
    if not session or not request:
        return None
    started = payload.get('started_at')
    if not isinstance(started, (int, float)) or not math.isfinite(started):
        return None
    output = usage['output_tokens']
    if not isinstance(output, int) or output < 0:
        return None
    return (session, request, str(payload.get('provider') or '')[:128],
            str(payload.get('model') or '')[:256], float(started), float(duration), output)


def save_record(home: Path, record):
    if not record or not home.is_dir():
        return
    folder = home / 'cache' / 'usage-plus'
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / 'metrics.db', timeout=5.0)) as con:
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('''CREATE TABLE IF NOT EXISTS timing(
            session_id TEXT, request_id TEXT, provider TEXT, model TEXT,
            started_at REAL, duration REAL, output_tokens INTEGER,
            PRIMARY KEY(session_id,request_id))''')
        con.execute('INSERT OR IGNORE INTO timing VALUES(?,?,?,?,?,?,?)', record)
        # Bounded disk footprint; DELETE by primary rowid index, never scan conversation data.
        con.execute('DELETE FROM timing WHERE rowid < (SELECT MAX(rowid)-50000 FROM timing)')
        con.commit()


def read_timing(home: Path, cutoff):
    from usage_core import canonical_model, canonical_provider, collect_state_homes
    homes = collect_state_homes(home)
    if not homes:
        return {}
    results = {}
    for h in homes:
        path = h / 'cache' / 'usage-plus' / 'metrics.db'
        state_path = h / 'state.db'
        if not path.exists() or not state_path.is_file():
            continue
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=1.0)) as con:
                con.row_factory = sqlite3.Row
                con.execute('ATTACH DATABASE ? AS history', (state_path.resolve().as_uri() + '?mode=ro',))
                con.execute('PRAGMA query_only=ON')
                deadline = time.monotonic() + 2
                con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
                con.create_function('canonical_model', 1, canonical_model, deterministic=True)
                cols = {r[1] for r in con.execute('PRAGMA history.table_info(sessions)').fetchall()}
                usage_cols = {r[1] for r in con.execute('PRAGMA history.table_info(session_model_usage)').fetchall()}
                s_p = "s.billing_provider" if "billing_provider" in cols else "''"
                s_url = "s.billing_base_url" if "billing_base_url" in cols else "''"
                # Timing stores no URL. Its route is the one recorded on the matching usage
                # row (same session, model and provider), so both resolve to one provider;
                # an ambiguous or missing route stays unknown.
                if {'session_id', 'model', 'billing_provider', 'billing_base_url'} <= usage_cols:
                    route_join = '''LEFT JOIN (SELECT session_id, model, billing_provider,
                                          COUNT(DISTINCT COALESCE(billing_base_url, '')) AS routes,
                                          MAX(billing_base_url) AS route
                                      FROM history.session_model_usage GROUP BY session_id, model, billing_provider) r
                                    ON r.session_id=t.session_id AND r.model=t.model AND r.billing_provider=t.provider'''
                    # A mixed sample can contribute to the model reference only.
                    provider_col = f"""CASE WHEN r.routes > 1 THEN NULL
                                      ELSE canonical_provider(t.provider, {s_p}, {s_url}, t.model, r.route) END"""
                else:
                    route_join = ''
                    provider_col = f"canonical_provider(t.provider, {s_p}, {s_url}, t.model, '')"
                con.create_function('canonical_provider', 5, canonical_provider, deterministic=True)
                rows = con.execute(f'''SELECT {provider_col} AS provider,
                                             lower(canonical_model(t.model)) AS model,
                                             COUNT(*) AS timing_samples,
                                             SUM(t.output_tokens) AS sum_out,
                                             SUM(t.duration) AS sum_dur
                                      FROM timing t JOIN history.sessions s ON s.id=t.session_id {route_join}
                                      WHERE s.started_at >= ?
                                      GROUP BY {provider_col}, lower(canonical_model(t.model))''', (cutoff,)).fetchall()
                for r in rows:
                    key = (r['provider'], r['model'])
                    if key not in results:
                        results[key] = {'provider': r['provider'], 'model': r['model'], 'timing_samples': 0, 'sum_out': 0.0, 'sum_dur': 0.0}
                    results[key]['timing_samples'] += int(r['timing_samples'])
                    results[key]['sum_out'] += float(r['sum_out'] or 0.0)
                    results[key]['sum_dur'] += float(r['sum_dur'] or 0.0)
        except (sqlite3.OperationalError, sqlite3.DatabaseError):
            continue
    final = {}
    for key, data in results.items():
        dur = data['sum_dur']
        avg_tps = (data['sum_out'] / dur) if dur > 0 else None
        avg_lat = (dur / data['timing_samples']) if data['timing_samples'] > 0 else None
        final[key] = {
            'provider': data['provider'],
            'model': data['model'],
            'timing_samples': data['timing_samples'],
            'avg_tps': avg_tps,
            'avg_latency_s': avg_lat,
            'sum_dur': dur,
            'sum_out': data['sum_out'],
            'timing_scope': 'provider_model'
        }
    return final


def _drain():
    while True:
        item = _QUEUE.get()
        try:
            home, record = item
            save_record(home, record)
        except (OSError, sqlite3.Error, ValueError):
            # Metrics must never interrupt the user's LLM call; a dropped sample remains absent.
            pass
        finally:
            _QUEUE.task_done()


def record_call(**payload):
    global _THREAD
    try:
        record = make_record(payload)
        if record is None:
            return
        from hermes_constants import get_hermes_home
        home = Path(get_hermes_home())  # capture owning scope before crossing the thread boundary
        with _LOCK:
            if _THREAD is None or not _THREAD.is_alive():
                # Worker uses explicit paths only; it never reads ambient profile/secret state.
                _THREAD = threading.Thread(target=_drain, daemon=True, name='usage-plus-metrics')
                _THREAD.start()
        _QUEUE.put_nowait((home, record))
    except (queue.Full, OSError, ValueError, TypeError):
        return
