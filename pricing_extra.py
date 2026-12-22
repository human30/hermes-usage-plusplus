"""Pure official price parsers. No network, files, or catalog imports.

Rates are USD per million tokens; missing prices remain None. Aliases only
name versions explicitly published by that source, never neighboring models.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from decimal import Decimal
from html import unescape
from html.parser import HTMLParser

SOURCES = {
    'deepseek': 'https://api-docs.deepseek.com/quick_start/pricing/',
    'opencode': 'https://opencode.ai/v2/docs/console/models/',
    'thehive': 'https://thehive.ai/pricing',
    'google': 'https://ai.google.dev/gemini-api/docs/pricing',
    'upstage': 'https://console.upstage.ai/docs/models/solar-mini-4',
    'upstage45': 'https://console.upstage.ai/docs/models/solar-mini-4-5',
    'river': 'https://console.river.ai/api/public/pricing',
}
JSON_SOURCES = frozenset({'river'})
RATE_FIELDS = ('input_cost_per_million', 'output_cost_per_million',
               'cache_read_cost_per_million', 'cache_write_cost_per_million')
MAX_RESPONSE_BYTES = 4 * 1024 * 1024

# Exact display-name/API-key pairs observed in official Hive docs. The dated
# and undated documents exist in different public page revisions; neither
# proves that those two API routes are aliases of one another.
HIVE_MODEL_ID_SOURCE = 'https://docs.thehive.ai/docs/chat-completions-openai-compatible-llms'
HIVE_MODEL_IDS = {
    'DeepSeek-V4.1-Flash': 'deepseek-ai/deepseek-v4.1-flash',
    'DeepSeek-V4.1-Flash-1017': 'deepseek-ai/deepseek-v4.1-flash-1017',
    'Z.AI GLM-5.3-Flash': 'zai-org/glm-5.3-flash',
    # The price row links to https://docs.thehive.ai/docs/hive-vision-language-model-vlm,
    # whose requests name this key.
    'DeployVLM': 'hive/vision-language-model',
}
# Published with input and output rates only; its cache-read rate stays unknown.
HIVE_NO_CACHE_RATE = frozenset({'hive/vision-language-model'})
HIVE_SECTION = 'Large Language Models'
HIVE_RATE = re.compile(r'\$([0-9]+(?:\.[0-9]+)?) / 1M (Input|Output|Cache Read) Tokens')
HIVE_UNITS = {'Input': 'input_cost_per_million',
              'Output': 'output_cost_per_million',
              'Cache Read': 'cache_read_cost_per_million'}
# The page prints "$" with no other currency marker; refuse anything that
# would make the bare symbol ambiguous.
FOREIGN_CURRENCY = re.compile(r'[€£¥₹₩]|\b(?:EUR|GBP|JPY|KRW|INR|CNY|CHF|AUD|CAD|HKD|SGD|TWD|BRL)\b')
ROUTE_ALIASES = {}  # No official evidence of cross-version Hive equivalence.

# Google publishes one section per Gemini model. Only text-first sections with a
# Standard USD/1M-token table are mapped; media/audio/TTS/Live/embedding sections
# and their per-image/per-second or per-minute rates are deliberately excluded.
GOOGLE_MODEL_SECTIONS = {
    'gemini-4-carbon': 'gemini-4-carbon',
    'gemini-helium': 'gemini-helium',
    'gemini-4-neon': 'gemini-4-neon',
    'gemini-4-hydrogen': 'gemini-4-hydrogen',
    'gemini-4-argon': 'gemini-4-argon',
    'gemini-3.8-flash': 'gemini-3.8-flash',
    'gemini-3.6-flash': 'gemini-3.6-flash',
    'gemini-3.5-flash-lite': 'gemini-3.5-flash-lite',
    'gemini-3.1-flash-lite': 'gemini-3.1-flash-lite',
    'gemini-3.1-pro-preview': 'gemini-3.1-pro-preview',
    'gemini-3-flash-preview': 'gemini-3-flash-preview',
    'gemini-2.5-pro': 'gemini-2.5-pro',
    'gemini-2.5-flash': 'gemini-2.5-flash',
    'gemini-2.5-flash-lite': 'gemini-2.5-flash-lite',
}
# The section names both IDs above its one table.
GOOGLE_SECTION_ALIASES = {'gemini-3.1-pro-preview': ('gemini-3.1-pro-preview-customtools',)}
# Retired IDs that Google still serves by routing them to a successor "at" that
# successor's rates, in the words of https://aistudio.google.com/docs/deprecations.
# Used only once the ID has no price table of its own. Other retired IDs, whose
# billing rate the page does not state, stay unpriced.
GOOGLE_ROUTED_MODELS = {
    'gemini-4-argon': 'gemini-4-carbon',
    'gemini-2.5-pro': 'gemini-3.8-flash',
    'gemini-2.5-flash': 'gemini-3.5-flash-lite',
}
GOOGLE_PAID_HEADER = 'Paid Tier, per 1M tokens in USD'
GOOGLE_IMPLICIT_CACHE = ' Implicit caching only (explicit caching is not supported).'
GOOGLE_STORAGE = re.compile(
    r' \$[0-9]+(?:\.[0-9]+)? / 1,000,000 tokens per hour \(storage price\)'
    r'(?: (?:through|starting) [A-Z][a-z]+ [0-9]{1,2}, [0-9]{4}\.)?')
GOOGLE_SCHEDULE = re.compile(
    r'\$([0-9]+(?:\.[0-9]+)?) through ([A-Z][a-z]+ [0-9]{1,2}, [0-9]{4})\. '
    r'\$([0-9]+(?:\.[0-9]+)?) starting ([A-Z][a-z]+ [0-9]{1,2}, [0-9]{4})\.')
GOOGLE_TIER = re.compile(
    r'\$([0-9]+(?:\.[0-9]+)?), prompts <= ([1-9][0-9]{0,5})k tokens '
    r'\$([0-9]+(?:\.[0-9]+)?), prompts > ([1-9][0-9]{0,5})k(?: tokens)?')
GOOGLE_SEGMENT = re.compile(r'\$([0-9]+(?:\.[0-9]+)?)(?: \(([a-z][a-z /]*)\))?')
GOOGLE_MODALITIES = {'text', 'image', 'video', 'audio'}


def _clean(text):
    return ' '.join(text.split())


def _row(name, model, checked_at, condition) -> dict:
    return dict(provider=name, model=model, source_id=name,
                source=SOURCES[name] + ' | ' + condition,
                pricing_version=datetime.fromtimestamp(checked_at, timezone.utc).isoformat() + ' UTC',
                checked_at=checked_at, request_cost=None, tier_threshold_tokens=None,
                **dict.fromkeys(RATE_FIELDS))


def _price(text):
    match = re.fullmatch(r'\$([0-9]+(?:\.[0-9]+)?)', text)
    if not match or len(match[1]) > 64:
        raise ValueError('unknown_price')
    value = Decimal(match[1])
    if value > Decimal('1e12'):
        raise ValueError('invalid_rate')
    return str(value)


class _Document(HTMLParser):
    """Small inert HTML reader, retaining physical table spans."""
    VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
            'link', 'meta', 'param', 'source', 'track', 'wbr'}

    def __init__(self, deadline=None):
        super().__init__(convert_charrefs=True)
        self.deadline = deadline
        self.stack = []
        self.tables = []
        self.table = self.row = self.cell = None
        self.text = []
        self.section_start = 0
        self.table_intros = []
        self.heading = None
        self.section = None
        self.paragraph_label = None
        self.paragraph = None
        self.paragraphs = []
        self.nodes = 0
        self.section_h2 = self.section_h3 = None
        self.anchors = []

    def check(self):
        if self.deadline is not None and time.monotonic() >= self.deadline:
            raise ValueError('timeout')

    def handle_starttag(self, tag, attrs):
        self.check()
        self.nodes += 1
        if self.nodes > 100000 or len(self.stack) >= 256:
            raise ValueError('document_too_complex')
        attrs = dict(attrs)
        if tag in ('h3', 'h4', 'h5', 'h6'):
            self.heading = []
        if tag in ('h4', 'h5'):
            # A price row only ever belongs to the nearest model heading.
            self.paragraph_label = None
        if tag == 'p':
            self.paragraph = []
        if tag in ('h1', 'h2', 'h3'):
            self.section_start = len(self.text)
        if tag == 'h2':
            self.section_h2 = attrs.get('id')
            self.section_h3 = None
        elif tag == 'h3':
            self.section_h3 = attrs.get('id')
        if tag == 'table':
            if self.table is not None:
                raise ValueError('nested_table')
            self.table = []
            self.table_intros.append(_clean(' '.join(self.text[self.section_start:])))
            self.anchors.append((self.section_h2, self.section_h3))
        elif tag == 'tr' and self.table is not None:
            self.row = []
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = {'text': '', 'rowspan': int(attrs.get('rowspan', '1')),
                         'colspan': int(attrs.get('colspan', '1'))}
            self.row.append(self.cell)
        if tag == 'br' and self.cell is not None:
            self.cell['text'] += ' '
        if tag not in self.VOID:
            struck = (tag in ('del', 's', 'strike') or
                      any(c in ('line-through', 'ptl-line-through') for c in attrs.get('class', '').split()) or
                      bool(re.search(r'text-decoration(?:-line)?\s*:[^;]*\bline-through\b', attrs.get('style', ''), re.I)))
            self.stack.append((tag, struck))

    def handle_data(self, data):
        self.check()
        if any(t in ('script', 'style', 'sup') or struck for t, struck in self.stack):
            return
        self.text.append(data)
        if self.heading is not None:
            self.heading.append(data)
        if self.paragraph is not None:
            self.paragraph.append(data)
        if self.cell is not None:
            self.cell['text'] += data
            if len(self.cell['text']) > 16384:
                raise ValueError('document_too_complex')

    def handle_endtag(self, tag):
        self.check()
        if tag in ('h3', 'h4', 'h5', 'h6') and self.heading is not None:
            label = _clean(''.join(self.heading))
            if tag == 'h3':
                self.section = label
            elif tag in ('h4', 'h5'):
                self.paragraph_label = label
            self.heading = None
        if tag == 'p' and self.paragraph is not None:
            self.paragraphs.append((self.section, self.paragraph_label, _clean(''.join(self.paragraph))))
            self.paragraph = None
        if tag in ('td', 'th'):
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == 'table' and self.table is not None:
            self.tables.append(self.table)
            self.table = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break


def _grid(table, document):
    if len(table) > 4096:
        raise ValueError('document_too_complex')
    occupied = {}
    for y, cells in enumerate(table):
        document.check()
        x = 0
        for cell in cells:
            document.check()
            while (y, x) in occupied:
                x += 1
            height, width = cell['rowspan'], cell['colspan']
            if not (1 <= height <= 64 and 1 <= width <= 32) or x + width > 32:
                raise ValueError('invalid_span')
            text = _clean(cell['text'])
            for dy in range(height):
                document.check()
                for dx in range(width):
                    key = (y + dy, x + dx)
                    if key in occupied or key[0] >= len(table):
                        raise ValueError('overlapping_or_dangling_span')
                    occupied[key] = text
            x += width
    width = max((x + 1 for _, x in occupied), default=0)
    return [[occupied.get((y, x), '') for x in range(width)] for y in range(len(table))]


DEEPSEEK_LEGACY = re.compile(
    r'The legacy names ([a-z0-9.\-]+(?:(?:, | and )[a-z0-9.\-]+)*) are still accepted\b'
    r'[^.]*(?:\.[0-9][^.]*)* billed at the Flash price\.')


def _deepseek(document, checked_at):
    tables = [_grid(t, document) for t in document.tables]
    candidates = [t for t in tables if t and t[0][:3] == ['MODEL'] * 3]
    if len(candidates) != 1:
        raise ValueError('missing_or_ambiguous_model_table')
    data = candidates[0]
    if len(data[0]) != 5 or data[0][3:] != ['deepseek-flash', 'deepseek-v4-pro']:
        raise ValueError('changed_model_columns')
    versions = [r[3:] for r in data if r[:3] == ['MODEL VERSION'] * 3]
    if len(versions) != 1:
        raise ValueError('missing_model_version')
    fields = {'1M INPUT TOKENS (CACHE HIT)': 'cache_read_cost_per_million',
              '1M INPUT TOKENS (CACHE MISS)': 'input_cost_per_million',
              '1M OUTPUT TOKENS': 'output_cost_per_million'}
    prices = {}
    for cells in data:
        if cells[0] != 'PRICING':
            continue
        if cells[1] not in fields or cells[2] not in ('PEAK', 'OFF-PEAK'):
            raise ValueError('unknown_price_condition')
        key = (cells[2], fields[cells[1]])
        if key in prices:
            raise ValueError('duplicate_price')
        prices[key] = [_price(c) for c in cells[3:]]
    if len(prices) != 6:
        raise ValueError('missing_peak_or_off_peak')
    # Retired API names that the page says are now served and billed as Flash.
    legacy = [name for match in DEEPSEEK_LEGACY.finditer(_clean(''.join(document.text)))
              for name in re.split(r', | and ', match[1])]
    result = []
    for i, model in enumerate(data[0][3:]):
        version = versions[0][i]
        expected = r'DeepSeek-V4\.1-Flash(?:-\d{4})?' if i == 0 else r'DeepSeek-V4-Pro(?:-\d{4})?'
        if not re.fullmatch(expected, version):
            raise ValueError('unknown_model_version')
        row = _row('deepseek', model, checked_at,
            'PEAK USD/1M token reference; peak/off-peak schedule and holidays vary; '
            'not actual hourly billed cost; tool/media charges excluded; MODEL VERSION ' + version)
        row.update({field: prices['PEAK', field][i] for field in fields.values()})
        row['off_peak_rates'] = {field: prices['OFF-PEAK', field][i] for field in fields.values()}
        row['model_version'] = version
        row['aliases'] = [version.lower()]
        if i == 0:
            row['legacy_aliases'] = legacy
        result.append(row)
    return result, {'model_count': len(result), 'skipped_count': 0}


def _opencode(document, checked_at):
    tables = [_grid(t, document) for t in document.tables]
    endpoints = [t for t in tables if t and t[0] == ['Model', 'Model ID', 'Endpoint', 'AI SDK Package']]
    pricing = [t for t in tables if t and t[0] == ['Model', 'Input', 'Output', 'Cached Read', 'Cached Write']]
    if len(endpoints) != 1 or len(pricing) != 1:
        raise ValueError('missing_or_ambiguous_tables')
    intro = document.table_intros[tables.index(pricing[0])]
    if not re.search(r'\bper 1M tokens\b', intro):
        raise ValueError('unverified_units')
    ids = {}
    for cells in endpoints[0][1:]:
        document.check()
        label, identifier = cells[:2]
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./:\-]{0,255}', identifier) or label in ids:
            raise ValueError('invalid_or_duplicate_model_id')
        ids[label] = identifier
    result, seen = [], set()
    for cells in pricing[0][1:]:
        document.check()
        label = cells[0]
        threshold = None
        condition = ''
        tier = re.fullmatch(r'(.+) \(([≤>]) ([1-9][0-9]{0,5})K tokens\)', label)
        discount = re.fullmatch(r'(.+) \(([1-9][0-9]?% off)\)', label)
        if tier:
            if tier[2] == '>':
                continue
            label = tier[1]
            threshold = int(tier[3]) * 1000
            condition = f'; base per-request prompt tier ≤ {threshold} tokens, never aggregate usage'
        elif discount:
            label = discount[1]
            condition = '; published active discount (' + discount[2] + '), not list price'
        if label not in ids:
            continue
        identifier = ids[label]
        if identifier in seen:
            raise ValueError('duplicate_price')
        seen.add(identifier)
        row = _row('opencode', identifier, checked_at,
            'OpenCode Console USD/1M token reference; not billed; published cache-write rate only; '
            'tools/media/processing fees excluded' + condition)
        row['tier_threshold_tokens'] = threshold
        for field, value in zip(RATE_FIELDS, cells[1:]):
            row[field] = None if value == '-' else '0' if value == 'Free' else _price(value)
        if any(row[f] is not None for f in RATE_FIELDS):
            result.append(row)
    if not result:
        raise ValueError('no_supported_prices')
    count = len(pricing[0]) - 1
    return result, {'model_count': count, 'skipped_count': count - len(result)}


def _hive(document, checked_at):
    """Deploy/Hive price rows: one model heading, then its exact token rates.

    Crossed-out promotional rates are dropped by the document reader, an
    unlabeled or unparsable dollar row aborts, and unmapped display labels are
    reported instead of being silently discarded.
    """
    if FOREIGN_CURRENCY.search(' '.join(document.text)):
        raise ValueError('unverified_currency')
    rows, unmapped = {}, set()
    for section, label, text in document.paragraphs:
        document.check()
        if section != HIVE_SECTION or '$' not in text:
            continue
        match = HIVE_RATE.fullmatch(text)
        if not match:
            raise ValueError('unknown_hive_price_condition')
        if not label:
            raise ValueError('unlabeled_hive_price')
        if label not in HIVE_MODEL_IDS:
            unmapped.add(label)
            continue
        identifier, field = HIVE_MODEL_IDS[label], HIVE_UNITS[match[2]]
        rate = _price('$' + match.group(1))
        if identifier not in rows:
            row = _row('thehive', identifier, checked_at,
                'Deploy (thehive.ai) published USD/1M token reference for this exact model; '
                'crossed-out promotional rates excluded; not billed; tool/media charges excluded')
            row['model_id_source'] = HIVE_MODEL_ID_SOURCE
            row['display_name'] = label
            rows[identifier] = row
        if rows[identifier][field] not in (None, rate):
            raise ValueError('conflicting_hive_duplicate')
        rows[identifier][field] = rate
    if not rows:
        raise ValueError('missing_llm_pricing_section')
    if any(row[f] is None for row in rows.values() for f in HIVE_UNITS.values()
           if f != 'cache_read_cost_per_million' or row['model'] not in HIVE_NO_CACHE_RATE):
        raise ValueError('missing_hive_prices')
    return (list(rows.values()),
            {'model_count': len(rows) + len(unmapped), 'skipped_count': len(unmapped),
             'unmapped': sorted(unmapped)[:16]})


def _usd(value):
    """Per-1M USD scalar from the provider's own JSON catalog."""
    if value is None:
        return None
    if type(value) not in (int, float, Decimal):
        raise ValueError('invalid_rate')
    number = value if isinstance(value, Decimal) else Decimal(str(value))
    if not number.is_finite() or number < 0 or number > Decimal('1e12'):
        raise ValueError('invalid_rate')
    return str(number)


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate_key')
        obj[key] = value
    return obj


