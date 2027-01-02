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


class SavedStateTests(unittest.TestCase):
    """The last good answer fills the page until a fresh one arrives."""

    def setUp(self):
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch
        import bridge
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.bridge = bridge
        modules = {
            'hermes_constants': SimpleNamespace(__file__=__file__, get_hermes_home=lambda: self.home),
            'tools.environments.local': SimpleNamespace(served_profile_child_env=lambda **kw: {}),
        }
        for patcher in (patch.dict(sys.modules, modules), patch.object(bridge, 'CACHE', bridge.SnapshotCache())):
            patcher.start()
            self.addCleanup(patcher.stop)

    def usage(self, **extra):
        return {'status': 'ok', 'fetched_at': time.time(), 'period_days': 30, 'warnings': ['Usage note'],
                'models': [{'model': 'm', 'provider': 'p', 'api_calls': 3, 'pricing_source_url': 'internal'}],
                'totals': {'api_calls': 3},
                'pricing': {'price_count': 9, 'stale': False, 'notice': 'Daily', 'path': '/private',
                            'sources': {'river': {'status': 'error', 'count': 1, 'checked_at': 5, 'stale': True,
                                                  'error': 'internal'}}}, **extra}

    def fetch(self, answer, kind='summary', days=30, **options):
        from unittest.mock import patch
        with patch.object(self.bridge, 'run_child', side_effect=lambda *a, **k: answer) as run:
            result = self.bridge.fetch_snapshot(kind, days, refresh=True, **options)
        return result, run.call_count

    def saved(self, kind='summary', days=30):
        from unittest.mock import patch
        with patch.object(self.bridge, 'run_child', side_effect=AssertionError('no worker may start')):
            return self.bridge.fetch_snapshot(kind, days, saved=True)

    def file(self, name='summary-30'):
        return self.home / 'cache' / 'usage-plus' / 'last' / f'{name}.json'

    def test_a_good_answer_is_kept_for_the_next_visit_with_only_what_the_page_shows(self):
        self.assertEqual(self.saved(), {'status': 'ok', 'saved': True, 'empty': True})
        fresh, _ = self.fetch(self.usage())
        self.assertNotIn('saved', fresh)
        last = self.saved()
        self.assertIs(last['saved'], True)
        self.assertEqual(last['fetched_at'], fresh['fetched_at'])
        self.assertEqual(last['models'], [{'model': 'm', 'provider': 'p', 'api_calls': 3}])
        self.assertEqual(last['totals'], fresh['totals'])
        self.assertEqual(last['pricing'], {'price_count': 9, 'stale': False, 'notice': 'Daily', 'sources': {
            'river': {'status': 'error', 'count': 1, 'checked_at': 5, 'stale': True}}})
        self.assertNotRegex(self.file().read_text(), 'internal|/private')
        self.assertEqual([p.name for p in self.file().parent.iterdir()], ['summary-30.json'])

    def test_every_field_the_page_reads_is_saved(self):
        import re
        view = (Path(__file__).resolve().parents[1] / 'dashboard' / 'dist' / 'index.js').read_text(encoding='utf-8')
        used = set(re.findall(r'\bm\??\.([a-z_]+)\b', view)) - {'map'}
        self.assertIn('avg_tps', used)
        self.assertLessEqual(used, set(self.bridge._MODEL_FIELDS))
        used = set(re.findall(r'\ba\??\.([a-z_]+)\b', view)) - {'name', 'rows', 'notes', 'total', 'map'}
        self.assertIn('windows', used)
        self.assertLessEqual(used, set(self.bridge._ACCOUNT_FIELDS))

    def test_periods_kinds_and_profiles_never_share_a_file(self):
        self.fetch(self.usage(), days=7)
        self.assertTrue(self.saved(days=30)['empty'])
        self.assertTrue(self.saved('accounts')['empty'])
        first, self.home = self.home, self.home / 'profiles' / 'other'
        self.assertTrue(self.saved(days=7)['empty'])
        self.home = first
        self.assertEqual(self.saved(days=7)['totals'], {'api_calls': 3})
        # A file moved by hand to another period is not accepted for it.
        self.file('summary-7').rename(self.file('summary-90'))
        self.assertTrue(self.saved(days=90)['empty'])
        # Only the periods offered by the page are kept, so the folder cannot grow.
        self.fetch(self.usage(), days=123)
        self.assertFalse(self.file('summary-123').exists())

    @unittest.skipIf(sys.platform == 'win32', 'POSIX permissions')
    def test_the_saved_file_is_private_to_its_owner(self):
        import os
        previous = os.umask(0)
        try:
            self.fetch(self.usage())
        finally:
            os.umask(previous)
        self.assertEqual(self.file().stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.file().parent.stat().st_mode & 0o777, 0o700)

    def test_login_bound_and_failed_accounts_are_never_written_to_disk(self):
        answer = {'status': 'ok', 'fetched_at': time.time(), 'warnings': [], 'accounts': [
            {'provider': 'nous', 'status': 'ok', 'windows': [], 'details': ['Rollover: 5'], 'token': 'hidden'},
            {'provider': 'google-ai-ultra', 'status': 'ok', 'windows': [{'label': 'Monthly allowance'}]},
            {'provider': 'openrouter', 'status': 'error', 'reason': 'private reason'}]}
        for background in (False, True):
            fresh, _ = self.fetch(answer, 'accounts', background=background)
            self.assertEqual(len(fresh['accounts']), 3)
            self.assertEqual(self.saved('accounts')['accounts'],
                             [{'provider': 'nous', 'status': 'ok', 'windows': [], 'details': ['Rollover: 5']}])
            self.assertNotRegex(self.file('accounts').read_text(), 'google-ai-ultra|Monthly|hidden|private')

    def test_saved_accounts_of_one_provider_keep_their_labels(self):
        row = {'provider': 'openai-codex', 'status': 'ok', 'windows': [], 'details': []}
        answer = {'status': 'ok', 'fetched_at': time.time(), 'warnings': [], 'accounts': [
            {**row, 'label': 'first', 'active': True, 'identity': 'hidden'}, {**row, 'label': 'second', 'active': False}]}
        self.fetch(answer, 'accounts', background=True)
        self.assertEqual([(a['label'], a['active']) for a in self.saved('accounts')['accounts']],
                         [('first', True), ('second', False)])
        self.assertNotIn('hidden', self.file('accounts').read_text())

    def test_a_failed_refresh_keeps_the_last_good_file_and_its_time(self):
        good = self.usage(fetched_at=time.time() - 500)
        self.fetch(good)
        before = self.file().read_bytes()
        for bad in (self.bridge.error_result('timeout'), {**self.usage(), 'status': 'stale'}):
            self.fetch(bad)
            self.assertEqual(self.file().read_bytes(), before)
        self.assertEqual(self.saved()['fetched_at'], good['fetched_at'])

    def test_a_slow_poll_never_replaces_the_result_of_a_later_manual_refresh(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        from unittest.mock import patch
        started, release = threading.Event(), threading.Event()
        names = iter(('slow', 'next'))
        def load(command, **kwargs):
            name = next(names) if '--background' in command else 'manual'
            if name == 'slow':
                started.set()
                self.assertTrue(release.wait(5))
            return {'status': 'ok', 'fetched_at': time.time(), 'accounts': [{'provider': name, 'status': 'ok'}]}
        def shown(result):
            return result['accounts'][0]['provider']
        fetch = self.bridge.fetch_snapshot
        with patch.object(self.bridge, 'run_child', side_effect=load), ThreadPoolExecutor(max_workers=1) as pool:
            slow = pool.submit(fetch, 'accounts', background=True)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(shown(fetch('accounts', refresh=True)), 'manual')
                self.assertEqual(shown(fetch('accounts', saved=True)), 'manual')
            finally:
                release.set()
            self.assertEqual(shown(slow.result(5)), 'slow')
            self.assertEqual(shown(fetch('accounts', saved=True)), 'manual')
            # The slow answer was not cached either, so the next poll reads again.
            self.assertEqual(shown(fetch('accounts', background=True)), 'next')
            self.assertEqual(shown(fetch('accounts', background=True)), 'next')
            self.assertEqual(shown(fetch('accounts', saved=True)), 'next')
        self.assertEqual(self.bridge.CACHE._busy, {})

    def test_a_poll_after_a_manual_refresh_does_not_join_an_older_read(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        cache = self.bridge.SnapshotCache()
        started, release = threading.Event(), threading.Event()
        def old():
            started.set()
            self.assertTrue(release.wait(5))
            return {'status': 'ok', 'n': 'old'}
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(cache.get, 'key', old)
            try:
                self.assertTrue(started.wait(5))
                cache.discard('key')
                self.assertEqual(cache.get('key', lambda: {'status': 'ok', 'n': 'new'})['n'], 'new')
                self.assertEqual(len(cache._busy), 1)
            finally:
                release.set()
            self.assertEqual(first.result(5)['n'], 'old')
        self.assertEqual(cache.get('key', lambda: self.fail('must be cached'))['n'], 'new')
        self.assertEqual(cache._busy, {})

    def test_damaged_old_or_foreign_files_are_ignored_and_replaced(self):
        import json
        from unittest.mock import patch
        self.fetch(self.usage())
        good = self.file().read_bytes()
        plain = json.dumps(self.usage()).encode()
        for bad in (b'', b'\n', good[:-9], good + b' ', good.replace(b'"api_calls":3', b'"api_calls":4'),
                    plain, b'\xff\x00' * 40, b'[' * 200_000, b'x' * (self.bridge.MAX_RESPONSE_BYTES + 5)):
            self.file().write_bytes(bad)
            self.assertEqual(self.saved(), {'status': 'ok', 'saved': True, 'empty': True})
        with patch.object(self.bridge, 'SAVED_VERSION', self.bridge.SAVED_VERSION + 1):
            self.file().write_bytes(good)
            self.assertTrue(self.saved()['empty'])
        self.assertEqual(self.fetch(self.usage())[0]['status'], 'ok')
        self.assertNotIn('empty', self.saved())

    def test_answers_too_old_or_from_the_future_are_not_shown(self):
        now = time.time()
        for at, kept in ((now - 6 * 86400, True), (now + 60, True), (now - 8 * 86400, False),
                         (now + 3600, False), (None, False), ('yesterday', False)):
            self.fetch(self.usage(fetched_at=at))
            self.assertEqual('empty' not in self.saved(), kept, at)

    def test_a_folder_that_cannot_be_written_does_not_break_the_answer(self):
        (self.home / 'cache').write_text('not a folder')
        self.assertEqual(self.fetch(self.usage())[0]['status'], 'ok')
        self.assertTrue(self.saved()['empty'])


if __name__ == '__main__': unittest.main()
