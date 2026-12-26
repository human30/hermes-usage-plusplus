(function () {
'use strict';
const SDK = window.__HERMES_PLUGIN_SDK__;
const { React } = SDK;
// Kept dependency-free and mirrored in the dashboard IIFE; parity is tested.
const h = React.createElement;
function resourcePath(path, refresh) {
  return refresh ? path + (path.includes('?') ? '&' : '?') + 'refresh=true' : path;
}
function savedPath(path) { return path + (path.includes('?') ? '&' : '?') + 'saved=true'; }
// The gateway marks an answer it read back from disk. Anything else, such as a
// live answer from an older plugin backend, is left to the normal request.
function savedSnapshot(data) {
  return data?.saved === true && data.status === 'ok' && !data.empty && finite(data.fetched_at) ? data : null;
}
const googleUltra = 'google-ai-ultra';
// Keep the last explicit read in this mounted view only. The normal five-minute
// poll and other providers' reset events must not start a Google Ultra request.
function quotaRequests() {
  let opened = false, monthly = null;
  return {
    path(mode) {
      const background = mode === 'rollover' || (opened && !mode);
      return resourcePath('/accounts' + (background ? '?background=true' : ''), mode);
    },
    accept(path, data) {
      opened = true;
      const rows = Array.isArray(data.accounts) ? data.accounts : [];
      const latest = rows.find(a => a?.provider === googleUltra);
      if (!path.includes('background=true') || latest) {
        monthly = latest?.status === 'ok' ? latest : null;
      } else if (monthly) {
        return { ...data, accounts: [...rows, monthly].sort((a, b) => String(a?.provider).localeCompare(String(b?.provider))) };
      }
      return data;
    }
  };
}
function checkedSnapshot(data) {
  if (data?.status === 'error') throw new Error(String(data.error || 'Could not load data.'));
  if (!data || !['ok', 'stale'].includes(data.status)) throw new Error('Invalid response.');
  return data;
}
const finite = v => typeof v === 'number' && Number.isFinite(v);
const numberFormat = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 });
const moneyFormat = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 6 });
const number = v => finite(v) ? numberFormat.format(v) : 'Unknown';
const money = v => finite(v) ? `$${moneyFormat.format(v)}` : 'Unknown';
// Speed is shown only when measured. A same-model reference from another route is labelled as such.
const speedCell = m => !finite(m.avg_tps) ? [h('span', { className: 'usage-plus-muted' }, 'No data')] : [
  number(m.avg_tps) + ' tok/s',
  h('p', null, finite(m.avg_latency_s) ? number(m.avg_latency_s) + ' s/req' : 'Time unknown'),
  h('p', { className: 'usage-plus-extra' }, number(m.timing_samples) + (m.timing_samples === 1 ? ' sample' : ' samples')),
  m.timing_scope === 'mixed_reference' ? h('p', null, 'Reference · mixed routes') :
  m.timing_scope === 'model_reference' ? h('p', null, 'Reference · other route') : null];
const priceBasis = b => ({ route: 'Provider catalog', provider_reference: 'Provider API',
  multiple: 'Variant rates', native_reference: 'Model API' })[b] || 'Rate unknown';
