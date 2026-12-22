import importlib.util
import sys
import time
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

class IsolationTests(unittest.TestCase):
    def setUp(self):
        # Unit tests only mock the process environment boundary when running
        # outside Hermes. A bundled-runtime run exercises the real integration.
        if importlib.util.find_spec('hermes_constants') is None:
            from types import SimpleNamespace
            from unittest.mock import patch
            modules = patch.dict(sys.modules, {
                'hermes_constants': SimpleNamespace(__file__=__file__, get_hermes_home=Path.cwd),
                'tools.environments.local': SimpleNamespace(served_profile_child_env=lambda **kw: {}),
            })
            modules.start()
            self.addCleanup(modules.stop)

    def test_worker_crash_and_timeout_are_bounded_sanitized(self):
        self.assertIsNotNone(importlib.util.find_spec('bridge'), 'isolated bridge missing')
        from bridge import run_child
        start = time.monotonic()
        timed = run_child([sys.executable, '-c', 'import time; time.sleep(60)'], timeout=.2)
        self.assertEqual(timed['status'], 'error')
        self.assertLess(time.monotonic()-start, 4)
        failed = run_child([sys.executable, '-c', "import sys; print('SECRET',file=sys.stderr); sys.exit(7)"], timeout=2)
        self.assertEqual(failed['status'], 'error')
        self.assertNotIn('SECRET', str(failed))
        ok = run_child([sys.executable, '-c', 'print(\'{"status":"ok","models":[]}\')'], timeout=2)
        self.assertEqual(ok['status'], 'ok')

    def test_cache_reuses_success_retains_stale_and_bounds_concurrency(self):
        import bridge
        self.assertTrue(hasattr(bridge, 'SnapshotCache'), 'cache controller missing')
        cache = bridge.SnapshotCache()
        calls = []
        def success():
            calls.append(1)
            return {'status':'ok','fetched_at':10,'models':[{'model':'kept'}]}
        first = cache.get('x', success, ttl=60)
        self.assertEqual(cache.get('x', success, ttl=60), first)
        self.assertEqual(len(calls), 1)
        stale = cache.get('x', lambda: bridge.error_result('timeout'), ttl=0)
        self.assertEqual(stale['status'], 'stale')
        self.assertEqual(stale['models'][0]['model'], 'kept')
        self.assertEqual(stale['fetched_at'], 10)
        cache._slots.acquire(); cache._slots.acquire()
        try:
            denied = cache.get('new', success, ttl=0)
            self.assertEqual(denied['status'], 'error')
            self.assertEqual(len(calls), 1)
        finally:
            cache._slots.release(); cache._slots.release()

    def test_concurrent_cold_reads_share_one_result_and_no_cache_slot_leaks(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        import bridge
        cache = bridge.SnapshotCache()
        started, joined = threading.Event(), threading.Event()
        calls = []
        def load():
            calls.append(1)
            started.set()
            if not joined.wait(2):
                raise RuntimeError('second reader never joined')
            return {'status': 'ok', 'models': ['shared']}
        class Shared(bridge.Future):
            def result(self, timeout=None):
                joined.set()
                return super().result(timeout)
        with patch.object(bridge, 'Future', Shared), ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(cache.get, 'key', load)
            self.assertTrue(started.wait(2))
            second = pool.submit(cache.get, 'key', load)
            self.assertEqual(first.result(3), {'status': 'ok', 'models': ['shared']})
            self.assertEqual(second.result(3), first.result())
        self.assertEqual(len(calls), 1)
        self.assertEqual(cache.get('key', lambda: None, ttl=0)['status'], 'stale')

    def test_fast_period_changes_queue_behind_initial_account_and_usage_requests(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        import bridge
        cache = bridge.SnapshotCache()
        release = threading.Event()
        full = threading.Event()
        ready = threading.Barrier(3)
        active = peak = 0
        lock = threading.Lock()
        def load(*args, **kwargs):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            if not release.is_set():
                ready.wait(timeout=4)
                release.wait(timeout=5)
            with lock:
                active -= 1
            return {'status': 'ok'}
        acquire = cache._slots.acquire
        def acquire_slot(*args, **kwargs):
            with cache._guard:
                if len(cache._busy) == 4:
                    full.set()
            return acquire(*args, **kwargs)
        with patch.object(bridge, 'CACHE', cache), patch.object(bridge, 'run_child', load), \
                patch.object(cache._slots, 'acquire', acquire_slot), ThreadPoolExecutor(max_workers=4) as pool:
            try:
                requests = [pool.submit(bridge.fetch_snapshot, kind) for kind in ('summary', 'accounts')]
                ready.wait(timeout=4)
                requests.extend(pool.submit(bridge.fetch_snapshot, 'summary', days) for days in (7, 90))
                self.assertTrue(full.wait(3))
                self.assertEqual(cache.get('overflow', lambda: self.fail('backlog exceeded'))['status'], 'error')
            finally:
                release.set()
            self.assertEqual([r.result(5)['status'] for r in requests], ['ok'] * 4)
            self.assertEqual(peak, 2)
            self.assertEqual(cache._busy, {})

    def test_nonfinite_or_invalid_child_json_never_reaches_the_gateway(self):
        import tempfile
        import bridge
        with tempfile.TemporaryDirectory() as tmp:
            for bad in ('{"status":"ok","balance":NaN}', '{"status":"ok","rate":1e999}', '{"status":[]}'):
                value = bridge.run_child([sys.executable, '-c', f'print({bad!r})'], scratch=tmp)
                self.assertEqual(value['status'], 'error')

    def test_manual_refresh_skips_ttl_and_keeps_last_success_on_failure(self):
        import bridge
        from unittest.mock import patch
        with patch.object(bridge, 'CACHE', bridge.SnapshotCache()), patch.object(
                bridge, 'run_child', side_effect=[{'status': 'ok', 'n': 1}, {'status': 'ok', 'n': 2},
                                                  bridge.error_result('timeout')]) as run:
            self.assertEqual(bridge.fetch_snapshot('summary')['n'], 1)
            self.assertEqual(bridge.fetch_snapshot('summary')['n'], 1)
            self.assertEqual(bridge.fetch_snapshot('summary', refresh=True)['n'], 2)
            failed = bridge.fetch_snapshot('summary', refresh=True)
            self.assertEqual((failed['status'], failed['n']), ('stale', 2))
            self.assertEqual(run.call_count, 3)

    def test_child_inherits_runtime_import_paths(self):
        import bridge
        from unittest.mock import patch
        bridge.CACHE = bridge.SnapshotCache()
        with patch('sys.path', sys.path + ['runtime-extra-package-path']), patch.object(bridge, 'run_child', return_value={'status':'ok'}) as run:
            bridge.fetch_snapshot('summary', 31)
            self.assertIn('runtime-extra-package-path', run.call_args.kwargs['env']['PYTHONPATH'])

    def test_background_accounts_cache_never_replays_or_polls_the_explicit_login(self):
        import bridge
        from unittest.mock import patch
        def load(args, **kwargs):
            return {'status': 'ok', 'explicit': '--background' not in args}
        with patch.object(bridge, 'CACHE', bridge.SnapshotCache()), patch.object(
                bridge, 'run_child', side_effect=load) as run:
            self.assertTrue(bridge.fetch_snapshot('accounts')['explicit'])
            self.assertFalse(bridge.fetch_snapshot('accounts', background=True)['explicit'])
            self.assertFalse(bridge.fetch_snapshot('accounts', background=True)['explicit'])
            self.assertTrue(bridge.fetch_snapshot('accounts')['explicit'])
            self.assertEqual(run.call_count, 3)
            self.assertFalse(bridge.fetch_snapshot('accounts', background=True, refresh=True)['explicit'])
            self.assertEqual(run.call_count, 4)

    def test_every_poll_loads_new_data_even_when_it_arrives_slightly_early(self):
        import bridge
        from unittest.mock import patch
        for kind, background, interval in (('summary', False, 60), ('accounts', True, 300)):
            now, loads = [1000.0], []
            def load(*args, **kwargs):
                loads.append(now[0])
                now[0] += 3  # A slow read must not extend the life of its result.
                return {'status': 'ok', 'n': len(loads)}
            with self.subTest(kind=kind), patch.object(bridge, 'CACHE', bridge.SnapshotCache()), \
                    patch.object(bridge, 'run_child', load), patch.object(bridge.time, 'monotonic', lambda: now[0]):
                seen = []
                for poll, jitter in enumerate((0, .02, 0, .02, 0)):
                    now[0] = 1000 + poll * interval + jitter
                    seen.append(bridge.fetch_snapshot(kind, background=background)['n'])
                self.assertEqual(seen, [1, 2, 3, 4, 5])
                now[0] += 1  # A second window still shares the newest result.
                self.assertEqual(bridge.fetch_snapshot(kind, background=background)['n'], 5)

    def test_poll_after_an_explicit_read_never_restores_older_quotas(self):
        import bridge
        from unittest.mock import patch
        reads = iter(range(1, 9))
        with patch.object(bridge, 'CACHE', bridge.SnapshotCache()), patch.object(
                bridge, 'run_child', side_effect=lambda *a, **k: {'status': 'ok', 'n': next(reads)}):
            self.assertEqual(bridge.fetch_snapshot('accounts', background=True)['n'], 1)
            self.assertEqual(bridge.fetch_snapshot('accounts', refresh=True)['n'], 2)
            self.assertEqual(bridge.fetch_snapshot('accounts', background=True)['n'], 3)
            self.assertEqual(bridge.fetch_snapshot('accounts', background=True)['n'], 3)
            with patch.object(bridge, 'run_child', return_value=bridge.error_result('timeout')):
                self.assertEqual(bridge.fetch_snapshot('accounts', refresh=True)['status'], 'error')
            self.assertEqual(bridge.fetch_snapshot('accounts', background=True)['n'], 3)

if __name__ == '__main__': unittest.main()
