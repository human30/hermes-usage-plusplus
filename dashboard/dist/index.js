(function () {
'use strict';
const SDK = window.__HERMES_PLUGIN_SDK__;
const { React } = SDK;
// Kept dependency-free and mirrored in the dashboard IIFE; parity is tested.
const h = React.createElement;
function resourcePath(path, refresh) {
  return refresh ? path + (path.includes('?') ? '&' : '?') + 'refresh=true' : path;
}
function checkedSnapshot(data) {
  if (data?.status === 'error') throw new Error(String(data.error || '조회할 수 없습니다.'));
  if (!data || !['ok', 'stale'].includes(data.status)) throw new Error('잘못된 조회 응답입니다.');
  return data;
}
const finite = v => typeof v === 'number' && Number.isFinite(v);
const numberFormat = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 2 });
const moneyFormat = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 6 });
const number = v => finite(v) ? numberFormat.format(v) : '미확인';
const money = v => finite(v) ? `$${moneyFormat.format(v)}` : '미확인';
// Speed is shown only when measured. A same-model reference from another route is labelled as such.
const speedCell = m => !finite(m.avg_tps) ? ['속도 측정 없음'] : [`평균 ${number(m.avg_tps)} tokens/s`,
  h('p', null, `평균 요청 시간 ${number(m.avg_latency_s)}초`), h('p', null, `timing 표본 ${number(m.timing_samples)}`),
  m.timing_scope === 'mixed_reference' ? h('p', { className: 'usage-plus-muted' }, '참고값 · 여러 경로가 섞인 측정') :
  m.timing_scope === 'model_reference' ? h('p', { className: 'usage-plus-muted' }, '참고값: 같은 모델의 다른 경로 측정') : null];
const priceBasis = b => ({ route: '제공자 공식 카탈로그', provider_reference: '제공자 API 참조',
  multiple: '변형별 단가 합산', native_reference: '모델 공식 API' })[b] || '단가 미확인';
