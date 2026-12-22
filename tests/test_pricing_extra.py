"""Offline parser contracts; fixture prices are synthetic, not snapshots."""
import importlib.util
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def deepseek_page(version='DeepSeek-V4.1-Flash-1017'):
    return ('<p>Prices per 1M tokens.</p><table>'
        '<tr><td colspan="3">MODEL</td><td>deepseek-flash<sup>(1)</sup></td><td>deepseek-v4-pro</td></tr>'
        '<tr><td colspan="3">MODEL VERSION</td><td>' + version + '</td><td>DeepSeek-V4-Pro-0813</td></tr>'
        '<tr><td rowspan="6">PRICING<sup>(2)</sup></td><td rowspan="2">1M INPUT TOKENS<br>(CACHE HIT)</td>'
        '<td>OFF-PEAK</td><td>$0.01</td><td>$0.02</td></tr>'
        '<tr><td>PEAK</td><td>$0.02</td><td>$0.04</td></tr>'
        '<tr><td rowspan="2">1M INPUT TOKENS<br>(CACHE MISS)</td><td>OFF-PEAK</td><td>$1</td><td>$2</td></tr>'
        '<tr><td>PEAK</td><td>$2</td><td>$4</td></tr>'
        '<tr><td rowspan="2">1M OUTPUT TOKENS</td><td>OFF-PEAK</td><td>$3</td><td>$4</td></tr>'
        '<tr><td>PEAK</td><td>$6</td><td>$8</td></tr></table>')


def table(headers, rows):
    return '<table><tr>' + ''.join('<th>' + h + '</th>' for h in headers) + '</tr>' + ''.join(
        '<tr>' + ''.join('<td>' + c + '</td>' for c in row) + '</tr>' for row in rows) + '</table>'


def opencode_page(prices=None, endpoints=None):
    return '<h2>Endpoints</h2>' + table(['Model', 'Model ID', 'Endpoint', 'AI SDK Package'],
        endpoints or [['Paid Display', 'paid-exact.1', 'https://opencode.ai/inference/openai/v1/responses', '-'],
                      ['Free Display', 'free-exact', 'https://opencode.ai/inference/openai/v1/responses', '-']]) + (
        '<h2>Pricing</h2><p>Prices per <strong>1M tokens</strong>.</p>') + table(
        ['Model', 'Input', 'Output', 'Cached Read', 'Cached Write'], prices or [
            ['Paid Display', '$1.23', '$4.56', '$0.001', '-'],
            ['Free Display', 'Free', 'Free', 'Free', '-'],
            ['Paid Display Neighbor', '$99', '$99', '$99', '$99']])


def river_json(**overrides):
    """Shape of River's public console pricing endpoint (synthetic rates)."""
    payload = {'inference': [
        {'model': 'deepseek-ai/DeepSeek-V4.1-Flash-1017', 'input': 0.12,
         'cached_input': 0.0024, 'output': 0.48},
        {'model': 'zai-org/GLM-5.3-Flash', 'input': 0.12, 'cached_input': 0.024, 'output': 0.4},
    ], 'training_and_sampling': [], 'full_weight': []}
    payload.update(overrides)
    return json.dumps(payload).encode()


GOOGLE_PAID = 'Paid Tier, per 1M tokens in USD'