def _river(payload, checked_at):
    """River's public console pricing endpoint: exact model IDs and USD/1M rates.

    The endpoint is the same table River's pricing page renders at load time, so
    IDs match transport IDs verbatim (no alias rewriting).
    """
    try:
        document = json.loads(payload.decode('utf-8'), object_pairs_hook=_unique, parse_float=Decimal)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError('invalid_catalog')
    if not isinstance(document, dict) or set(document) - {'inference', 'training_and_sampling', 'full_weight'}:
        raise ValueError('changed_river_schema')
    inference = document.get('inference')
    if not isinstance(inference, list) or not 0 < len(inference) <= 4096:
        raise ValueError('invalid_catalog')
    rows, seen = [], set()
    for item in inference:
        if not isinstance(item, dict) or set(item) != {'model', 'cached_input', 'input', 'output'}:
            raise ValueError('changed_river_row')
        model = item['model']
        if (not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./:~+\-]{0,255}', model)
                or model in seen):
            raise ValueError('invalid_model_id')
        seen.add(model)
        row = _row('river', model, checked_at,
            'River public console pricing table USD/1M token reference for this exact model; '
            'inference sampling only; training, checkpoint storage and on-prem excluded; not billed')
        row['input_cost_per_million'] = _usd(item['input'])
        row['cache_read_cost_per_million'] = _usd(item['cached_input'])
        row['output_cost_per_million'] = _usd(item['output'])
        if row['input_cost_per_million'] is None or row['output_cost_per_million'] is None:
            raise ValueError('missing_text_rates')
        rows.append(row)
    return rows, {'model_count': len(inference), 'skipped_count': 0}


