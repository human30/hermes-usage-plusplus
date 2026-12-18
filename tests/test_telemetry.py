import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

class TelemetryTests(unittest.TestCase):
    def test_only_numeric_metadata_saved_deduplicated_and_timing_weighted(self):
        self.assertIsNotNone(importlib.util.find_spec('telemetry'), 'timing recorder missing')
        from telemetry import make_record, save_record, read_timing
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            payload = dict(api_request_id='r1', session_id='s', model='m', provider='p',
                api_duration=2.0, started_at=1000, usage={'output_tokens':100},
                assistant_message='PRIVATE', base_url='PRIVATE', response={'secret':'PRIVATE'})
            record = make_record(payload)
            self.assertNotIn('PRIVATE', str(record))
            save_record(home, record)
            save_record(home, record)
            payload.update(api_request_id='r2', api_duration=8.0, usage={'output_tokens':100})
            save_record(home, make_record(payload))
            con=sqlite3.connect(home/'state.db')
            con.execute('CREATE TABLE sessions(id TEXT, started_at REAL, model TEXT)')
            con.execute("INSERT INTO sessions VALUES('s',1000,'m')"); con.commit(); con.close()
            result = read_timing(home, 999)[('p','m')]
            self.assertEqual(result['timing_samples'], 2)
            self.assertEqual(result['timing_scope'], 'provider_model')
            self.assertNotIn('billing_mode', result)
            self.assertEqual(result['avg_tps'], 20)
            self.assertEqual(result['avg_latency_s'], 5)
            self.assertIsNone(make_record(dict(payload, api_duration=float('nan'))))
            self.assertIsNone(make_record(dict(payload, usage=None)))
            self.assertNotIn(b'PRIVATE', (home/'cache'/'usage-plus'/'metrics.db').read_bytes())

    def test_timing_merges_gemini_effort_variants_onto_the_model(self):
        from telemetry import make_record, save_record, read_timing
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for index, (model, duration, output) in enumerate([
                    ('gemini-3.8-flash', 2.0, 100),
                    ('gemini-3.8-flash-high', 4.0, 200),
                    ('gemini-3.8-flash-low', 6.0, 300)]):
                save_record(home, make_record(dict(api_request_id=f'r{index}', session_id='s',
                    model=model, provider='antigravity-oauth', api_duration=duration,
                    started_at=1000, usage={'output_tokens': output})))
            con = sqlite3.connect(home / 'state.db')
            con.execute('CREATE TABLE sessions(id TEXT, started_at REAL, model TEXT)')
            con.execute("INSERT INTO sessions VALUES('s',1000,'gemini-3.8-flash')")
            con.commit()
            con.close()
            result = read_timing(home, 999)
            self.assertEqual(list(result), [('antigravity-oauth', 'gemini-3.8-flash')])
            merged = result[('antigravity-oauth', 'gemini-3.8-flash')]
            self.assertEqual(merged['timing_samples'], 3)
            self.assertEqual(merged['avg_tps'], 600 / 12)
            self.assertEqual(merged['avg_latency_s'], 4)

    def test_timing_keeps_recased_spellings_on_one_model(self):
        from telemetry import make_record, save_record, read_timing
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for index, (model, duration, output) in enumerate([
                    ('DeepSeek-V4.1-Flash-1017', 2.0, 100),
                    ('deepseek-v4.1-flash-1017', 8.0, 100)]):
                save_record(home, make_record(dict(api_request_id=f'r{index}', session_id='s',
                    model=model, provider='custom', api_duration=duration,
                    started_at=1000, usage={'output_tokens': output})))
            con = sqlite3.connect(home / 'state.db')
            con.execute('CREATE TABLE sessions(id TEXT, started_at REAL, model TEXT)')
            con.execute("INSERT INTO sessions VALUES('s',1000,'x')")
            con.commit()
            con.close()
            result = read_timing(home, 999)
            self.assertEqual(list(result), [('custom', 'deepseek-v4.1-flash')])
            merged = result[('custom', 'deepseek-v4.1-flash')]
            self.assertEqual(merged['timing_samples'], 2)
            self.assertEqual(merged['avg_tps'], 20)
            self.assertEqual(merged['avg_latency_s'], 5)

    def test_read_timing_graceful_without_state_db(self):
        from telemetry import make_record, save_record, read_timing
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            payload = dict(api_request_id='r1', session_id='s', model='m', provider='p',
                api_duration=2.0, started_at=1000, usage={'output_tokens':100})
            save_record(home, make_record(payload))
            # No state.db exists in home
            res = read_timing(home, 999)
            self.assertEqual(res, {})

    def test_invalid_measurements_cannot_overflow_or_stop_the_writer(self):
        from telemetry import make_record
        sample = dict(session_id='s', api_request_id='r', started_at=1, api_duration=1,
                      usage={'output_tokens': 0})
        for key in ('started_at', 'api_duration'):
            for value in (True, 10**500, float('inf'), float('nan')):
                self.assertIsNone(make_record({**sample, key: value}))
        for tokens in (True, -1, 2**63, 1.2):
            self.assertIsNone(make_record({**sample, 'usage': {'output_tokens': tokens}}))

    def test_batch_writes_once_per_profile_and_prunes_to_the_exact_limit(self):
        import queue
        import sqlite3
        from contextlib import closing
        from unittest.mock import patch
        import telemetry
        batch = queue.Queue()
        with tempfile.TemporaryDirectory() as directory:
            first, second = Path(directory), Path(directory) / 'other'
            second.mkdir()
            for home in (first, second):
                for index in (0, 1, 2, 3, 3):
                    batch.put((home, ('s', str(index), 'vendor', 'm', 1, 2, 42)))
            with patch.object(telemetry, '_QUEUE', batch), patch.object(telemetry, 'MAX_RECORDS', 3), \
                    patch.object(telemetry, '_save_batch', wraps=telemetry._save_batch) as store:
                telemetry._drain_batch()
                self.assertEqual(store.call_count, 2)
                self.assertEqual(batch.unfinished_tasks, 0)
            for home in (first, second):
                with closing(sqlite3.connect(home / 'cache/usage-plus/metrics.db')) as con:
                    self.assertEqual(con.execute('SELECT request_id FROM timing ORDER BY rowid').fetchall(),
                                     [('1',), ('2',), ('3',)])

    def test_plugin_registers_only_observer_hooks(self):
        self.assertTrue((ROOT/'__init__.py').exists(), 'plugin entry missing')
        spec=importlib.util.spec_from_file_location('usage_plus_test',ROOT/'__init__.py',submodule_search_locations=[str(ROOT)])
        module=importlib.util.module_from_spec(spec); sys.modules[spec.name]=module; spec.loader.exec_module(module)
        class Context:
            def __init__(self): self.hooks={}
            def register_hook(self,name,callback): self.hooks[name]=callback
        ctx=Context(); module.register(ctx)
        self.assertEqual(set(ctx.hooks), {'post_api_request','post_auxiliary_call'})


