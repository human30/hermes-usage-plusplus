import importlib.util
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

class SummaryTests(unittest.TestCase):
    def test_standard_reference_metadata_keeps_billed_zero_and_original_model(self):
        from contextlib import closing
        from test_price_snapshot import write_usage
        from test_pricing_catalog import openai_page
        from usage_core import build_summary
        import pricing_catalog as prices
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_usage(home)
            with closing(sqlite3.connect(home/'state.db')) as db, db:
                db.execute("UPDATE session_model_usage SET model='gpt-example-900k', billing_provider='openai-codex', actual_cost_usd=0, estimated_cost_usd=0, cost_status='actual'")
            before = (home/'state.db').read_bytes()
            prices.refresh_prices(home, sources={'openai':openai_page([['gpt-example',2,'.1',10]])})
            snapshot=prices.PriceSnapshot(home)
            result=build_summary(home, 7, now=1000010, price_lookup=snapshot.lookup_price)
            row=result['models'][0]
            self.assertEqual(row['model'], 'gpt-example-900k')
            self.assertEqual(row['provider'], 'openai-codex')
            self.assertEqual(row['actual_cost_usd'], 0)
            self.assertEqual(row['estimated_cost_usd'], 0)
            self.assertEqual(row['pricing_model'], 'gpt-example')
            self.assertEqual(row.get('pricing_reference_adjustments'), ['standard_variant'])
            self.assertGreater(row['api_value_usd'], 0)
            self.assertEqual(before, (home/'state.db').read_bytes())

    def test_gemini_reasoning_effort_variants_report_one_model(self):
        from usage_core import build_summary, canonical_model
        self.assertEqual(canonical_model('gemini-3.8-flash-high'), 'gemini-3.8-flash')
        self.assertEqual(canonical_model('gemini-3.8-flash-low'), 'gemini-3.8-flash')
        self.assertEqual(canonical_model('claude-opus-4-6-thinking'), 'claude-opus-4-6')
        self.assertEqual(canonical_model('claude-opus-5-5-high'), 'claude-opus-5-5')
        self.assertEqual(canonical_model('claude-sonnet-5-5-low'), 'claude-sonnet-5-5')
        self.assertEqual(canonical_model('gemini-2.5-flash-lite'), 'gemini-2.5-flash-lite')
        self.assertEqual(canonical_model('gpt-6.1-sol'), 'gpt-6.1-sol')
        self.assertEqual(canonical_model(''), '')
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            con = sqlite3.connect(home / 'state.db')
            con.executescript("""
                CREATE TABLE sessions(id TEXT PRIMARY KEY, started_at REAL);
                INSERT INTO sessions VALUES ('s', 1000000);
                CREATE TABLE session_model_usage(session_id TEXT, model TEXT, billing_provider TEXT,
                    billing_mode TEXT, task TEXT, api_call_count INTEGER, input_tokens INTEGER,
                    output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,
                    reasoning_tokens INTEGER, estimated_cost_usd REAL, actual_cost_usd REAL, cost_status TEXT);
                INSERT INTO session_model_usage VALUES ('s','gemini-3.8-flash','antigravity-oauth','','',1,100,10,0,0,0,0,0,'unknown');
                INSERT INTO session_model_usage VALUES ('s','gemini-3.8-flash-high','antigravity-oauth','','',2,200,20,0,0,0,0,0,'unknown');
                INSERT INTO session_model_usage VALUES ('s','gemini-3.8-flash-low','antigravity-oauth','','',3,300,30,0,0,0,0,0,'unknown');
                INSERT INTO session_model_usage VALUES ('s','gemini-3.8-flash-high','google','','',1,1,1,0,0,0,0,0,'unknown');
            """)
            con.commit()
            con.close()
            before = (home / 'state.db').read_bytes()
            rows = build_summary(home, now=1000010, price_lookup=lambda p, m: None)['models']
            self.assertEqual(len(rows), 2, 'one row per provider, not per effort suffix')
            merged = next(r for r in rows if r['provider'] == 'antigravity-oauth')
            self.assertEqual(merged['model'], 'gemini-3.8-flash')
            self.assertEqual(merged['api_calls'], 6)
            self.assertEqual(merged['input_tokens'], 600)
            self.assertEqual(merged['output_tokens'], 60)
            self.assertEqual(merged['model_variants'],
                             ['gemini-3.8-flash', 'gemini-3.8-flash-high', 'gemini-3.8-flash-low'])
            other = next(r for r in rows if r['provider'] == 'google')
            self.assertEqual(other['model'], 'gemini-3.8-flash')
            self.assertEqual(other['model_variants'], ['gemini-3.8-flash-high'])
            self.assertEqual(before, (home / 'state.db').read_bytes(), 'merge must stay read-only')

    def test_billing_modes_and_recased_spellings_never_split_one_provider_model(self):
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            con = sqlite3.connect(home / 'state.db')
            con.executescript("""
                CREATE TABLE sessions(id TEXT PRIMARY KEY, started_at REAL);
                INSERT INTO sessions VALUES ('s', 1000000);
                CREATE TABLE session_model_usage(session_id TEXT, model TEXT, billing_provider TEXT,
                    billing_mode TEXT, task TEXT, api_call_count INTEGER, input_tokens INTEGER,
                    output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,
                    reasoning_tokens INTEGER, estimated_cost_usd REAL, actual_cost_usd REAL, cost_status TEXT);
                INSERT INTO session_model_usage VALUES ('s','gemini-3.8-flash','antigravity-oauth','','',2,100,20,0,0,0,0,0,'unknown');
                INSERT INTO session_model_usage VALUES ('s','gemini-3.8-flash','antigravity-oauth','chat_completions','',1,10,5,0,0,0,0,0,'unknown');
                INSERT INTO session_model_usage VALUES ('s','gemini-3.8-flash-high','antigravity-oauth','chat_completions','',3,7,1,0,0,0,0,0,'unknown');
                INSERT INTO session_model_usage VALUES ('s','gemini-3.8-flash','google','','',1,1,1,0,0,0,0,0,'unknown');
                INSERT INTO session_model_usage VALUES ('s','deepseek-ai/DeepSeek-V4.1-Flash-1017','custom','','',2,4,2,0,0,0,0,0,'unknown');
                INSERT INTO session_model_usage VALUES ('s','deepseek-ai/deepseek-v4.1-flash-1017','custom','','',5,10,5,0,0,0,0,0,'unknown');
            """)
            con.commit()
            con.close()
            before = (home / 'state.db').read_bytes()
            result = build_summary(home, now=1000010, price_lookup=lambda p, m: None)
            rows = {(r['provider'], r['model']): r for r in result['models']}
            self.assertEqual(len(result['models']), 3, 'one row per provider and model')
            merged = rows[('antigravity-oauth', 'gemini-3.8-flash')]
            self.assertEqual(merged['api_calls'], 6)
            self.assertEqual(merged['input_tokens'], 117)
            self.assertEqual(merged['output_tokens'], 26)
            self.assertEqual(merged['sessions'], 1)
            # Two billing modes of the same model stay on one row and are both shown.
            self.assertEqual(merged['billing_modes'], ['chat_completions'])
            self.assertEqual(merged['billing_mode'], 'chat_completions')
            self.assertEqual(merged['model_variants'],
                             ['gemini-3.8-flash', 'gemini-3.8-flash-high'])
            self.assertEqual(merged['merged_models'], ['gemini-3.8-flash-high'])
            # A different provider is a different bill: never merged.
            self.assertEqual(rows[('google', 'gemini-3.8-flash')]['api_calls'], 1)
            self.assertEqual(rows[('google', 'gemini-3.8-flash')]['billing_modes'], [])
            # Provider catalogs re-case the same transport id; that is one model.
            deepseek = rows[('custom', 'deepseek-ai/deepseek-v4.1-flash')]
            self.assertEqual(deepseek['api_calls'], 7)
            self.assertEqual(deepseek['input_tokens'], 14)
            self.assertEqual(deepseek['sessions'], 1)
            self.assertEqual(sorted(deepseek['merged_models']),
                             ['deepseek-ai/DeepSeek-V4.1-Flash-1017', 'deepseek-ai/deepseek-v4.1-flash-1017'])
            self.assertEqual(result['totals']['models'], 3)
            self.assertEqual(result['totals']['api_calls'], 14)
            self.assertEqual(before, (home / 'state.db').read_bytes(), 'merge must stay read-only')

    def test_cost_sum_requires_every_corresponding_cost_with_accepted_status(self):
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with sqlite3.connect(home / 'state.db') as con:
                con.executescript('''
                    CREATE TABLE sessions(id TEXT PRIMARY KEY, started_at REAL);
                    INSERT INTO sessions VALUES ('s',1000000);
                    CREATE TABLE session_model_usage(session_id TEXT,model TEXT,billing_provider TEXT,
                        billing_mode TEXT,task TEXT,api_call_count INTEGER,input_tokens INTEGER,
                        output_tokens INTEGER,cache_read_tokens INTEGER,cache_write_tokens INTEGER,
                        reasoning_tokens INTEGER,estimated_cost_usd REAL,actual_cost_usd REAL,cost_status TEXT);
                ''')
                cases = {
                    'actual_missing': [(1, 1, 'actual'), (1, None, 'actual')],
                    'estimated_missing': [(1, 1, 'actual'), (None, 1, 'estimated')],
                    'included_missing': [(1, 1, 'actual'), (None, 0, 'included')],
                    'complete_zero': [(0, 0, 'actual'), (0, 0, 'actual')],
                    'complete': [(1, 2, 'actual'), (3, 4, 'actual')],
                }
                for model, costs in cases.items():
                    for estimated, actual, status in costs:
                        con.execute('INSERT INTO session_model_usage VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                            ('s', model, 'test', 'api', '', 1, 1, 1, 0, 0, 0, estimated, actual, status))
            con.close()
            rows = {r['model']: r for r in build_summary(home, now=1000010,
                price_lookup=lambda p, m: None)['models']}
            with self.subTest(cost='actual'):
                self.assertIsNone(rows['actual_missing']['actual_cost_usd'])
            for model in ('estimated_missing', 'included_missing'):
                with self.subTest(model=model):
                    self.assertIsNone(rows[model]['estimated_cost_usd'])
            self.assertEqual(rows['actual_missing']['estimated_cost_usd'], 2)
            self.assertEqual(rows['complete_zero']['actual_cost_usd'], 0)
            self.assertEqual(rows['complete_zero']['estimated_cost_usd'], 0)
            self.assertEqual(rows['complete']['actual_cost_usd'], 6)
            self.assertEqual(rows['complete']['estimated_cost_usd'], 4)

    def test_model_switch_auxiliary_and_canonical_cache_not_double_counted(self):
        self.assertIsNotNone(importlib.util.find_spec('usage_core'), 'usage_core implementation missing')
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            con = sqlite3.connect(home / 'state.db')
            con.executescript('''
              CREATE TABLE sessions(id TEXT PRIMARY KEY, started_at REAL);
              CREATE TABLE session_model_usage(session_id TEXT,model TEXT,billing_provider TEXT,billing_mode TEXT,task TEXT,
              api_call_count INTEGER,input_tokens INTEGER,output_tokens INTEGER,cache_read_tokens INTEGER,cache_write_tokens INTEGER,
              reasoning_tokens INTEGER,estimated_cost_usd REAL,actual_cost_usd REAL,cost_status TEXT);
              INSERT INTO sessions VALUES ('s', 1000000), ('old', 1);
              INSERT INTO session_model_usage VALUES ('s','model-a','test','api','',2,100,20,80,20,5,0,0,'unknown');
              INSERT INTO session_model_usage VALUES ('s','model-a','test','api','title_generation',1,10,5,0,0,0,0,0,'unknown');
              INSERT INTO session_model_usage VALUES ('s','model-b','test','subscription_included','',1,20,7,0,0,2,0,0,'included');
              INSERT INTO session_model_usage VALUES ('old','model-a','test','api','',90,900,900,0,0,0,0,0,'unknown');
            ''')
            con.commit(); con.close()
            before = (home / 'state.db').read_bytes()
            result = build_summary(home, 7, now=1000010, price_lookup=lambda p,m: None)
            a, b = result['models']
            self.assertEqual(a['api_calls'], 3)
            self.assertEqual(a['aux_calls'], 1)
            self.assertEqual(a['prompt_tokens'], 210)
            self.assertAlmostEqual(a['cache_hit_pct'], 80/210*100)
            self.assertIsNone(a['actual_cost_usd'])
            self.assertIsNone(a['avg_tps'])
            self.assertIsNone(b['cache_hit_pct'])
            self.assertEqual(result['totals']['api_calls'], 4)
            self.assertEqual(result['totals']['models'], 2)
            self.assertIsNone(result['totals']['api_value_usd'])
            self.assertEqual(before, (home / 'state.db').read_bytes())

    def test_native_fallback_completes_missing_route_components_without_changing_billing(self):
        from decimal import Decimal
        from types import SimpleNamespace
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            con = sqlite3.connect(home / 'state.db')
            con.executescript('''
                CREATE TABLE sessions(id TEXT PRIMARY KEY, started_at REAL);
                INSERT INTO sessions VALUES ('s',1000000);
                CREATE TABLE session_model_usage(session_id TEXT,model TEXT,billing_provider TEXT,
                    billing_mode TEXT,task TEXT,api_call_count INTEGER,input_tokens INTEGER,
                    output_tokens INTEGER,cache_read_tokens INTEGER,cache_write_tokens INTEGER,
                    reasoning_tokens INTEGER,estimated_cost_usd REAL,actual_cost_usd REAL,cost_status TEXT);
                INSERT INTO session_model_usage VALUES ('s','gpt-example','unknown','', '',1,1000000,0,1000000,0,0,NULL,NULL,'unknown');
            ''')
            con.commit(); con.close()
            route = SimpleNamespace(input_cost_per_million=Decimal('99'), output_cost_per_million=Decimal('99'),
                cache_read_cost_per_million=None, cache_write_cost_per_million=None, request_cost=None,
                source='route', pricing_version='route-version')
            native = SimpleNamespace(input_cost_per_million=Decimal('2'), output_cost_per_million=Decimal('10'),
                cache_read_cost_per_million=Decimal('.2'), cache_write_cost_per_million=None, request_cost=None,
                source='official', source_url='https://example.test/prices', pricing_version='native-version',
                pricing_basis='native_reference', provider='openai', model='gpt-example')
            result = build_summary(home, now=1000010, price_lookup=lambda p,m: route,
                native_price_lookup=lambda p,m: native)
            row = result['models'][0]
            self.assertEqual(row['api_value_usd'], 2.2)
            self.assertEqual(row['pricing_source_url'], native.source_url)
            self.assertEqual(row['pricing_basis'], 'native_reference')
            self.assertEqual(row['provider'], 'unknown')
            self.assertEqual(row['billing_mode'], '')
            self.assertIsNone(row['actual_cost_usd'])
            self.assertIsNone(row['estimated_cost_usd'])

class PricingTests(unittest.TestCase):
    def test_api_equivalent_is_base_tariff_not_subscription_zero_or_aggregate_tier(self):
        import usage_core
        self.assertTrue(hasattr(usage_core, 'api_value'), 'API value calculation missing')
        from decimal import Decimal
        from types import SimpleNamespace
        entry = SimpleNamespace(input_cost_per_million=Decimal('2'), output_cost_per_million=Decimal('10'),
            cache_read_cost_per_million=Decimal('.2'), cache_write_cost_per_million=Decimal('2.5'),
            request_cost=None, source='test_snapshot', pricing_version='test', tier_threshold_tokens=100)
        row = dict(input_tokens=1000000, output_tokens=1000000, cache_read_tokens=1000000,
                   cache_write_tokens=1000000, api_calls=4)
        self.assertEqual(usage_core.api_value(row, entry), 14.7)
        entry.cache_read_cost_per_million = None
        self.assertIsNone(usage_core.api_value(row, entry))
        self.assertIsNone(usage_core.api_value(row, None))


USAGE_SCHEMA = """
    CREATE TABLE sessions(id TEXT PRIMARY KEY, started_at REAL, billing_provider TEXT, billing_base_url TEXT);
    CREATE TABLE session_model_usage(session_id TEXT, model TEXT, billing_provider TEXT,
        billing_mode TEXT, task TEXT, api_call_count INTEGER, input_tokens INTEGER,
        output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,
        reasoning_tokens INTEGER, estimated_cost_usd REAL, actual_cost_usd REAL, cost_status TEXT,
        billing_base_url TEXT);
"""


def write_routes(home, sessions, usage):
    """sessions: (id, provider, url); usage: (session, model, provider, calls, url[, actual_cost, status])."""
    from contextlib import closing
    home.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(home / 'state.db')) as con, con:
        con.executescript(USAGE_SCHEMA)
        con.executemany('INSERT INTO sessions VALUES (?,1000000,?,?)', sessions)
        con.executemany('INSERT INTO session_model_usage VALUES (?,?,?,\'\',\'\',?,10,5,0,0,0,NULL,?,?,?)',
                        [(sid, model, prov, calls, (rest[0] if rest else None),
                          (rest[1] if len(rest) > 1 else 'unknown'), url)
                         for sid, model, prov, calls, url, *rest in usage])