GOOGLE_RATE_FIELDS = {'input': 'input_cost_per_million', 'output': 'output_cost_per_million',
                      'cache_read': 'cache_read_cost_per_million'}


def _google_text_rate(text):
    """Select the one text-token rate; neighbouring modality rows are never borrowed."""
    rates, position, count = [], 0, 0
    while position < len(text):
        match = GOOGLE_SEGMENT.match(text, position)
        if not match:
            raise ValueError('unknown_price_condition')
        count += 1
        if count > 4:
            raise ValueError('unknown_price_condition')
        modalities = match.group(2)
        names = modalities.split(' / ') if modalities else None
        if names is not None and not set(names) <= GOOGLE_MODALITIES:
            raise ValueError('unknown_price_condition')
        rates.append((names is None or 'text' in names, _price('$' + match.group(1))))
        position = match.end()
        if position < len(text):
            if text[position] != ' ':
                raise ValueError('unknown_price_condition')
            position += 1
    if not rates or sum(1 for text_segment, _ in rates if text_segment) != 1 or not rates[0][0]:
        raise ValueError('no_text_rate')
    return rates[0][1]


def _google_value(text, checked_at):
    """Standard-tier cell: plain, modality-scoped, context-tiered or date-scheduled."""
    text = _clean(GOOGLE_STORAGE.sub('', text))
    if text.endswith(GOOGLE_IMPLICIT_CACHE):
        text = text[:-len(GOOGLE_IMPLICIT_CACHE)]
    text = _clean(text)
    today = datetime.fromtimestamp(checked_at, timezone.utc).date()
    schedule = GOOGLE_SCHEDULE.fullmatch(text)
    if schedule:
        until = datetime.strptime(schedule.group(2), '%B %d, %Y').date()
        start = datetime.strptime(schedule.group(4), '%B %d, %Y').date()
        if (start - until).days != 1:
            raise ValueError('inconsistent_schedule')
        if today > until:
            return {'rate': _price('$' + schedule.group(3)), 'above': None, 'threshold': None,
                    'until': None, 'next': None, 'start': None}
        return {'rate': _price('$' + schedule.group(1)), 'above': None, 'threshold': None,
                'until': until.isoformat(), 'next': _price('$' + schedule.group(3)),
                'start': start.isoformat()}
    tier = GOOGLE_TIER.fullmatch(text)
    if tier:
        if tier.group(2) != tier.group(4):
            raise ValueError('inconsistent_tier')
        return {'rate': _price('$' + tier.group(1)), 'above': _price('$' + tier.group(3)),
                'threshold': int(tier.group(2)) * 1000, 'until': None, 'next': None, 'start': None}
    return {'rate': _google_text_rate(text), 'above': None, 'threshold': None,
            'until': None, 'next': None, 'start': None}


