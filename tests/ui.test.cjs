const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { createRequire } = require('node:module');
const base = path.resolve(__dirname, '..');
const core = process.env.HERMES_CORE_DIR || base;
const req = createRequire(path.join(core, 'package.json'));
const React = req('react');
const { JSDOM } = req('jsdom');
const dom = new JSDOM('<!doctype html><html><body></body></html>');
global.window = dom.window;
global.document = dom.window.document;
global.IS_REACT_ACT_ENVIRONMENT = true;
// React DOM checks for input event support once, during import.
const { createRoot } = req('react-dom/client');
const { QueryClient, QueryClientProvider, useQuery } = req('@tanstack/react-query');
const { act } = React;
const pricing = () => ({ updated_at: 1700000000, price_count: 1006, stale: false, notice: 'Prices update daily.', sources: { river: { status: 'ok', count: 7, checked_at: 1700000000, stale: false }, openai: { status: 'error', count: 37, checked_at: 1699900000, stale: true, error: 'timeout' } } });
const summary = (overrides = {}) => ({ status: 'ok', fetched_at: 1700000000, period_days: 30, period_basis: 'session_started_at', models: [{ model: '<img src=x onerror=alert(1)>', provider: 'fixture', billing_mode: 'subscription', api_calls: 3, main_calls: 2, aux_calls: 1, sessions: 1, input_tokens: 100, output_tokens: 20, cache_read_tokens: 40, cache_write_tokens: 10, prompt_tokens: 150, reasoning_tokens: 5, cache_hit_pct: null, cache_status: 'unreported', actual_cost_usd: 0, estimated_cost_usd: null, api_value_usd: null, pricing_source: null, pricing_version: null, pricing_basis: null, pricing_provider: null, pricing_model: null, model_variants: ['<img src=x onerror=alert(1)>'], avg_tps: 2, avg_latency_s: 10, timing_samples: 1 }], totals: { api_calls: 3, input_tokens: 100, output_tokens: 20, prompt_tokens: 150, cache_read_tokens: 40, api_value_usd: null, priced_models: 0, models: 1 }, pricing: pricing(), warnings: ['Test warning'], ...overrides });
const accounts = () => ({ status: 'ok', fetched_at: 1700000000, accounts: [{ provider: 'unsupported-provider', status: 'unsupported', source: null, fetched_at: null, plan: null, windows: [], details: [], reason: 'Provider unsupported' }, { provider: 'working-provider', status: 'ok', source: 'provider', fetched_at: 1700000000, plan: 'Pro', windows: [{ label: '5h', used_percent: 25, remaining_percent: 75, reset_at: null, scope: 'account', detail: 'Shared quota' }], details: ['Credits balance: USD 12'], reason: null }], warnings: [] });
function atom(value) { const subs = new Set(); return { get: () => value, subscribe: cb => (subs.add(cb), () => subs.delete(cb)), set(v) { value = v; subs.forEach(cb => cb()); } }; }
// Every page also asks for the last saved answer. Tests that are not about it see an
// empty one, answered here, so their request lists hold only live requests.
const nothingSaved = async () => ({ status: 'ok', saved: true, empty: true });
const withSaved = fetcher => (url, options) => url.includes('saved=true') ? (fetcher.saved || nothingSaved)(url, options) : fetcher(url, options);
function loadDesktop(fetcher, clock = {}) {
  const contributions = [], options = [];
  const host = { state: { profile: atom('fixture-profile'), gateway: atom('open') } };
  const sdk = { host, gatewayActivationEpoch: () => host.epoch || 0, useValue: a => React.useSyncExternalStore(a.subscribe, a.get, a.get), useQuery: o => { options.push(o); return useQuery(o); }, ROUTES_AREA: 'routes', SIDEBAR_NAV_AREA: 'nav' };
  const context = vm.createContext({ React, ...sdk, console, URL, AbortController, setTimeout, clearTimeout, setInterval, clearInterval, ...clock });
  const source = fs.readFileSync(path.join(base, 'desktop/plugin.js'), 'utf8').replace(/^import .*?;?\s*$/gm, '').replace('export default', 'globalThis.plugin =');
  vm.runInContext(source, context);
  context.plugin.register({ rest: withSaved(fetcher), registerMany: c => contributions.push(...c) });
  const route = contributions.find(c => c.area === 'routes');
  return { Page: () => route.render(), contributions, options, plugin: context.plugin, host };
}
async function mount(Page, query = false) {
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  await act(async () => { root.render(query ? React.createElement(QueryClientProvider, { client }, React.createElement(Page)) : React.createElement(Page)); });
  await flush();
  return { container, root, client, async close() { await act(async () => root.unmount()); client.clear(); container.remove(); } };
}
async function flush() { await act(async () => { await new Promise(r => setTimeout(r, 20)); }); }
function text(ui) { return ui.container.textContent; }
function button(ui, label) { return [...ui.container.querySelectorAll('button')].find(b => b.textContent.includes(label)); }
async function click(ui, label) { await act(async () => button(ui, label).click()); await flush(); }
function deferred() { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; }
function loadDashboard(fetcher, timeout = setTimeout, clock = {}) {
  const registrations = [], slots = [], timers = new Map(); let id = 0;
  const context = vm.createContext({ window: { __HERMES_PLUGIN_SDK__: { React, fetchJSON: withSaved(fetcher) }, __HERMES_PLUGINS__: { register: (...args) => registrations.push(args), registerSlot: (...args) => slots.push(args) } }, console, URL, AbortController, setInterval: (fn, ms) => { timers.set(++id, { fn, ms }); return id; }, clearInterval: id => timers.delete(id), setTimeout: timeout, clearTimeout, ...clock });
  vm.runInContext(fs.readFileSync(path.join(base, 'dashboard/dist/index.js'), 'utf8'), context);
  return { Page: registrations[0]?.[1], registrations, slots, timers };
}