class WorkerSpeedTests(unittest.TestCase):
    def _home(self, tmp):
        import sqlite3, time
        from telemetry import make_record, save_record
        home = Path(tmp)
        now = time.time()
        con = sqlite3.connect(home / 'state.db')
        con.executescript("""
            CREATE TABLE sessions(id TEXT PRIMARY KEY, started_at REAL, model TEXT);
            CREATE TABLE session_model_usage(session_id TEXT, model TEXT, billing_provider TEXT,
                billing_mode TEXT, task TEXT, api_call_count INTEGER, input_tokens INTEGER,
                output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,
                reasoning_tokens INTEGER, estimated_cost_usd REAL, actual_cost_usd REAL, cost_status TEXT);
        """)
        con.execute("INSERT INTO sessions VALUES('s', ?, 'gemini-3.8-flash')", (now,))
        con.executemany('INSERT INTO session_model_usage VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', [
            ('s', 'gemini-3.8-flash', 'antigravity-oauth', '', '', 2, 10, 5, 0, 0, 0, None, None, 'unknown'),
            ('s', 'gemini-3.8-flash', 'google', '', '', 1, 10, 5, 0, 0, 0, None, None, 'unknown'),
            ('s', 'qwen3-coder', 'nous', '', '', 1, 10, 5, 0, 0, 0, None, None, 'unknown'),
        ])
        con.commit()
        con.close()
        for index, duration in enumerate([2.0, 6.0]):
            save_record(home, make_record(dict(api_request_id=f'r{index}', session_id='s',
                model='gemini-3.8-flash', provider='antigravity-oauth', api_duration=duration,
                started_at=now, usage={'output_tokens': 200})))
        return home

    def test_unmeasured_models_get_no_invented_speed(self):
        import worker
        with tempfile.TemporaryDirectory() as tmp:
            result = worker.summary(self._home(tmp), 7)
            rows = {(r['provider'], r['model']): r for r in result['models']}
            measured = rows[('antigravity-oauth', 'gemini-3.8-flash')]
            self.assertEqual(measured['timing_scope'], 'provider_model')
            self.assertEqual(measured['avg_tps'], 400 / 8)
            self.assertEqual(measured['avg_latency_s'], 4)
            # Same model on another route: a labelled reference, never a measurement.
            reference = rows[('google', 'gemini-3.8-flash')]
            self.assertEqual(reference['timing_scope'], 'model_reference')
            self.assertEqual(reference['avg_tps'], 400 / 8)
            # No provider-wide or global default for a model nobody measured.
            unmeasured = rows[('nous', 'qwen3-coder')]
            self.assertIsNone(unmeasured['avg_tps'])
            self.assertIsNone(unmeasured['avg_latency_s'])
            self.assertEqual(unmeasured['timing_samples'], 0)
            self.assertNotIn('timing_scope', unmeasured)

    def test_no_timing_history_leaves_every_speed_unknown(self):
        import os
        import worker
        with tempfile.TemporaryDirectory() as tmp:
            home = self._home(tmp)
            os.remove(home / 'cache' / 'usage-plus' / 'metrics.db')
            result = worker.summary(home, 7)
            self.assertTrue(result['models'])
            for row in result['models']:
                self.assertIsNone(row['avg_tps'], row['model'])
                self.assertIsNone(row['avg_latency_s'], row['model'])