POOL = 'http://127.0.0.1:18080/v1'


class ProviderInferenceTests(unittest.TestCase):
    def test_model_name_alone_never_assigns_the_antigravity_pool(self):
        from usage_core import canonical_provider as provider
        self.assertEqual(provider('', 'anthropic', 'https://api.anthropic.com', 'claude-sonnet-4-5'), 'anthropic')
        self.assertEqual(provider('', 'gemini', '', 'gemini-2.5-flash'), 'gemini')
        self.assertEqual(provider('custom', 'custom', 'http://localhost:4000/v1', 'gemini-2.5-pro'), 'custom')
        self.assertEqual(provider('custom', '', '', 'claude-opus-4-6'), 'custom')

    def test_explicit_custom_row_is_never_overwritten_by_an_antigravity_session(self):
        from usage_core import canonical_provider as provider
        for session in ('antigravity-oauth', 'antigravity-pool', 'google-antigravity', 'agy-gw'):
            # Legacy row without a route of its own: neither the session's pool provider
            # nor the pool port of the session's URL decides it.
            self.assertEqual(provider('custom', session, '', 'gemini-3.8-flash'), 'custom', session)
            self.assertEqual(provider('custom', session, POOL, 'gemini-3.8-flash'), 'custom', session)
            # The row used another route than its session.
            self.assertEqual(provider('custom', session, POOL, 'gemini-3.8-flash', 'http://localhost:4000/v1'),
                             'custom', session)
            self.assertEqual(provider('custom', session, POOL, 'claude-opus-4-6', 'https://api.deploy.com/v1'),
                             'thehive', session)
            # Same route as the session (normalised): it is the pool's traffic.
            self.assertEqual(provider('custom', session, POOL, 'gemini-3.8-flash', POOL.upper() + '/'),
                             'antigravity-oauth', session)
        self.assertEqual(provider('custom', 'agy-gw', POOL, 'qwen3', POOL), 'agy-gw')
        # Other session providers follow the same route rule for explicit custom rows.
        self.assertEqual(provider('custom', 'anthropic', '', 'claude-opus-4-6'), 'custom')
        self.assertEqual(provider('custom', 'aistudio2api', 'route-a', 'gemini-2.5-flash', 'route-b'), 'custom')
        self.assertEqual(provider('custom', 'aistudio2api', 'route-a', 'gemini-2.5-flash', 'route-a'), 'aistudio2api')
        self.assertEqual(provider('custom', 'river', 'https://river.ai/v1', 'm', 'https://other.example/v1'), 'custom')
        self.assertEqual(provider('custom', 'river', '', 'm'), 'river')  # legacy gateway row

    def test_pool_and_gateways_still_resolve_from_recorded_evidence(self):
        from usage_core import canonical_provider as provider
        for row in [('agy-gw', '', '', 'qwen3'), ('', 'agy-gw', '', 'gemini-3.8-flash'),
                    ('', '', POOL, 'gemini-3.8-flash'), ('custom', '', '', 'gemini-3.8-flash', POOL),
                    ('custom', 'custom', POOL, 'gemini-3.8-flash', POOL), ('custom', '', '', 'anything', 'agy://pool')]:
            self.assertEqual(provider(*row), 'antigravity-oauth', row)
        self.assertEqual(provider('', 'agy-gw', '', 'qwen3'), 'agy-gw')
        self.assertEqual(provider('custom', '', '', 'qwen3', POOL), 'custom')
        self.assertEqual(provider('custom', '', 'https://api.deploy.com/v1', 'm'), 'thehive')
        self.assertEqual(provider('custom', '', '', 'm', 'https://chatgpt.com/backend-api'), 'openai-codex')
        self.assertEqual(provider('nous', 'openrouter', '', 'm'), 'nous')
        self.assertEqual(provider('', '', '', ''), 'custom')

    def test_route_identity_keeps_case_sensitive_paths_and_query_values(self):
        from usage_core import canonical_provider
        base = 'https://API.example/TeamA/v1?tenant=Foo'
        resolve = lambda route: canonical_provider('custom', 'anthropic', base, 'claude-opus-4-6', route)
        self.assertEqual(resolve('HTTPS://api.example/TeamA/v1/?tenant=Foo'), 'anthropic')
        self.assertEqual(resolve('https://api.example/teama/v1?tenant=Foo'), 'custom')
        self.assertEqual(resolve('https://api.example/TeamA/v1?tenant=foo'), 'custom')

    def test_gateway_hosts_match_whole_domains_not_substrings(self):
        from usage_core import canonical_provider as provider
        for url in ['https://notdeploy.com/v1', 'https://deliver.ai/v1', 'http://10.0.0.5/v1?port=18080',
                    'https://chatgpt.com.example.net/v1']:
            self.assertEqual(provider('custom', '', '', 'm', url), 'custom', url)

    def test_summary_keeps_custom_rows_on_their_own_route(self):
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_routes(home, [('pool', 'agy-gw', POOL)], [
                ('pool', 'gemini-3.8-flash', 'custom', 2, POOL),
                ('pool', 'gemini-3.8-flash', 'custom', 3, 'http://localhost:4000/v1'),
                ('pool', 'gemini-3.8-flash', 'custom', 5, None),
            ])
            rows = {r['provider']: r['api_calls'] for r in
                    build_summary(home, 7, now=1000010, price_lookup=lambda p, m: None)['models']}
            self.assertEqual(rows, {'antigravity-oauth': 2, 'custom': 8})