test('dashboard adds its own page and analytics section, polls safely, and renders account/money semantics', async () => {
  const calls = [];
  const d = loadDashboard(async (url, options) => { calls.push({ url, options }); return url.includes('/summary') ? summary() : accounts(); });
  assert.equal(d.registrations[0][0], 'usage-plus');
  assert.deepEqual(d.slots.map(s => s.slice(0, 2)), [['usage-plus', 'analytics:top']]);
  assert.equal(d.slots[0][2], d.Page);
  const ui = await mount(d.Page);
  try {
    assert.equal(calls.length, 2);
    assert.ok(calls.every(c => c.url.startsWith('/api/plugins/usage-plus/')));
    assert.match(text(ui), /Billed.*\$0\.00/s); assert.match(text(ui), /API.*Unknown/s);
    assert.doesNotMatch(text(ui), /Provider unsupported/); assert.match(text(ui), /working-provider/);
    const unsupported = [...ui.container.querySelectorAll('article')].find(a => a.textContent.includes('unsupported-provider'));
    assert.equal(unsupported, undefined);
    assert.match(text(ui), /Write /); assert.match(text(ui), /1 sample/);
    assert.match(text(ui), /Missing rates for fixture\//);
    assert.match(text(ui), /Rate unknown/);
    assert.match(text(ui), /1,006 rates/);
    assert.equal(ui.container.querySelector('img'), null);
    assert.deepEqual([...d.timers.values()].map(t => t.ms).sort((a,b) => a-b), [60000, 300000]);
    await click(ui, '7D'); assert.ok(calls.some(c => c.url.endsWith('days=7')));
    await click(ui, '90D'); assert.ok(calls.some(c => c.url.endsWith('days=90')));
    const before = calls.length; await click(ui, 'Refresh'); assert.equal(calls.length, before + 2);
  } finally { await ui.close(); }
  assert.equal(d.timers.size, 0);
});

test('pricing section states full coverage, merged variants and the tariff basis', async () => {
  const base = summary();
  const row = { ...base.models[0], model: 'gemini-3.8-flash', api_value_usd: 1.5, pricing_basis: 'route',
    pricing_provider: 'river', pricing_model: 'gemini-3.8-flash',
    model_variants: ['gemini-3.8-flash', 'gemini-3.8-flash-high', 'gemini-3.8-flash-low'] };
  const d = loadDashboard(async url => url.includes('/summary')
    ? summary({ models: [row], totals: { ...base.totals, api_value_usd: 1.5, priced_models: 1 } })
    : accounts());
  const ui = await mount(d.Page);
  try {
    assert.match(text(ui), /All displayed models have published rates\./);
    assert.doesNotMatch(text(ui), /Models missing rates/);
    assert.match(text(ui), /Provider catalog · river\/gemini-3\.8-flash/);
    assert.match(text(ui), /Variants · gemini-3\.8-flash · gemini-3\.8-flash-high · gemini-3\.8-flash-low/);
    assert.match(text(ui), /openai · Refresh failed, using saved rates/);
  } finally { await ui.close(); }
});

test('dashboard retains global errors but hides failed account cards', async () => {
  let fail = false; const pending = deferred();
  const d = loadDashboard(async url => {
    if (url.includes('/summary')) { if (fail) throw new Error('Test connection error'); return pending.promise; }
    const a = accounts(); a.accounts[0].status = 'error'; a.accounts[0].reason = 'Individual request failed'; return a;
  });
  const ui = await mount(d.Page);
  try {
    assert.match(text(ui), /Loading/); assert.doesNotMatch(text(ui), /Individual request failed/); assert.match(text(ui), /working-provider/);
    await act(async () => { pending.resolve({ ...summary(), status: 'stale' }); }); await flush();
    assert.match(text(ui), /Out of date/);
    fail = true; await click(ui, 'Refresh');
    assert.match(text(ui), /Test connection error/); assert.match(text(ui), /Showing the last available data/); assert.match(text(ui), /Calls 3/);
  } finally { await ui.close(); }
});

test('dashboard ignores late filter results, aborts on cleanup and prevents polling overlap', async () => {
  const pending = [], calls = [];
  const d = loadDashboard((url, options) => {
    calls.push({ url, options });
    if (!url.includes('/summary')) return Promise.resolve(accounts());
    const p = deferred(); pending.push({ ...p, url, options }); return p.promise;
  });
  const ui = await mount(d.Page);
  try {
    const tick = [...d.timers.values()].find(t => t.ms === 60000);
    await act(async () => { tick.fn(); tick.fn(); }); assert.equal(pending.length, 1);
    await click(ui, '7D'); assert.equal(pending.length, 2); assert.equal(pending[0].options.signal.aborted, true);
    await act(async () => pending[1].resolve({ ...summary(), models: [{ ...summary().models[0], model: 'NEW-7-DAY' }] })); await flush();
    await act(async () => pending[0].resolve({ ...summary(), models: [{ ...summary().models[0], model: 'OLD-30-DAY' }] })); await flush();
    assert.match(text(ui), /NEW-7-DAY/); assert.doesNotMatch(text(ui), /OLD-30-DAY/);
  } finally { await ui.close(); }
  assert.equal(d.timers.size, 0); assert.ok(calls.every(c => c.options.signal.aborted));
});

test('desktop filters, refresh and profile/connection changes discard late responses', async () => {
  const pending = [], calls = [];
  const d = loadDesktop(p => {
    calls.push(p); if (p.startsWith('/accounts')) return Promise.resolve(accounts());
    const request = deferred(); pending.push(request); return request.promise;
  });
  const ui = await mount(d.Page, true);
  try {
    assert.match(text(ui), /Loading/);
    await click(ui, '7D'); assert.equal(pending.length, 2);
    await act(async () => pending[1].resolve({ ...summary(), models: [{ ...summary().models[0], model: 'SEVEN' }] })); await flush();
    assert.match(text(ui), /SEVEN/);
    await act(async () => { d.host.state.profile.set('second-profile'); }); await flush();
    assert.doesNotMatch(text(ui), /SEVEN/); assert.equal(pending.length, 3);
    await act(async () => pending[2].resolve({ ...summary(), models: [{ ...summary().models[0], model: 'SECOND-PROFILE' }] })); await flush();
    await act(async () => pending[0].resolve({ ...summary(), models: [{ ...summary().models[0], model: 'OLD-PROFILE' }] })); await flush();
    assert.match(text(ui), /SECOND-PROFILE/); assert.doesNotMatch(text(ui), /OLD-PROFILE/);
    await act(async () => { d.host.epoch = 1; d.host.state.gateway.set('connecting'); }); await flush();
    assert.doesNotMatch(text(ui), /SECOND-PROFILE/); assert.equal(pending.length, 4);
    await act(async () => pending[3].resolve({ ...summary(), models: [{ ...summary().models[0], model: 'NEW-CONNECTION' }] })); await flush();
    assert.match(text(ui), /NEW-CONNECTION/);
    await click(ui, 'Refresh'); assert.equal(pending.length, 5);
    const count = calls.length; await click(ui, 'Refresh'); assert.equal(calls.length, count);
    await act(async () => pending[4].reject(new Error('Desktop request failed'))); await flush();
    assert.match(text(ui), /Desktop request failed/); assert.match(text(ui), /NEW-CONNECTION/);
    await click(ui, '90D'); assert.ok(calls.includes('/summary?days=90')); assert.doesNotMatch(text(ui), /NEW-CONNECTION/);
  } finally { await ui.close(); }
});

test('both surfaces preserve known zero versus unknown money and label partial API coverage', async () => {
  for (const surface of ['desktop', 'dashboard']) {
    const s = summary(); s.totals.api_value_usd = 0; s.totals.models = 2; s.totals.priced_models = 1;
    s.models[0] = { ...s.models[0], actual_cost_usd: null, estimated_cost_usd: 0, api_value_usd: 0, cache_hit_pct: 0, cache_status: 'reported', pricing_source: 'fixture-snapshot', pricing_version: 'test-v1', avg_tps: null };
    const a = accounts(); a.accounts[1].windows[0].remaining_percent = null;
    const d = surface === 'desktop' ? loadDesktop(async p => p.includes('/summary') ? s : a) : loadDashboard(async p => p.includes('/summary') ? s : a);
    const ui = await mount(d.Page, surface === 'desktop');
    try {
      const cells = [...ui.container.querySelectorAll('td')].map(c => c.textContent);
      const moneyCell = cells.find(c => c.includes('Billed'));
      assert.match(moneyCell, /^Billed UnknownAPI \$0\.00Estimate \$0\.00Rate unknown$/);
      assert.match(moneyCell, /Rate unknown/, 'every row states which catalog priced it');
      assert.match(text(ui), /API value · partial/); assert.match(text(ui), /Priced 1 \/ 2/);
      assert.match(text(ui), /Hit rate 0%/); assert.match(text(ui), /Remaining Unknown/);
      assert.doesNotMatch(text(ui), /fixture-snapshot|test-v1/);
      const speedCell = cells.find(c => c.includes('No data'));
      assert.equal(speedCell, 'No data', 'unmeasured speed is not presented as a number');
    } finally { await ui.close(); }
  }
});

test('both surfaces label a speed borrowed from another route of the same model', async () => {
  for (const surface of ['desktop', 'dashboard']) {
    const s = summary(); s.models[0] = { ...s.models[0], timing_scope: 'model_reference' };
    const d = surface === 'desktop' ? loadDesktop(async p => p.includes('/summary') ? s : accounts()) : loadDashboard(async p => p.includes('/summary') ? s : accounts());
    const ui = await mount(d.Page, surface === 'desktop');
    try {
      assert.match(text(ui), /2 tok\/s/);
      assert.match(text(ui), /Reference · other route/);
    } finally { await ui.close(); }
  }
  for (const surface of ['desktop', 'dashboard']) {
    const d = surface === 'desktop' ? loadDesktop(async p => p.includes('/summary') ? summary() : accounts()) : loadDashboard(async p => p.includes('/summary') ? summary() : accounts());
    const ui = await mount(d.Page, surface === 'desktop');
    try { assert.doesNotMatch(text(ui), /Reference ·/, 'a direct measurement carries no reference label'); }
    finally { await ui.close(); }
  }
});

test('both surfaces show daily official price freshness and source failures', async () => {
  for (const surface of ['desktop', 'dashboard']) {
    const s = summary();
    s.pricing = { price_count: 10, stale: true, notice: 'Prices update daily. Totals exclude models with unknown prices.',
      sources: { official: { status: 'error', checked_at: 1700000000, count: 10, stale: true } } };
    const fetcher = async p => p.includes('/summary') ? s : accounts();
    const d = surface === 'desktop' ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, surface === 'desktop');
    try {
      assert.match(text(ui), /Pricing/);
      assert.match(text(ui), /using saved rates/);
      assert.match(text(ui), /official/);
      assert.match(text(ui), /Out of date/);
      assert.match(text(ui), /Prices update daily/);
      const body = text(ui);
      assert.ok(body.indexOf('Model usage') < body.indexOf('Pricing'),
        'price refresh notice must follow the model table');
      assert.ok(body.indexOf('Pricing') > body.indexOf('Priced'),
        'price refresh notice must not precede the summary metrics');
      const sections = [...ui.container.querySelectorAll('.usage-plus-section')];
      assert.equal(sections[sections.length - 2].getAttribute('aria-label'), 'Pricing');
      assert.equal(sections[sections.length - 1].getAttribute('aria-label'), 'Usage notes',
        'caveats and reading notes live in the last section');
      assert.doesNotMatch(body, /Prices update daily[\s\S]*Prices update daily/);
    } finally { await ui.close(); }
  }
});

