"""Coverage-audit contracts: every observed model must resolve to a tariff."""
import json
import os
import sqlite3
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def write_usage(home, pairs):
    from contextlib import closing
    with closing(sqlite3.connect(Path(home) / 'state.db')) as con, con:
        con.executescript('''
            CREATE TABLE sessions(id TEXT PRIMARY KEY, started_at REAL);
            INSERT INTO sessions VALUES ('s', 1000000);
            CREATE TABLE session_model_usage(session_id TEXT, model TEXT, billing_provider TEXT,
                billing_mode TEXT, task TEXT, api_call_count INTEGER, input_tokens INTEGER,
                output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,
                reasoning_tokens INTEGER, estimated_cost_usd REAL, actual_cost_usd REAL, cost_status TEXT);
        ''')
        con.executemany('INSERT INTO session_model_usage VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        [('s', model, provider, '', '', calls, 10, 5, 0, 0, 0, None, None, 'unknown')
                         for provider, model, calls in pairs])


def write_prices(home):
    import pricing_catalog
    payload = json.dumps({'data': [
        {'id': 'vendor/priced-model', 'pricing': {'prompt': '0.000002', 'completion': '0.000009'}},
    ]}).encode()
    pricing_catalog.refresh_prices(home, sources={'nous': payload})


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)

    def module(self):
        import pricing_maintenance
        return pricing_maintenance

    def test_missing_model_is_reported_and_fails_the_run(self):
        p = self.module()
        write_usage(self.home, [('nous', 'vendor/priced-model', 3),
                                ('river', 'vendor/unpublished-model', 1)])
        write_prices(self.home)
        result = p.report(self.home, refresh=False)
        self.assertFalse(result['complete'])
        self.assertEqual(result['models'], 2)
        self.assertEqual(result['priced'], 1)
        self.assertEqual(result['missing'], [{'provider': 'river', 'model': 'vendor/unpublished-model'}])
        self.assertEqual(result['schema_version'], 1)
        path = Path(result['report_path'])
        self.assertEqual(path, (self.home / 'cache' / 'usage-plus' / 'coverage.json').resolve())
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        stored = json.loads(path.read_text())
        self.assertEqual(stored['missing'], result['missing'])
        self.assertFalse(stored['complete'])
        self.assertEqual(set(stored['sources']), {'nous'})

    def test_complete_catalog_passes_and_needs_no_state_database(self):
        p = self.module()
        write_usage(self.home, [('nous', 'vendor/priced-model', 3)])
        write_prices(self.home)
        self.assertTrue(p.report(self.home, refresh=False)['complete'])
        empty = Path(self.tmp.name) / 'empty-home'
        empty.mkdir()
        result = p.report(empty, refresh=False)
        self.assertTrue(result['complete'])
        self.assertEqual(result['models'], 0)
        self.assertEqual(result['missing'], [])

    def test_missing_home_is_not_created_or_reported_as_complete(self):
        from contextlib import redirect_stdout
        from io import StringIO
        p = self.module()
        missing = self.home / 'mistyped'
        output = StringIO()
        with redirect_stdout(output), patch.object(p.pricing_catalog, 'refresh_prices') as refresh:
            code = p.main(['--home', str(missing), '--json'])
        refresh.assert_not_called()
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(output.getvalue())[0]['complete'])
        self.assertFalse(missing.exists())

    def test_non_file_state_does_not_replace_the_previous_coverage_report(self):
        p = self.module()
        prior = p.report(self.home, refresh=False)
        report = Path(prior['report_path'])
        contents = report.read_bytes()
        (self.home / 'state.db').mkdir()
        results, code = p.run([self.home], refresh=False)
        self.assertEqual(code, 2)
        self.assertFalse(results[0]['complete'])
        self.assertEqual(report.read_bytes(), contents)

    @unittest.skipUnless(os.name == 'posix', 'symlink support required')
    def test_state_database_symlink_must_point_to_an_existing_database(self):
        p = self.module()
        other = self.home / 'other'
        other.mkdir()
        link = self.home / 'state.db'
        link.symlink_to(other / 'state.db')
        self.assertEqual(p.run([self.home], refresh=False)[1], 2)
        write_usage(other, [('nous', 'vendor/priced-model', 1)])
        write_prices(self.home)
        result = p.report(self.home, refresh=False)
        self.assertEqual((result['models'], result['priced']), (1, 1))

    def test_refresh_flag_controls_network_entry_point(self):
        p = self.module()
        write_usage(self.home, [('nous', 'vendor/priced-model', 1)])
        with patch.object(p.pricing_catalog, 'refresh_prices') as refresh:
            p.report(self.home, refresh=False)
            refresh.assert_not_called()
            p.report(self.home, refresh=True)
            refresh.assert_called_once()

    def test_neon_uses_google_standard_reference_for_web2api(self):
        from decimal import Decimal
        from html import escape

        p = self.module()
        model = 'gemini-4-neon'
        route = 'gemini-web2api'
        write_usage(self.home, [(route, model, 1)])
        markdoc = (
            '## Gemini 4 Neon {% id="gemini-4-neon" %}\n'
            '{% tab title="Standard" %}\n{% table %}\n'
            '* Feature\n* Free Tier\n* Paid Tier, per 1M tokens in USD\n'
            '---\n* Input price\n* Not available\n* $3.00\n'
            '---\n* Output price (including thinking tokens)\n* Not available\n* $15.00\n'
            '---\n* Context caching price\n* Not available\n* $0.15\n'
            '  Implicit caching only (explicit caching is not supported).\n'
            '{% /table %}\n{% /tab %}\n'
            '{% tab title="Batch" %}\n{% table %}\n'
            '* Feature\n* Free Tier\n* Paid Tier, per 1M tokens in USD\n'
            '---\n* Input price\n* Not available\n* $1.50\n'
            '---\n* Output price (including thinking tokens)\n* Not available\n* $7.50\n'
            '{% /table %}\n{% /tab %}\n'
        )
        payload = '<pre>' + escape(markdoc) + '</pre>'
        status = p.pricing_catalog.refresh_prices(self.home, sources={'google': payload})
        self.assertEqual(status['sources']['google']['status'], 'ok')
        self.assertTrue(p.report(self.home, refresh=False)['complete'])
        snap = p.pricing_catalog.PriceSnapshot(self.home)
        price = snap.lookup_price(route, model)
        assert price is not None
        self.assertEqual((price.provider, price.model, price.pricing_basis),
                         ('google', model, 'native_reference'))
        self.assertEqual((price.input_cost_per_million, price.output_cost_per_million,
                          price.cache_read_cost_per_million, price.request_cost),
                         (Decimal('3.00'), Decimal('15.00'), Decimal('0.15'), None))
        self.assertIsNone(snap.lookup_price(route, model + '-unverified'))

    def test_argon_search_custom_needs_matching_proxy_route_in_audit_and_summary(self):
        from test_pricing_extra import google_page
        from usage_core import build_summary
        from contextlib import closing

        name = 'gemini-4-argon-search'
        p = self.module()
        write_usage(self.home, [('custom', name, 1), ('aistudio2api', name, 1)])
        with closing(sqlite3.connect(self.home / 'state.db')) as con, con:
            con.execute('ALTER TABLE sessions ADD billing_provider TEXT')
            con.execute('ALTER TABLE sessions ADD billing_base_url TEXT')
            con.execute('ALTER TABLE session_model_usage ADD billing_base_url TEXT')
            con.execute("UPDATE sessions SET billing_provider='aistudio2api', billing_base_url='route-a'")
            con.execute("UPDATE session_model_usage SET billing_base_url='route-a'")
        p.pricing_catalog.refresh_prices(self.home, sources={'google': google_page()})
        self.assertEqual(p.report(self.home, refresh=False)['priced'], 2)
        snap = p.pricing_catalog.PriceSnapshot(self.home)
        summary = build_summary(self.home, 1, now=1000010, price_lookup=snap.lookup_price)
        row, = summary['models']
        self.assertEqual((row['provider'], row['model'], row['api_calls']), ('aistudio2api', name, 2))
        self.assertEqual(row['pricing_reference_adjustments'], ['search_grounding'])
        self.assertTrue(any('exclude Google Search fees' in w for w in summary['warnings']))

        with closing(sqlite3.connect(self.home / 'state.db')) as con, con:
            con.execute("INSERT INTO session_model_usage SELECT session_id, model, billing_provider, "
                        "billing_mode, task, api_call_count, input_tokens, output_tokens, cache_read_tokens, "
                        "cache_write_tokens, reasoning_tokens, estimated_cost_usd, actual_cost_usd, cost_status, "
                        "'route-b' FROM session_model_usage WHERE billing_provider='custom'")
        result = p.report(self.home, refresh=False)
        self.assertEqual(result['missing'], [{'provider': 'custom', 'model': name}])
        summary = build_summary(self.home, 1, now=1000010, price_lookup=snap.lookup_price)
        self.assertEqual([row['api_calls'] for row in summary['models'] if row['api_value_usd'] is not None], [2])

    def test_run_exit_codes_cover_complete_incomplete_and_unrunnable(self):
        p = self.module()
        good = Path(self.tmp.name) / 'good'
        bad = Path(self.tmp.name) / 'bad'
        for home in (good, bad):
            home.mkdir()
        write_usage(good, [('nous', 'vendor/priced-model', 1)])
        write_prices(good)
        write_usage(bad, [('nous', 'vendor/missing-model', 1)])
        write_prices(bad)
        self.assertEqual(p.run([good], refresh=False)[1], 0)
        self.assertEqual(p.run([bad], refresh=False)[1], 1)
        self.assertEqual(p.run([good, bad], refresh=False)[1], 1)

        def explode(home, **kwargs):
            raise OSError('no database directory')
        with patch.object(p, 'report', side_effect=explode):
            reports, code = p.run([good], refresh=False)
        self.assertEqual(code, 2)
        self.assertEqual(reports, [{'home': str(good.resolve()), 'complete': False, 'error': 'OSError'}])

    def test_several_homes_share_one_download(self):
        p = self.module()
        catalog = json.dumps({'data': [
            {'id': 'vendor/priced-model', 'pricing': {'prompt': '0.000002', 'completion': '0.000009'}}]}).encode()
        payloads = {'nous': catalog, 'openai': p.pricing_catalog._SourceError('timeout')}
        homes = [self.home / name for name in ('one', 'two', 'three')]
        for home in homes:
            home.mkdir()
            write_usage(home, [('nous', 'vendor/priced-model', 1)])
        with patch.object(p.pricing_catalog, '_fetch_sources', return_value=payloads) as fetch:
            reports, code = p.run(homes)
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(code, 0)
            for item in reports:
                self.assertEqual((item['priced'], item['sources']['openai']['error']), (1, 'timeout'))
            p.run(homes[:1])
            self.assertEqual(fetch.call_count, 2)
            p.run(homes, refresh=False)
            self.assertEqual(fetch.call_count, 2)

    def test_discovery_covers_default_profile_and_every_profile_with_the_plugin(self):
        p = self.module()
        base = self.home / 'hermes'
        for path in (base / 'plugins' / 'usage-plus',
                     base / 'profiles' / 'alpha' / 'plugins' / 'usage-plus',
                     base / 'profiles' / 'beta'):
            path.mkdir(parents=True)
        with patch.dict(os.environ, {'HERMES_HOME': str(base)}):
            homes = p.discover_homes()
        self.assertEqual(homes, [base, base / 'profiles' / 'alpha'])
        with patch.dict(os.environ, {'HERMES_HOME': str(base / 'nowhere')}):
            self.assertEqual(p.discover_homes(), [])
            self.assertEqual(p.main(['--all-homes']), 2)

    def test_main_reports_missing_models_on_stderr_and_returns_one(self):
        import contextlib
        import io
        p = self.module()
        write_usage(self.home, [('nous', 'vendor/priced-model', 1),
                                ('nous', 'vendor/missing-model', 1)])
        write_prices(self.home)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = p.main(['--home', str(self.home), '--no-refresh'])
        self.assertEqual(code, 1)
        self.assertIn('MISSING nous vendor/missing-model', err.getvalue())
        self.assertIn('1/2 models priced', out.getvalue())

    def test_oversized_observation_set_is_bounded(self):
        p = self.module()
        self.assertLessEqual(p.MAX_MODELS, 8192)
        pairs = [('nous', 'vendor/priced-model', 1)] * 3
        write_usage(self.home, pairs)
        write_prices(self.home)
        result = p.report(self.home, refresh=False)
        self.assertEqual(result['models'], 1, 'GROUP BY keeps one row per provider/model')

    def test_official_reference_degrades_cleanly_without_runtime_or_on_lookup_error(self):
        p = self.module()
        write_usage(self.home, [('nous', 'vendor/priced-model', 1),
                                ('nous', 'vendor/fallback-model', 1)])
        write_prices(self.home)
        with patch.object(p, 'official_reference', return_value=(None, None)):
            degraded = p.report(self.home, refresh=False)
        self.assertEqual(degraded['reference'], 'catalog_only')
        self.assertEqual(degraded['missing'], [{'provider': 'nous', 'model': 'vendor/fallback-model'}])

        def exploding_ref(prov, mod):
            raise RuntimeError('broken runtime snapshot')

        with patch.object(p, 'official_reference', return_value=(exploding_ref, lambda m: m)):
            isolated = p.report(self.home, refresh=False)
        self.assertEqual(isolated['reference'], 'hermes_runtime')
        self.assertEqual(isolated['missing'], [{'provider': 'nous', 'model': 'vendor/fallback-model'}])


if __name__ == '__main__':
    unittest.main()