class ProfileAggregationTests(unittest.TestCase):
    def test_model_sessions_deduplicate_providers_within_each_profile(self):
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_routes(base, [('s', 'nous', ''), ('later', 'custom', '')], [
                ('s', 'AISTUDIO/gemini-3.8-flash-HIGH', 'nous', 3, ''),
                ('s', 'Gemini-3.8-flash', 'custom', 4, 'http://localhost:4000/v1'),
                ('later', 'gemini-3.8-flash\u200b', 'custom', 5, ''),
            ])
            write_routes(base / 'profiles' / 'a', [('s', 'nous', '')],
                         [('s', 'gemini-3.8-flash', 'nous', 2, '')])
            result = build_summary(base, 7, now=1000010)
            self.assertEqual(result['totals']['unique_models'], 1)
            self.assertEqual(result['totals']['api_calls'], 14)
            self.assertEqual({r['model_key'] for r in result['models']}, {'gemini-3.8-flash'})
            self.assertEqual({r['provider']: (r['sessions'], r['model_sessions']) for r in result['models']},
                             {'nous': (2, 3), 'custom': (2, 3)})

    def test_display_limit_keeps_full_provider_breakdowns(self):
        from unittest.mock import patch
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp, patch('usage_core.MAX_MODEL_ROWS', 2):
            home = Path(tmp)
            write_routes(home, [('s', 'nous', '')], [
                ('s', 'model-a', 'nous', 1, ''), ('s', 'model-b', 'nous', 2, ''),
                ('s', 'model-b', 'custom', 3, 'http://localhost:4000/v1')])
            result = build_summary(home, 7, now=1000010)
            self.assertEqual([r['model'] for r in result['models']], ['model-b', 'model-b'])
            self.assertEqual(result['totals']['unique_models'], 2)
            self.assertEqual(result['totals']['api_calls'], 6)

    def test_unreadable_databases_do_not_replace_cached_totals_with_zero(self):
        from bridge import SnapshotCache
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_routes(home, [('s', 'nous', '')], [('s', 'vendor/m', 'nous', 3, '')])
            cache = SnapshotCache()
            def summary():
                return build_summary(home, 7, now=1000010)
            self.assertEqual(cache.get('k', summary)['totals']['api_calls'], 3)
            (home / 'state.db').write_bytes(b'corrupt' * 512)
            self.assertEqual(summary()['status'], 'error')
            # Another, brand-new profile must not turn this failure into a zero.
            empty = home / 'profiles' / 'unused'
            empty.mkdir(parents=True)
            (empty / 'state.db').touch()
            self.assertEqual(summary()['status'], 'error')
            stale = cache.get('k', summary, ttl=0)
            self.assertEqual(stale['status'], 'stale')
            self.assertEqual(stale['totals']['api_calls'], 3)

    def test_empty_and_corrupt_profiles_are_isolated(self):
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_routes(base, [('s', 'nous', '')], [('s', 'vendor/m', 'nous', 1, '')])
            write_routes(base / 'profiles' / 'a', [('s', 'nous', '')], [('s', 'vendor/m', 'nous', 2, '')])
            (base / 'profiles' / 'zero').mkdir(parents=True)
            (base / 'profiles' / 'zero' / 'state.db').write_bytes(b'')  # fresh profile
            (base / 'profiles' / 'tables').mkdir()
            sqlite3.connect(base / 'profiles' / 'tables' / 'state.db').close()
            (base / 'profiles' / 'corrupt').mkdir()
            (base / 'profiles' / 'corrupt' / 'state.db').write_bytes(b'not a database' * 512)
            result = build_summary(base / 'profiles' / 'a', 7, now=1000010, price_lookup=lambda p, m: None)
            self.assertEqual(result['status'], 'ok')
            row, = result['models']
            self.assertEqual((row['provider'], row['api_calls'], row['sessions']), ('nous', 3, 2))
            unread = [w for w in result['warnings'] if 'could not be read' in w]
            self.assertEqual(len(unread), 1, 'only the corrupt profile is reported')
            self.assertIn('1 local profile', unread[0])
            self.assertNotIn(tmp, ' '.join(result['warnings']), 'no local paths in warnings')

    def test_unusable_counters_in_one_profile_do_not_fail_the_others(self):
        from contextlib import closing
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ('good', 'bad'):
                write_routes(base / 'profiles' / name, [('s', 'nous', '')], [('s', 'vendor/m', 'nous', 2, '')])
            with closing(sqlite3.connect(base / 'profiles' / 'bad' / 'state.db')) as con, con:
                con.execute('UPDATE session_model_usage SET input_tokens=?', (float('inf'),))
            result = build_summary(base / 'profiles' / 'good', 7, now=1000010, price_lookup=lambda p, m: None)
            self.assertEqual((result['status'], result['totals']['api_calls']), ('ok', 2))
            self.assertTrue(any('1 local profile' in w for w in result['warnings']))

    def test_more_profiles_than_sqlite_can_attach_are_all_counted(self):
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_routes(base, [('s', 'nous', '')], [('s', 'vendor/m', 'nous', 1, '', 0.5, 'actual')])
            for index in range(14):
                write_routes(base / 'profiles' / f'p{index:02d}', [('s', 'nous', '')],
                             [('s', 'vendor/m', 'nous', 1, '', 0.25, 'actual')])
            result = build_summary(base, 7, now=1000010, price_lookup=lambda p, m: None)
            row, = result['models']
            self.assertEqual(row['api_calls'], 15)
            self.assertEqual(row['sessions'], 15)
            self.assertAlmostEqual(row['actual_cost_usd'], 0.5 + 14 * 0.25)
            self.assertFalse([w for w in result['warnings'] if 'could not be read' in w])

    def test_cost_is_unknown_when_any_profile_lacks_it(self):
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_routes(base, [('s', 'nous', '')], [('s', 'vendor/m', 'nous', 1, '', 0.5, 'actual')])
            write_routes(base / 'profiles' / 'a', [('s', 'nous', '')], [('s', 'vendor/m', 'nous', 1, '')])
            row, = build_summary(base, 7, now=1000010, price_lookup=lambda p, m: None)['models']
            self.assertIsNone(row['actual_cost_usd'])

    def test_totals_cover_every_group_beyond_the_display_limit(self):
        from types import SimpleNamespace
        from decimal import Decimal
        import usage_core
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            count = usage_core.MAX_MODEL_ROWS + 5
            write_routes(home, [('s', 'nous', '')],
                         [('s', f'vendor/m{i:04d}', 'nous', 1, '') for i in range(count)])
            entry = SimpleNamespace(input_cost_per_million=Decimal(1), output_cost_per_million=Decimal(1),
                                    cache_read_cost_per_million=None, cache_write_cost_per_million=None,
                                    request_cost=None, source='fixture')
            result = build_summary(home, 7, now=1000010, price_lookup=lambda p, m: entry)
            self.assertEqual(len(result['models']), usage_core.MAX_MODEL_ROWS)
            totals = result['totals']
            self.assertEqual(totals['models'], count)
            self.assertEqual(totals['displayed_models'], usage_core.MAX_MODEL_ROWS)
            self.assertEqual(totals['api_calls'], count)
            self.assertEqual(totals['input_tokens'], 10 * count)
            self.assertEqual(totals['priced_models'], count)
            self.assertAlmostEqual(totals['api_value_usd'], count * 15 / 1_000_000)
            self.assertTrue(any('Totals cover all groups' in w for w in result['warnings']))