test('both surfaces omit unavailable accounts and the empty account section', async () => {
  for (const surface of ['desktop', 'dashboard']) {
    const a = accounts();
    a.accounts = ['unsupported', 'unavailable', 'error', 'unknown'].map(status => ({ ...a.accounts[0], provider: 'hidden-' + status, status }));
    const fetcher = async p => p.includes('/summary') ? summary() : a;
    const d = surface === 'desktop' ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, surface === 'desktop');
    try {
      assert.equal(Boolean(ui.container.querySelector('[aria-label="Quotas"]')), false);
      assert.doesNotMatch(text(ui), /hidden-|No account data/);
      assert.match(text(ui), /Model usage/);
    } finally { await ui.close(); }
  }
});

test('both surfaces remove the entire price-source column but preserve amounts', async () => {
  for (const surface of ['desktop', 'dashboard']) {
    const s = summary();
    s.models[0] = { ...s.models[0], api_value_usd: 12.34,
      pricing_source_url: 'https://prices.example.test/models',
      pricing_source: 'https://prices.example.test/models | long pricing conditions',
      pricing_version: 'snapshot-version', pricing_basis: 'native_reference' };
    const fetcher = async p => p.includes('/summary') ? s : accounts();
    const d = surface === 'desktop' ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, surface === 'desktop');
    try {
      assert.equal(ui.container.querySelectorAll('thead th').length, 6);
      assert.equal(ui.container.querySelectorAll('tbody a').length, 0);
      assert.doesNotMatch(text(ui), /Price source|Provider price|Price version|https:|snapshot-version|long pricing conditions/);
      assert.match(text(ui), /API \$12\.34/);
    } finally { await ui.close(); }
  }
});

test('both surfaces provide scoped responsive hierarchy without hiding financial or health caveats', async () => {
  for (const surface of ['desktop', 'dashboard']) {
    const s = summary();
    s.status = 'stale';
    s.pricing = { price_count: 10, stale: true, sources: { official: { status: 'error', checked_at: 1700000000, count: 10, stale: true } } };
    const fetcher = async p => p.includes('/summary') ? s : accounts();
    const d = surface === 'desktop' ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, surface === 'desktop');
    try {
      const page = ui.container.querySelector('.usage-plus');
      assert.ok(page, 'view has a scoped theme root');
      const styles = page.querySelectorAll('style');
      assert.equal(styles.length, 1, 'one constant stylesheet, not per-row styles');
      const css = styles[0].textContent;
      for (const token of ['--ui-text-primary', '--ui-text-secondary', '--ui-stroke-secondary', '--ui-accent', '--color-foreground', '--vscode-foreground']) assert.ok(css.includes(token));
      // Hermes Teal on a light OS defines card-foreground, but no color-foreground.
      assert.match(css, /--up-text:.*var\(--color-card-foreground, currentColor\)/);
      assert.doesNotMatch(css, /CanvasText/);
      assert.match(css, /font-family:\s*inherit/);
      assert.match(css, /font-variant-numeric:\s*tabular-nums/);
      assert.match(css, /:focus-visible/);
      assert.match(css, /overflow-x:\s*auto/);
      assert.match(css, /repeat\(auto-fit,\s*minmax/);
      assert.doesNotMatch(css, /animation|transition|gradient|backdrop-filter|@import|url\(/);
      assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b/i, 'fallback colors follow the host or browser system theme');
      assert.ok(page.querySelector('header.usage-plus-header h1'));
      assert.deepEqual([...page.querySelectorAll('.usage-plus-metric > strong')].map(el => el.textContent), ['3', '100', '20', 'Unknown']);
      assert.equal(page.lang, 'en');
      assert.doesNotMatch(page.innerHTML, /[가-힣]/);
      assert.equal(page.querySelector('[aria-pressed="true"]').textContent, '30D');
      const scroll = page.querySelector('.usage-plus-table-scroll');
      assert.equal(scroll.tabIndex, 0);
      assert.equal(scroll.getAttribute('role'), 'region');
      assert.ok(scroll.getAttribute('aria-label'));
      assert.ok(scroll.querySelector('caption'));
      assert.equal(scroll.querySelectorAll('th[scope="col"]').length, 6);
      assert.equal(scroll.querySelectorAll('th[scope="row"]').length, 1);
      assert.equal(page.querySelectorAll('[style]').length, 0, 'presentation uses shared CSS');
      const visibleText = [...page.querySelectorAll('summary, p, caption, [role="status"], [role="alert"]')]
        .filter(el => !el.closest('details:not([open])')).map(el => el.textContent).join('\n');
      for (const warning of ['Session totals', 'Actual charges', 'unpriced models', 'Older cache', 'balances', 'Refresh failed', 'Out of date', 'Test warning'])
        assert.ok(visibleText.includes(warning), warning);
      assert.equal(ui.container.querySelector('.usage-plus-notes details').open, false);
      assert.match(css, /container: up-view \/ inline-size/);
    } finally { await ui.close(); }
  }
});

test('both surfaces cache numeric formatters while preserving locale and unknown semantics', () => {
  for (const file of ['desktop/plugin.js', 'dashboard/dist/index.js']) {
    const source = fs.readFileSync(path.join(base, file), 'utf8');
    let constructions = 0;
    const context = vm.createContext({ React, Intl: { NumberFormat: class extends Intl.NumberFormat {
      constructor(...args) { super(...args); constructions++; }
    } } });
    vm.runInContext(source.slice(source.indexOf('// Kept dependency-free'), source.indexOf('class UsageBoundary')) + '\nglobalThis.format = { number, money, date };', context);
    assert.equal(constructions, 2, 'number and money formatters are created once at module scope');
    for (let repeat = 0; repeat < 3; repeat++) {
      for (const value of [null, undefined, NaN, Infinity, -Infinity, '12', 0, -0, 1234567.891, -0.000123, 12.3456789]) {
        const known = typeof value === 'number' && Number.isFinite(value);
        assert.equal(context.format.number(value), known ? value.toLocaleString('en-US', { maximumFractionDigits: 2 }) : 'Unknown');
        assert.equal(context.format.money(value), known ? `$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 6 })}` : 'Unknown');
      }
    }
    assert.equal(constructions, 2, 'formatting cells never constructs more formatters');
    for (const value of [null, undefined, '', 'invalid', NaN, 0, 1700000000, '2026-01-01T00:00:00Z', '1700000000']) {
      const d = new Date(typeof value === 'number' ? value * 1000 : value);
      assert.equal(context.format.date(value), value == null || Number.isNaN(d.getTime()) ? 'Unknown' : d.toLocaleString('en-US'));
    }
  }
});

