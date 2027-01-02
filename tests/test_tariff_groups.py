"""Route-level pricing and distinct session counts must survive model grouping."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pricing_catalog as prices
import pricing_maintenance as maintenance
import usage_core
from test_core import write_routes
from test_pricing_catalog import catalog, model


class TariffGroups(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def test_distinct_tariffs_and_incomplete_versions(self):
        ids = ['vendor/deepseek-fixture-1017', 'vendor/deepseek-fixture-1214']
        write_routes(self.home, [('s', 'nous', '')], [('s', name, 'nous', 1, '') for name in ids])
        for full in (True, False):
            fixture = [model(name=ids[0], prompt='0.1', completion='0'),
                       model(name='vendor/deepseek-fixture', prompt='0.9', completion='0')]
            if full:
                fixture.append(model(name=ids[1], prompt='0.2', completion='0'))
            prices.refresh_prices(self.home, sources={'nous': catalog(fixture)})
            result = usage_core.build_summary(self.home, now=1000010,
                                              price_lookup=prices.PriceSnapshot(self.home).lookup_price)
            row, = result['models']
            self.assertEqual(row['model_variants'], ids)
            self.assertEqual((row['sessions'], row['model_sessions']), (1, 1))
            self.assertEqual(row['api_value_usd'], 3 if full else 1)
            self.assertEqual(row['api_value_partial'], not full)
            self.assertEqual(result['totals']['fully_priced_models'], int(full))
            self.assertEqual(maintenance.report(self.home, refresh=False)['complete'], full)

    def test_effort_suffix_after_a_snapshot_date_never_takes_the_undated_price(self):
        name = 'claude-demo-20241022'
        ids = [name + '-high', name + '-thinking-low']
        for raw in ids:
            self.assertEqual(usage_core.canonical_model(raw), 'claude-demo')
            self.assertEqual(usage_core.tariff_model(raw), name)
        self.assertEqual(usage_core.tariff_model('google-antigravity/claude-demo-high'), 'claude-demo')
        write_routes(self.home, [('s', 'nous', '')], [('s', raw, 'nous', 1, '') for raw in ids])
        undated = model(name='claude-demo', prompt='0.9', completion='0')
        for dated in (True, False):
            fixture = [undated] + [model(name=name, prompt='0.1', completion='0')] * dated
            prices.refresh_prices(self.home, sources={'nous': catalog(fixture)})
            lookup = prices.PriceSnapshot(self.home).lookup_price
            row, = usage_core.build_summary(self.home, now=1000010, price_lookup=lookup)['models']
            report = maintenance.report(self.home, refresh=False)
            self.assertEqual((row['model'], row['model_variants']), ('claude-demo', ids))
            self.assertEqual(row['api_value_usd'], 2 if dated else None)
            self.assertEqual(row['pricing_model'], name if dated else None)
            self.assertEqual(report['complete'], dated)
            self.assertEqual(sorted(m['model'] for m in report['missing']), [] if dated else ids)

    def test_coverage_needs_a_price_for_every_observed_component(self):
        name = 'vendor/paid'
        write_routes(self.home, [('s', 'nous', '')], [('s', name, 'nous', 1, '')])
        with closing(sqlite3.connect(self.home / 'state.db')) as db, db:
            db.execute('UPDATE session_model_usage SET cache_read_tokens=3')
        prices.refresh_prices(self.home, sources={'nous': catalog([model(name=name, prompt='.1', completion='.2')])})
        with patch.object(prices, '_read', wraps=prices._read) as read:
            report = maintenance.report(self.home, refresh=False)
            self.assertEqual(read.call_count, 1)
        self.assertEqual(report['missing'], [{'provider': 'nous', 'model': name}])

    def test_coverage_cannot_pass_corrupt_or_truncated_database(self):
        write_routes(self.home, [('s', 'nous', '')], [('s', 'a', 'nous', 1, ''), ('s', 'b', 'nous', 1, '')])
        with patch.object(maintenance, 'MAX_MODELS', 1):
            self.assertEqual(maintenance.run([self.home], refresh=False)[1], 2)
        (self.home / 'state.db').write_bytes(b'bad database' * 100)
        self.assertEqual(maintenance.run([self.home], refresh=False)[1], 2)

    def test_empty_provider_does_not_override_a_different_route(self):
        self.assertEqual(usage_core.canonical_provider('', 'nous', 'https://first.example',
                                                       'm', 'https://api.river.ai/v1'), 'river')

    def test_variant_session_count_across_many_providers(self):
        write_routes(self.home, [('s', 'p', ''), ('other', 'p', '')],
                     [(session, 'gemini-x' + tail, provider, 1, '')
                      for provider in 'abcdefghij' for session in ('s', 'other') for tail in ('', '-low')])
        result = usage_core.build_summary(self.home, now=1000010, price_lookup=lambda *_: None)
        self.assertEqual(len(result['models']), 10)
        for row in result['models']:
            self.assertEqual((row['sessions'], row['model_sessions'], row['api_calls']), (2, 2, 4))
