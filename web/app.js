'use strict';
(() => {
  const el = id => document.getElementById(id);
  const tz = 'America/Toronto';
  const day = new Intl.DateTimeFormat('en-US', {
    year: 'numeric', month: 'short', day: 'numeric', timeZone: tz
  });
  const hour = new Intl.DateTimeFormat('en-US', {hour: 'numeric', minute: '2-digit', timeZone: tz});
  const isoDay = new Intl.DateTimeFormat('sv-SE', {
    year: 'numeric', month: '2-digit', day: '2-digit', timeZone: tz
  });
  const states = ['All', 'Buy', 'Watch', 'Skip'];
  const size = 8;
  let updatesOnly = false;
  let data, publishers, selected = 'All', visible = size;
  const isDay = value => /^\d{4}-\d{2}-\d{2}$/.test(value);
  function stamp(value) {
    if (!value) return 'Date unavailable';
    const date = new Date(isDay(value) ? value + 'T12:00:00Z' : value);
    if (Number.isNaN(date.getTime())) return 'Date unavailable';
    return day.format(date) + (isDay(value) ? '' : ' · ' + hour.format(date));
  }
  function make(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  }
  function external(label, raw) {
    try {
      const url = new URL(raw);
      if (url.protocol === 'https:' && !url.username && !url.password && !url.port &&
          /^[a-z0-9.-]+\.[a-z]{2,}$/i.test(url.hostname) && !url.hostname.endsWith('.local')) {
        const a = make('a', 'external', label);
        a.href = url.href;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        return a;
      }
    } catch { /* Leave the attribution as plain text when the URL is invalid. */ }
    return make('span', '', label);
  }
  function listLinks(items) {
    const box = make('div', 'links');
    for (const item of items || []) box.append(external(item.label, item.url));
    if (!box.children.length) box.append(make('span', 'meta', 'No source attached'));
    return box;
  }
  function badge(value) {
    const text = states.slice(1).includes(value) ? value : 'Review';
    return make('span', 'badge ' + text.toLowerCase(), text);
  }
  function money(value, currency) {
    if (!Number.isFinite(value)) return '—';
    return (currency === 'CAD' ? 'C$' : currency === 'USD' ? 'US$' : currency + ' ') +
      value.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  }
  function note(heading, value) {
    const block = make('div', 'note');
    block.append(make('h4', '', heading), make('p', '', value));
    return block;
  }
  function signalLine(event, tags) {
    const node = make('li', 'event');
    const source = publishers.get(event.source);
    const meta = make('div', 'event-meta');
    meta.append(make('span', 'signal-kind', source?.kind || 'Publication'),
      make('span', 'meta', stamp(event.published || event.firstSeen)));
    const title = external(event.title, event.url);
    title.classList.add('event-link');
    const host = title.hostname?.replace(/^www\./, '');
    const via = host && event.source === 'pulse' ? host + ' via ' : '';
    const provenance = make('p', 'meta', via + (source?.name || event.source) +
      ' · First seen ' + stamp(event.firstSeen));
    if (!event.published) provenance.append(' · Publication time unknown');
    node.append(meta, title, provenance);
    if (event.source === 'pulse' && event.pulseReview) {
      const insight = make('p', 'pulse-reading', event.pulseReview.implication);
      const credit = make('span', 'meta');
      credit.append(external('Pulse AI Market', 'https://johnson-lee-v0.github.io/ai-news/'),
        ' · Reviewed ' + stamp(event.pulseReview.at));
      insight.append(credit);
      node.append(insight);
    }
    if (tags && event.tickers.length) {
      const links = make('div', 'tickers');
      for (const symbol of event.tickers) {
        if (!data.companies.some(c => c.ticker === symbol)) continue;
        const a = make('a', 'ticker-link', symbol);
        a.href = '#review-' + encodeURIComponent(symbol);
        links.append(a);
      }
      if (links.children.length) node.append(links);
    }
    return node;
  }
  function recent(c) {
    return data.events.filter(e => {
      if (!e.tickers.includes(c.ticker) || !e.published) return false;
      const date = new Date(e.published);
      if (!Number.isFinite(date.getTime())) return false;
      const key = isDay(e.published) ? e.published : isoDay.format(date);
      return key > c.reviewDate;
    });
  }
  function history(c) {
    const revisions = make('ol', 'timeline');
    const records = [c, ...(c.history || []).slice().sort((a,b) => Date.parse(b.date) - Date.parse(a.date))];
    const dates = new Set();
    for (const h of records) {
      const date = h.date || h.reviewDate;
      const key = [date, h.headline, h.decision, h.target].join('|');
      if (dates.has(key)) continue;
      dates.add(key);
      const row = make('li');
      row.append(make('p', 'meta', stamp(date) + ' · ' + h.reviewer));
      const signal = make('p', 'revision');
      signal.append(badge(h.decision), h.headline);
      row.append(signal, make('p', 'meta', '12-month target ' + money(h.target, c.currency)));
      if (h !== c) row.append(listLinks([h.origin, ...(h.evidence || [])].filter(Boolean)));
      revisions.append(row);
    }
    const section = make('details', 'revisions');
    section.append(make('summary', '', 'Review history (' + dates.size + ')'), revisions);
    return section;
  }
  function card(c) {
    const box = make('details', 'review');
    box.id = 'review-' + c.ticker;
    const summary = make('summary', 'card-top');
    const names = make('span', 'names');
    names.append(make('strong', 'symbol', c.ticker));
    if (c.company !== c.ticker) names.append(make('span', 'company', c.company));
    names.append(badge(c.decision));
    const headline = make('span', 'headline', c.headline);
    const details = make('span', 'details-row');
    details.append(make('span', 'theme', c.theme), make('span', 'meta', 'Reviewed ' + stamp(c.reviewDate)));
    const stats = make('span', 'metrics');
    for (const [label, value, estimate] of [['Close · ' + stamp(c.priceDate), c.price, false], ['12-month target', c.target, true], ['Blind estimate', c.blind, true]]) {
      const pair = make('span', 'metric');
      const amount = make('span', 'amount');
      amount.append(make('strong', '', money(value, c.currency)));
      if (estimate && Number.isFinite(value) && c.price > 0) {
        const change = (value / c.price - 1) * 100;
        const delta = make('span', 'delta', (change > 0 ? '+' : '') + change.toFixed(1) + '%');
        delta.title = 'Estimate compared with the dated close';
        amount.append(delta);
      }
      pair.append(make('span', 'meta', label), amount);
      stats.append(pair);
    }
    const attribution = make('span', 'attribution');
    attribution.append(make('span', '', 'Idea · ' + c.origin.label), make('span', '', 'Review · ' + c.reviewer));
    const updates = recent(c);
    if (updates.length) details.append(make('span', 'flag', updates.length + (updates.length === 1 ? ' later signal' : ' later signals')));
    const arrow = make('span', 'chevron');
    arrow.setAttribute('aria-hidden', 'true');
    summary.append(names, details, headline, stats, attribution, arrow);
    const body = make('div', 'dossier');
    if (updates.length) {
      const later = make('div', 'later');
      later.append(make('h4', '', 'New since this review'), make('p', 'meta', 'The Scout decision predates these items. They are pending a new company review.'));
      const stream = make('ol', 'substream');
      for (const event of updates.slice(0, 4)) stream.append(signalLine(event, false));
      later.append(stream);
      if (updates.length > 4) {
        const more = make('button', 'text-button', 'Show all ' + updates.length + ' signals');
        more.type = 'button';
        more.addEventListener('click', () => {
          for (const event of updates.slice(4)) stream.append(signalLine(event, false));
          more.remove();
        });
        later.append(more);
      }
      body.append(later);
    }
    const origin = note('Original idea', c.thesis);
    origin.append(listLinks([c.origin]));
    const review = note('What the evidence shows', c.review);
    review.append(listLinks(c.evidence));
    const next = note('What would change the call', c.trigger);
    next.classList.add('trigger');
    body.append(origin, review, note('Risk to the thesis', c.risk), next,
      note('Valuation', c.valuation), note('Blind check', c.blindNote), history(c));
    const anchor = make('a', 'permalink', 'Link to ' + c.ticker + ' review');
    anchor.href = '#review-' + encodeURIComponent(c.ticker);
    body.append(anchor);
    box.append(summary, body);
    box.addEventListener('toggle', () => {
      if (!box.open && box.isConnected && location.hash === anchor.hash) {
        window.history.replaceState(null, '', '#brief');
      }
    });
    return box;
  }
  function empty(text, reset) {
    const node = make('div', 'empty');
    node.append(make('p', '', text));
    if (reset) {
      const button = make('button', 'text-button', 'Clear filters');
      button.type = 'button';
      button.addEventListener('click', clear);
      node.append(button);
    }
    return node;
  }
  function query() {
    return el('search').value.trim().toLowerCase().replace(/^\$/, '');
  }
  function choose(value) {
    selected = value;
    visible = size;
    renderMatches();
  }
  function clear() {
    updatesOnly = false;
    el('search').value = '';
    el('theme-filter').value = '';
    el('source-filter').value = '';
    choose('All');
  }
  function matches(c, filter) {
    return [c.ticker, c.company, c.theme, c.headline, c.origin.label].some(field => field.toLowerCase().includes(filter));
  }
  function renderStream() {
    const source = el('source-filter').value;
    const filter = query();
    const theme = el('theme-filter').value;
    const restrict = selected !== 'All' || theme;
    const eligible = data.companies.filter(c => (!theme || c.theme === theme) && (selected === 'All' || selected === c.decision));
    const symbols = new Set(eligible.map(c => c.ticker));
    const matching = new Set(eligible.filter(c => matches(c, filter)).map(c => c.ticker));
    const later = updatesOnly ? new Set(eligible.flatMap(c => recent(c).map(e => e.id))) : null;
    const events = data.events.filter(e => {
      if (later && !later.has(e.id)) return false;
      if (source && source !== e.source) return false;
      if (restrict && !e.tickers.some(t => symbols.has(t))) return false;
      return !filter || e.title.toLowerCase().includes(filter) || e.tickers.some(t => matching.has(t)) ||
        publishers.get(e.source)?.name.toLowerCase().includes(filter);
    });
    const list = make('ol', 'stream');
    for (const event of events.slice(0, visible)) list.append(signalLine(event, true));
    el('stream').replaceChildren(list);
    if (!events.length) {
      const text = data.events.length ? 'No signals match these filters.' :
        'No public signals in this edition. The dated reviews and their evidence are still available.';
      el('stream').append(empty(text, data.events.length > 0));
    }
    el('more').hidden = visible >= events.length;
    el('more').textContent = 'Show more signals (' + Math.max(0, events.length - visible) + ')';
  }
  function renderMatches() {
    const theme = el('theme-filter').value;
    const filter = query();
    const affected = data.companies.filter(c => recent(c).length);
    const toggle = el('changes');
    if (!affected.length) updatesOnly = false;
    toggle.hidden = !affected.length;
    toggle.setAttribute('aria-pressed', String(updatesOnly));
    toggle.textContent = updatesOnly ? 'Show all companies' : 'Show ' + affected.length + ' affected ' + (affected.length === 1 ? 'company' : 'companies');
    const found = (updatesOnly ? affected : data.companies).filter(c => (!theme || c.theme === theme) && matches(c, filter));
    const displayed = found.filter(c => selected === 'All' || c.decision === selected);
    for (const button of el('decisions').children) {
      const value = button.value;
      const count = value === 'All' ? found.length : found.filter(c => c.decision === value).length;
      button.setAttribute('aria-pressed', String(value === selected));
      button.replaceChildren(value, make('span', '', count));
    }
    el('matched').textContent = displayed.length + ' of ' + data.companies.length;
    const cards = el('cards');
    const expanded = new Set(Array.from(cards.children).filter(n => n.open).map(n => n.id));
    const items = displayed.map(c => {
      const node = card(c);
      node.open = expanded.has(node.id);
      return node;
    });
    cards.replaceChildren(...items);
    if (!items.length) {
      const text = !data.companies.length ? 'No published reviews yet.' :
        query() || el('theme-filter').value ? 'No company reviews match these filters.' : 'No ' + selected + ' decisions in this edition.';
      cards.append(empty(text, data.companies.length > 0));
    }
    renderStream();
  }
  function isStale(when) {
    const instant = Date.parse(when);
    return !Number.isFinite(instant) || Date.now() - instant > 36 * 3600000;
  }
  function renderSources() {
    const checks = data.sources;
    const good = checks.filter(s => s.status === 'ok').length;
    const stale = isStale(data.asOf);
    const total = checks.length;
    const status = total ? good + ' of ' + total + ' sources checked successfully' : 'No feed checks published';
    el('health').textContent = status;
    el('health').classList.toggle('issue', stale || good !== total || !total);
    el('source-total').textContent = status;
    el('updated').textContent = 'Last check · ' + stamp(data.asOf);
    el('warning').hidden = !stale && total > 0 && total === good;
    el('warning').textContent = stale ? 'The daily check is overdue. Treat this as an older edition.' :
      total === 0 ? 'Daily checks have yet to report. Showing the latest published reviews.' :
        'Some feeds returned incomplete results. Check the source log for coverage gaps.';
    el('method-stamp').replaceChildren(
      make('strong', '', 'Daily at 22:37 UTC'),
      make('span', 'meta', 'Latest check · ' + stamp(data.asOf)));
    if (data.runUrl) el('method-stamp').append(external('View workflow run', data.runUrl));
    const filter = el('source-filter');
    const prior = filter.value;
    filter.replaceChildren(new Option('All sources', ''));
    const list = el('source-list');
    list.replaceChildren();
    for (const item of checks) {
      filter.add(new Option(item.name, item.id));
      const row = make('div', 'source');
      const name = make('div', 'source-name');
      name.append(external(item.name, item.url), make('span', 'meta', item.kind));
      const state = item.status === 'ok' ? 'Success' : item.status === 'partial' ? 'Partial' : 'Failed';
      const mark = make('span', 'health-label', state);
      mark.classList.toggle('issue', state !== 'Success');
      const success = item.lastSuccess ? stamp(item.lastSuccess) : 'None recorded';
      row.append(name, mark, make('span', 'meta', item.count + (item.count === 1 ? ' item' : ' items')),
        make('span', 'meta success', 'Last success · ' + success));
      list.append(row);
    }
    if (publishers.has(prior)) filter.value = prior;
    if (!total) list.append(empty('The first source report is pending.'));
    const runs = el('runs');
    runs.replaceChildren();
    for (const run of data.runs.slice().sort((a, b) => Date.parse(b.asOf) - Date.parse(a.asOf)).slice(0, 14)) {
      const row = make('div', 'run');
      row.append(external(stamp(run.asOf), run.runUrl),
        make('span', 'meta', run.ok + '/' + run.total + ' sources · ' + run.newCount + ' new'));
      runs.append(row);
    }
    if (!data.runs.length) runs.append(empty('No earlier runs recorded.'));
  }
  function render() {
    const filter = el('theme-filter');
    const prior = filter.value;
    const themes = [...new Set(data.companies.map(c => c.theme))].sort();
    filter.replaceChildren(new Option('All themes', ''));
    for (const theme of themes) filter.add(new Option(theme, theme));
    if (themes.includes(prior)) filter.value = prior;
    const latest = data.runs.find(run => run.asOf === data.asOf);
    el('signals-summary').textContent = (latest
      ? latest.newCount + (latest.newCount === 1 ? ' new item' : ' new items') + ' in the last check. '
      : '') + 'New headlines do not automatically change a decision.';
    const previous = new Set(data.companies.flatMap(c => recent(c).map(e => e.id))).size;
    el('overview').textContent = previous
      ? previous + (previous === 1 ? ' signal has' : ' signals have') + ' appeared since the related reviews.'
      : 'Daily signals and dated investment decisions. Select a company for the evidence behind its call.';
    renderSources();
    renderMatches();
  }
  function route() {
    const hash = location.hash;
    const how = hash === '#how' || hash === '#how-it-works' || hash === '#sources';
    el('how').hidden = !how;
    el('brief').hidden = how;
    el(how ? 'how-tab' : 'brief-tab').setAttribute('aria-current', 'page');
    el(how ? 'brief-tab' : 'how-tab').removeAttribute('aria-current');
    document.title = (how ? 'How it works' : 'Daily brief') + ' · Thesis Scout';
    if (hash.startsWith('#review-')) {
      const company = data.companies.find(c => '#review-' + encodeURIComponent(c.ticker) === hash);
      if (company) {
        const id = 'review-' + company.ticker;
        if (!el(id)) clear();
        el(id).open = true;
        el(id).querySelector('summary').focus({preventScroll: true});
        el(id).scrollIntoView({block:'start'});
        return;
      }
    }
    if (hash === '#sources' || hash === '#signals' || hash === '#content') {
      el(hash.slice(1)).scrollIntoView({block:'start'});
    } else {
      window.scrollTo(0, 0);
    }
  }
  async function load() {
    if (el('refresh').disabled) return;
    el('refresh').disabled = true;
    const abort = new AbortController();
    const timeout = setTimeout(() => abort.abort(), 18000);
    const notice = el('notice');
    try {
      const response = await fetch('./data.json', {
        mode: 'same-origin', cache: 'no-store', redirect: 'error', signal: abort.signal
      });
      if (!response.ok) throw new Error();
      const next = await response.json();
      if (![next.companies, next.sources, next.events, next.runs].every(Array.isArray)) throw new Error();
      const first = !data;
      data = next;
      data.events.sort((a, b) => Date.parse(b.published || b.firstSeen) - Date.parse(a.published || a.firstSeen));
      publishers = new Map(data.sources.map(s => [s.id, s]));
      render();
      notice.hidden = true;
      if (first) route();
    } catch {
      notice.hidden = false;
      notice.textContent = data ? 'Reload failed. The earlier edition is still on screen.' :
        'The latest edition could not be loaded. Check the connection and select Reload.';
    } finally {
      clearTimeout(timeout);
      el('refresh').disabled = false;
    }
  }
  for (const value of states) {
    const button = make('button');
    button.type = 'button';
    button.value = value;
    button.addEventListener('click', () => choose(value));
    el('decisions').append(button);
  }
  el('changes').addEventListener('click', () => {
    const show = !updatesOnly;
    clear();
    updatesOnly = show;
    renderMatches();
  });
  el('search').addEventListener('input', () => { visible = size; renderMatches(); });
  el('theme-filter').addEventListener('change', () => { visible = size; renderMatches(); });
  el('source-filter').addEventListener('change', () => { visible = size; renderStream(); });
  el('more').addEventListener('click', () => {
    const first = visible;
    visible += size;
    renderStream();
    el('stream').querySelectorAll('.event-link')[first]?.focus({preventScroll: true});
  });
  el('refresh').addEventListener('click', load);
  window.addEventListener('hashchange', () => { if (data) route(); });
  load();
})();
