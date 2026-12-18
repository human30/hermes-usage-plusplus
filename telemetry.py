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
    from usage_core import group_key, canonical_provider, collect_state_homes, _route_key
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
                con.create_function('group_key', 1, group_key, deterministic=True)
                con.create_function('route_key', 1, _route_key, deterministic=True)
                cols = {r[1] for r in con.execute('PRAGMA history.table_info(sessions)').fetchall()}
                usage_cols = {r[1] for r in con.execute('PRAGMA history.table_info(session_model_usage)').fetchall()}
                s_p = "s.billing_provider" if "billing_provider" in cols else ("s.model_provider" if "model_provider" in cols else "''")
                s_url = "s.billing_base_url" if "billing_base_url" in cols else "''"
                # Look up only routes with timing samples in the requested period.
                # Group before joining to avoid duplicating samples across billing modes.
                if {'session_id', 'model', 'billing_provider', 'billing_base_url'} <= usage_cols:
                    route_join = '''LEFT JOIN history.session_model_usage u
                                     ON u.session_id=t.session_id AND u.model=t.model AND u.billing_provider=t.provider
                                     GROUP BY t.session_id, t.model, t.provider'''
                    provider_col = '''CASE WHEN COUNT(DISTINCT route_key(u.billing_base_url)) > 1 THEN NULL
                                      ELSE canonical_provider(t.provider, t.session_provider, t.session_url,
                                                              t.model, MAX(u.billing_base_url)) END'''
                else:
                    route_join = ''
                    provider_col = "canonical_provider(t.provider, t.session_provider, t.session_url, t.model, '')"
                con.create_function('canonical_provider', 5, canonical_provider, deterministic=True)
                rows = con.execute(f'''WITH samples AS (
                        SELECT t.session_id, t.model, t.provider,
                               {s_p} AS session_provider, {s_url} AS session_url,
                               COUNT(*) AS n, SUM(t.output_tokens) AS tokens, SUM(t.duration) AS duration
                        FROM timing t JOIN history.sessions s ON s.id=t.session_id
                        WHERE s.started_at >= ?
                        GROUP BY t.session_id, t.model, t.provider
                    ), routed AS (
                        SELECT {provider_col} AS provider, group_key(t.model) AS model, t.n, t.tokens, t.duration
                        FROM samples t {route_join}
                    )
                    SELECT provider, model, SUM(n) AS timing_samples, SUM(tokens) AS sum_out, SUM(duration) AS sum_dur
                    FROM routed GROUP BY provider, model''', (cutoff,)).fetchall()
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
            'timing_scope': 'provider_model' if data['provider'] is not None else 'mixed_reference'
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
