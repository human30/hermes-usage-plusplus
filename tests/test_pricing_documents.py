"""Synthetic fixtures for the live document formats, including competing tiers."""
from html import escape
from pathlib import Path
import tempfile
import unittest

import pricing_catalog as catalog
from test_pricing_extra import google_page, upstage_page


class DocumentTests(unittest.TestCase):
    def test_escaped_markdown_selects_standard_only_within_the_model_section(self):
        table = google_page([('gemini-4-carbon', [('Input price', '$2'), ('Output price', '$7')])])
        table = '<table>' + table.split('<table>', 1)[1].split('</table>', 1)[0] + '</table>'
        section = '## Carbon {#gemini-4-carbon}\nStandard\n\n' + table
        unpriced = '\nBatch\n' + table.replace('$2', '$1') + '\n## Not a model\nStandard\n' + table

        def parse(text):
            return catalog._parse('google', '<pre>' + escape(text) + '</pre>', 1000)[0]

        row, routed = parse(section + unpriced)
        self.assertEqual((row['model'], row['input_cost_per_million']), ('gemini-4-carbon', '2'))
        self.assertEqual((routed['model'], routed['input_cost_per_million']), ('gemini-4-argon', '2'))
        # The page also draws anchorless tables once its scripts have run.
        drawn = '<pre>' + escape(section) + '</pre>' + table.replace('$2', '$9')
        self.assertEqual(catalog._parse('google', drawn, 1000)[0][0]['input_cost_per_million'], '2')
        for text in (section + '\n' + section, section.replace('Standard', 'Batch'),
                     section.replace('1M tokens', '1K tokens'), section.replace('</table>', '')):
            with self.assertRaises(ValueError):
                parse(text)

    def test_step5_write_clause_must_name_the_billed_model(self):
        table = ('<table><tr><th>Model</th><th>Billing unit</th><th>Input (cache miss)</th>'
                 '<th>Input (cache hit)</th><th>Output</th></tr>'
                 '<tr><td>step-5</td><td>1M tokens</td><td>$2</td><td>$1</td><td>$5</td></tr></table>')
        note = '<p>For step-5 and step-5-preview, the cache-miss input price includes writing new content to the cache.</p>'
        rows, _ = catalog._parse('stepfun', table + note, 1000)
        self.assertEqual(rows[0]['cache_write_cost_per_million'], '2')
        with self.assertRaises(ValueError):
            catalog._parse('stepfun', table + note.replace('step-5 and ', ''), 1000)

    def test_ember_versions_in_one_section_keep_independent_tariffs(self):
        intro = ('<h3 id="muse-ember-pricing">Muse Ember</h3><p>muse-ember-1.1 and muse-ember-1.0</p>'
                 '<p>Muse Ember 1.1 (<code>muse-ember-1.1</code>) rates:</p>')
        base = '<table><tr><th>Usage</th><th>Standard mode (per 1M tokens)</th></tr>'
        tier = ('<p>Muse Ember 1.0 (<code>muse-ember-1.0</code>) has two price tiers, based on context.</p>'
                '<table><tr><th>Usage</th><th>Up to 200K input tokens (per 1M tokens)</th>'
                '<th>Over 200K input tokens (per 1M tokens)</th></tr>')
        for field in ('Input', 'Output', 'Cached input'):
            base += f'<tr><td>{field}</td><td>$1</td></tr>'
            tier += f'<tr><td>{field}</td><td>$2</td><td>$3</td></tr>'
        payload = intro + base + '</table>' + tier + '</table>'
        rows, _ = catalog._parse('meta', payload, 1000)
        self.assertEqual([(row['model'], row['input_cost_per_million']) for row in rows],
                         [('muse-ember-1.1', '1'), ('muse-ember-1.0', '2')])
        with self.assertRaises(ValueError):
            catalog._parse('meta', payload.replace('1.1 (', '1.0 ('), 1000)

    def test_solar_4_pinned_and_rerouted_aliases_have_separate_cards(self):
        legacy = upstage_page().replace('solar-mini4-260922', 'solar-mini-4-260922 Released on 2026-09-22')
        current = (upstage_page().replace('Solar Mini 4', 'Solar Mini 4.5')
                   .replace('solar-mini4', 'solar-mini-4-5').replace('1.25', '2.50')
                   .replace('</main>', ' Requests to solar-mini-4-5-preview and the solar-mini-4 alias '
                                       'are automatically routed to this version</main>'))
        with tempfile.TemporaryDirectory() as tmp:
            catalog.refresh_prices(Path(tmp), sources={'upstage': legacy, 'upstage45': current})
            snapshot = catalog.PriceSnapshot(Path(tmp))
            self.assertEqual(snapshot.status()['healthy_sources'], 2)
            for name, expected in [('solar-mini-4-260922', '1.25'), ('solar-mini-4', '2.50'),
                                   ('solar-mini4', '2.50'), ('solar-mini-4-5', '2.50')]:
                entry = snapshot.lookup_price('custom', 'upstage/' + name)
                self.assertEqual(str(entry.input_cost_per_million), expected)
                self.assertEqual(entry.provider, 'upstage')