test('shared view stays identical and desktop imports only approved modules', () => {
  const desktop = fs.readFileSync(path.join(base, 'desktop/plugin.js'), 'utf8');
  const dashboard = fs.readFileSync(path.join(base, 'dashboard/dist/index.js'), 'utf8');
  const start = '// Kept dependency-free';
  assert.equal(desktop.slice(desktop.indexOf(start), desktop.indexOf('function DesktopUsage')).trim(), dashboard.slice(dashboard.indexOf(start), dashboard.indexOf('// Each resource owns')).trim());
  const modules = [...desktop.matchAll(/^import .* from '([^']+)'/gm)].map(m => m[1]);
  assert.ok(modules.every(m => ['@hermes/plugin-sdk', 'react', 'react/jsx-runtime'].includes(m)));
  assert.doesNotMatch(desktop + dashboard, /dangerouslySetInnerHTML|\.innerHTML|https?:\/\/|localStorage|sessionStorage/);
});

test('both surfaces isolate render failures in a React error boundary', async () => {
  const broken = { ...summary(), models: [null] };
  for (const surface of ['desktop', 'dashboard']) {
    const fetcher = async p => p.includes('/summary') ? broken : accounts();
    const d = surface === 'desktop' ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const errors = []; const previous = console.error; console.error = (...args) => errors.push(args);
    let ui;
    try { ui = await mount(d.Page, surface === 'desktop'); assert.match(text(ui), /Usage\+ could not display this page/); assert.ok(button(ui, 'Try again')); assert.ok(errors.length); }
    finally { console.error = previous; if (ui) await ui.close(); }
  }
});

test('both surfaces list every billing mode of one provider+model on a single row', async () => {
  for (const surface of ['desktop', 'dashboard']) {
    const data = summary();
    data.models = [
      { ...data.models[0], model: 'gemini-3.8-flash', provider: 'antigravity-oauth',
        billing_mode: 'chat_completions, subscription_included',
        billing_modes: ['chat_completions', 'subscription_included'],
        model_variants: ['gemini-3.8-flash', 'gemini-3.8-flash-high'], merged_models: ['gemini-3.8-flash-high'] },
      { ...data.models[0], model: 'single-mode-model', provider: 'p', billing_mode: 'subscription',
        billing_modes: undefined, model_variants: ['single-mode-model'], merged_models: [] }
    ];
    data.totals = { ...data.totals, models: 2 };
    const fetcher = async p => p.includes('/summary') ? data : accounts();
    const d = surface === 'desktop' ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, surface === 'desktop');
    try {
      const rows = [...ui.container.querySelectorAll('tbody tr')];
      assert.equal(rows.length, 2);
      const merged = rows[0].querySelector('th[scope="row"]').textContent;
      assert.match(merged, /antigravity-oauth · chat_completions · subscription_included/);
      assert.match(merged, /Variants · gemini-3\.8-flash · gemini-3\.8-flash-high/);
      const single = rows[1].querySelector('th[scope="row"]').textContent;
      assert.match(single, /^single-mode-model.*p · subscription/);
      assert.doesNotMatch(single, /Variants/);
    } finally { await ui.close(); }
  }
});

test('desktop registers a standalone page and renders the real schema without unsafe money assumptions', async () => {
  const calls = [];
  const d = loadDesktop(async p => { calls.push(p); return p.startsWith('/summary') ? summary() : accounts(); });
  assert.equal(d.plugin.id, 'usage-plus'); assert.equal(d.plugin.defaultEnabled, true);
  assert.equal(d.contributions.find(c => c.area === 'routes').data.path, '/usage-plus');
  assert.equal(d.contributions.find(c => c.area === 'nav').data.label, 'Usage+');
  const ui = await mount(d.Page, true);
  try {
    assert.ok(calls.includes('/summary?days=30')); assert.ok(calls.includes('/accounts'));
    assert.match(text(ui), /Billed.*\$0\.00/s);
    assert.match(text(ui), /API.*Unknown/s);
    assert.match(text(ui), /Priced.*0\s*\/\s*1/s);
    assert.match(text(ui), /sessions started/); assert.match(text(ui), /span multiple days/);
    assert.match(text(ui), /wait for the first token/); assert.match(text(ui), /recorded after installation/);
    assert.match(text(ui), /Unreported/); assert.doesNotMatch(text(ui), /Provider unsupported/);
    assert.match(text(ui), /working-provider/); assert.match(text(ui), /75%/);
    assert.match(text(ui), /<img src=x/); assert.equal(ui.container.querySelector('img'), null);
    assert.match(text(ui), /Write /); assert.match(text(ui), /Reasoning/);
    assert.ok(d.options.some(o => o.refetchInterval >= 60000 && o.queryKey.includes('summary')));
    assert.ok(d.options.some(o => o.refetchInterval >= 300000 && o.queryKey.includes('accounts')));
    assert.ok(d.options.every(o => o.queryKey.includes('fixture-profile') && o.queryKey.includes('open')));
  } finally { await ui.close(); }
});

test('one model expands to independent provider prices and speeds without double-counting sessions', async () => {
  for (const surface of ['desktop', 'dashboard']) {
    const data = summary();
    const common = { ...data.models[0], model: 'gemini-2.5-pro', model_key: 'gemini-2.5-pro',
      model_sessions: 3, sessions: 2, cache_read_tokens: 0, cache_write_tokens: 0, avg_latency_s: 1, model_variants: [] };
    data.models = [
      { ...common, provider: 'google', avg_tps: 80, actual_cost_usd: 0, api_value_usd: 1.25,
        prompt_tokens: 100, input_tokens: 25, cache_read_tokens: 75 },
      { ...common, provider: 'openrouter', model: 'Gemini-2.5-Pro', avg_tps: 20,
        actual_cost_usd: 0.5, api_value_usd: 2.25, prompt_tokens: 200, input_tokens: 200 }
    ];
    data.totals = { ...data.totals, models: 2, priced_models: 2, unique_models: 1, fully_priced_models: 1 };
    const fetcher = async p => p.includes('/summary') ? data : accounts();
    const d = surface === 'desktop' ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, surface === 'desktop');
    try {
      const rows = () => [...ui.container.querySelectorAll('tbody tr')];
      assert.equal(rows().length, 1);
      const top = rows()[0];
      assert.match(top.textContent, /Calls 6.*Sessions 3.*In 225.*Out 40.*Hit rate 25%/);
      assert.match(top.textContent, /Billed \$0\.50API \$3\.50.*Unknown/);
      assert.doesNotMatch(top.textContent, /tok\/s/);
      assert.match(text(ui), /Priced 1 \/ 1 model/);
      assert.equal(top.querySelector('button').getAttribute('aria-expanded'), 'false');
      await click(ui, 'Show 2 providers');
      assert.equal(top.querySelector('button').getAttribute('aria-expanded'), 'true');
      assert.equal(rows().length, 3);
      assert.match(rows()[1].textContent, /google.*\$1\.25.*80 tok\/s/);
      assert.match(rows()[2].textContent, /openrouter.*\$2\.25.*20 tok\/s/);
      await click(ui, 'Hide 2 providers');
      assert.equal(rows().length, 1);
    } finally { await ui.close(); }
  }
});

test('partial values, ambiguous timing and missing distinct sessions stay explicit on both surfaces', async () => {
  for (const surface of ['desktop', 'dashboard']) {
    const data = summary();
    const row = { ...data.models[0], model: 'same', timing_scope: 'mixed_reference' };
    data.models = [row, { ...row, model: 'SAME', provider: 'other', api_value_usd: 0, actual_cost_usd: null }];
    const fetcher = async p => p.includes('/summary') ? data : accounts();
    const d = surface === 'desktop' ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, surface === 'desktop');
    try {
      const top = ui.container.querySelector('tbody tr');
      assert.match(top.textContent, /Sessions by provider/);
      assert.match(top.textContent, /Billed UnknownPartial API \$0\.00/);
      await click(ui, 'Show 2 providers');
      assert.match(text(ui), /Reference · mixed routes/);
    } finally { await ui.close(); }
  }
});