// One row per provider+model: every billing mode of that model is shown, never split apart.
const billingLabel = m => {
  const modes = (Array.isArray(m?.billing_modes) ? m.billing_modes : String(m?.billing_mode || '').split(','))
    .filter(v => typeof v === 'string' && v.trim()).map(v => v.trim());
  return modes.length ? modes.join(' · ') : 'Billing method unknown';
};
const date = v => {
  if (v == null) return 'Unknown';
  const d = new Date(typeof v === 'number' ? v * 1000 : v);
  return Number.isNaN(d.getTime()) ? 'Unknown' : d.toLocaleString('en-US');
};
const usageCSS = `
.usage-plus {
  --up-text: var(--ui-text-primary, var(--color-foreground, var(--vscode-foreground, var(--color-card-foreground, currentColor))));
  --up-muted: var(--ui-text-secondary, var(--color-muted-foreground, var(--vscode-descriptionForeground, GrayText)));
  --up-line: var(--ui-stroke-secondary, var(--color-border, var(--vscode-panel-border, ButtonBorder)));
  --up-accent: var(--ui-accent, var(--color-primary, var(--vscode-focusBorder, Highlight)));
  --up-soft: color-mix(in srgb, var(--up-text) 3%, transparent);
  --up-line-soft: color-mix(in srgb, var(--up-line) 55%, transparent);
  color: var(--up-text); font-family: inherit; font-size: 13px; line-height: 1.6;
  /* Keep intrinsic table widths out of the host grid, even in a narrow Desktop pane. */
  container: up-view / inline-size; width: 100%; height: 100%; min-width: 0; overflow: auto;
  padding: 16px clamp(12px, 2.5%, 24px) 24px; box-sizing: border-box;
  font-variant-numeric: tabular-nums; max-width: 1280px; margin: 0 auto;
}
.usage-plus h1, .usage-plus h2, .usage-plus h3, .usage-plus p { margin: 0; }
.usage-plus h1 { font-size: 20px; font-weight: 650; letter-spacing: -.02em; line-height: 1.3; }
.usage-plus h2 { font-size: 14px; font-weight: 650; line-height: 1.4; }
.usage-plus h3 { font-size: 14px; font-weight: 650; }
.usage-plus p + p { margin-top: 4px; }
.usage-plus .usage-plus-muted { color: var(--up-muted); font-size: 12px; }
.usage-plus .usage-plus-header { display: flex; align-items: center; justify-content: space-between; gap: 10px 16px; flex-wrap: wrap; margin-bottom: 14px; }
.usage-plus h1 span { color: var(--up-muted); margin-left: 10px; font-size: 13px; font-weight: 500; letter-spacing: 0; }
.usage-plus .usage-plus-toolbar, .usage-plus .usage-plus-periods { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.usage-plus button { color: var(--up-muted); background: transparent; border: 1px solid var(--up-line); border-radius: 6px; padding: 4px 11px; font: inherit; font-size: 12px; cursor: pointer; }
.usage-plus button:hover:not(:disabled) { color: var(--up-text); background: var(--up-soft); }
.usage-plus .usage-plus-periods { border: 1px solid var(--up-line-soft); border-radius: 8px; padding: 2px; gap: 2px; background: var(--up-soft); }
.usage-plus .usage-plus-periods button { border: 0; padding: 3px 8px; min-width: 44px; }
.usage-plus button[aria-pressed="true"] { color: var(--up-text); background: color-mix(in srgb, var(--up-text) 10%, transparent); font-weight: 650; }
.usage-plus .usage-plus-button { display: inline-flex; align-items: center; justify-content: center; gap: 6px; padding: 5px 10px; border-radius: 8px; border-color: var(--up-line-soft); color: var(--up-text); }
.usage-plus button:disabled { opacity: .5; cursor: default; }
.usage-plus :is(button, input, summary, .usage-plus-table-scroll):focus-visible { outline: 2px solid var(--up-accent); outline-offset: 2px; }
.usage-plus .usage-plus-status { color: var(--up-muted); font-size: 12px; overflow-wrap: anywhere; margin: 6px 0; }
.usage-plus .usage-plus-warning { color: var(--up-text); border-left: 2px solid var(--ui-warning, var(--up-accent)); padding-left: 10px; overflow-wrap: anywhere; }
.usage-plus .usage-plus-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border: 1px solid var(--up-line-soft); border-radius: 10px; background: var(--up-soft); }
.usage-plus .usage-plus-metric { padding: 0 16px; margin-block: 12px; min-width: 0; overflow-wrap: anywhere; }
.usage-plus .usage-plus-metric + .usage-plus-metric { border-left: 1px solid var(--up-line-soft); }
.usage-plus .usage-plus-metric h2 { color: var(--up-muted); font-size: 12px; font-weight: 500; }
.usage-plus .usage-plus-metric > strong { display: block; font-size: clamp(17px, 2.4cqi, 22px); font-weight: 620; letter-spacing: -.03em; line-height: 1.25; margin-top: 4px; }
.usage-plus .usage-plus-summary-info { grid-column: 1 / -1; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 16px; padding: 6px 16px; border-top: 1px solid var(--up-line-soft); font-size: 11.5px; color: var(--up-muted); }
.usage-plus .usage-plus-section { margin-top: 18px; min-width: 0; }
.usage-plus .usage-plus-section-title { display: flex; align-items: center; justify-content: space-between; gap: 5px 12px; flex-wrap: wrap; margin-bottom: 7px; }
@container up-view (max-width: 620px) {
  .usage-plus .usage-plus-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .usage-plus .usage-plus-metric { margin: 0; padding: 9px 12px; }
  .usage-plus .usage-plus-metric:nth-child(3) { border-left: 0; }
  .usage-plus .usage-plus-metric:nth-child(n+3) { border-top: 1px solid var(--up-line-soft); }
  .usage-plus .usage-plus-summary-info { padding-inline: 12px; }
  .usage-plus .usage-plus-section { margin-top: 14px; }
}
@container up-view (max-width: 490px) {
  .usage-plus .usage-plus-toolbar { width: 100%; justify-content: space-between; }
  .usage-plus h1 { font-size: 18px; }
}
.usage-plus .usage-plus-more { display: inline-flex; align-items: center; gap: 7px; border: 0; padding: 3px 2px; }
.usage-plus .usage-plus-more::after { content: ''; width: 6px; height: 6px; border-right: 1.5px solid; border-bottom: 1.5px solid; transform: translateY(-2px) rotate(45deg); }
.usage-plus .usage-plus-more[aria-expanded="true"]::after { transform: translateY(1px) rotate(225deg); }
.usage-plus .usage-plus-quotas {
  container: up-quota / inline-size;
  border: 1px solid var(--up-line-soft); border-radius: 10px; overflow: hidden;
  background: var(--up-soft); font-size: 12.5px; line-height: 1.45; overflow-wrap: anywhere;
}
.usage-plus .usage-plus-account, .usage-plus .usage-plus-quota-head {
  display: grid; grid-template-columns: minmax(146px, 24%) minmax(0, 1fr); gap: 6px 14px;
  padding: 6px 16px; border-top: 1px solid var(--up-line-soft);
}
.usage-plus .usage-plus-quota-head { border: 0; background: var(--up-soft); font-size: 11.5px; font-weight: 500; color: var(--up-muted); padding-block: 7px; }
.usage-plus .usage-plus-account h3 { font-size: 13px; line-height: 24px; font-weight: 600; }
.usage-plus .usage-plus-login { font-size: 12px; line-height: 1.4; color: var(--up-muted); padding-bottom: 4px; }
.usage-plus .usage-plus-login b { font-weight: 500; color: var(--up-text); }
.usage-plus .usage-plus-quota-line {
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr) max(96px, 25%);
  column-gap: 14px; align-items: center; word-break: keep-all;
}
.usage-plus .usage-plus-quota-line > :not(:first-child) { text-align: right; }
.usage-plus .usage-plus-window .usage-plus-quota-line { min-height: 24px; }
.usage-plus .usage-plus-remaining { display: flex; align-items: center; justify-content: flex-end; gap: 10px; font-weight: 600; }
.usage-plus .usage-plus-remaining > span { min-width: min(56px, 100%); }
.usage-plus .usage-plus-reset { font-size: 12px; color: color-mix(in srgb, var(--up-text) 68%, var(--up-muted)); }
.usage-plus .usage-plus-unknown { color: var(--up-muted); font-weight: 400; font-size: 12px; }
.usage-plus .usage-plus-window progress {
  --up-fill: color-mix(in srgb, var(--ui-success, var(--color-success, var(--up-accent))) 80%, var(--up-text));
  appearance: none; display: block; min-width: 0; flex: 1; width: 0; height: 5px;
  border: 0; border-radius: 5px; overflow: hidden; background: color-mix(in srgb, var(--up-text) 12%, transparent);
}
.usage-plus .usage-plus-window progress[value="0"] { background: color-mix(in srgb, var(--ui-danger, var(--color-destructive, var(--up-muted))) 40%, transparent); }
.usage-plus .usage-plus-window progress[data-low] { --up-fill: color-mix(in srgb, var(--ui-warning, var(--color-warning, var(--up-muted))) 87%, var(--up-text)); }
.usage-plus .usage-plus-window progress::-webkit-progress-bar { background: transparent; }
.usage-plus .usage-plus-window progress::-webkit-progress-value { border-radius: 5px; background: var(--up-fill); }
.usage-plus .usage-plus-window progress::-moz-progress-bar { border-radius: 5px; background: var(--up-fill); }
.usage-plus .usage-plus-breakdown { grid-column: 1 / -1; color: var(--up-muted); font-size: 12px; padding: 1px 0 6px; }
.usage-plus .usage-plus-breakdown p + p { margin-top: 3px; }
.usage-plus .usage-plus-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
@container up-quota (max-width: 620px) {
  .usage-plus .usage-plus-account, .usage-plus .usage-plus-quota-head { grid-template-columns: minmax(0, 1fr); row-gap: 2px; padding: 7px 12px; }
  .usage-plus .usage-plus-quota-head > :first-child { display: none; }
  .usage-plus .usage-plus-quota-line { column-gap: 8px; grid-template-columns: minmax(0, 1.12fr) minmax(0, 1fr) 82px; }
  .usage-plus .usage-plus-remaining { gap: 6px; }
  .usage-plus .usage-plus-remaining > span { min-width: min(48px, 100%); }
}
@container up-quota (max-width: 340px) {
  .usage-plus .usage-plus-quota-line { grid-template-columns: minmax(0, 1fr) 60px min(32%, 78px); column-gap: 6px; }
  .usage-plus .usage-plus-window progress { display: none; }
}
.usage-plus .usage-plus-table-scroll { overflow-x: auto; min-width: 0; border: 1px solid var(--up-line-soft); border-radius: 10px; }
.usage-plus .usage-plus-model-tools { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.usage-plus .usage-plus-search { color: var(--up-text); background: var(--up-soft); border: 1px solid var(--up-line-soft); border-radius: 7px; font: inherit; font-size: 12px; padding: 3px 9px; width: 156px; max-width: 100%; box-sizing: border-box; }
.usage-plus .usage-plus-search::placeholder { color: var(--up-muted); }
.usage-plus .usage-plus-count { font-size: 12px; font-weight: 500; margin-left: 6px; color: var(--up-muted); }
.usage-plus table { border-collapse: collapse; table-layout: fixed; width: 100%; font-size: 12px; line-height: 1.45; }
.usage-plus th, .usage-plus td { text-align: right; vertical-align: top; box-sizing: border-box; padding: 10px 7px; overflow-wrap: anywhere; word-break: keep-all; }
.usage-plus th:first-child { text-align: left; padding-left: 16px; }
.usage-plus :is(th, td):last-child { padding-right: 16px; }
.usage-plus thead th { color: var(--up-muted); font-size: 11.5px; font-weight: 500; padding-block: 7px; background: var(--up-soft); }
.usage-plus thead th:nth-child(1) { width: 24%; }
.usage-plus thead th:nth-child(2) { width: 12%; }
.usage-plus thead th:nth-child(3), .usage-plus thead th:nth-child(4) { width: 15%; }
.usage-plus thead th:nth-child(5) { width: 19%; }
.usage-plus tbody tr { border-top: 1px solid var(--up-line-soft); }
.usage-plus tbody tr:hover { background: var(--up-soft); }
.usage-plus tbody th { font-weight: 600; font-size: 12.5px; }
.usage-plus .usage-plus-toggle { display: block; color: inherit; text-align: left; padding: 0; border: 0; font: inherit; overflow-wrap: anywhere; max-width: 100%; }
.usage-plus .usage-plus-toggle span { display: block; margin-top: 3px; font-size: 11.5px; font-weight: 500; color: var(--up-accent); }
.usage-plus .usage-plus-toggle span::before { content: '▸ '; }
.usage-plus .usage-plus-toggle[aria-expanded="true"] span::before { content: '▾ '; }
.usage-plus .usage-plus-provider { background: var(--up-soft); box-shadow: inset 2px 0 var(--up-accent); }
.usage-plus .usage-plus-provider th:first-child { padding-left: 24px; }
.usage-plus td { font-weight: 550; }
.usage-plus td p, .usage-plus tbody th p { font-weight: 400; font-size: 11.5px; color: var(--up-muted); margin-top: 3px; }
.usage-plus td:nth-child(5) > p:first-child { font-weight: 550; font-size: 12px; color: var(--up-text); margin-top: 0; }
.usage-plus .usage-plus-table-scroll:not([data-detailed]) .usage-plus-extra { display: none; }
.usage-plus .usage-plus-table-scroll[data-detailed] .usage-plus-brief { display: none; }
.usage-plus .usage-plus-empty { padding: 18px 12px; text-align: center; font-size: 12px; color: var(--up-muted); }
@container up-view (max-width: 755px) {
  .usage-plus .usage-plus-table-scroll .usage-plus-sr-mobile { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; }
  .usage-plus table, .usage-plus tbody { display: block; }
  .usage-plus tbody tr { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 12px; padding: 12px; }
  .usage-plus tbody tr:first-child { border: 0; }
  .usage-plus tbody tr > :is(td, th):nth-child(n) { padding: 0; min-width: 0; }
  .usage-plus tbody tr > :nth-child(odd) { text-align: left; }
  .usage-plus .usage-plus-mobile { position: static; clip-path: none; width: auto; height: auto; white-space: normal; }
}
@container up-view (min-width: 510px) and (max-width: 755px) {
  .usage-plus tbody tr { grid-template-columns: minmax(0, 1.3fr) repeat(2, minmax(0, 1fr)); }
  .usage-plus tbody tr > :is(td, th):nth-child(n) { text-align: right; }
  .usage-plus tbody tr > :is(td, th):nth-child(3n+1) { text-align: left; }
}
@container up-view (max-width: 420px) {
  .usage-plus .usage-plus-model-tools:has(input) { justify-content: space-between; width: 100%; }
}
.usage-plus [data-saved] { opacity: .68; }
.usage-plus .usage-plus-foot { padding-top: 12px; border-top: 1px solid var(--up-line-soft); font-size: 12px; color: var(--up-muted); line-height: 1.55; overflow-wrap: anywhere; }
.usage-plus .usage-plus-foot + .usage-plus-foot { margin-top: 12px; }
.usage-plus .usage-plus-foot summary { display: flex; gap: 4px 12px; align-items: center; cursor: pointer; list-style: none; min-height: 24px; }
.usage-plus .usage-plus-foot summary::-webkit-details-marker { display: none; }
.usage-plus .usage-plus-foot summary::after { content: ''; flex: 0 0 6px; height: 6px; border-bottom: 1.5px solid; border-right: 1.5px solid; transform: translateY(-2px) rotate(45deg); margin: 0 3px 0 auto; }
.usage-plus .usage-plus-foot details[open] summary::after { transform: translateY(1px) rotate(225deg); }
.usage-plus .usage-plus-foot summary strong { font-size: 13px; font-weight: 600; color: var(--up-text); }
.usage-plus .usage-plus-foot summary:hover { color: var(--up-text); }
.usage-plus .usage-plus-foot details[open] summary { margin-bottom: 8px; }
.usage-plus .usage-plus-foot p { margin-top: 5px; }
.usage-plus .usage-plus-sources { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 272px), 1fr)); gap: 4px 20px; margin-bottom: 8px; }
.usage-plus .usage-plus-source { display: flex; gap: 6px; justify-content: space-between; align-items: baseline; }
.usage-plus .usage-plus-source strong { font-weight: 500; color: var(--up-text); }
.usage-plus .usage-plus-source time { text-align: right; font-size: 11.5px; }
`;
class UsageBoundary extends React.Component {
  constructor(props) { super(props); this.state = { failed: false }; }
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed ? h('section', { role: 'alert', className: 'usage-plus' }, h('style', null, usageCSS),
      h('p', null, 'Usage+ could not display this page.'),
      h('button', { className: 'usage-plus-button', onClick: () => this.setState({ failed: false }) }, 'Try again')) : this.props.children;
  }
}
function QueryStatus({ title, query }) {
  const data = query.data;
  const failed = query.error || data?.status === 'error';
  const stale = data?.status === 'stale';
  // Saved numbers must always say so, whether or not fresh ones are on the way.
  const saved = data?.saved ? 'Showing saved data from ' + date(data.fetched_at) : null;
  if (saved && !failed) return h('div', { role: 'status', 'aria-live': 'polite', className: 'usage-plus-status usage-plus-warning' },
    `${title} · ${saved} · ${query.isFetching ? 'Refreshing…' : 'Out of date'}`);
  // Once data is healthy and settled, stay silent: caveats live in the notes at the bottom.
  if (!failed && !stale && !query.isLoading && !query.isFetching) return null;
  if (!failed && !stale && query.isFetching && data) return h('span', { className: 'usage-plus-sr', role: 'status' }, 'Refreshing ' + title);
  return h('div', { role: failed ? 'alert' : 'status', 'aria-live': 'polite', className: `usage-plus-status${failed || stale ? ' usage-plus-warning' : ''}` },
    `${title} · `,
    query.isLoading ? 'Loading…' : failed ? 'Request failed' : query.isFetching ? 'Refreshing…' : 'Out of date',
    failed || (stale && data.error) ? ` · ${String(query.error?.message || data?.error || 'Could not load data.')}` : '',
    saved ? ` · ${saved}, which is out of date` :
    (failed || stale) && data ? ' · Showing the last available data, which may be out of date' : '');
}
const providerNames = new Map([
  ['antigravity-oauth', 'Google Antigravity'], ['anthropic', 'Anthropic'], ['openai-codex', 'OpenAI Codex'],
  [googleUltra, 'Google AI Ultra'],
  ['nous', 'Nous'], ['opencode-go', 'OpenCode Go'], ['openrouter', 'OpenRouter'], ['google', 'Google'], ['openai', 'OpenAI'], ['deepseek', 'DeepSeek'],
  ['muse-code', 'Muse Code'], ['opengateway', 'OpenGateway']
]);
const quotaNames = new Map([
  ['Current session', 'Session'], ['Current week', 'Weekly'], ['Opus week', 'Opus weekly'],
  ['Sonnet week', 'Sonnet weekly'], ['API key quota', 'API key']
]);
const creditNames = new Set(['Subscription credits', 'Top-up credits', 'Rollover', 'Total usable', 'Credits balance', 'Balance']);
function resetMillis(value) {
  if (finite(value)) return new Date(value * 1000).getTime();
  // A period name, date alone or zone-less local time is not a reset instant.
  if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)$/i.test(value)) return NaN;
  return Date.parse(value);
}
function quotaRows(a) {
  const details = (Array.isArray(a.details) ? a.details : []).map(String);
  const renewal = details.find(line => line.startsWith('Renews: '))?.slice(8);
  const rows = (Array.isArray(a.windows) ? a.windows : []).filter(Boolean).map(w => {
    const renews = a.provider === 'nous' && w.label === 'Subscription' && !w.reset_at;
    // A prepaid balance measured against the amount its owner calls full. It never resets.
    const balance = a.provider === 'opengateway' && String(w.label).match(/^Balance (-?\$[\d,]+\.\d\d) of \$[\d,]+\.\d\d$/);
    if (balance) return { ...w, name: 'Balance', amount: balance[1], detail: w.label, at: NaN };
    const name = a.provider === googleUltra && w.label === 'Monthly allowance' ? 'Monthly (Hermes)' : quotaNames.get(w.label);
    return { ...w, name: name || String(w.label || 'Quota'),
      at: resetMillis(renews ? renewal : w.reset_at), renewal: renews };
  });
  // Hermes supplies balances as labelled details, even for accounts with no percentage windows.
  const notes = [];
  for (const line of details) {
    const credit = line.match(/^([^:]+): (-?(?:USD )?\$?-?\d[\d,]*(?:\.\d+)?|unlimited)(?: available)?$/);
    if (credit && creditNames.has(credit[1])) {
      if (credit[1] === 'Balance' && rows.some(row => row.name === 'Balance')) continue;
      const renews = credit[1] === 'Subscription credits';
      rows.push({ name: credit[1], amount: credit[2] === 'unlimited' ? 'Unlimited' : credit[2],
        at: renews ? resetMillis(renewal) : NaN, renewal: renews });
      continue;
    }
    const extra = line.match(/^Extra usage: (\d+\.\d+) \/ (\d+\.\d+) ([A-Z]{3})$/);
    if (a.provider === 'anthropic' && extra && finite(Number(extra[1])) && finite(Number(extra[2]))) {
      rows.push({ name: 'Extra usage', amount: number(Math.max(0, Number(extra[2]) - Number(extra[1]))) + ' ' + extra[3] });
    }
    const bank = line.match(/^You have (\d+) resets? banked\b/);
    if (a.provider === 'openai-codex' && bank) rows.push({ name: 'Banked resets', amount: bank[1] });
    notes.push(line);
  }
  return { ...a, name: providerNames.get(a.provider) || String(a.provider || 'Unknown provider'), rows, notes };
}
function countdown(ms) {
  if (ms <= 0) return 'Updating';
  if (ms <= 60000) return Math.ceil(ms / 1000) + 's';
  const minutes = Math.ceil(ms / 60000);
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor(minutes / 60) % 24;
  return [days && days + 'd', hours && hours + 'h', minutes % 60 && minutes % 60 + 'm'].filter(Boolean).join(' ');
}
// One local clock for all rows. Fetch only the account snapshot when a displayed window rolls over.
function useQuotaClock(accounts, fetchedAt, refresh) {
  const [, tick] = React.useReducer(n => n + 1, 0);
  const now = Date.now();
  const mounted = React.useRef(now);
  const refreshed = React.useRef(0);
  const collected = finite(fetchedAt) ? fetchedAt * 1000 : mounted.current;
  let next = Infinity, expired = 0, monthlyExpired = false;
  for (const account of accounts) {
    // A poll can finish just after the retained monthly reading rolls over.
    const readAt = account.provider === googleUltra && finite(account.fetched_at) ? account.fetched_at * 1000 : collected;
    for (const { at } of account.rows) {
      if (!finite(at)) continue;
      if (at <= now) {
        if (at > readAt) {
          expired = Math.max(expired, at);
          if (account.provider === googleUltra) monthlyExpired = true;
        }
        continue;
      }
      const left = at - now;
      const unit = left <= 60000 ? 1000 : 60000;
      next = Math.min(next, now + (left % unit || unit));
    }
  }
  React.useEffect(() => {
    // The page can open on a five-minute snapshot that predates a reset.
    if (refresh && expired > refreshed.current) {
      refreshed.current = expired;
      refresh(monthlyExpired ? 'explicit' : 'rollover');
    }
    if (!finite(next)) return;
    const timer = setTimeout(tick, Math.max(1, next - Date.now()));
    return () => clearTimeout(timer);
  }, [next, expired, monthlyExpired, refresh]);
  return now;
}
function QuotaLine({ provider, row: live, now, expanded, saved }) {
  // A saved reading says nothing about the period that began after its reset.
  const passed = saved && finite(live.at) && live.at <= now;
  const row = passed ? { ...live, amount: undefined, remaining_percent: null, used_percent: null } : live;
  const pct = row.remaining_percent;
  const known = finite(pct) && pct >= 0 && pct <= 100;
  const amount = row.amount || (known ? number(pct) + '%' : 'Unknown');
  const scope = row.scope === 'model' ? 'Per model' : 'Account-wide';
  const resetLabel = row.renewal ? 'Renews' : 'Resets';
  const exact = React.useMemo(() => finite(row.at) ? new Date(row.at).toLocaleString('en-US') : null, [row.at]);
  const label = passed ? 'Passed' : exact ? countdown(row.at - now) : row.amount && !row.renewal ? '—' : 'Unknown';
  const detail = expanded && [!row.amount && scope, finite(row.used_percent) && number(row.used_percent) + '% used',
    exact && resetLabel + ' ' + exact, row.detail && String(row.detail)].filter(Boolean).join(' · ');
  return h('div', { className: 'usage-plus-window' },
    h('div', { className: 'usage-plus-quota-line' },
      h('span', { title: row.amount ? undefined : scope }, row.name),
      h('div', { className: 'usage-plus-remaining' },
        known && h('progress', { value: pct, max: 100, 'data-low': pct <= 20 || undefined,
          'aria-label': provider + ' ' + row.name + ' remaining' }),
        h('span', { className: !known && !row.amount ? 'usage-plus-unknown' : undefined },
          h('span', { className: 'usage-plus-sr' }, 'Remaining '), amount)),
      exact ? h('time', { className: 'usage-plus-reset', dateTime: new Date(row.at).toISOString(),
        title: resetLabel + ' ' + exact, 'aria-label': resetLabel + ' in ' + label + ' · ' + exact }, label)
        : h('span', { className: 'usage-plus-unknown' }, h('span', { className: 'usage-plus-sr' }, resetLabel + ' '), label)),
    detail && h('div', { className: 'usage-plus-breakdown' }, detail));
}
function AccountQuotas({ data, refresh }) {
  const [expanded, setExpanded] = React.useState(false);
  const accounts = React.useMemo(() => (Array.isArray(data?.accounts) ? data.accounts : [])
    // One of several accounts stays listed when it fails, or it would look signed out.
    .filter(a => a?.status === 'ok' || a?.label).map(quotaRows), [data?.accounts]);
  const saved = data?.saved || undefined;
  // Only a fresh answer may ask for another one when a window rolls over.
  const now = useQuotaClock(accounts, data?.fetched_at, saved ? null : refresh);
  if (!accounts.length) return null;
  return h('section', { className: 'usage-plus-section', 'aria-label': 'Quotas', 'data-saved': saved },
    h('div', { className: 'usage-plus-section-title' }, h('h2', null, 'Quotas'),
      h('button', { type: 'button', className: 'usage-plus-more', 'aria-expanded': expanded,
        onClick: () => setExpanded(v => !v) }, 'Details')),
    h('div', { className: 'usage-plus-quotas' },
      h('div', { className: 'usage-plus-quota-head' }, h('span', null, 'Provider'),
        h('div', { className: 'usage-plus-quota-line' }, h('span', null, 'Quota'), h('span', null, 'Remaining'), h('span', null, 'Resets in'))),
      accounts.map((a, i) => h('article', { key: a.provider + '-' + i, className: 'usage-plus-account' },
        h('div', null, h('h3', null, a.name),
          a.label && h('p', { className: 'usage-plus-login' }, a.label,
            a.active && h('b', { title: 'New chats use this account' }, ' · Active'))),
        h('div', null, a.status !== 'ok' ? h('p', { className: 'usage-plus-unknown' }, 'Unavailable') : a.rows.length ? a.rows.map((row, j) =>
          h(QuotaLine, { key: j, provider: a.label ? a.name + ' ' + a.label : a.name, row, now, expanded, saved })) :
          a.notes.map((note, j) => h('p', { key: j }, note))),
        expanded && h('div', { className: 'usage-plus-breakdown' },
          h('p', null, [a.plan, a.source, a.fetched_at && 'Updated ' + date(a.fetched_at), a.reason].filter(Boolean).join(' · ')),
          !!a.rows.length && a.notes.map((note, j) => h('p', { key: j }, note)))))));
}
// Provider rows are priced independently. Combine their results only for display.
function modelGroups(rows) {
  const grouped = new Map();
  for (const row of rows) {
    const key = row.model_key ?? String(row.model).replace(/[\u200b\ufeff]/g, '').trim().toLowerCase();
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(row);
  }
  return Array.from(grouped, ([key, providers]) => ({
    key, providers, total: providers.length === 1 ? providers[0] : modelTotal(providers)
  })).sort((a, b) => (b.total.prompt_tokens + b.total.output_tokens) - (a.total.prompt_tokens + a.total.output_tokens));
}

