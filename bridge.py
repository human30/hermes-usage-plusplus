"""Thin gateway bridge. Heavy imports, SQL and HTTP run in killable child processes."""
from __future__ import annotations
from concurrent.futures import Future, TimeoutError
import hashlib
import json
import math
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path

MAX_RESPONSE_BYTES = 2_000_000
# Slightly shorter than the 60s and 300s client polls, so that a poll arriving a
# moment early still loads new data instead of replaying the previous answer.
USAGE_TTL = 55
ACCOUNTS_TTL = 290
# The last good answer is kept on disk only to fill the page until fresh data
# arrives. Raise the version whenever the saved fields change meaning.
SAVED_VERSION = 1
SAVED_DAYS = {7, 30, 90}
SAVED_MAX_AGE = 7 * 86400
_MODEL_FIELDS = ('model', 'model_key', 'provider', 'billing_mode', 'billing_modes', 'model_variants',
                 'sessions', 'model_sessions', 'api_calls', 'main_calls', 'aux_calls',
                 'input_tokens', 'output_tokens', 'reasoning_tokens', 'prompt_tokens',
                 'cache_read_tokens', 'cache_write_tokens', 'cache_hit_pct',
                 'actual_cost_usd', 'estimated_cost_usd', 'api_value_usd', 'api_value_partial',
                 'pricing_basis', 'pricing_provider', 'pricing_model',
                 'avg_tps', 'avg_latency_s', 'timing_samples', 'timing_scope')
_ACCOUNT_FIELDS = ('provider', 'label', 'active', 'status', 'source', 'fetched_at', 'plan', 'windows', 'details', 'reason')
_SOURCE_FIELDS = ('status', 'count', 'checked_at', 'stale')


class SnapshotCache:
    def __init__(self):
        self._guard = threading.Lock()
        self._slots = threading.BoundedSemaphore(2)
        self._values = {}
        self._busy = {}
        # Raised by discard(), so that a read started before it cannot publish after it.
        self._generations = {}

    def _failure(self, key, reason):
        prior = self._values.get(key)
        if prior:
            return {**prior[1], 'status': 'stale', 'error': reason}
        return error_result(reason)

    def discard(self, key):
        """Forget the value and disown any read of it that is still running."""
        with self._guard:
            self._values.pop(key, None)
            self._generations[key] = self._generations.get(key, 0) + 1

    def generation(self, key):
        with self._guard:
            return self._generations.get(key, 0)

    def get(self, key, loader, *, ttl=60, queue_timeout=0, retain=True):
        with self._guard:
            cached = self._values.get(key)
            if cached and time.monotonic() - cached[0] < ttl:
                return cached[1]
            # A disowned read keeps its place in the backlog, but nobody joins it.
            generation = self._generations.get(key, 0)
            pending = self._busy.get((key, generation))
            if pending is None:
                # A new dashboard can issue one account request and all three
                # date ranges before the first worker exits. Bound both the
                # running set and its backlog, including cancelled HTTP calls.
                if len(self._busy) >= 4:
                    return self._failure(key, 'Another request is running. Try again shortly.')
                self._busy[key, generation] = shared = Future()
        if pending is not None:
            # Concurrent tabs may request the same snapshot before the first load
            # has a cached value. Join that worker without holding the cache lock.
            try:
                return pending.result(timeout=31 + queue_timeout)
            except TimeoutError:
                with self._guard:
                    return self._failure(key, 'The previous request timed out.')
        # Wait outside the guard so completed workers can release their slots.
        acquired = False
        try:
            acquired = self._slots.acquire(timeout=queue_timeout)
            if not acquired:
                with self._guard:
                    result = self._failure(key, 'Another request is running. Try again shortly.')
                shared.set_result(result)
                return result
            # The data is as old as the start of the read, not its end.
            loaded_at = time.monotonic()
            try:
                result = loader()
                if not isinstance(result, dict):
                    result = error_result('Invalid response')
            except Exception:
                result = error_result('Request failed')
            with self._guard:
                if result.get('status') != 'ok':
                    result = self._failure(key, result.get('error') or 'Request failed')
                elif retain and generation == self._generations.get(key, 0):
                    if len(self._values) >= 32 and key not in self._values:
                        self._values.pop(next(iter(self._values)))
                    self._values[key] = (loaded_at, result)
            shared.set_result(result)
            return result
        finally:
            with self._guard:
                del self._busy[key, generation]
                if acquired:
                    self._slots.release()


CACHE = SnapshotCache()
# Explicit and background account reads write the same saved file. Checking
# whether a read is still current and writing its result must be one step.
_ACCOUNTS_SAVE = threading.Lock()


def _pick(row, fields):
    return {key: row[key] for key in fields if key in row}


def _saved_view(kind, result):
    """Only what the page shows, without anything tied to one particular login."""
    view = _pick(result, ('status', 'fetched_at', 'warnings'))
    if kind == 'accounts':
        # The Google AI Ultra allowance belongs to one login and is never written to disk.
        view['accounts'] = [_pick(row, _ACCOUNT_FIELDS) for row in result['accounts']
                            if row['status'] == 'ok' and row['provider'] != 'google-ai-ultra']
        return view
    view['models'] = [_pick(row, _MODEL_FIELDS) for row in result['models']]
    view['totals'] = result['totals']
    pricing = result.get('pricing') or {}
    view['pricing'] = {**_pick(pricing, ('price_count', 'stale', 'notice')), 'sources': {
        name: _pick(info, _SOURCE_FIELDS) for name, info in (pricing.get('sources') or {}).items()}}
    return view