def _google_row(anchor, data, checked_at):
    if (not data or len(data[0]) != 3 or data[0][1] != 'Free Tier'
            or data[0][2] != GOOGLE_PAID_HEADER or data[0][0] not in ('', 'Feature')):
        raise ValueError('unverified_units')
    values = {}
    for cells in data[1:]:
        if len(cells) != 3:
            raise ValueError('changed_columns')
        label = cells[0]
        if label.startswith('Input price'):
            key = 'input'
        elif label.startswith('Output price'):
            key = 'output'
        elif label == 'Context caching price':
            key = 'cache_read'
        else:
            continue
        if key in values:
            raise ValueError('duplicate_price_row')
        values[key] = _google_value(cells[2], checked_at)
    if 'input' not in values or 'output' not in values:
        raise ValueError('missing_text_rates')
    thresholds = {value['threshold'] for value in values.values() if value['threshold']}
    if len(thresholds) > 1:
        raise ValueError('inconsistent_tier')
    untils = {value['until'] for value in values.values()}
    if len(untils - {None}) > 1 or (len(untils) > 1 and None in untils):
        raise ValueError('inconsistent_schedule')
    until = next(iter(untils - {None}), None)
    threshold = next(iter(thresholds), None)
    row = _row('google', GOOGLE_MODEL_SECTIONS[anchor], checked_at,
               'Google Gemini API Standard tier USD/1M token reference; output includes thinking tokens; '
               'implicit context cache read only; cache storage, media, tool charges and '
               'Batch/Flex/Priority/Contributor tiers excluded; not billed')
    for key, field in GOOGLE_RATE_FIELDS.items():
        if key in values:
            row[field] = values[key]['rate']
    row['tier_threshold_tokens'] = threshold
    if threshold:
        row['above_threshold_rates'] = {GOOGLE_RATE_FIELDS[key]: value['above']
                                        for key, value in values.items() if value['above']}
        row['source'] += f'; base per-request prompt tier <= {threshold} tokens, never aggregate usage'
    if until:
        row['current_until'] = until
        row['next_rates'] = {GOOGLE_RATE_FIELDS[key]: value['next']
                             for key, value in values.items() if value['next']}
        row['next_rate_from'] = next(value['start'] for value in values.values() if value['start'])
        row['source'] += '; published rate change recorded as current_until/next_rates, not extrapolated'
    return row