function modelTotal(rows) {
  // Older agents only know per-provider sessions. Adding them could count a session twice.
  const total = { model: rows[0].model, sessions: rows[0].model_sessions };
  for (const field of ['api_calls', 'main_calls', 'aux_calls', 'input_tokens', 'output_tokens',
                       'reasoning_tokens', 'prompt_tokens', 'cache_read_tokens', 'cache_write_tokens',
                       'actual_cost_usd', 'estimated_cost_usd']) {
    total[field] = rows.every(row => finite(row[field])) ? rows.reduce((n, row) => n + row[field], 0) : null;
  }
  const priced = rows.filter(row => finite(row.api_value_usd));
  total.api_value_usd = priced.length ? priced.reduce((n, row) => n + row.api_value_usd, 0) : null;
  total.api_value_partial = priced.length > 0 && (priced.length < rows.length || priced.some(row => row.api_value_partial));
  const observed = total.cache_read_tokens > 0 || total.cache_write_tokens > 0;
  total.cache_hit_pct = observed && total.prompt_tokens > 0 ? 100 * total.cache_read_tokens / total.prompt_tokens : null;
  return total;
}

function UsageRow({ m, heading, detail, combined }) {
  const extra = content => h('p', { className: 'usage-plus-extra' }, content);
  const keyLabel = content => h('span', { className: 'usage-plus-sr usage-plus-mobile' }, content);
  const provider = m.provider || 'Unknown provider';
  const rate = priceBasis(m.pricing_basis) + (m.pricing_provider ? ' · ' + m.pricing_provider + '/' + m.pricing_model : '');
  return h('tr', { className: detail ? 'usage-plus-provider' : undefined },
    h('th', { scope: 'row' }, heading,
      !combined && !detail && h('p', { className: 'usage-plus-muted usage-plus-brief' }, providerNames.get(provider) || provider),
      !combined && extra(detail ? billingLabel(m) : provider + ' · ' + billingLabel(m)),
      Array.isArray(m.model_variants) && m.model_variants.length > 1 && extra('Variants · ' + m.model_variants.join(' · '))),
    h('td', null, keyLabel('Calls '), number(m.api_calls),
      h('p', null, combined && !finite(m.sessions) ? 'Sessions by provider' : 'Sessions ' + number(m.sessions)),
      extra('Main ' + number(m.main_calls) + ' · Aux ' + number(m.aux_calls))),
    h('td', null, 'In ' + number(m.input_tokens), h('p', null, 'Out ' + number(m.output_tokens)),
      extra('Reasoning ' + number(m.reasoning_tokens))),
    h('td', null, keyLabel('Hit rate '), finite(m.cache_hit_pct) ? number(m.cache_hit_pct) + '%' : 'Unreported',
      h('p', null, 'Read ' + number(m.cache_read_tokens)), extra('Write ' + number(m.cache_write_tokens)),
      extra('Prompt ' + number(m.prompt_tokens))),
    h('td', null, h('p', null, 'Billed ' + money(m.actual_cost_usd)),
      h('p', null, (m.api_value_partial ? 'Partial API ' : 'API ') + money(m.api_value_usd)),
      extra('Estimate ' + money(m.estimated_cost_usd)), !combined && extra(rate)),
    combined ? h('td', null, 'By provider') : h('td', null, ...speedCell(m)));
}