test('manual refresh bypasses both worker caches and application errors retain only real previous data', async () => {
  for (const desktop of [true, false]) {
    const calls = [];
    let fail = false;
    const fetcher = async path => {
      calls.push(path);
      if (fail) return { status: 'error', error: 'Try again later' };
      return path.includes('/summary') ? summary() : accounts();
    };
    const d = desktop ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, desktop);
    try {
      assert.ok(calls.every(path => !path.includes('refresh=')));
      fail = true;
      await click(ui, 'Refresh');
      assert.ok(calls.some(path => path.endsWith('/summary?days=30&refresh=true')));
      assert.ok(calls.some(path => path.endsWith('/accounts?refresh=true')));
      assert.match(text(ui), /Try again later/);
      assert.match(text(ui), /Showing the last available data/);
      assert.match(text(ui), /working-provider/);
      assert.match(text(ui), /Calls 3/);
      await click(ui, '7D');
      assert.doesNotMatch(text(ui), /Calls 3|No models used/);
      assert.doesNotMatch(ui.container.querySelector('[role="alert"]').textContent, /Showing the last available data/);
    } finally { await ui.close(); }
  }
});

test('partial pricing within a provider remains partial on both surfaces', async () => {
  for (const desktop of [true, false]) {
    const s = summary();
    Object.assign(s.models[0], {api_value_partial: true, api_value_usd: 1, pricing_basis: 'multiple'});
    const fetcher = async p => p.includes('/summary') ? s : accounts();
    const d = desktop ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, desktop);
    try {
      assert.match(text(ui), /Models missing rates · 1/);
      assert.match(text(ui), /Partial API \$1\.00/);
      assert.match(text(ui), /Variant rates/);
    } finally { await ui.close(); }
  }
});

test('dashboard pauses polling in a hidden tab and catches up once when shown', async () => {
  const calls = [], listeners = new Set();
  const page = { visibilityState: 'visible',
    addEventListener: (type, fn) => { assert.equal(type, 'visibilitychange'); listeners.add(fn); },
    removeEventListener: (type, fn) => listeners.delete(fn) };
  const d = loadDashboard(async url => { calls.push(url); return url.includes('/summary') ? summary() : accounts(); },
    undefined, { document: page });
  const ui = await mount(d.Page);
  const poll = async () => { await act(async () => { await [...d.timers.values()].find(t => t.ms === 60000).fn(); }); await flush(); };
  const show = async state => { page.visibilityState = state; await act(async () => listeners.forEach(fn => fn())); await flush(); };
  try {
    assert.equal(calls.length, 2);
    await poll();
    assert.equal(calls.length, 3);
    await show('hidden');
    await poll(); await poll();
    assert.equal(calls.length, 3, 'a hidden tab must not start workers');
    await show('visible');
    assert.equal(calls.length, 4);
    assert.ok(calls[3].endsWith('/summary?days=30'));
    await show('hidden'); await show('visible');
    assert.equal(calls.length, 4, 'nothing was missed, so nothing is reloaded');
  } finally { await ui.close(); }
  assert.equal(listeners.size, 0);
});

test('dashboard releases a stalled refresh even if the host ignores AbortSignal', async () => {
  const timers = [];
  let hung = true;
  const d = loadDashboard(async p => p.includes('/summary') ? (hung ? deferred().promise : summary()) : accounts(),
    (fn, ms) => { timers.push({ fn, ms }); return 0; });
  const ui = await mount(d.Page);
  try {
    assert.equal(timers[0].ms, 45000);
    await act(async () => timers[0].fn());
    assert.match(text(ui), /timed out/);
    assert.equal(button(ui, 'Refresh').disabled, false);
    hung = false;
    await click(ui, 'Refresh');
    assert.match(text(ui), /Calls 3/);
    assert.doesNotMatch(text(ui), /Request failed/);
  } finally { await ui.close(); }
});

test('Google Antigravity quota renders without prior model use on both surfaces', async () => {
  const data = accounts();
  data.accounts = [{
    provider: 'antigravity-oauth', status: 'ok', source: 'Google Antigravity CLI',
    windows: [
      { label: 'Gemini 5h', scope: 'account', used_percent: 100, remaining_percent: 0 },
      { label: 'Gemini weekly', scope: 'account', used_percent: 35, remaining_percent: 65 }
    ]
  }];
  for (const desktop of [true, false]) {
    const fetcher = async path => path.includes('/summary') ? summary({ models: [], totals: {} }) : data;
    const loader = desktop ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(loader.Page, desktop);
    try {
      const card = ui.container.querySelector('.usage-plus-account');
      assert.equal(card.querySelector('h3').textContent, 'Google Antigravity');
      const windows = card.querySelectorAll('.usage-plus-window');
      assert.equal(windows.length, 2);
      assert.match(windows[0].textContent, /Gemini 5h.*Remaining 0%/);
      assert.match(windows[1].textContent, /Gemini weekly.*Remaining 65%/);
      assert.match(windows[1].textContent, /Resets Unknown/);
    } finally { await ui.close(); }
  }
});

function quotaClock() {
  let now = Date.parse('2030-03-01T00:00:00Z');
  const pending = new Map();
  const clock = {
    Date: class extends Date { static now() { return now; } },
    setTimeout(fn, ms) { pending.set(fn, ms); return fn; },
    clearTimeout(fn) { pending.delete(fn); }
  };
  return { clock, pending, async advance(ms, dashboardRequestPending = false) {
    // Dashboard also has a 45s network deadline during an in-flight poll.
    const timers = [...pending];
    if (dashboardRequestPending) {
      const deadline = timers.findIndex(([, delay]) => delay === 45000);
      assert.notEqual(deadline, -1);
      timers.splice(deadline, 1);
    }
    assert.equal(timers.length, 1, 'one timer for all visible quotas');
    const [[run, delay]] = timers;
    assert.ok(ms >= delay);
    now += ms;
    pending.delete(run);
    await act(async () => run());
    await flush();
  } };
}

test('compact quota list keeps every window, credit and exact reset accessible on both surfaces', async () => {
  for (const desktop of [true, false]) {
    const { clock, pending } = quotaClock();
    const data = accounts();
    data.accounts = [
      { provider: 'anthropic', status: 'ok', plan: 'Pro', source: 'test-source', windows: [
        { label: 'Current week', remaining_percent: 78, used_percent: 22, reset_at: '2030-03-03T12:04:00+09:00' },
        { label: 'Sonnet week', remaining_percent: 0, used_percent: 100, scope: 'model', reset_at: null },
        { label: 'New quota', remaining_percent: null, reset_at: 'not a date', detail: '<script>noop()</script>' }
      ] },
      { provider: 'nous', status: 'ok', windows: [], details: [
        'Subscription credits: $1,000.00', 'Top-up credits: $0.00', 'Total usable: $1,000.00',
        'Renews: 2030-03-01T00:20:00Z', 'billing note'
      ] },
      { provider: 'openrouter', status: 'ok', windows: [
        { label: 'API key quota', remaining_percent: 7.5, reset_at: '2030-03-01T01:00:00' }
      ], details: ['Credits balance: unlimited'] }
    ];
    const fetcher = async path => path.includes('/summary') ? summary() : data;
    const loader = desktop ? loadDesktop(fetcher, clock) : loadDashboard(fetcher, undefined, clock);
    const ui = await mount(loader.Page, desktop);
    try {
      const panel = ui.container.querySelector('.usage-plus-quotas');
      const rows = panel.querySelectorAll('.usage-plus-window');
      assert.equal(rows.length, 8);
      assert.equal(rows[0].querySelector('progress').value, 78, 'meter shows remaining, not usage');
      assert.equal(rows[0].querySelector('time').textContent, '2d 3h 4m');
      assert.equal(rows[0].querySelector('time').dateTime, '2030-03-03T03:04:00.000Z');
      assert.match(rows[1].textContent, /Sonnet weekly.*Remaining 0%.*Unknown/);
      assert.equal(rows[1].querySelector('progress').value, 0);
      assert.match(rows[2].textContent, /New quota.*Remaining Unknown/);
      assert.equal(rows[2].querySelector('progress, time'), null);
      assert.match(rows[3].textContent, /Subscription credits.*\$1,000\.00.*20m/);
      assert.match(rows[4].textContent, /Top-up credits.*\$0\.00/);
      assert.match(rows[5].textContent, /Total usable.*\$1,000\.00/);
      assert.match(rows[6].textContent, /API key.*7\.5%.*Unknown/);
      assert.match(rows[7].textContent, /Unlimited/);
      assert.doesNotMatch(panel.textContent, /test-source|billing note|Per model|22% used/);
      await click(ui, 'Details');
      assert.equal(button(ui, 'Details').getAttribute('aria-expanded'), 'true');
      assert.match(panel.textContent, /test-source/);
      assert.match(rows[0].textContent, /22% used.*Resets .*2030/);
      assert.match(rows[1].textContent, /Per model/);
      assert.match(panel.textContent, /billing note/);
      assert.equal(panel.querySelector('script'), null);
      await click(ui, 'Details');
      assert.doesNotMatch(panel.textContent, /test-source/);
    } finally { await ui.close(); }
    assert.equal(pending.size, 0);
  }
});