def _google_coverage(rows):
    """Add the IDs that share a published table, then count what is missing."""
    published = {row['model']: row for row in rows}
    extra = [dict(published[model], model=alias) for model, aliases in GOOGLE_SECTION_ALIASES.items()
             if model in published for alias in aliases]
    for model, successor in GOOGLE_ROUTED_MODELS.items():
        if model not in published and successor in published:
            row = dict(published[successor], model=model)
            row['source'] += f'; retired ID, served and billed by Google as {successor}'
            extra.append(row)
    covered = set(published) | {row['model'] for row in extra}
    missing = len(set(GOOGLE_MODEL_SECTIONS.values()) - covered)
    rows = rows + extra
    return rows, {'model_count': len(rows) + missing, 'skipped_count': missing}


def _google(document, checked_at):
    if len(document.tables) != len(document.anchors):
        raise ValueError('incomplete_document')
    rows, seen = [], set()
    for index, table in enumerate(document.tables):
        document.check()
        anchor, heading = document.anchors[index]
        if anchor not in GOOGLE_MODEL_SECTIONS or not (heading or '').startswith('standard'):
            continue
        if anchor in seen:
            raise ValueError('duplicate_model_section')
        seen.add(anchor)
        rows.append(_google_row(anchor, _grid(table, document), checked_at))
    if not rows:
        raise ValueError('no_supported_prices')
    return _google_coverage(rows)