def google_page(sections=None, *, paid=GOOGLE_PAID):
    sections = sections if sections is not None else [
        ('gemini-4-argon', [
            ('Input price', '$2.00 through November 30, 2026. $4.00 starting December 1, 2026.'),
            ('Output price (including thinking tokens)',
             '$10.00 through November 30, 2026. $20.00 starting December 1, 2026.'),
            ('Context caching price', '$0.10 through November 30, 2026. $0.20 starting December 1, 2026. '
             'Implicit caching only (explicit caching is not supported).'),
            ('Grounding with Google Search*', '5,000 free requests, then $14 per 1,000 requests.'),
        ]),
        ('gemini-3.1-pro-preview', [
            ('Input price', '$2.00, prompts <= 200k tokens $4.00, prompts > 200k tokens'),
            ('Output price (including thinking tokens)', '$12.00, prompts <= 200k tokens $18.00, prompts > 200k'),
            ('Context caching price', '$0.20, prompts <= 200k tokens $0.40, prompts > 200k '
             '$4.50 / 1,000,000 tokens per hour (storage price)'),
        ]),
        ('gemini-2.5-flash', [
            ('Input price', '$0.30 (text / image / video) $1.00 (audio)'),
            ('Output price (including thinking tokens)', '$2.50'),
            ('Context caching price', '$0.03 (text / image / video) $0.1 (audio) '
             '$1.00 / 1,000,000 tokens per hour (storage price)'),
        ]),
    ]
    body = ''
    for anchor, rows in sections:
        body += ('<h2 id="' + anchor + '">Display name</h2><h3 id="standard">Standard</h3><table>'
                 '<tr><th></th><th>Free Tier</th><th>' + paid + '</th></tr>')
        body += ''.join('<tr><td>' + label + '</td><td>Free of charge</td><td>' + value + '</td></tr>'
                        for label, value in rows)
        body += '</table><h3 id="batch">Batch</h3><table><tr><th></th><th>Free Tier</th><th>' + paid
        body += ('</th></tr><tr><td>Input price</td><td>Not available</td>'
                 '<td>$99.00</td></tr></table>')
    # Unmapped media section: text-only coverage must not borrow its image rate.
    body += ('<h2 id="gemini-2.5-flash-image">Image</h2><h3 id="standard_9">Standard</h3><table>'
             '<tr><th></th><th>Free Tier</th><th>' + paid + '</th></tr>'
             '<tr><td>Input price</td><td>Not available</td><td>$0.30 (text / image)</td></tr>'
             '<tr><td>Output price</td><td>Not available</td><td>$0.039 per image*</td></tr></table>')
    return body


def hive_page(label='DeepSeek-V4.1-Flash-1017', discounted=True, labels=None, stray=None, tag='h4'):
    """Deploy/Hive pricing markup: h3 section, h4/h5 model, then per-unit rows."""
    body = '<h3>Large Language Models</h3>'
    for name in (labels or (label, 'Z.AI GLM-5.3-Flash')):
        body += f'<div><{tag}>' + name + f'</{tag}><span>Description</span>'
        for unit, rate in [('Input', '1.25'), ('Output', '4.50'), ('Cache Read', '0.03')]:
            price = ('<span class="line-through">$99</span> ' if discounted else '') + '$' + rate
            body += '<p data-slot="typography">' + price + ' / 1M ' + unit + ' Tokens</p>'
        body += '</div>'
    body += (stray or '')
    return body + '<h3>Content Safety</h3><h4>Visual Moderation</h4><p>$3.00 / 1000 Requests</p>' \
        '<h3>Large Language Models</h3><a>nav</a>'


def upstage_page():
    return ('<nav>Solar Mini 4 Price $999/1M tokens Input Token</nav>'
            '<main><span>Solar Mini 4</span><div>Price <span>$<!-- -->1.25<!-- -->/1M tokens</span>'
            '<span>Input Token</span></div><div>Price <span>$5.00/1M tokens</span>'
            '<span>Output Token</span></div><div>Price <span>$0.125/1M tokens</span>'
            '<span>Cached Token</span></div><span>Versions</span><span>solar-mini4-260922</span>'
            '<div>Alias: <!-- -->solar-mini4</div></main>')


class ExtraTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('pricing_extra'), 'pricing_extra missing')
        import pricing_extra
        return pricing_extra

    def test_upstage_parses_only_official_model_cards(self):
        p = self.module()
        rows, stats = p.parse('upstage', upstage_page(), 1000)
        self.assertEqual(stats, {'model_count': 1, 'skipped_count': 0})
        row, = rows
        self.assertEqual((row['provider'], row['model']), ('upstage', 'solar-mini4'))
        self.assertEqual([row[f] for f in p.RATE_FIELDS], ['1.25', '5.00', '0.125', None])
        self.assertIsNone(row['request_cost'])
        self.assertTrue(row['source'].startswith(p.SOURCES['upstage'] + ' | '))

    def test_upstage_rejects_changed_price_card_contract(self):
        p = self.module()
        for old, new in [('1.25', 'USD 1.25'), ('$5.00', '€5.00'), ('1M tokens', '1K tokens'),
                         ('Cached Token', 'Output Token'), ('Cached Token', 'Unknown Token'),
                         ('Alias: <!-- -->solar-mini4', 'Alias: solar-mini-next'),
                         ('<main>', '<aside>'), ('<span>Solar Mini 4</span>', '<span>Solar Mini 5</span>'),
                         ('<span>Cached Token</span>', '<span>Cached Token</span>Price $9/1M tokens')]:
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                p.parse('upstage', upstage_page().replace(old, new), 1000)

    def test_deepseek_spans_peak_reference_and_exact_versions(self):
        p = self.module()
        rows, stats = p.parse('deepseek', deepseek_page(), 1000)
        self.assertEqual(stats, {'model_count': 2, 'skipped_count': 0})
        self.assertEqual([r['model'] for r in rows], ['deepseek-flash', 'deepseek-v4-pro'])
        self.assertEqual(rows[0]['input_cost_per_million'], '2')
        self.assertEqual(rows[0]['output_cost_per_million'], '6')
        self.assertEqual(rows[0]['cache_read_cost_per_million'], '0.02')
        self.assertEqual(rows[1]['input_cost_per_million'], '4')
        self.assertEqual(rows[0]['model_version'], 'DeepSeek-V4.1-Flash-1017')
        self.assertEqual(rows[0]['aliases'], ['deepseek-v4.1-flash-1017'])
        self.assertEqual(rows[1]['aliases'], ['deepseek-v4-pro-0813'])
        self.assertEqual(rows[0]['off_peak_rates']['input_cost_per_million'], '1')
        for row in rows:
            self.assertEqual(row['provider'], 'deepseek')
            self.assertEqual(row['source_id'], 'deepseek')
            self.assertTrue(row['source'].startswith(p.SOURCES['deepseek'] + ' | '))
            self.assertIn('PEAK', row['source'])
            self.assertIn('off-peak', row['source'])
            self.assertIn('not actual hourly billed', row['source'])
            self.assertIsNone(row['cache_write_cost_per_million'])
            self.assertIsNone(row['request_cost'])
            self.assertIsNone(row['tier_threshold_tokens'])
            self.assertEqual(row['checked_at'], 1000)
            self.assertIn('UTC', row['pricing_version'])


    def test_opencode_joins_exact_endpoint_ids_and_preserves_free_and_unknown(self):
        p = self.module()
        rows, stats = p.parse('opencode', opencode_page().encode(), 1000)
        self.assertEqual(stats, {'model_count': 3, 'skipped_count': 1})
        self.assertEqual([r['model'] for r in rows], ['paid-exact.1', 'free-exact'])
        self.assertEqual([rows[0][f] for f in p.RATE_FIELDS], ['1.23', '4.56', '0.001', None])
        self.assertEqual([rows[1][f] for f in p.RATE_FIELDS], ['0', '0', '0', None])
        self.assertTrue(all(r['source'].startswith(p.SOURCES['opencode'] + ' | ') for r in rows))
        self.assertTrue(all(r['provider'] == r['source_id'] == 'opencode' for r in rows))


    def test_opencode_base_context_tiers_and_active_discount(self):
        p = self.module()
        payload = opencode_page([
            ['Paid Display (≤ 272K tokens)', '$2', '$7', '$0.2', '$2.50'],
            ['Paid Display (> 272K tokens)', '$4', '$11', '$0.4', '$5'],
            ['Free Display (50% off)', '<del>$8</del> $4', '<s>$16</s> $8', '-', '-'],
        ])
        rows, stats = p.parse('opencode', payload, 1000)
        self.assertEqual(stats, {'model_count': 3, 'skipped_count': 1})
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['tier_threshold_tokens'], 272000)
        self.assertIn('per-request', rows[0]['source'])
        self.assertIn('272000', rows[0]['source'])
        self.assertEqual(rows[1]['input_cost_per_million'], '4')
        self.assertEqual(rows[1]['output_cost_per_million'], '8')
        self.assertIn('50% off', rows[1]['source'])

    def test_opencode_units_must_belong_to_pricing_section(self):
        p = self.module()
        payload = '<h2>Unrelated</h2><p>per 1M tokens</p>' + opencode_page().replace('1M tokens', '1K tokens')
        with self.assertRaisesRegex(ValueError, 'unverified_units'):
            p.parse('opencode', payload, 1000)


    def test_hive_section_rows_map_to_verified_exact_ids(self):
        p = self.module()
        for label, identifier in [('DeepSeek-V4.1-Flash-1017', 'deepseek-ai/deepseek-v4.1-flash-1017'),
                                  ('DeepSeek-V4.1-Flash', 'deepseek-ai/deepseek-v4.1-flash')]:
            with self.subTest(label=label):
                rows, stats = p.parse('thehive', hive_page(label), 1000)
                self.assertEqual(stats, {'model_count': 2, 'skipped_count': 0, 'unmapped': []})
                self.assertEqual([r['model'] for r in rows], [identifier, 'zai-org/glm-5.3-flash'])
                for row in rows:
                    self.assertEqual([row[f] for f in p.RATE_FIELDS], ['1.25', '4.50', '0.03', None])
                    self.assertEqual(row['provider'], 'thehive')
                    self.assertEqual(row['source_id'], 'thehive')
                    self.assertTrue(row['source'].startswith(p.SOURCES['thehive'] + ' | '))
                    self.assertIn('docs.thehive.ai', row['model_id_source'])
                self.assertNotIn('deepseek-ai/deepseek-v4.1-flash-1017', rows[0].get('aliases', []))

    def test_hive_reports_unmapped_llm_labels_instead_of_dropping_them(self):
        p = self.module()
        for tag in ('h4', 'h5'):
            with self.subTest(tag=tag):
                rows, stats = p.parse('thehive',
                                      hive_page(labels=('DeepSeek-V4.1-Flash-1017', 'Unlisted-LLM'), tag=tag), 1000)
                self.assertEqual([r['model'] for r in rows], ['deepseek-ai/deepseek-v4.1-flash-1017'])
                self.assertEqual(stats, {'model_count': 2, 'skipped_count': 1, 'unmapped': ['Unlisted-LLM']})

    def test_hive_vision_model_without_a_cache_rate_keeps_it_unknown(self):
        p = self.module()
        vision = ('<h4>DeployVLM</h4><p>$1.25 / 1M Input Tokens</p><p>$4.50 / 1M Output Tokens</p>')
        page = hive_page().replace('<h3>Content Safety</h3>', vision + '<h3>Content Safety</h3>')
        rows, stats = p.parse('thehive', page, 1000)
        self.assertEqual(rows[-1]['model'], 'hive/vision-language-model')
        self.assertEqual([rows[-1][f] for f in p.RATE_FIELDS], ['1.25', '4.50', None, None])
        self.assertEqual(stats['skipped_count'], 0)
        with self.assertRaisesRegex(ValueError, 'missing_hive_prices'):
            p.parse('thehive', page.replace('<p>$4.50 / 1M Output Tokens</p>', ''), 1000)


    def test_google_standard_text_rates_scheduled_change_and_tiers(self):
        from datetime import datetime, timezone
        p = self.module()
        checked = datetime(2026, 10, 26, tzinfo=timezone.utc).timestamp()
        rows, stats = p.parse('google', google_page(), checked)
        self.assertEqual([r['model'] for r in rows],
                         ['gemini-4-argon', 'gemini-3.1-pro-preview', 'gemini-2.5-flash',
                          'gemini-3.1-pro-preview-customtools'])
        self.assertEqual(stats, {'model_count': len(p.GOOGLE_MODEL_SECTIONS) + 1,
                                 'skipped_count': len(p.GOOGLE_MODEL_SECTIONS) - 3})
        argon = rows[0]
        self.assertEqual([argon[f] for f in p.RATE_FIELDS], ['2.00', '10.00', '0.10', None])
        self.assertEqual(argon['current_until'], '2026-11-30')
        self.assertEqual(argon['next_rates'], {'input_cost_per_million': '4.00',
                                              'output_cost_per_million': '20.00',
                                              'cache_read_cost_per_million': '0.20'})
        self.assertIsNone(argon['tier_threshold_tokens'])
        tiered = rows[1]
        self.assertEqual([tiered[f] for f in p.RATE_FIELDS], ['2.00', '12.00', '0.20', None])
        self.assertEqual(tiered['tier_threshold_tokens'], 200000)
        self.assertEqual(tiered['above_threshold_rates'], {'input_cost_per_million': '4.00',
                                                           'output_cost_per_million': '18.00',
                                                           'cache_read_cost_per_million': '0.40'})
        self.assertIsNone(tiered.get('current_until'))
        self.assertEqual([rows[2][f] for f in p.RATE_FIELDS], ['0.30', '2.50', '0.03', None])
        for row in rows:
            self.assertEqual(row['provider'], 'google')
            self.assertEqual(row['source_id'], 'google')
            self.assertTrue(row['source'].startswith(p.SOURCES['google'] + ' | '))
            self.assertIn('Standard', row['source'])
            self.assertIn('not billed', row['source'])
            self.assertEqual(row['checked_at'], checked)
            self.assertIn('UTC', row['pricing_version'])

    def test_google_retired_ids_use_the_successor_only_without_their_own_table(self):
        p = self.module()
        def section(model, rate):
            return (model, [('Input price', rate), ('Output price', '$7.00'), ('Context caching price', '$0.10')])
        rows, _ = p.parse('google', google_page([section('gemini-4-carbon', '$3.00'),
                                                 section('gemini-3.8-flash', '$1.00')]), 1000)
        prices = {row['model']: row for row in rows}
        self.assertEqual(set(prices), {'gemini-4-carbon', 'gemini-3.8-flash', 'gemini-4-argon', 'gemini-2.5-pro'})
        self.assertEqual(prices['gemini-4-argon']['input_cost_per_million'], '3.00')
        self.assertEqual(prices['gemini-2.5-pro']['input_cost_per_million'], '1.00')
        self.assertIn('billed by Google as gemini-4-carbon', prices['gemini-4-argon']['source'])
        rows, _ = p.parse('google', google_page([section('gemini-4-carbon', '$3.00'),
                                                 section('gemini-4-argon', '$2.00')]), 1000)
        self.assertEqual([(r['model'], r['input_cost_per_million']) for r in rows],
                         [('gemini-4-carbon', '3.00'), ('gemini-4-argon', '2.00')])

    def test_deepseek_legacy_names_need_the_page_to_bill_them_as_flash(self):
        p = self.module()
        note = ('<p>(1) Use <code>deepseek-flash</code> as the model name. The legacy names <code>old-flash</code> and '
                '<code>old-flash-vision</code> are still accepted, but the corresponding models have been retired, '
                'their requests are served by the DeepSeek-V4.1-Flash-1017 model and billed at the Flash price.</p>')
        rows, _ = p.parse('deepseek', deepseek_page() + note, 1000)
        self.assertEqual(rows[0]['legacy_aliases'], ['old-flash', 'old-flash-vision'])
        self.assertNotIn('legacy_aliases', rows[1])
        for other in ('', note.replace('billed at the Flash price', 'billed at another price'),
                      note.replace('are still accepted', 'are rejected')):
            self.assertEqual(p.parse('deepseek', deepseek_page() + other, 1000)[0][0]['legacy_aliases'], [])

    def test_google_hydrogen_exact_published_section(self):
        p = self.module()
        page = google_page([('gemini-4-hydrogen', [('Input price', '$1.25'),
            ('Output price (including thinking tokens)', '$5.00'),
            ('Context caching price', '$0.12')])])
        rows, _ = p.parse('google', page, 1000)
        self.assertEqual(rows[0]['model'], 'gemini-4-hydrogen')
        self.assertEqual([rows[0][f] for f in p.RATE_FIELDS], ['1.25', '5.00', '0.12', None])

    def test_google_scheduled_rate_switches_after_the_published_transition(self):
        from datetime import datetime, timezone
        p = self.module()
        rows, _ = p.parse('google', google_page(), datetime(2026, 12, 2, tzinfo=timezone.utc).timestamp())
        self.assertEqual([rows[0][f] for f in p.RATE_FIELDS], ['4.00', '20.00', '0.20', None])
        self.assertNotIn('current_until', rows[0])
        self.assertNotIn('next_rates', rows[0])
        boundary, _ = p.parse('google', google_page(), datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp())
        self.assertEqual(boundary[0]['input_cost_per_million'], '4.00')
        last_day, _ = p.parse('google', google_page(), datetime(2026, 11, 30, 23, tzinfo=timezone.utc).timestamp())
        self.assertEqual(last_day[0]['input_cost_per_million'], '2.00')

    def test_google_units_conditions_and_mixed_tiers_fail_closed(self):
        p = self.module()
        mixed = [('gemini-2.5-pro', [
            ('Input price', '$1.25, prompts <= 200k tokens $2.50, prompts > 200k tokens'),
            ('Output price (including thinking tokens)', '$10.00, prompts <= 100k tokens $15.00, prompts > 100k tokens'),
        ])]
        bad_schedule = [('gemini-2.5-pro', [
            ('Input price', '$1.25 through November 30, 2026. $2.50 starting December 2, 2026.'),
            ('Output price (including thinking tokens)', '$10.00'),
        ])]
        unsupported = [('gemini-9.9-unknown', [
            ('Input price', '$1.00'), ('Output price (including thinking tokens)', '$10.00')])]
        cases = [
            (google_page(paid='Paid Tier, per 1M tokens in EUR'), 'unverified_units'),
            (google_page([('gemini-2.5-pro', [
                ('Input price', 'Contact sales'),
                ('Output price (including thinking tokens)', '$10.00')])]), 'unknown_price'),
            (google_page([('gemini-2.5-pro', [
                ('Input price', '$1.00 (audio)'),
                ('Output price (including thinking tokens)', '$10.00')])]), 'no_text_rate'),
            (google_page([('gemini-2.5-pro', [('Input price', '$1.00')])]), 'missing_text_rates'),
            (google_page(mixed), 'inconsistent_tier'),
            (google_page(bad_schedule), 'inconsistent_schedule'),
            (google_page([('gemini-2.5-pro', [
                ('Input price', '$1.00'), ('Output price (including thinking tokens)', '$10.00')])] * 2),
             'duplicate_model_section'),
            (google_page(unsupported), 'no_supported_prices'),
        ]
        for payload, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                p.parse('google', payload, 1000)

    def test_google_never_borrows_batch_or_unmapped_media_rates(self):
        p = self.module()
        rows, _ = p.parse('google', google_page(), 1000)
        self.assertNotIn('gemini-2.5-flash-image', [r['model'] for r in rows])
        for row in rows:
            self.assertNotIn('99', [row[f] for f in p.RATE_FIELDS if row[f]])

    def test_google_markdoc_pre_rendering_and_feature_header(self):
        from html import escape
        p = self.module()
        markdoc = (
            '## Gemini 2.5 Flash {% id="gemini-2.5-flash" %}\n'
            '{% tab title="Standard" %}\n'
            '{% table %}\n'
            '* Feature\n'
            '* Free Tier\n'
            f'* {p.GOOGLE_PAID_HEADER}\n'
            '---\n'
            '* Input price\n'
            '* Free of charge\n'
            '* $0.30 (text / image / video)\n'
            '---\n'
            '* Output price (including thinking tokens)\n'
            '* Free of charge\n'
            '* $2.50\n'
            '---\n'
            '* Context caching price\n'
            '* Not available\n'
            '* $0.03 (text / image / video)\n'
            '{% /table %}\n'
            '{% tab title="Batch" %}\n'
            '{% table %}\n'
            '* Feature\n* Free Tier\n'
            f'* {p.GOOGLE_PAID_HEADER}\n---\n* Input price\n* Free\n* $99.00\n'
            '{% /table %}\n'
        )
        payload = ('<html><body><pre>' + escape(markdoc) + '</pre></body></html>').encode('utf-8')
        rows, stats = p.parse('google', payload, 1000)
        self.assertEqual([r['model'] for r in rows], ['gemini-2.5-flash'])
        self.assertEqual([rows[0][f] for f in p.RATE_FIELDS], ['0.30', '2.50', '0.03', None])
        self.assertEqual(stats['model_count'], len(p.GOOGLE_MODEL_SECTIONS))
        with self.assertRaisesRegex(ValueError, 'missing_markdoc_tables'):
            p.parse('google', b'<html><body>{% table %}</body></html>', 1000)
        dup = ('<html><body><pre>' + escape(markdoc + '\n' + markdoc) + '</pre></body></html>').encode('utf-8')
        with self.assertRaisesRegex(ValueError, 'duplicate_model_section'):
            p.parse('google', dup, 1000)

    def test_input_limits_deadlines_and_unknown_source(self):
        p = self.module()
        for name, payload, error in [
            ('other', deepseek_page(), 'unknown_source'),
            ('deepseek', {}, 'invalid_payload'),
            ('deepseek', b'x' * (p.MAX_RESPONSE_BYTES + 1), 'response_too_large'),
            ('deepseek', '<div>' * 300 + deepseek_page(), 'document_too_complex'),
        ]:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                p.parse(name, payload, 1000)
        for payload in ('', deepseek_page()):
            with self.assertRaisesRegex(ValueError, 'timeout'):
                p.parse('deepseek', payload, 1000, deadline=time.monotonic() - 1)

    def test_opencode_rejects_extra_columns_and_duplicate_id_bindings(self):
        p = self.module()
        for payload in [opencode_page().replace('<td>$1.23</td>', '<td>$1.23</td><td>$0.001</td>'),
                        opencode_page().replace('free-exact', 'paid-exact.1')]:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                p.parse('opencode', payload, 1000)

    def test_hive_missing_active_prices_cannot_silently_drop_a_model(self):
        p = self.module()
        payload = hive_page().replace('$1.25', 'Contact sales', 1)
        with self.assertRaisesRegex(ValueError, 'missing_hive_prices'):
            p.parse('thehive', payload, 1000)
        only_other_sections = '<h3>Content Safety</h3><h4>Visual Moderation</h4><p>$3.00 / 1000 Requests</p>'
        with self.assertRaisesRegex(ValueError, 'missing_llm_pricing_section'):
            p.parse('thehive', only_other_sections, 1000)


    def test_hive_unlabelled_unknown_conditions_and_currency_fail_closed(self):
        p = self.module()
        cases = [
            ('<h3>Large Language Models</h3><p>$1.00 / 1M Input Tokens</p>', 'unlabeled_hive_price'),
            (hive_page().replace('$1.25 / 1M Input Tokens', '$1.25 or $0.60 / 1M Input Tokens'),
             'unknown_hive_price_condition'),
            (hive_page().replace('1M Input Tokens', '1K Input Tokens'), 'unknown_hive_price_condition'),
            (hive_page().replace('1M Cache Read Tokens', '1M Cache Write Tokens'), 'unknown_hive_price_condition'),
            (hive_page(stray='<p>Promotional rate EUR 0.90 available.</p>'), 'unverified_currency'),
            (hive_page().replace('$1.25', '$1.99', 1) + hive_page(), 'conflicting_hive_duplicate'),
        ]
        for payload, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                p.parse('thehive', payload, 1000)

    def test_hive_struck_promotional_rates_are_never_used(self):
        p = self.module()
        for old_markup in ('<del>$99</del>', '<s>$99</s>',
                           '<span style="text-decoration: line-through">$99</span>',
                           '<span style="text-decoration-line: line-through">$99</span>',
                           '<span class="ptl-line-through">$99</span>'):
            payload = hive_page().replace('<span class="line-through">$99</span>', old_markup)
            rows, _ = p.parse('thehive', payload, 1000)
            self.assertEqual(rows[0]['input_cost_per_million'], '1.25')
        with self.assertRaisesRegex(ValueError, 'unknown_hive_price_condition'):
            p.parse('thehive', hive_page().replace('class="line-through"', 'class="unknown-price-class"'), 1000)


    def test_river_public_endpoint_keys_exact_ids_and_decimal_rates(self):
        p = self.module()
        self.assertIn('river', p.JSON_SOURCES)
        rows, stats = p.parse('river', river_json(), 1000)
        self.assertEqual(stats, {'model_count': 2, 'skipped_count': 0})
        self.assertEqual([r['model'] for r in rows],
                         ['deepseek-ai/DeepSeek-V4.1-Flash-1017', 'zai-org/GLM-5.3-Flash'])
        self.assertEqual([rows[0][f] for f in p.RATE_FIELDS], ['0.12', '0.48', '0.0024', None])
        self.assertEqual([rows[1][f] for f in p.RATE_FIELDS], ['0.12', '0.4', '0.024', None])
        for row in rows:
            self.assertEqual(row['provider'], 'river')
            self.assertEqual(row['source_id'], 'river')
            self.assertTrue(row['source'].startswith(p.SOURCES['river'] + ' | '))
            self.assertIn('not billed', row['source'])

    def test_river_missing_cache_rate_stays_unknown_and_never_zero(self):
        p = self.module()
        rows, _ = p.parse('river', river_json(inference=[
            {'model': 'zai-org/GLM-5.3-Flash', 'input': 0, 'cached_input': None, 'output': 1}]), 1000)
        self.assertEqual(rows[0]['input_cost_per_million'], '0')
        self.assertIsNone(rows[0]['cache_read_cost_per_million'])
        self.assertEqual(rows[0]['output_cost_per_million'], '1')

    def test_river_schema_drift_duplicates_and_bad_rates_fail_closed(self):
        p = self.module()
        good = {'model': 'zai-org/GLM-5.3-Flash', 'input': 1, 'cached_input': 0.1, 'output': 2}
        cases = [
            (b'not json', 'invalid_catalog'),
            (json.dumps({'inference': []}).encode(), 'invalid_catalog'),
            (json.dumps({'other': []}).encode(), 'changed_river_schema'),
            (json.dumps({'inference': [dict(good, unit='per-token')]}).encode(), 'changed_river_row'),
            (json.dumps({'inference': [good, good]}).encode(), 'invalid_model_id'),
            (json.dumps({'inference': [dict(good, model='bad model')]}).encode(), 'invalid_model_id'),
            (json.dumps({'inference': [dict(good, input=-1)]}).encode(), 'invalid_rate'),
            (json.dumps({'inference': [dict(good, output='2.00')]}).encode(), 'invalid_rate'),
            (json.dumps({'inference': [dict(good, input=None)]}).encode(), 'missing_text_rates'),
            (b'{"inference":[{"model":"a","input":1,"input":2,"cached_input":0,"output":3}]}', 'duplicate_key'),
        ]
        for payload, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                p.parse('river', payload, 1000)

    def test_deepseek_undated_version_never_gains_a_dated_alias(self):
        p = self.module()
        rows, _ = p.parse('deepseek', deepseek_page('DeepSeek-V4.1-Flash'), 1000)
        self.assertEqual(rows[0]['model_version'], 'DeepSeek-V4.1-Flash')
        self.assertEqual(rows[0]['aliases'], ['deepseek-v4.1-flash'])
        self.assertNotIn('1017', repr(rows[0]))

    def test_deepseek_malformed_spans_missing_peak_and_unknown_versions_fail(self):
        p = self.module()
        for payload in [
            deepseek_page().replace('rowspan="6"', 'rowspan="999999"'),
            deepseek_page().replace('colspan="3"', 'colspan="0"'),
            deepseek_page().replace('<td>PEAK</td>', '<td>AVERAGE</td>', 1),
            deepseek_page().replace('1M INPUT TOKENS', '1K INPUT TOKENS'),
            deepseek_page().replace('DeepSeek-V4.1-Flash-1017', 'DeepSeek-V4.2-Flash'),
            deepseek_page() + deepseek_page(),
        ]:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                p.parse('deepseek', payload, 1000)

    def test_opencode_unknown_conditions_and_missing_prices_not_invented(self):
        p = self.module()
        rows, stats = p.parse('opencode', opencode_page([
            ['Paid Display (special tier)', '$99', '$99', '$99', '$99'],
            ['Paid Display-1017', '$99', '$99', '$99', '$99'],
            ['Paid Display', '-', '-', '-', '-'],
            ['Free Display', 'Free', '-', '-', '-'],
        ]), 1000)
        self.assertEqual([r['model'] for r in rows], ['free-exact'])
        self.assertEqual(rows[0]['input_cost_per_million'], '0')
        self.assertIsNone(rows[0]['output_cost_per_million'])
        self.assertEqual(stats, {'model_count': 4, 'skipped_count': 3})

    def test_script_prices_are_inert_and_invalid_rates_are_rejected(self):
        p = self.module()
        rows, _ = p.parse('opencode', '<script>' + opencode_page() + '</script>' + opencode_page(), 1000)
        self.assertEqual(len(rows), 2)
        for bad in ('$NaN', '$Infinity', '$-1', '$1e2', '$1000000000001', '$1 $2', 'Free*'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                p.parse('opencode', opencode_page().replace('$1.23', bad), 1000)


    def test_oversized_cells_and_truncated_html_fail_closed(self):
        p = self.module()
        with self.assertRaisesRegex(ValueError, 'document_too_complex'):
            p.parse('opencode', opencode_page().replace('Paid Display', 'x' * 17000), 1000)
        with self.assertRaisesRegex(ValueError, 'incomplete_document'):
            p.parse('opencode', opencode_page() + '<table><tr><td>unfinished', 1000)


if __name__ == '__main__':
    unittest.main()