test('Muse Code windows and OpenGateway balances read naturally on both surfaces', async () => {
  for (const desktop of [true, false]) {
    const { clock } = quotaClock();
    const data = accounts();
    data.accounts = [
      { provider: 'muse-code', status: 'ok', windows: [
        { label: '5-hour', remaining_percent: 88, used_percent: 12, reset_at: '2030-03-01T02:00:00Z' },
        { label: 'Weekly', remaining_percent: 60, used_percent: 40, reset_at: '2030-03-03T03:04:00Z' }
      ], details: [] },
      { provider: 'opengateway', status: 'ok', windows: [
        { label: 'Balance $12.50 of $50.00', remaining_percent: 25, used_percent: 75, reset_at: null },
        { label: 'Monthly key limit $40.00 of $50.00', remaining_percent: 80, used_percent: 20, reset_at: '2030-03-03T03:04:00Z' }
      ], details: ['Balance: $12.50 available', 'Credit for deepseek/*: $5.00 left'] },
      { provider: 'opengateway', status: 'ok', windows: [], details: ['Balance: -$0.50 available'] },
      { provider: 'muse-code', status: 'ok', windows: [], details: ['Last measured 2030-02-28 09:00, may have changed since: Weekly 40% used'] }
    ];
    const fetcher = async path => path.includes('/summary') ? summary() : data;
    const loader = desktop ? loadDesktop(fetcher, clock) : loadDashboard(fetcher, undefined, clock);
    const ui = await mount(loader.Page, desktop);
    try {
      const panel = ui.container.querySelector('.usage-plus-quotas');
      const cards = panel.querySelectorAll('article');
      assert.equal(cards[0].querySelector('h3').textContent, 'Muse Code');
      assert.match(cards[0].textContent, /5-hour.*88%.*Weekly.*60%/);
      assert.equal(cards[1].querySelector('h3').textContent, 'OpenGateway');
      const [balance, limit, extra] = cards[1].querySelectorAll('.usage-plus-window');
      assert.match(balance.textContent, /^Balance.*\$12\.50.*—$/);
      assert.equal(balance.querySelector('progress').value, 25);
      assert.match(limit.textContent, /Monthly key limit \$40\.00 of \$50\.00.*80%/);
      assert.equal(extra, undefined, 'the balance is listed once');
      assert.match(cards[2].textContent, /Balance.*-\$0\.50.*—/);
      assert.equal(cards[2].querySelector('progress'), null);
      assert.equal(cards[3].querySelector('.usage-plus-window'), null, 'an old reading is never a meter');
      assert.match(cards[3].textContent, /Last measured .* may have changed since/);
      await click(ui, 'Details');
      assert.match(balance.textContent, /75% used.*Balance \$12\.50 of \$50\.00/);
      assert.match(cards[1].textContent, /Credit for deepseek/);
    } finally { await ui.close(); }
  }
});

test('several accounts of one provider stay apart and a failed one stays listed on both surfaces', async () => {
  for (const desktop of [true, false]) {
    const data = accounts();
    const row = { provider: 'openai-codex', status: 'ok', plan: 'Plus', details: [] };
    data.accounts = [
      { ...row, label: 'first', active: true, windows: [{ label: 'Weekly', remaining_percent: 80, used_percent: 20 }] },
      { ...row, label: '<b>second</b>', active: false, windows: [{ label: 'Weekly', remaining_percent: 30, used_percent: 70 }] },
      { ...row, label: 'third', active: false, status: 'unavailable', windows: [], reason: 'Sign-in check failed' },
      { ...row, status: 'unavailable', windows: [], reason: 'hidden-single' }
    ];
    const fetcher = async path => path.includes('/summary') ? summary() : data;
    const ui = await mount((desktop ? loadDesktop(fetcher) : loadDashboard(fetcher)).Page, desktop);
    try {
      const cards = [...ui.container.querySelectorAll('.usage-plus-account')];
      assert.deepEqual(cards.map(c => c.querySelector('h3').textContent), Array(3).fill('OpenAI Codex'));
      assert.deepEqual(cards.map(c => c.querySelector('.usage-plus-login').textContent), ['first · Active', '<b>second</b>', 'third']);
      assert.deepEqual(cards.map(c => c.querySelector('progress')?.value), [80, 30, undefined]);
      assert.equal(cards[1].querySelector('progress').getAttribute('aria-label'), 'OpenAI Codex <b>second</b> Weekly remaining');
      assert.match(cards[2].textContent, /Unavailable$/);
      await click(ui, 'Details');
      assert.match(cards[2].textContent, /Sign-in check failed/);
      assert.doesNotMatch(text(ui), /hidden-single/);
    } finally { await ui.close(); }
  }
});

test('one local countdown refreshes just accounts once on rollover and cleans up on both surfaces', async () => {
  for (const desktop of [true, false]) {
    const { clock, pending, advance } = quotaClock();
    const calls = [];
    const data = accounts();
    const account = data.accounts[1];
    account.windows = ['Session', 'Weekly'].map(label => ({
      label, remaining_percent: 45, reset_at: clock.Date.now() / 1000 + 62
    }));
    const fetcher = async path => {
      calls.push(path);
      return path.includes('/summary') ? summary() : data;
    };
    const loader = desktop ? loadDesktop(fetcher, clock) : loadDashboard(fetcher, undefined, clock);
    const ui = await mount(loader.Page, desktop);
    try {
      const times = () => [...ui.container.querySelectorAll('.usage-plus-quotas time')].map(t => t.textContent);
      assert.equal(times().length, 2);
      await advance(3000);
      assert.deepEqual(times(), ['59s', '59s']);
      await advance(58000);
      assert.deepEqual(times(), ['1s', '1s']);
      assert.equal(calls.length, 2);
      await advance(1000);
      assert.deepEqual(times(), ['Updating', 'Updating']);
      assert.equal(calls.length, 3);
      assert.match(calls[2], /\/accounts\?background=true&refresh=true$/);
      assert.equal(pending.size, 0, 'a late provider timestamp must not cause a refresh loop');
    } finally { await ui.close(); }
    assert.equal(pending.size, 0);
  }
});

test('extra allowances stay visible and free-form account notes are never treated as limits', async () => {
  const data = { status: 'ok', accounts: [
    { provider: 'anthropic', status: 'ok', details: ['Extra usage: 12.50 / 25.00 USD', 'unrelated: $250.00'] },
    { provider: 'openai-codex', status: 'ok', details: ['You have 1 reset banked - use /usage reset to activate'] },
    { provider: 'opencode-go', status: 'ok', windows: [
      { label: 'Rolling window', remaining_percent: 0 }, { label: 'Weekly', remaining_percent: 75 },
      { label: 'Monthly', remaining_percent: 80 }
    ] }
  ] };
  for (const desktop of [true, false]) {
    const fetcher = async path => path.includes('/summary') ? summary() : data;
    const loader = desktop ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(loader.Page, desktop);
    try {
      const rows = ui.container.querySelectorAll('.usage-plus-window');
      assert.equal(rows.length, 5);
      assert.match(rows[0].textContent, /Extra usage.*Remaining 12\.5 USD/);
      assert.match(rows[1].textContent, /Banked resets.*Remaining 1/);
      assert.match(rows[2].textContent, /Remaining 0%/);
      assert.match(rows[3].textContent, /Weekly.*Remaining 75%/);
      assert.match(rows[4].textContent, /Monthly.*Remaining 80%/);
      assert.equal(ui.container.querySelectorAll('.usage-plus-quotas time').length, 0);
      assert.doesNotMatch(text(ui), /unrelated/);
      await click(ui, 'Details');
      assert.match(text(ui), /unrelated: \$250.00/);
    } finally { await ui.close(); }
  }
});