const ModelRows = React.memo(function ModelRows({ group }) {
  const [open, setOpen] = React.useState(false);
  const { total, providers } = group;
  if (providers.length === 1) return h(UsageRow, { m: total, heading: String(total.model) });
  const heading = h('button', { type: 'button', className: 'usage-plus-toggle', 'aria-expanded': open,
    onClick: () => setOpen(value => !value) },
    String(total.model), h('span', null, (open ? 'Hide ' : 'Show ') + number(providers.length) + ' providers'));
  return h(React.Fragment, null,
    h(UsageRow, { m: total, heading, combined: true }),
    open && providers.map(row => h(UsageRow, { key: row.provider, m: row, detail: true, heading: row.provider || 'Unknown' })));
});

const ModelTable = React.memo(function ModelTable({ groups, saved }) {
  const [detailed, setDetailed] = React.useState(false);
  const [search, setSearch] = React.useState('');
  const headers = ['Model / Provider', 'Calls', 'Tokens', 'Cache hit', 'USD', 'Avg speed'];
  const query = search.toLowerCase().trim();
  const matches = query ? groups.filter(group => group.providers.some(m =>
    [m.model, m.provider, providerNames.get(m.provider), ...(Array.isArray(m.model_variants) ? m.model_variants : [])]
      .some(v => v && String(v).toLowerCase().includes(query)))) : groups;
  return h('section', { className: 'usage-plus-section', 'aria-label': 'Model usage', 'data-saved': saved },
    h('div', { className: 'usage-plus-section-title' },
      h('h2', null, 'Model usage', h('span', { className: 'usage-plus-count' },
        (query ? number(matches.length) + ' / ' : '') + number(groups.length))),
      h('div', { className: 'usage-plus-model-tools' },
        (groups.length > 6 || !!search) && h('input', { className: 'usage-plus-search', type: 'search',
          'aria-label': 'Filter by model or provider', placeholder: 'Model or provider', value: search, onChange: e => setSearch(e.target.value) }),
        groups.length > 0 && h('button', { type: 'button', className: 'usage-plus-more', 'aria-expanded': detailed,
          onClick: () => setDetailed(v => !v) }, 'More metrics'))),
    h('div', { className: 'usage-plus-table-scroll', tabIndex: 0, role: 'region', 'aria-label': 'Usage by model',
      'data-detailed': detailed || undefined },
      matches.length > 0 ? h('table', null,
        h('caption', { className: 'usage-plus-sr' }, 'Usage by model for the selected period'),
        h('thead', { className: 'usage-plus-sr-mobile' }, h('tr', null, ...headers.map(v => h('th', { key: v, scope: 'col' }, v)))),
        h('tbody', null, matches.map(group => h(ModelRows, { key: group.key, group })))) :
        h('p', { className: 'usage-plus-empty', role: 'status' }, query ? 'No matching models.' : 'No models used in this period.')));
});