MARKDOC_PRE = re.compile(r'<pre>(.*?)</pre>', re.S)
MARKDOC_SECTION = re.compile(r'^##\s+.*?\s*\{%\s*id="([^"]+)"\s*%\}$')
MARKDOC_TAB = re.compile(r'^\{%\s*tab title="([^"]+)"\s*%\}$')
MARKDOC_CELL = re.compile(r'^ {0,3}\* (.*)$')
MARKDOC_TAG = re.compile(r'\{%.*?%\}')


def _markdown_standard_tables(text, deadline):
    """AI Studio also serves Markdown with embedded, escaped HTML tables."""
    document = _Document(deadline)
    section = previous = None
    for line in text.splitlines():
        document.check()
        if document.table is not None:
            document.feed(line + '\n')
            continue
        if line.startswith('#'):
            match = re.fullmatch(r'## .+ \{#([a-z0-9.-]+)\}', line)
            section = match[1] if match else None
        elif (section in GOOGLE_MODEL_SECTIONS and previous == 'Standard'
              and line.lstrip().startswith('<table>')):
            document.section_h2, document.section_h3 = section, 'standard'
            document.feed(line + '\n')
        if line.strip():
            previous = line.strip()
    document.close()
    if document.table is not None or document.cell is not None:
        raise ValueError('incomplete_document')
    return document