def _saved_file(home, kind, days):
    name = f'summary-{days}' if kind == 'summary' else kind
    return Path(home) / 'cache' / 'usage-plus' / 'last' / f'{name}.json'


def _saved_header(kind, days, body):
    # The digest rejects a cut-off or edited file as a whole, so the page never
    # has to cope with a half-valid one.
    label = f'{kind}-{days}' if kind == 'summary' else kind
    return f'usage-plus {SAVED_VERSION} {label} {hashlib.sha256(body).hexdigest()}'.encode()


def save_last(home, kind, days, result):
    """Best effort: a page that cannot be saved is still a good page."""
    if kind == 'summary' and days not in SAVED_DAYS:
        return
    temporary = None
    try:
        path = _saved_file(home, kind, days)
        body = json.dumps(_saved_view(kind, result), allow_nan=False, separators=(',', ':')).encode()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # mkstemp creates the file readable by its owner only; the rename keeps that.
        handle, temporary = tempfile.mkstemp(prefix='.last-', suffix='.tmp', dir=path.parent)
        with os.fdopen(handle, 'wb') as stream:
            stream.write(_saved_header(kind, days, body) + b'\n' + body)
        os.replace(temporary, path)
        temporary = None
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        pass
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def read_last(home, kind, days):
    """The last good answer, marked as saved. Never starts a worker or asks a provider."""
    try:
        with _saved_file(home, kind, days).open('rb') as stream:
            header, _, body = stream.read(MAX_RESPONSE_BYTES + 1).partition(b'\n')
        if header == _saved_header(kind, days, body):
            result = json.loads(body, parse_float=_finite_number, parse_constant=_finite_number)
            # A few minutes of clock correction are normal; more means an unusable time.
            if -300 < time.time() - result['fetched_at'] < SAVED_MAX_AGE:
                return {**result, 'saved': True}
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        pass
    return {'status': 'ok', 'saved': True, 'empty': True}


def fetch_snapshot(kind, days=30, *, refresh=False, background=False, saved=False):
    import sys
    import hermes_constants
    from tools.environments.local import served_profile_child_env
    home = Path(hermes_constants.get_hermes_home())
    if kind not in {'summary','accounts','pricing-status'}:
        return error_result('Unsupported request')
    if saved:
        return read_last(home, kind, days)
    background = kind == 'accounts' and background
    key = (str(home.resolve()), kind, days if kind=='summary' else 0, background)
    generation = CACHE.generation(key)
    def load():
        env = served_profile_child_env(target_home=home, inherit_credentials=kind == 'accounts')
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        env['HERMES_HOME'] = str(home)
        env['PYTHONPATH'] = os.pathsep.join(dict.fromkeys([str(Path(hermes_constants.__file__).resolve().parent), *[p for p in sys.path if p]]))
        env['PYTHONIOENCODING'] = 'utf-8'
        command = [sys.executable, str(Path(__file__).with_name('worker.py')), kind,
                   '--home', str(home), '--days', str(days)]
        if background:
            command.append('--background')
        result = run_child(command, timeout=30, env=env, scratch=home/'cache'/'scratch')
        if result.get('status') != 'ok':
            return result
        if kind == 'accounts':
            with _ACCOUNTS_SAVE:
                if not background:
                    # Neither the next poll nor one that is still running may put
                    # back quotas older than the ones about to be shown.
                    CACHE.discard((*key[:-1], True))
                if not background or generation == CACHE.generation(key):
                    save_last(home, kind, days, result)
        elif kind == 'summary':
            save_last(home, kind, days, result)
        return result
    ttl = ACCOUNTS_TTL if background else USAGE_TTL
    # An explicit read can contain a Google allowance tied to a particular login.
    # Coalesce concurrent requests, but never reuse it after the view closes.
    return CACHE.get(key, load, ttl=0 if refresh else ttl, queue_timeout=6,
                     retain=kind != 'accounts' or background)


def error_result(reason):
    return dict(status='error', fetched_at=time.time(), error=reason, warnings=[reason])


def _finite_number(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError('nonfinite worker response')
    return value


def run_child(command, *, timeout: float=30, env=None, scratch=None):
    """Spool output to disk, cap what the gateway reads, kill/reap on deadline.

    Worker code is trusted, not a sandbox. The process boundary contains normal
    Python crashes and blocking I/O; it does not impose OS CPU/RAM limits.
    """
    scratch = scratch or tempfile.gettempdir()
    spool_dir = scratch
    try:
        Path(scratch).mkdir(parents=True, exist_ok=True)
    except OSError:
        spool_dir = None
    try:
        with tempfile.TemporaryFile(dir=spool_dir) as output:
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output,
                stderr=subprocess.DEVNULL, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
                return error_result('The request timed out and the worker stopped.')
            if proc.returncode:
                return error_result('The worker failed. The gateway is still running.')
            if os.fstat(output.fileno()).st_size > MAX_RESPONSE_BYTES:
                return error_result('The response exceeds the size limit.')
            output.seek(0)
            result = json.load(output, parse_float=_finite_number, parse_constant=_finite_number)
            if not isinstance(result, dict) or result.get('status') not in {'ok','error','stale'}:
                return error_result('Invalid response')
            return result
    except (OSError, ValueError, TypeError, RecursionError):
        return error_result('Could not start the worker or read its response.')
