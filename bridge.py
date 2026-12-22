"""Thin gateway bridge. Heavy imports, SQL and HTTP run in killable child processes."""
from __future__ import annotations
from concurrent.futures import Future, TimeoutError
import json
import math
import os
import subprocess
import tempfile
import time
from pathlib import Path

MAX_RESPONSE_BYTES = 2_000_000
# Slightly shorter than the 60s and 300s client polls, so that a poll arriving a
# moment early still loads new data instead of replaying the previous answer.
USAGE_TTL = 55
ACCOUNTS_TTL = 290


class SnapshotCache:
    def __init__(self):
        import threading
        self._guard = threading.Lock()
        self._slots = threading.BoundedSemaphore(2)
        self._values = {}
        self._busy = {}

    def _failure(self, key, reason):
        prior = self._values.get(key)
        if prior:
            return {**prior[1], 'status': 'stale', 'error': reason}
        return error_result(reason)

    def discard(self, key):
        with self._guard:
            self._values.pop(key, None)

    def get(self, key, loader, *, ttl=60, queue_timeout=0, retain=True):
        with self._guard:
            cached = self._values.get(key)
            if cached and time.monotonic() - cached[0] < ttl:
                return cached[1]
            pending = self._busy.get(key)
            if pending is None:
                # A new dashboard can issue one account request and all three
                # date ranges before the first worker exits. Bound both the
                # running set and its backlog, including cancelled HTTP calls.
                if len(self._busy) >= 4:
                    return self._failure(key, 'Another request is running. Try again shortly.')
                self._busy[key] = shared = Future()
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
                elif retain:
                    if len(self._values) >= 32 and key not in self._values:
                        self._values.pop(next(iter(self._values)))
                    self._values[key] = (loaded_at, result)
            shared.set_result(result)
            return result
        finally:
            with self._guard:
                del self._busy[key]
                if acquired:
                    self._slots.release()


CACHE = SnapshotCache()


def fetch_snapshot(kind, days=30, *, refresh=False, background=False):
    import sys
    import hermes_constants
    from tools.environments.local import served_profile_child_env
    home = Path(hermes_constants.get_hermes_home())
    if kind not in {'summary','accounts','pricing-status'}:
        return error_result('Unsupported request')
    background = kind == 'accounts' and background
    key = (str(home.resolve()), kind, days if kind=='summary' else 0, background)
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
        return run_child(command, timeout=30, env=env, scratch=home/'cache'/'scratch')
    ttl = ACCOUNTS_TTL if background else USAGE_TTL
    # An explicit read can contain a Google allowance tied to a particular login.
    # Coalesce concurrent requests, but never reuse it after the view closes.
    result = CACHE.get(key, load, ttl=0 if refresh else ttl, queue_timeout=6,
                       retain=kind != 'accounts' or background)
    if kind == 'accounts' and not background and result.get('status') == 'ok':
        # The next poll must not put back quotas older than the ones just shown.
        CACHE.discard((*key[:-1], True))
    return result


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