def _markdoc_tables(text):
    """(section id, tab title, grid) for every Markdoc table, in document order.

    The provider also publishes the same pricing document as escaped Markdoc in
    one <pre> block, so the identical Standard-tier contracts are read from that
    rendering when the HTML tables are gone. Cells are the `* ` bullets and rows
    are separated by `---`; anything unstructured stays in the cell text and is
    rejected later by the per-cell rate contract.
    """
    section = tab = None
    grid = row = None
    tables = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith('{%'):
            if line == '{% table %}':
                grid, row = [], []
            elif line == '{% /table %}':
                if grid is not None and row:
                    grid.append(row)
                if grid is not None:
                    tables.append((section, tab, [cells for cells in grid if cells]))
                grid = row = None
            else:
                match = MARKDOC_TAB.match(line)
                if match:
                    tab = match.group(1)
            continue
        if grid is None:
            match = MARKDOC_SECTION.match(line)
            if match:
                section, tab = match.group(1), None
            continue
        if not line:
            continue
        if line == '---':
            if row:
                grid.append(row)
            row = []
            continue
        match = MARKDOC_CELL.match(raw)
        if match and row is not None:
            row.append(MARKDOC_TAG.sub('', match.group(1)).strip())
        elif row:
            row[-1] += ' ' + MARKDOC_TAG.sub('', line)
    return tables


def _google_markdoc(text, checked_at):
    """Standard-tier Gemini rates from the escaped-Markdoc rendering."""
    rows, seen = [], set()
    for section, tab, grid in _markdoc_tables(text):
        if section not in GOOGLE_MODEL_SECTIONS or tab != 'Standard':
            continue
        if section in seen:
            raise ValueError('duplicate_model_section')
        seen.add(section)
        rows.append(_google_row(section, grid, checked_at))
    if not rows:
        raise ValueError('no_supported_prices')
    return _google_coverage(rows)


class _UpstageDocument(_Document):
    """Only the model-detail content, not the navigation or script data."""

    def __init__(self, deadline):
        super().__init__(deadline)
        self.main_count = 0

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == 'main':
            self.main_count += 1

    def handle_data(self, data):
        if any(tag == 'main' for tag, _ in self.stack):
            super().handle_data(data)