class TimingRouteTests(unittest.TestCase):
    def test_ambiguous_routes_never_become_provider_measurements(self):
        from test_core import write_routes, POOL
        from telemetry import save_record
        from unittest.mock import patch
        import worker
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_routes(home, [('s', 'agy-gw', POOL)], [
                ('s', 'gemini-3.8-flash', 'custom', 1, POOL),
                ('s', 'gemini-3.8-flash', 'custom', 1, 'http://localhost:4000/v1')])
            save_record(home, ('s', 'req', 'custom', 'gemini-3.8-flash', 1000000, 2, 100))
            with patch('time.time', return_value=1000010):
                result = worker.summary(home, 7)
            self.assertEqual(len(result['models']), 2)
            for row in result['models']:
                self.assertEqual(row['timing_scope'], 'mixed_reference')
                self.assertEqual(row['avg_tps'], 50)

    def test_timing_counts_each_request_once_across_matching_billing_rows(self):
        from test_core import write_routes
        from telemetry import save_record, read_timing
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            route = 'https://api.example/v1'
            write_routes(home, [('s', 'google', route)], [
                ('s', 'gemini-3.8-flash', 'custom', 1, route),
                ('s', 'gemini-3.8-flash', 'custom', 1, 'https://API.example/v1/')])
            for index in range(2):
                save_record(home, ('s', str(index), 'custom', 'gemini-3.8-flash', 1000000, 2, 100))
            timing = read_timing(home, 999999)[('google', 'gemini-3.8-flash')]
            self.assertEqual(timing['timing_samples'], 2)
            self.assertEqual(timing['sum_out'], 200)
            self.assertEqual(read_timing(home, 1000001), {})

    def test_timing_follows_the_usage_row_route_not_the_session_pool(self):
        import sqlite3
        from telemetry import make_record, save_record, read_timing
        pool = 'http://127.0.0.1:18080/v1'
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            con = sqlite3.connect(home / 'state.db')
            con.executescript("""
                CREATE TABLE sessions(id TEXT, started_at REAL, billing_provider TEXT, billing_base_url TEXT);
                CREATE TABLE session_model_usage(session_id TEXT, model TEXT, billing_provider TEXT,
                    billing_base_url TEXT);
            """)
            con.executemany('INSERT INTO sessions VALUES (?,1000,?,?)',
                            [('same', 'agy-gw', pool), ('other', 'agy-gw', pool), ('legacy', 'agy-gw', pool)])
            con.executemany('INSERT INTO session_model_usage VALUES (?,?,?,?)', [
                ('same', 'gemini-3.8-flash', 'custom', pool),
                ('other', 'gemini-3.8-flash', 'custom', 'http://localhost:4000/v1')])
            con.commit()
            con.close()
            for session in ('same', 'other', 'legacy'):
                save_record(home, make_record(dict(api_request_id='r', session_id=session,
                    model='gemini-3.8-flash', provider='custom', api_duration=2.0,
                    started_at=1000, usage={'output_tokens': 100})))
            result = read_timing(home, 999)
            self.assertEqual(result[('antigravity-oauth', 'gemini-3.8-flash')]['timing_samples'], 1)
            self.assertEqual(result[('custom', 'gemini-3.8-flash')]['timing_samples'], 2)

if __name__ == '__main__': unittest.main()