// One row per provider+model: every billing mode of that model is shown, never split apart.
const billingLabel = m => {
  const modes = (Array.isArray(m?.billing_modes) ? m.billing_modes : String(m?.billing_mode || '').split(','))
    .filter(v => typeof v === 'string' && v.trim()).map(v => v.trim());
  return modes.length ? modes.join(' · ') : '결제 방식 미확인';
};
const date = v => {
  if (v == null) return '미확인';
  const d = new Date(typeof v === 'number' ? v * 1000 : v);
  return Number.isNaN(d.getTime()) ? '미확인' : d.toLocaleString('ko-KR');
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
  padding: 24px 28px 40px; height: 100%; min-width: 0; overflow: auto; box-sizing: border-box;
  font-variant-numeric: tabular-nums; max-width: 1280px; margin: 0 auto;
}
.usage-plus h1, .usage-plus h2, .usage-plus h3, .usage-plus p { margin: 0; }
.usage-plus h1 { font-size: 20px; font-weight: 650; letter-spacing: -.02em; line-height: 1.3; }
.usage-plus h2 { font-size: 14px; font-weight: 650; line-height: 1.4; }
.usage-plus h3 { font-size: 14px; font-weight: 650; }
.usage-plus p + p { margin-top: 4px; }
.usage-plus .usage-plus-muted { color: var(--up-muted); font-size: 12px; }
.usage-plus .usage-plus-header { display: flex; align-items: center; justify-content: space-between; gap: 12px 24px; flex-wrap: wrap; margin-bottom: 16px; }
.usage-plus .usage-plus-header > p { flex-basis: 100%; max-width: 90ch; }
.usage-plus .usage-plus-toolbar { display: flex; flex-wrap: wrap; gap: 6px; }
.usage-plus button { color: var(--up-muted); background: transparent; border: 1px solid var(--up-line); border-radius: 6px; padding: 4px 11px; font: inherit; font-size: 12px; cursor: pointer; }
.usage-plus button:hover:not(:disabled) { color: var(--up-text); background: var(--up-soft); }
.usage-plus button[aria-pressed="true"] { color: var(--up-accent); border-color: var(--up-accent); background: color-mix(in srgb, var(--up-accent) 10%, transparent); font-weight: 600; }
.usage-plus button:disabled { opacity: .5; cursor: default; }
.usage-plus button:focus-visible, .usage-plus summary:focus-visible, .usage-plus .usage-plus-table-scroll:focus-visible { outline: 2px solid var(--up-accent); outline-offset: 2px; }
.usage-plus .usage-plus-status { color: var(--up-muted); font-size: 12px; overflow-wrap: anywhere; margin: 6px 0; }
.usage-plus .usage-plus-warning { color: var(--up-text); border-left: 2px solid var(--up-accent); padding-left: 10px; }
.usage-plus .usage-plus-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr)); gap: 14px 20px; }
.usage-plus .usage-plus-metrics { margin-top: 16px; }
.usage-plus .usage-plus-metric { min-width: 0; overflow-wrap: anywhere; background: var(--up-soft); border: 1px solid var(--up-line-soft); border-radius: 10px; padding: 16px 18px; }
.usage-plus .usage-plus-metric h2 { color: var(--up-muted); font-size: 12px; font-weight: 500; }
.usage-plus .usage-plus-metric > strong { display: block; font-size: 28px; font-weight: 650; letter-spacing: -.03em; line-height: 1.2; margin: 6px 0 10px; }
.usage-plus .usage-plus-metric p { color: var(--up-muted); font-size: 12px; }
.usage-plus .usage-plus-section { margin-top: 28px; min-width: 0; }
.usage-plus .usage-plus-section > h2 { margin-bottom: 12px; }
.usage-plus .usage-plus-section > .usage-plus-grid { margin-top: 12px; }
.usage-plus .usage-plus-notes { margin-top: 36px; padding-top: 20px; border-top: 1px solid var(--up-line-soft); }
.usage-plus .usage-plus-notes h2 { color: var(--up-muted); font-size: 13px; margin-bottom: 8px; }
.usage-plus .usage-plus-quota-title { display: flex; align-items: center; justify-content: space-between; margin-bottom: 9px; }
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
.usage-plus .usage-plus-quota-line {
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr) max(110px, 25%);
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
  .usage-plus .usage-plus-quota-line { column-gap: 8px; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 100px; }
  .usage-plus .usage-plus-remaining { gap: 6px; }
  .usage-plus .usage-plus-remaining > span { min-width: min(48px, 100%); }
}
@container up-quota (max-width: 340px) {
  .usage-plus .usage-plus-quota-line { grid-template-columns: minmax(0, 1fr) 50px min(38%, 90px); column-gap: 6px; }
  .usage-plus .usage-plus-window progress { display: none; }
}
.usage-plus .usage-plus-table-scroll { overflow-x: auto; border: 1px solid var(--up-line-soft); border-radius: 10px; }
.usage-plus table { border-collapse: collapse; width: 100%; font-size: 12px; }
.usage-plus caption { text-align: left; color: var(--up-muted); padding: 10px 16px; border-bottom: 1px solid var(--up-line-soft); background: var(--up-soft); }
.usage-plus th, .usage-plus td { text-align: left; vertical-align: top; padding: 13px 16px; border-bottom: 1px solid var(--up-line-soft); min-width: 140px; }
.usage-plus tbody tr:last-child th, .usage-plus tbody tr:last-child td { border-bottom: none; }
.usage-plus tbody tr:hover { background: var(--up-soft); }
.usage-plus thead th { color: var(--up-muted); font-size: 11px; font-weight: 600; padding-top: 9px; padding-bottom: 9px; white-space: nowrap; background: var(--up-soft); border-bottom: 1px solid var(--up-line); }
.usage-plus th:first-child { padding-left: 16px; min-width: 170px; max-width: 260px; overflow-wrap: anywhere; }
.usage-plus tbody th { font-weight: 600; font-size: 13px; }
.usage-plus .usage-plus-toggle { display: block; color: inherit; text-align: left; padding: 0; border: none; font: inherit; overflow-wrap: anywhere; }
.usage-plus .usage-plus-toggle span { display: block; margin-top: 5px; font-size: 12px; font-weight: 500; color: var(--up-accent); }
.usage-plus .usage-plus-toggle span::before { content: '▸ '; }
.usage-plus .usage-plus-toggle[aria-expanded="true"] span::before { content: '▾ '; }
.usage-plus .usage-plus-provider { background: var(--up-soft); }
.usage-plus .usage-plus-provider th:first-child { padding-left: 30px; box-shadow: inset 3px 0 var(--up-accent); }
.usage-plus tbody th p { font-weight: 400; margin-top: 3px; }
.usage-plus td { font-weight: 600; font-size: 12.5px; color: var(--up-text); }
.usage-plus td > p { font-weight: 400; font-size: 11.5px; color: var(--up-muted); margin-top: 3px; }
.usage-plus td > p:first-child { font-weight: 600; font-size: 12.5px; color: var(--up-text); margin-top: 0; }
.usage-plus .usage-plus-note { margin-top: 10px; max-width: 100ch; }
.usage-plus summary { cursor: pointer; width: fit-content; }
.usage-plus details > p { margin-top: 6px; }
@media (max-width: 600px) { .usage-plus { padding: 16px; } .usage-plus h1 { font-size: 18px; } }
`;
class UsageBoundary extends React.Component {
  constructor(props) { super(props); this.state = { failed: false }; }
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed ? h('section', { role: 'alert', className: 'usage-plus' }, h('style', null, usageCSS),
      h('p', null, 'Usage+ 화면을 표시하지 못했습니다. 다른 화면에는 영향을 주지 않습니다.'),
      h('button', { className: 'usage-plus-button', onClick: () => this.setState({ failed: false }) }, '화면 다시 시도')) : this.props.children;
  }
}
function QueryStatus({ title, query }) {
  const data = query.data;
  const failed = query.error || data?.status === 'error';
  const stale = data?.status === 'stale';
  // Once data is healthy and settled, stay silent: caveats live in the notes at the bottom.
  if (!failed && !stale && !query.isLoading && !query.isFetching) return null;
  return h('div', { role: failed ? 'alert' : 'status', 'aria-live': 'polite', className: `usage-plus-status${failed || stale ? ' usage-plus-warning' : ''}` },
    `${title}: `,
    query.isLoading ? '불러오는 중…' : failed ? '조회 오류' : query.isFetching ? '새로고침 중…' : '오래된 데이터',
    failed || (stale && data.error) ? ` · ${String(query.error?.message || data?.error || '조회할 수 없습니다.')}` : '',
    (failed || stale) && data ? ' · 마지막 데이터 표시 (오래된 데이터일 수 있음)' : '');
}
const providerNames = new Map([
  ['antigravity-oauth', 'Google Antigravity'], ['anthropic', 'Anthropic'], ['openai-codex', 'OpenAI Codex'],
  ['nous', 'Nous'], ['opencode-go', 'OpenCode Go'], ['openrouter', 'OpenRouter']
]);
const quotaNames = new Map([
  ['Current session', '세션'], ['Session', '세션'], ['Current week', '주간'], ['Weekly', '주간'],
  ['Opus week', 'Opus 주간'], ['Sonnet week', 'Sonnet 주간'], ['Monthly', '월간'],
  ['Rolling window', '이동 한도'], ['Subscription', '구독'], ['API key quota', 'API 키']
]);
const creditNames = new Map([
  ['Subscription credits', '구독 크레딧'], ['Top-up credits', '충전 크레딧'], ['Rollover', '이월 크레딧'],
  ['Total usable', '사용 가능 합계'], ['Credits balance', '크레딧 잔액'],
  ['제공자 크레딧 잔액', '크레딧 잔액'], ['제공자 선불 크레딧 잔액', '선불 크레딧']
]);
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
    return { ...w, name: quotaNames.get(w.label) || String(w.label || '한도').replace(/ 한도 \(현재 계정\)$/, ''),
      at: resetMillis(renews ? renewal : w.reset_at), renewal: renews };
  });
  // Hermes supplies balances as labelled details, even for accounts with no percentage windows.
  const notes = [];
  for (const line of details) {
    const credit = line.match(/^([^:]+): ((?:USD )?\$?-?\d[\d,]*(?:\.\d+)?|unlimited)$/);
    if (credit && creditNames.has(credit[1])) {
      const renews = credit[1] === 'Subscription credits';
      rows.push({ name: creditNames.get(credit[1]), amount: credit[2] === 'unlimited' ? '무제한' : credit[2],
        at: renews ? resetMillis(renewal) : NaN, renewal: renews });
      continue;
    }
    const extra = line.match(/^Extra usage: (\d+\.\d+) \/ (\d+\.\d+) ([A-Z]{3})$/);
    if (a.provider === 'anthropic' && extra && finite(Number(extra[1])) && finite(Number(extra[2]))) {
      rows.push({ name: '추가 사용', amount: number(Math.max(0, Number(extra[2]) - Number(extra[1]))) + ' ' + extra[3] });
    }
    const bank = line.match(/^You have (\d+) resets? banked\b/);
    if (a.provider === 'openai-codex' && bank) rows.push({ name: '추가 초기화', amount: bank[1] + '회' });
    notes.push(line);
  }
  return { ...a, name: providerNames.get(a.provider) || String(a.provider || '제공자 미확인'), rows, notes };
}
function countdown(ms) {
  if (ms <= 0) return '갱신 대기';
  if (ms <= 60000) return Math.ceil(ms / 1000) + '초';
  const minutes = Math.ceil(ms / 60000);
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor(minutes / 60) % 24;
  return [days && days + '일', hours && hours + '시간', minutes % 60 && minutes % 60 + '분'].filter(Boolean).join(' ');
}
// One local clock for all rows. Fetch only the account snapshot when a displayed window rolls over.
function useQuotaClock(accounts, refresh) {
  const [, tick] = React.useReducer(n => n + 1, 0);
  const now = Date.now();
  let next = Infinity, firstReset = Infinity;
  for (const account of accounts) {
    for (const { at } of account.rows) {
      if (!(at > now)) continue;
      const left = at - now;
      const unit = left <= 60000 ? 1000 : 60000;
      next = Math.min(next, now + (left % unit || unit));
      firstReset = Math.min(firstReset, at);
    }
  }
  React.useEffect(() => {
    if (!finite(next)) return;
    const timer = setTimeout(() => {
      tick();
      if (Date.now() >= firstReset) refresh();
    }, Math.max(1, next - Date.now()));
    return () => clearTimeout(timer);
  }, [next, firstReset, refresh]);
  return now;
}
function QuotaLine({ provider, row, now, expanded }) {
  const pct = row.remaining_percent;
  const known = finite(pct) && pct >= 0 && pct <= 100;
  const amount = row.amount || (known ? number(pct) + '%' : '미확인');
  const scope = row.scope === 'model' ? '모델 범위' : '계정 공유 범위';
  const resetLabel = row.renewal ? '갱신' : '초기화';
  const exact = React.useMemo(() => finite(row.at) ? new Date(row.at).toLocaleString('ko-KR') : null, [row.at]);
  const label = exact ? countdown(row.at - now) : row.amount && !row.renewal ? '—' : '미확인';
  const detail = expanded && [!row.amount && scope, finite(row.used_percent) && '사용 ' + number(row.used_percent) + '%',
    exact && resetLabel + ' ' + exact, row.detail && String(row.detail)].filter(Boolean).join(' · ');
  return h('div', { className: 'usage-plus-window' },
    h('div', { className: 'usage-plus-quota-line' },
      h('span', { title: row.amount ? undefined : scope }, row.name),
      h('div', { className: 'usage-plus-remaining' },
        known && h('progress', { value: pct, max: 100, 'data-low': pct <= 20 || undefined,
          'aria-label': provider + ' ' + row.name + ' 잔여량' }),
        h('span', { className: !known && !row.amount ? 'usage-plus-unknown' : undefined },
          h('span', { className: 'usage-plus-sr' }, '잔여 '), amount)),
      exact ? h('time', { className: 'usage-plus-reset', dateTime: new Date(row.at).toISOString(),
        title: resetLabel + ' ' + exact, 'aria-label': resetLabel + '까지 ' + label + ' · ' + exact }, label)
        : h('span', { className: 'usage-plus-unknown' }, h('span', { className: 'usage-plus-sr' }, resetLabel + ': '), label)),
    detail && h('div', { className: 'usage-plus-breakdown' }, detail));
}
function AccountQuotas({ data, refresh }) {
  const [expanded, setExpanded] = React.useState(false);
  const accounts = React.useMemo(() => (Array.isArray(data?.accounts) ? data.accounts : [])
    .filter(a => a?.status === 'ok').map(quotaRows), [data?.accounts]);
  const now = useQuotaClock(accounts, refresh);
  if (!accounts.length) return null;
  return h('section', { className: 'usage-plus-section', 'aria-label': '계정 한도' },
    h('div', { className: 'usage-plus-quota-title' }, h('h2', null, '계정 한도'),
      h('button', { type: 'button', className: 'usage-plus-more', 'aria-expanded': expanded,
        onClick: () => setExpanded(v => !v) }, '상세 정보')),
    h('div', { className: 'usage-plus-quotas' },
      h('div', { className: 'usage-plus-quota-head', 'aria-hidden': true }, h('span', null, '제공자'),
        h('div', { className: 'usage-plus-quota-line' }, h('span', null, '한도'), h('span', null, '잔여량'), h('span', null, '초기화까지'))),
      accounts.map((a, i) => h('article', { key: a.provider + '-' + i, className: 'usage-plus-account' },
        h('h3', null, a.name),
        h('div', null, a.rows.length ? a.rows.map((row, j) =>
          h(QuotaLine, { key: j, provider: a.name, row, now, expanded })) :
          a.notes.map((note, j) => h('p', { key: j }, note))),
        expanded && h('div', { className: 'usage-plus-breakdown' },
          h('p', null, [a.plan, a.source, a.fetched_at && '수집 ' + date(a.fetched_at), a.reason].filter(Boolean).join(' · ')),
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
  return h('tr', { className: detail ? 'usage-plus-provider' : undefined },
    h('th', { scope: 'row' }, heading,
      !combined ? h('p', { className: 'usage-plus-muted' }, detail ? billingLabel(m) : `${m.provider || '미확인'} · ${billingLabel(m)}`) : null,
      Array.isArray(m.model_variants) && m.model_variants.length > 1
        ? h('p', { className: 'usage-plus-muted' }, `변형 통합: ${m.model_variants.join(' · ')}`) : null),
    h('td', null, `API 호출 ${number(m.api_calls)}`, h('p', null, `main ${number(m.main_calls)} / aux ${number(m.aux_calls)}`),
      h('p', null, combined && !finite(m.sessions) ? '세션은 제공자별로 표시' : `세션 ${number(m.sessions)}`)),
    h('td', null, `입력 ${number(m.input_tokens)}`, h('p', null, `출력 ${number(m.output_tokens)}`), h('p', null, `reasoning ${number(m.reasoning_tokens)}`)),
    h('td', null, `캐시 읽기 ${number(m.cache_read_tokens)}`, h('p', null, `캐시 쓰기 ${number(m.cache_write_tokens)}`), h('p', null, `prompt ${number(m.prompt_tokens)}`),
      h('p', null, `적중률 ${finite(m.cache_hit_pct) ? number(m.cache_hit_pct) + '%' : '미보고 / 미확인'}`)),
    h('td', null, h('p', null, `실제 청구 ${money(m.actual_cost_usd)}`), h('p', null, `API 환산${m.api_value_partial ? ' 부분 합계' : ''} ${money(m.api_value_usd)}`),
      h('p', { className: 'usage-plus-muted' }, `추정 비용 (실제 청구 아님) ${money(m.estimated_cost_usd)}`),
      !combined ? h('p', { className: 'usage-plus-muted' }, `단가 기준 ${priceBasis(m.pricing_basis)}${m.pricing_provider ? ` · ${m.pricing_provider}/${m.pricing_model}` : ''}`) : null),
    combined ? h('td', null, '제공자별로 표시') : h('td', null, ...speedCell(m)));
}

function ModelRows({ group }) {
  const [open, setOpen] = React.useState(false);
  const { total, providers } = group;
  if (providers.length === 1) return h(UsageRow, { m: total, heading: String(total.model) });
  const heading = h('button', { type: 'button', className: 'usage-plus-toggle', 'aria-expanded': open,
    onClick: () => setOpen(value => !value) },
    String(total.model), h('span', null, `제공자 ${number(providers.length)}곳 ${open ? '접기' : '펼치기'}`));
  return h(React.Fragment, null,
    h(UsageRow, { m: total, heading, combined: true }),
    open && providers.map(row => h(UsageRow, { key: row.provider, m: row, detail: true, heading: row.provider || '미확인' })));
}

const ModelTable = React.memo(function ModelTable({ groups }) {
  const headers = ['모델 / 제공자', '호출 / 세션', '입력·출력 tokens', '캐시 / prompt tokens', '금액 (USD)', '요청 속도 / 시간'];
  return h('section', { className: 'usage-plus-section', 'aria-label': '모델별 사용량' }, h('h2', null, '모델별 사용량'),
    h('div', { className: 'usage-plus-table-scroll', tabIndex: 0, role: 'region', 'aria-label': '모델 표 가로 스크롤' },
      h('table', null,
        h('caption', null, '모델별 사용량 (기간 내 누적)'),
        h('thead', null, h('tr', null, ...headers.map(v => h('th', { key: v, scope: 'col' }, v)))),
        h('tbody', null, groups.map(group => h(ModelRows, { key: group.key, group }))))),
    !groups.length ? h('p', null, '선택한 기간에 표시할 모델이 없습니다.') : null);
});
function PricingStatus({ data, groups }) {
  if (!data) return null;
  const incomplete = m => !finite(m.api_value_usd) || m.api_value_partial;
  const unpriced = groups.filter(g => g.providers.some(incomplete));
  const show = unpriced.slice(0, 8).map(g => {
    const missing = g.providers.filter(incomplete).map(m => m.provider || '제공자 미확인');
    return `${missing.join(' · ')}/${g.total.model}`;
  }).join(', ');
  return h('section', { className: 'usage-plus-section', 'aria-label': '공식 가격 자동 갱신' },
    h('h2', null, '공식 가격 자동 갱신'),
    h('p', null, `저장 가격 ${number(data.price_count)}개 · ${data.stale || !data.price_count ? '가격 오래됨 / 미확인' : '가격 최신'}`),
    h('p', { className: unpriced.length ? 'usage-plus-warning' : 'usage-plus-muted' },
      !groups.length ? '가격을 대조할 모델이 없습니다.' : unpriced.length ? `가격 미확인 모델 ${number(unpriced.length)}개: ${show}${unpriced.length > 8 ? ` 외 ${number(unpriced.length - 8)}개` : ''}`
        : `가격 표기 완료 · 이 화면의 모델 ${number(groups.length)}개 모두 공식 단가가 있습니다.`),
    ...Object.entries(data.sources || {}).map(([name, info]) => h('p', { key: name, className: info.status !== 'ok' || info.stale ? 'usage-plus-warning' : 'usage-plus-muted' },
      `${name}: ${info.status === 'ok' ? '정상' : info.count ? '갱신 실패 — 마지막 정상 단가 유지' : '갱신 실패 — 저장 단가 없음'} · ${number(info.count)}개 · 마지막 정상 확인 ${date(info.checked_at)}${info.stale ? ' · 가격 오래됨' : ''}`)),
    data.notice ? h('p', { className: 'usage-plus-muted' }, String(data.notice)) : null);
}
function UsageNotes({ days, summary, accounts }) {
  const warnings = [...(Array.isArray(summary?.warnings) ? summary.warnings : []),
                    ...(Array.isArray(accounts?.warnings) ? accounts.warnings : [])];
  return h('section', { className: 'usage-plus-section usage-plus-notes', 'aria-label': '안내 및 참고사항' }, h('h2', null, '안내 및 참고사항'),
    h('p', { className: 'usage-plus-muted' }, `최근 ${days}일 안에 시작한 세션의 전체 생애 누적 사용량입니다 (session_started_at 기준). 정확한 일별 지출이 아닙니다. 기간 밖에서 발생한 해당 세션의 사용량도 포함됩니다.`),
    h('p', { className: 'usage-plus-muted' }, '입력 tokens는 캐시 제외 · prompt tokens는 입력 + 캐시 읽기 + 캐시 쓰기. 과거 캐시 0은 미보고일 수 있으며 0% 적중의 증거가 아닙니다.'),
    h('p', { className: 'usage-plus-muted' }, '같은 모델은 한 행에 합산합니다. 여러 제공자를 사용한 모델을 펼치면 제공자별 결제 방식, 단가와 속도를 볼 수 있습니다. 같은 세션이 여러 제공자를 사용해도 모델 합계에서는 한 번만 셉니다.'),
    h('p', { className: 'usage-plus-muted' }, 'API 환산은 가격 스냅샷 기준이며 실제 청구액이 아닙니다. 미확인 모델 비용은 합산하지 않습니다.'),
    h('p', { className: 'usage-plus-muted' }, '계정 잔액·크레딧은 제공자가 전달한 값이며, 실제 청구 합계나 API 환산액이 아닙니다. 모델 범위와 계정 공유 한도를 구분합니다.'),
    h('details', { className: 'usage-plus-note usage-plus-muted' }, h('summary', null, '요청 속도와 표본 안내'), h('p', null, 'provider/model 전체 속도 (billing mode 공통 표본) = 출력 tokens / 전체 API 요청 시간 (first-token latency 포함). 순수 decode tokens/s가 아닙니다. timing 표본은 새로 수집한 요청에만 있습니다.')),
    summary?.fetched_at ? h('p', { className: 'usage-plus-muted' }, `사용량 수집 시각 ${date(summary.fetched_at)}${summary.period_days ? ` · 최근 ${summary.period_days}일` : ''}`) : null,
    accounts?.fetched_at ? h('p', { className: 'usage-plus-muted' }, `계정 수집 시각 ${date(accounts.fetched_at)}`) : null,
    ...warnings.map((w, i) => h('p', { key: `warning-${i}`, className: 'usage-plus-muted' }, String(w))));
}
function UsageView({ days, setDays, summary, accounts, refresh, refreshQuotas }) {
  const t = summary.data?.totals;
  const groups = React.useMemo(() => modelGroups(summary.data?.models || []), [summary.data?.models]);
  const complete = t?.fully_priced_models ?? t?.priced_models;
  const count = t?.unique_models ?? t?.models;
  return h('section', { className: 'usage-plus', 'aria-label': 'Usage+ 사용량 분석' }, h('style', null, usageCSS),
    h('header', { className: 'usage-plus-header' }, h('h1', null, 'Usage+ · 사용량과 계정 한도'),
      h('div', { role: 'group', 'aria-label': '기간 선택', className: 'usage-plus-toolbar' },
        ...[7, 30, 90].map(d => h('button', { key: d, type: 'button', 'aria-pressed': days === d, onClick: () => setDays(d) }, `${d}일`)),
        h('button', { type: 'button', className: 'usage-plus-button', disabled: summary.isFetching || accounts.isFetching, onClick: refresh }, '새로고침'))),
    h(QueryStatus, { title: '사용량', query: summary }), h(QueryStatus, { title: '계정', query: accounts }),
    t ? h('div', { className: 'usage-plus-grid usage-plus-metrics' },
      h('article', { className: 'usage-plus-metric' }, h('h2', null, 'API 호출'), h('strong', null, number(t.api_calls)), h('p', null, `입력 (캐시 제외) ${number(t.input_tokens)} · 출력 ${number(t.output_tokens)}`), h('p', null, `prompt ${number(t.prompt_tokens)} · 캐시 읽기 ${number(t.cache_read_tokens)}`)),
      h('article', { className: 'usage-plus-metric' }, h('h2', null, `API 환산 ${complete < count ? '부분 합계' : '합계'}`), h('strong', null, money(t.api_value_usd)), h('p', null, `가격 적용 ${number(complete)} / ${number(count)} ${t.unique_models == null ? '모델·제공자 조합' : '모델'}`))) : null,
    h(AccountQuotas, { data: accounts.data, refresh: refreshQuotas }), summary.data ? h(ModelTable, { groups }) : null,
    h(PricingStatus, { data: summary.data?.pricing, groups }),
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
    let controller;
    let deadline;
    async function load(refresh = false) {
      if (!active || inFlight) return;
      inFlight = true;
      controller = new AbortController();
      setState(old => ({ path, data: old.path === path ? old.data : undefined, error: null, isLoading: old.path !== path || !old.data, isFetching: true }));
      try {
        const timeout = new Promise((_, reject) => {
          deadline = setTimeout(() => {
            reject(new Error('조회 시간이 초과되었습니다. 다시 시도하세요.'));
            controller.abort();
          }, 45000);
        });
        const request = SDK.fetchJSON('/api/plugins/usage-plus' + resourcePath(path, refresh), { signal: controller.signal });
        const data = checkedSnapshot(await Promise.race([request, timeout]));
        if (active && !controller.signal.aborted) setState({ path, data, error: null, isLoading: false, isFetching: false });
      } catch (error) {
        if (active) setState(old => ({ ...old, error, isLoading: false, isFetching: false }));
      } finally { clearTimeout(deadline); inFlight = false; }
    }
    loader.current = load;
    void load();
    const timer = setInterval(load, interval);
    return () => {
      active = false;
      clearInterval(timer);
      clearTimeout(deadline);
      controller?.abort();
      if (loader.current === load) loader.current = null;
    };
  }, [path, interval]);
  const refetch = React.useCallback(() => loader.current?.(true), []);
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