class ReferencePriceTests(unittest.TestCase):
    def setUp(self):
        import usage_core
        usage_core.reference_price.cache_clear()
        self.addCleanup(usage_core.reference_price.cache_clear)

    def test_missing_or_changed_runtime_skips_the_reference_tier_only(self):
        import types
        from unittest.mock import patch
        import usage_core
        with patch.dict(sys.modules, {'agent': None, 'agent.usage_pricing': None}):
            self.assertIsNone(usage_core.reference_price('anthropic', 'claude-opus-4-6'))
        usage_core.reference_price.cache_clear()
        renamed = types.ModuleType('agent.usage_pricing')  # private helper renamed upstream
        with patch.dict(sys.modules, {'agent': types.ModuleType('agent'), 'agent.usage_pricing': renamed}):
            self.assertIsNone(usage_core.reference_price('anthropic', 'claude-opus-4-6'))
        usage_core.reference_price.cache_clear()
        failing = types.ModuleType('agent.usage_pricing')
        failing.BillingRoute = lambda owner, model: (owner, model)
        def boom(route):
            raise RuntimeError('lookup failed')
        failing._lookup_official_docs_pricing = boom
        with patch.dict(sys.modules, {'agent': types.ModuleType('agent'), 'agent.usage_pricing': failing}):
            self.assertIsNone(usage_core.reference_price('anthropic', 'claude-opus-4-6'))

    def test_summary_survives_without_the_hermes_runtime(self):
        from unittest.mock import patch
        from test_price_snapshot import write_usage
        from usage_core import build_summary
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(sys.modules, {'agent': None, 'agent.usage_pricing': None}):
            home = Path(tmp)
            write_usage(home)
            result = build_summary(home, 7, now=1000010, price_lookup=lambda p, m: None)
            self.assertEqual(result['status'], 'ok')
            self.assertEqual(len(result['models']), 4)
            self.assertTrue(all(m['api_value_usd'] is None for m in result['models']))

if __name__ == '__main__':
    unittest.main()