test('opening a cached quota after a reset refreshes it once without reloading usage', async () => {
  for (const desktop of [true, false]) {
    const { clock, pending } = quotaClock();
    const cached = accounts();
    cached.fetched_at = clock.Date.now() / 1000 - 120;
    cached.accounts[1].windows[0].reset_at = cached.fetched_at + 60;
    const calls = [];
    const fetcher = async path => {
      calls.push(path);
      return path.includes('/summary') ? summary() : cached;
    };
    const loader = desktop ? loadDesktop(fetcher, clock) : loadDashboard(fetcher, undefined, clock);
    const ui = await mount(loader.Page, desktop);
    try {
      await flush();
      assert.equal(calls.filter(p => p.includes('/summary')).length, 1);
      assert.equal(calls.filter(p => p.endsWith('/accounts?background=true&refresh=true')).length, 1);
      assert.equal(pending.size, 0);
      await click(ui, 'Details');
      assert.equal(calls.length, 3);
    } finally { await ui.close(); }
  }
});

test('model details, search and the compact English summary use existing data on both surfaces', async () => {
  for (const desktop of [true, false]) {
    const data = summary();
    const row = data.models[0];
    data.models = Array.from({ length: 7 }, (_, i) => ({
      ...row, model: 'Example-' + i, provider: i === 0 ? 'openai-codex' : 'other',
      model_variants: i === 6 ? ['Example-6', 'Alt Variant'] : []
    }));
    const calls = [];
    const fetcher = async path => {
      calls.push(path);
      return path.includes('/summary') ? data : accounts();
    };
    const loader = desktop ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(loader.Page, desktop);
    try {
      const panel = ui.container.querySelector('[aria-label="Model usage"]');
      const search = panel.querySelector('input[type="search"]');
      const filter = async value => act(async () => {
        Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(search, value);
        search.dispatchEvent(new window.Event('input', { bubbles: true }));
      });
      const toggle = button(ui, 'More metrics');
      const table = panel.querySelector('.usage-plus-table-scroll');
      assert.equal(toggle.getAttribute('aria-expanded'), 'false');
      await click(ui, 'More metrics');
      assert.ok(table.hasAttribute('data-detailed'));
      assert.equal(toggle.getAttribute('aria-expanded'), 'true');
      await filter('CODEX');
      assert.equal(panel.querySelectorAll('tbody tr').length, 1);
      assert.match(panel.querySelector('tbody').textContent, /Example-0/);
      await filter('alt variant');
      assert.match(panel.querySelector('tbody').textContent, /Example-6/);
      await filter('missing');
      assert.match(panel.textContent, /No matching models/);
      await filter('');
      assert.equal(panel.querySelectorAll('tbody tr').length, 7);
      await click(ui, 'More metrics');
      assert.equal(table.hasAttribute('data-detailed'), false);
      assert.equal(calls.length, 2);
    } finally { await ui.close(); }
  }
});

test('Hermes monthly allowance stays distinct from Antigravity across background polls and login changes', async () => {
  for (const desktop of [true, false]) {
    const { clock } = quotaClock();
    const calls = [];
    let signedIn = true;
    const fetcher = async path => {
      if (path.includes('/summary')) return summary();
      calls.push(path);
      const data = accounts();
      data.accounts = [{ provider: 'antigravity-oauth', status: 'ok', windows: [
        { label: 'Gemini weekly', remaining_percent: calls.length === 1 ? 70 : 60 }
      ] }];
      if (signedIn && !path.includes('background=true')) {
        data.accounts.push({ provider: 'google-ai-ultra', status: 'ok', windows: [
          { label: 'Monthly allowance', remaining_percent: 88.4, used_percent: 11.6, reset_at: '2030-03-13T10:00:00Z' }
        ], details: ['Share of usage · gemini-test 100%'] });
      }
      return data;
    };
    const loader = desktop ? loadDesktop(fetcher, clock) : loadDashboard(fetcher, undefined, clock);
    const ui = await mount(loader.Page, desktop);
    const panel = () => ui.container.querySelector('.usage-plus-quotas');
    try {
      assert.match(panel().textContent, /Google Antigravity.*Gemini weekly.*70%/);
      assert.match(panel().textContent, /Google AI Ultra.*Monthly \(Hermes\).*88.4%.*12d 10h/);
      assert.doesNotMatch(text(ui), /Share of usage/);
      await click(ui, 'Details');
      assert.match(text(ui), /Share of usage · gemini-test 100%/);
      assert.equal(panel().querySelectorAll('progress').length, 2);
      await act(async () => {
        if (desktop) await ui.client.refetchQueries({ predicate: query => query.queryKey.includes('accounts') });
        else await [...loader.timers.values()].find(t => t.ms === 300000).fn();
      });
      await flush();
      assert.ok(calls[1].endsWith('/accounts?background=true'));
      assert.match(panel().textContent, /Gemini weekly.*60%/);
      assert.match(panel().textContent, /Monthly \(Hermes\).*88.4%/);
      signedIn = false;
      await click(ui, 'Refresh');
      assert.ok(calls[2].endsWith('/accounts?refresh=true'));
      assert.doesNotMatch(panel().textContent, /Google AI Ultra|gemini-test/);
      assert.match(panel().textContent, /Google Antigravity/);
    } finally { await ui.close(); }
  }
});

test('the monthly reset fetches the new Google allowance once on both surfaces', async () => {
  for (const desktop of [true, false]) {
    const { clock, advance } = quotaClock();
    const calls = [];
    const fetcher = async path => {
      if (path.includes('/summary')) return summary();
      calls.push(path);
      const data = accounts();
      data.fetched_at = clock.Date.now() / 1000;
      data.accounts = [{ provider: 'google-ai-ultra', status: 'ok', windows: [
        { label: 'Monthly allowance', remaining_percent: calls.length === 1 ? 0 : 100,
          reset_at: data.fetched_at + (calls.length === 1 ? 1 : 86400) }
      ] }];
      return data;
    };
    const loader = desktop ? loadDesktop(fetcher, clock) : loadDashboard(fetcher, undefined, clock);
    const ui = await mount(loader.Page, desktop);
    try {
      assert.match(text(ui), /Monthly \(Hermes\).*Remaining 0%.*1s/);
      await advance(1000);
      assert.equal(calls.length, 2);
      assert.ok(calls[1].endsWith('/accounts?refresh=true'));
      assert.match(text(ui), /Monthly \(Hermes\).*Remaining 100%.*1d/);
    } finally { await ui.close(); }
  }
});

test('a background poll crossing the monthly reset cannot leave the old allowance stuck', async () => {
  for (const desktop of [true, false]) {
    const { clock, advance } = quotaClock();
    const background = deferred();
    const calls = [];
    const fetcher = async path => {
      if (path.includes('/summary')) return summary();
      calls.push(path);
      if (path.includes('background=true')) return background.promise;
      const at = clock.Date.now() / 1000;
      return {status: 'ok', fetched_at: at, accounts: [{
        provider: 'google-ai-ultra', status: 'ok', fetched_at: at, windows: [
          {label: 'Monthly allowance', remaining_percent: calls.length === 1 ? 7 : 100,
           reset_at: at + (calls.length === 1 ? 1 : 86400)}
        ]
      }]};
    };
    const loader = desktop ? loadDesktop(fetcher, clock) : loadDashboard(fetcher, undefined, clock);
    const ui = await mount(loader.Page, desktop);
    try {
      await act(async () => {
        if (desktop) void ui.client.refetchQueries({ predicate: q => q.queryKey.includes('accounts') });
        else void [...loader.timers.values()].find(t => t.ms === 300000).fn();
      });
      await flush();
      await advance(1000, !desktop);
      assert.equal(calls.length, 2);
      await act(async () => background.resolve({status: 'ok', fetched_at: clock.Date.now()/1000, accounts: []}));
      await flush();
      await flush();
      assert.equal(calls.length, 3);
      assert.ok(calls[2].endsWith('/accounts?refresh=true'));
      assert.match(text(ui), /Monthly \(Hermes\).*Remaining 100%/);
    } finally { await ui.close(); }
  }
});

