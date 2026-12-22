'use strict';
(() => {
  // All target data stays in this tab. A fresh load starts empty.
  let rows = new Map();
  const usd = n => 'US$' + n.toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2});
  const node = (tag, text, cls) => {
    const out = document.createElement(tag);
    if (cls) out.className = cls;
    if (text) out.textContent = text;
    return out;
  };
  function check(ok) {
    if (!ok) throw new Error('Unsupported file');
  }
  function fields(obj, names) {
    check(obj && typeof obj === 'object' && !Array.isArray(obj));
    const keys = names.split(' ');
    check(Object.keys(obj).length === keys.length && keys.every(k => Object.hasOwn(obj,k)));
  }
  function day(value) {
    check(typeof value === 'string' && /^\d{4}-\d\d-\d\d$/.test(value));
    const t = Date.parse(value);
    check(Number.isFinite(t) && new Date(t).toISOString().slice(0,10) === value);
    return t / 86400000;
  }
  const today = () => Math.floor(Date.now() / 86400000);
  const amount = n => Number.isFinite(n) && n > 0 && n <= 10000000;
  const old = d => today() - day(d) > 30 ? ' · Over 30 days old' : '';
  function parse(doc) {
    fields(doc, 'asOf rows');
    const asOf = day(doc.asOf);
    check(asOf <= today() && today() - asOf <= 93);
    check(Array.isArray(doc.rows) && doc.rows.length > 0 && doc.rows.length <= 1000);
    const result = new Map();
    for (const r of doc.rows) {
      fields(r, 'ticker currency low average high count date' + (r.institutions === undefined ? '' : ' institutions'));
      check(typeof r.ticker === 'string' && /^[A-Z][A-Z0-9]{0,8}(?:[.-][A-Z])?$/.test(r.ticker));
      check(r.currency === 'USD' && !result.has(r.ticker));
      check(Number.isInteger(r.count) && r.count > 0 && r.count <= 10000);
      check([r.low,r.average,r.high].every(amount) && r.low <= r.average && r.average <= r.high);
      check(day(r.date) <= asOf && asOf - day(r.date) <= 93);
      if (r.institutions !== undefined) {
        check(Array.isArray(r.institutions) && r.institutions.length <= 20);
        const seen = new Set();
        for (const firm of r.institutions) {
          fields(firm,'name target date');
          check(typeof firm.name === 'string' && firm.name.length <= 80 && firm.name.trim() &&
            !/[<>@/\p{C}]/u.test(firm.name) && !seen.has(firm.name.toLowerCase()));
          seen.add(firm.name.toLowerCase());
          check(amount(firm.target) && day(firm.date) <= asOf && asOf - day(firm.date) <= 93);
        }
      }
      if (today() - day(r.date) <= 93) result.set(r.ticker,r);
    }
    check(result.size);
    return result;
  }
  function init(onChange, tickers) {
    const host = document.getElementById('consensus-tools');
    if (!host) return;
    const tools = node('details', '', 'consensus-import');
    const title = node('summary','Moomoo targets');
    const note = node('p','Run Refresh-consensus.command with Moomoo OpenD signed in, then choose Analyst-consensus.json. US stocks only. Values stay in this tab until you clear or reload.','meta');
    const input = node('input');
    input.type = 'file';
    input.accept = '.json,application/json';
    input.setAttribute('aria-label','Choose private analyst targets');
    const status = node('span', '', 'meta');
    status.setAttribute('role','status');
    const clear = node('button','Clear targets','text-button');
    clear.type = 'button';
    clear.hidden = true;
    let version = 0;
    clear.addEventListener('click', () => {
      version++;
      rows.clear();
      input.value = '';
      title.textContent = 'Moomoo targets';
      status.textContent = 'Targets cleared.';
      clear.hidden = true;
      onChange();
    });
    input.addEventListener('change', async () => {
      const file = input.files[0];
      if (!file) return;
      const current = ++version;
      input.value = '';
      try {
        check(file.size > 0 && file.size <= 2 * 1024 * 1024);
        const doc = JSON.parse(await file.text());
        if (current !== version) return;
        const next = parse(doc);
        const universe = typeof tickers === 'function' ? tickers() : tickers;
        if (universe) {
          const allowed = new Set(universe);
          for (const ticker of next.keys()) if (!allowed.has(ticker)) next.delete(ticker);
        }
        check(next.size);
        rows = next;
        title.textContent = 'Moomoo targets · ' + rows.size;
        status.textContent = rows.size + (universe ? ' matched' : ' loaded') + ' · Exported ' + doc.asOf;
        clear.hidden = false;
      } catch {
        if (current === version) status.textContent = 'No current matches or invalid file. Choose a recent Scout export.' +
          (rows.size ? ' Previous targets retained.' : '');
        return;
      }
      onChange();
    });
    tools.append(title,note,input,status,clear);
    host.replaceChildren(tools);
  }
  function get(ticker, currency) {
    const r = rows.get(ticker);
    return r && r.currency === currency && today() - day(r.date) <= 93 ? r : null;
  }
  function summary(ticker, currency, target) {
    const r = get(ticker,currency);
    if (!r) return null;
    return node('span','Moomoo average ' + usd(r.average) + ' · ' + r.count +
      (r.count === 1 ? ' analyst' : ' analysts') + ' · ' + r.date + old(r.date),'consensus-summary');
  }
  function detail(ticker, currency, target) {
    const r = get(ticker,currency);
    if (!r) return null;
    const box = node('details','','consensus-detail');
    const gap = amount(target) ? 100 * (r.average / target - 1) : null;
    const delta = gap === null ? 'No Scout target' : (gap > 0 ? '+' : '') + gap.toFixed(1) + '% vs Scout';
    box.append(node('summary','Moomoo · ' + usd(r.average) + ' average · ' + delta),
      node('p','Low ' + usd(r.low) + ' · High ' + usd(r.high) + ' · Updated ' + r.date + old(r.date)),
      node('p',r.count + ' analysts submitted ratings over three months. The number contributing targets can differ. Scout calculates its target independently.','meta'));
    const firms = (r.institutions || []).filter(x => today() - day(x.date) <= 93);
    if (firms.length) {
      box.append(node('p','Selected institutions · Latest reported target per firm','meta'));
      const list = node('ul');
      for (const f of firms) list.append(node('li',f.name + ' · ' + usd(f.target) + ' · ' + f.date + old(f.date)));
      box.append(list);
    }
    return box;
  }
  window.ScoutConsensus = Object.freeze({init,summary,detail});
})();