function PricingStatus({ data, groups, saved }) {
  if (!data) return null;
  const incomplete = m => !finite(m.api_value_usd) || m.api_value_partial;
  const unpriced = groups.filter(g => g.providers.some(incomplete));
  const show = unpriced.slice(0, 8).map(g => {
    const missing = g.providers.filter(incomplete).map(m => m.provider || 'Unknown');
    return missing.join(' · ') + '/' + g.total.model;
  }).join(', ');
  const sources = Object.entries(data.sources || {});
  const warnings = sources.filter(([, info]) => info.status !== 'ok' || info.stale);
  const current = sources.filter(([, info]) => info.status === 'ok' && !info.stale);
  const state = saved ? 'Saved' : data.stale || !data.price_count ? 'Out of date' : warnings.length ? 'Check sources' : 'Up to date';
  return h('section', { className: 'usage-plus-section usage-plus-foot', 'aria-label': 'Pricing' },
    h('details', null,
      h('summary', null, h('strong', null, 'Pricing'), h('span', null, number(data.price_count) + ' rates · ' + state)),
      h('div', { className: 'usage-plus-sources' },
        current.map(([name, info]) => h('div', { key: name, className: 'usage-plus-source' },
          h('strong', null, name + ' · ' + number(info.count)), h('time', null, date(info.checked_at))))),
      h('p', null, !groups.length ? 'No models to check.' : unpriced.length ?
        'Missing rates for ' + show + (unpriced.length > 8 ? ' and ' + number(unpriced.length - 8) + ' more' : '') :
        'All displayed models have published rates.'),
      data.notice && h('p', null, String(data.notice))),
    unpriced.length > 0 && h('p', { className: 'usage-plus-warning' }, 'Models missing rates · ' + number(unpriced.length)),
    warnings.map(([name, info]) => h('p', { key: name, className: 'usage-plus-warning' },
      name + ' · ' + (info.status === 'ok' ? 'Outdated rates' : info.count ? 'Refresh failed, using saved rates' : 'Refresh failed, no saved rates') +
      ' · ' + number(info.count) + ' rates · Last success ' + date(info.checked_at))));
}
function UsageNotes({ days, summary, accounts }) {
  const warnings = [...(Array.isArray(summary?.warnings) ? summary.warnings : []),
                    ...(Array.isArray(accounts?.warnings) ? accounts.warnings : [])];
  // Fold only routine explanations. A new or unexpected warning must remain visible.
  const needsAttention = msg => !/^(Usage includes sessions|API value uses|Speed uses|Provider quotas may|Quotas use the active|Totals cover sessions|Totals exclude activity)/.test(msg);
  return h('section', { className: 'usage-plus-section usage-plus-foot usage-plus-notes', 'aria-label': 'Usage notes' },
    warnings.filter(needsAttention).map((w, i) => h('p', { key: i, className: 'usage-plus-warning' }, String(w))),
    h('details', null, h('summary', null, h('strong', null, 'Usage notes'), h('span', null, 'Last ' + days + ' days')),
      h('p', null, 'Totals include the full lifetime of sessions started in the selected period. They may include later activity.'),
      h('p', null, 'Input excludes cached tokens. Prompt tokens include input, cache reads and cache writes. A missing cache field can appear as zero even if the request used the cache.'),
      h('p', null, 'Expand a model to compare providers. A session that uses multiple providers counts once in the model total.'),
      h('p', null, 'Hermes estimates cost per request. Provider balances cover the account unless marked per model.'),
      h('p', null, 'Speed is measured in output tokens per second, including the wait for the first token. Only calls recorded after installation contribute. Reference speeds use another route for the same model.'),
      summary?.fetched_at && h('p', null, 'Usage updated ' + date(summary.fetched_at)),
      accounts?.fetched_at && h('p', null, 'Quotas updated ' + date(accounts.fetched_at)),
      warnings.filter(w => !needsAttention(w)).map((w, i) => h('p', { key: i }, String(w)))),
    h('p', null, 'Session totals can span multiple days. API value excludes unpriced models. Actual charges appear under Billed, separate from credit balances. Older cache data may be incomplete.'));
}
function UsageView({ days, setDays, summary, accounts, refresh, refreshQuotas }) {
  const t = summary.data?.totals;
  const groups = React.useMemo(() => modelGroups(summary.data?.models || []), [summary.data?.models]);
  const saved = summary.data?.saved || undefined;
  const complete = t?.fully_priced_models ?? t?.priced_models;
  const count = t?.unique_models ?? t?.models;
  const metric = (name, value) => h('article', { className: 'usage-plus-metric' }, h('h2', null, name), h('strong', null, value));
  return h('section', { className: 'usage-plus', lang: 'en', 'aria-label': 'Usage+ analytics' }, h('style', null, usageCSS),
    h('header', { className: 'usage-plus-header' }, h('h1', null, 'Usage+', h('span', null, 'Overview')),
      h('div', { className: 'usage-plus-toolbar' },
        h('div', { role: 'group', 'aria-label': 'Usage period', className: 'usage-plus-periods' },
          ...[7, 30, 90].map(d => h('button', { key: d, type: 'button', title: 'Last ' + d + ' days',
            'aria-pressed': days === d, onClick: () => setDays(d) }, d + 'D'))),
        h('button', { type: 'button', className: 'usage-plus-button', disabled: summary.isFetching || accounts.isFetching, onClick: refresh },
          h('svg', { 'aria-hidden': true, width: 14, height: 14, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
            strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round' },
            h('path', { d: 'M20 10a8 8 0 1 0-1.3 7M20 4v6h-6' })), 'Refresh'))),
    h(QueryStatus, { title: 'Usage', query: summary }), h(QueryStatus, { title: 'Quotas', query: accounts }),
    t && h('div', { className: 'usage-plus-metrics', 'data-saved': saved },
      metric('API calls', number(t.api_calls)), metric('Input tokens', number(t.input_tokens)), metric('Output tokens', number(t.output_tokens)),
      metric(complete < count ? 'API value · partial' : 'API value', money(t.api_value_usd)),
      h('div', { className: 'usage-plus-summary-info' },
        h('span', null, 'Prompt ' + number(t.prompt_tokens) + ' · Cache reads ' + number(t.cache_read_tokens)),
        h('span', null, 'Priced ' + number(complete) + ' / ' + number(count) + ((t.unique_models == null ? ' model/provider pair' : ' model') + (count === 1 ? '' : 's'))))),
    h(AccountQuotas, { data: accounts.data, refresh: accounts.isFetching ? null : refreshQuotas }), summary.data ? h(ModelTable, { groups, saved }) : null,
    h(PricingStatus, { data: summary.data?.pricing, groups, saved }),
    h(UsageNotes, { days, summary: summary.data, accounts: accounts.data }));
}

// Each resource owns its generation, timer and in-flight request. A filter
// change clears data immediately; a late response cannot populate the new view.
function usePolling(path, interval) {
  const [state, setState] = React.useState({ path, data: undefined, error: null, isLoading: true, isFetching: true });
  const loader = React.useRef(null);
  React.useEffect(() => {
    let active = true;
    let inFlight = false;
    const quotas = path === '/accounts' ? quotaRequests() : null;
    let controller;
    let deadline;
    const reading = new AbortController();
    // Fill an empty page with the last saved answer while the worker runs. It
    // never replaces fresh data, whichever of the two arrives first.
    async function restore() {
      try {
        const data = savedSnapshot(await SDK.fetchJSON('/api/plugins/usage-plus' + savedPath(path), { signal: reading.signal }));
        if (active && data) setState(old => old.path === path && !old.data ? { ...old, data, isLoading: false } : old);
      } catch { /* The normal request reports its own errors. */ }
    }
    async function load(refresh = false) {
      if (!active || inFlight) return;
      inFlight = true;
      controller = new AbortController();
      setState(old => ({ path, data: old.path === path ? old.data : undefined, error: null, isLoading: old.path !== path || !old.data, isFetching: true }));
      try {
        const timeout = new Promise((_, reject) => {
          deadline = setTimeout(() => {
            reject(new Error('Request timed out. Try again.'));
            controller.abort();
          }, 45000);
        });
        const url = quotas ? quotas.path(refresh) : resourcePath(path, refresh);
        const request = SDK.fetchJSON('/api/plugins/usage-plus' + url, { signal: controller.signal });
        const snapshot = checkedSnapshot(await Promise.race([request, timeout]));
        if (active && !controller.signal.aborted) {
          const data = quotas ? quotas.accept(url, snapshot) : snapshot;
          setState({ path, data, error: null, isLoading: false, isFetching: false });
        }
      } catch (error) {
        if (active) setState(old => ({ ...old, error, isLoading: false, isFetching: false }));
      } finally { clearTimeout(deadline); inFlight = false; }
    }
    loader.current = load;
    void load();
    void restore();
    // Every poll starts a worker process. Skip the polls of a hidden tab and
    // catch up once when it is shown again, as the Desktop query client does.
    const page = typeof document === 'undefined' ? null : document;
    let missed = false;
    const timer = setInterval(() => {
      if (page?.visibilityState === 'hidden') { missed = true; return; }
      return load();
    }, interval);
    const resume = () => {
      if (!missed || page.visibilityState === 'hidden') return;
      missed = false;
      void load();
    };
    page?.addEventListener('visibilitychange', resume);
    return () => {
      active = false;
      clearInterval(timer);
      page?.removeEventListener('visibilitychange', resume);
      clearTimeout(deadline);
      controller?.abort();
      reading.abort();
      if (loader.current === load) loader.current = null;
    };
  }, [path, interval]);
  const refetch = React.useCallback((mode = 'explicit') => loader.current?.(mode), []);
  const current = state.path === path ? state : { data: undefined, error: null, isLoading: true, isFetching: true };
  return { ...current, refetch };
}
function DashboardUsage() {
  const [days, setDays] = React.useState(30);
  const summary = usePolling('/summary?days=' + days, 60000);
  const accounts = usePolling('/accounts', 300000);
  return h(UsageView, { days, setDays, summary, accounts, refreshQuotas: accounts.refetch, refresh: () => { void summary.refetch(); void accounts.refetch(); } });
}
function Page() { return h(UsageBoundary, null, h(DashboardUsage)); }
window.__HERMES_PLUGINS__.register('usage-plus', Page);
window.__HERMES_PLUGINS__.registerSlot('usage-plus', 'analytics:top', Page);
})();