const lastUsage = (model = 'SAVED-MODEL', days = 30) => ({ ...summary(), period_days: days, saved: true, fetched_at: 1600000000,
  models: [{ ...summary().models[0], model }] });
const savedLine = /Usage · Showing saved data from [^·]+ · Refreshing…/;

test('both surfaces fill the empty page with saved data, say so, and let fresh data replace it', async () => {
  for (const desktop of [true, false]) {
    const usage = deferred(), quotas = deferred(), saved = [];
    const fetcher = path => path.includes('/summary') ? usage.promise : quotas.promise;
    fetcher.saved = async path => {
      saved.push(path.replace('/api/plugins/usage-plus', ''));
      return path.includes('/summary') ? lastUsage() : { ...accounts(), saved: true, fetched_at: 1600000000 };
    };
    const d = desktop ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, desktop);
    try {
      assert.deepEqual(saved.sort(), ['/accounts?saved=true', '/summary?days=30&saved=true']);
      assert.match(text(ui), /SAVED-MODEL/); assert.match(text(ui), /working-provider/);
      assert.match(text(ui), savedLine);
      assert.match(text(ui), /Quotas · Showing saved data from [^·]+ · Refreshing…/);
      assert.match(text(ui), /1,006 rates · Saved/);
      assert.doesNotMatch(text(ui), /Loading/);
      assert.equal(ui.container.querySelectorAll('[data-saved]').length, 3);
      assert.equal(button(ui, 'Refresh').disabled, true);
      await act(async () => { usage.resolve(summary({ models: [{ ...summary().models[0], model: 'FRESH-MODEL' }] })); });
      await flush();
      assert.match(text(ui), /FRESH-MODEL/); assert.doesNotMatch(text(ui), /SAVED-MODEL|Usage · Showing saved data/);
      assert.match(text(ui), /Quotas · Showing saved data/, 'each part is replaced on its own');
      await act(async () => { quotas.resolve(accounts()); });
      await flush();
      assert.doesNotMatch(text(ui), /saved data|rates · Saved/);
      assert.equal(ui.container.querySelectorAll('[data-saved]').length, 0);
      assert.equal(button(ui, 'Refresh').disabled, false);
    } finally { await ui.close(); }
  }
});

test('a late, failed or unmarked saved answer never reaches either surface', async () => {
  for (const desktop of [true, false]) {
    const late = deferred();
    const fetcher = async path => path.includes('/summary') ? summary() : accounts();
    fetcher.saved = path => path.includes('/summary') ? late.promise : Promise.reject(new Error('Saved read failed'));
    const d = desktop ? loadDesktop(fetcher) : loadDashboard(fetcher);
    let ui = await mount(d.Page, desktop);
    try {
      assert.match(text(ui), /Calls 3/);
      await act(async () => late.resolve(lastUsage())); await flush();
      assert.match(text(ui), /Calls 3/);
      assert.doesNotMatch(text(ui), /SAVED-MODEL|saved data|Saved read failed/);
    } finally { await ui.close(); }
    // An older backend ignores the parameter and answers with an ordinary snapshot.
    const waiting = path => path.includes('/summary') ? deferred().promise : Promise.resolve(accounts());
    for (const answer of [{ ...lastUsage(), saved: undefined }, { ...lastUsage(), status: 'stale' },
                          { ...lastUsage(), fetched_at: null }, { status: 'ok', saved: true, empty: true }, null]) {
      waiting.saved = async () => answer;
      const loader = desktop ? loadDesktop(waiting) : loadDashboard(waiting);
      ui = await mount(loader.Page, desktop);
      try { assert.match(text(ui), /Usage · Loading/); assert.doesNotMatch(text(ui), /SAVED-MODEL|saved data/); }
      finally { await ui.close(); }
    }
  }
});

test('a failed refresh keeps saved numbers labelled as out of date until one succeeds', async () => {
  for (const desktop of [true, false]) {
    let fail = true;
    const fetcher = async path => {
      if (fail) throw new Error('Gateway unreachable');
      return path.includes('/summary') ? summary() : accounts();
    };
    fetcher.saved = async path => path.includes('/summary') ? lastUsage() : { ...accounts(), saved: true, fetched_at: 1600000000 };
    const d = desktop ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, desktop);
    try {
      assert.match(text(ui), /SAVED-MODEL/);
      assert.match(text(ui), /Usage · Request failed · Gateway unreachable · Showing saved data from [^·]+, which is out of date/);
      assert.equal(ui.container.querySelectorAll('[role="alert"]').length, 2);
      assert.equal(ui.container.querySelectorAll('[data-saved]').length, 3);
      fail = false;
      await click(ui, 'Refresh');
      assert.match(text(ui), /Calls 3/); assert.doesNotMatch(text(ui), /SAVED-MODEL|saved data|Gateway unreachable/);
    } finally { await ui.close(); }
  }
});

test('changing the period shows only the saved data of that period', async () => {
  for (const desktop of [true, false]) {
    const old = deferred();
    const fetcher = path => path.includes('/summary') ? deferred().promise : Promise.resolve(accounts());
    fetcher.saved = path => !path.includes('/summary') ? nothingSaved() :
      path.includes('days=30') ? old.promise : Promise.resolve(lastUsage('SAVED-7-DAY', 7));
    const d = desktop ? loadDesktop(fetcher) : loadDashboard(fetcher);
    const ui = await mount(d.Page, desktop);
    try {
      await click(ui, '7D');
      assert.match(text(ui), /SAVED-7-DAY/); assert.match(text(ui), savedLine);
      await act(async () => old.resolve(lastUsage('SAVED-30-DAY'))); await flush();
      assert.match(text(ui), /SAVED-7-DAY/); assert.doesNotMatch(text(ui), /SAVED-30-DAY/);
    } finally { await ui.close(); }
  }
});

test('desktop never carries saved data over to another profile', async () => {
  const fetcher = () => deferred().promise;
  let profile = 'FIRST';
  fetcher.saved = async path => path.includes('/summary') ? lastUsage(profile + '-PROFILE') : nothingSaved();
  const d = loadDesktop(fetcher);
  const ui = await mount(d.Page, true);
  try {
    assert.match(text(ui), /FIRST-PROFILE/);
    profile = 'SECOND';
    await act(async () => { d.host.state.profile.set('second-profile'); });
    assert.doesNotMatch(text(ui), /FIRST-PROFILE/);
    await flush();
    assert.match(text(ui), /SECOND-PROFILE/);
  } finally { await ui.close(); }
});

test('a saved quota past its reset is not shown as current and starts no request of its own', async () => {
  for (const desktop of [true, false]) {
    const { clock, pending } = quotaClock();
    const last = { ...accounts(), saved: true, fetched_at: clock.Date.now() / 1000 - 600 };
    last.accounts[1].windows[0].reset_at = last.fetched_at + 60;
    const calls = [];
    const fetcher = async path => {
      if (path.includes('/summary')) return summary();
      calls.push(path); throw new Error('Offline');
    };
    fetcher.saved = path => path.includes('/summary') ? nothingSaved() : Promise.resolve(last);
    const loader = desktop ? loadDesktop(fetcher, clock) : loadDashboard(fetcher, undefined, clock);
    const ui = await mount(loader.Page, desktop);
    try {
      await flush();
      const quota = ui.container.querySelector('.usage-plus-window');
      assert.match(quota.textContent, /Remaining Unknown.*Passed/); assert.doesNotMatch(quota.textContent, /75%|Updating/);
      assert.equal(calls.length, 1, 'only the normal request was made');
    } finally { await ui.close(); }
    assert.equal(pending.size, 0);
  }
});

test('closing the dashboard cancels the saved read as well', async () => {
  let signal;
  const fetcher = () => deferred().promise;
  fetcher.saved = (url, options) => { signal = options.signal; return deferred().promise; };
  const ui = await mount(loadDashboard(fetcher).Page);
  assert.equal(signal.aborted, false);
  await ui.close();
  assert.equal(signal.aborted, true);
});