UPSTAGE_CARD = re.compile(r'\bPrice \$\s*([0-9]+(?:\.[0-9]+)?)\s*/1M tokens '
                          r'(Input Token|Output Token|Cached Token)\b')
UPSTAGE_FIELDS = {'Input Token': 'input_cost_per_million',
                  'Output Token': 'output_cost_per_million',
                  'Cached Token': 'cache_read_cost_per_million'}


def _upstage(document, checked_at, source):
    text = _clean(' '.join(document.text))
    title = 'Solar Mini 4.5' if source == 'upstage45' else 'Solar Mini 4'
    _, found, detail = text.partition(title + ' ')
    before_versions, versions, version_detail = detail.partition(' Versions ')
    if (document.main_count != 1 or any(tag == 'main' for tag, _ in document.stack)
            or not found or not versions):
        raise ValueError('unknown_model_section')
    if source == 'upstage45' and re.match(r'solar-mini-4-5-\d{6} Alias: solar-mini-4-5(?: |$)', version_detail):
        models = ['solar-mini-4-5', version_detail.split()[0]]
        if 'Requests to solar-mini-4-5-preview and the solar-mini-4 alias are automatically routed to this version' in version_detail:
            models.extend(('solar-mini-4-5-preview', 'solar-mini-4', 'solar-mini4'))
    elif source == 'upstage' and re.match(r'solar-mini4-\d{6} Alias: solar-mini4(?: |$)', version_detail):
        models = ['solar-mini4']
    elif source == 'upstage' and version_detail.startswith('solar-mini-4-260922 Released on 2026-09-22 '):
        # The undated aliases now route to 4.5. Only this pinned ID uses 4's cards.
        models = ['solar-mini-4-260922']
    else:
        raise ValueError('unknown_model_section')
    cards = UPSTAGE_CARD.findall(before_versions)
    if (len(cards) != len(UPSTAGE_FIELDS) or {label for _, label in cards} != UPSTAGE_FIELDS.keys()
            or len(re.findall(r'\bPrice\b', before_versions)) != len(cards)
            or FOREIGN_CURRENCY.search(before_versions)):
        raise ValueError('unknown_price_card')
    rates = {UPSTAGE_FIELDS[label]: _price('$' + rate) for rate, label in cards}
    rows = []
    for model in models:
        row = _row(source, model, checked_at, f'{title} advertised price cards, USD/1M tokens')
        row.update(provider='upstage', **rates)
        rows.append(row)
    return rows, {'model_count': len(rows), 'skipped_count': 0}


def parse(name, payload, checked_at, deadline=None):
    """Return (rows, coverage), matching pricing_catalog._parse's row schema."""
    if name not in SOURCES:
        raise ValueError('unknown_source')
    if type(payload) not in (str, bytes):
        raise ValueError('invalid_payload')
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError('response_too_large')
    if type(payload) is str:
        payload = payload.encode('utf-8')
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError('response_too_large')
    if name in JSON_SOURCES:
        return _river(payload, checked_at)
    text = payload.decode('utf-8')
    if name == 'google' and '{% table %}' in text and '<table' not in text.lower():
        body = MARKDOC_PRE.search(text)
        if body is None:
            raise ValueError('missing_markdoc_tables')
        return _google_markdoc(unescape(body.group(1)), checked_at)
    expires = time.monotonic() + 5
    if name == 'google' and '&lt;table&gt;' in text:
        # AI Studio's drawn tables carry no model anchors; its Markdown copy does.
        body = MARKDOC_PRE.search(text)
        if body is None:
            raise ValueError('missing_markdown_tables')
        document = _markdown_standard_tables(unescape(body.group(1)), min(deadline, expires) if deadline is not None else expires)
        return _google(document, checked_at)
    parser = _UpstageDocument if name in ('upstage', 'upstage45') else _Document
    document = parser(min(deadline, expires) if deadline is not None else expires)
    document.check()
    for start in range(0, len(text), 16384):
        document.check()
        document.feed(text[start:start + 16384])
    document.close()
    document.check()
    if document.table is not None or document.cell is not None or document.paragraph is not None or document.heading is not None:
        raise ValueError('incomplete_document')
    if name in ('upstage', 'upstage45'):
        return _upstage(document, checked_at, name)
    result = {'deepseek': _deepseek, 'opencode': _opencode, 'thehive': _hive,
              'google': _google}[name](document, checked_at)
    document.check()
    return result
