// Planner panel: design or replan an item, reverse a finished item, or plan an SSF upgrade.
// Everything shown comes from ctx.api. No odds are computed or estimated here.
import { h, clear, link, chip, notice, sideName, tableName } from './dom.js';

const MIN_GOALS = 3;
const MAX_GOALS = 6;
const SIDE_LIMIT = 3;
const MAX_TEXT = 24000;

const SAMPLE_REVERSE = [
  'Rarity: Rare', 'Gale Song', 'Warmonger Bow', 'Item Level: 77', 'Implicits: 0',
  '162% increased Physical Damage', '{crafted}Adds 20 to 35 Physical Damage', '18% increased Attack Speed',
].join('\n');
const SAMPLE_CURRENT = [
  'Rarity: Rare', 'Practice bow', 'Ironwood Shortbow', 'Item Level: 70', 'Implicits: 0',
  '140% increased Physical Damage', '{crafted}Adds 20 to 35 Physical Damage', '15% increased Attack Speed',
  'Gain 15 Mana per enemy killed',
].join('\n');
const SAMPLE_DISPLAY = [
  'Item Class: Bows', 'Rarity: Rare', 'Starter bow', 'Ironwood Shortbow', '--------',
  'Physical Damage: 85-130', 'Attacks per Second: 1.25', '--------', 'Item Level: 70',
].join('\n');
const MODES = [
  { id: 'design', label: 'Design an item', hint: 'Pick 3 to 6 affixes, get routes to the full item.' },
  { id: 'replan', label: 'Replan after a miss', hint: 'Same objective, from the item as it is now.' },
  { id: 'reverse', label: 'Reverse a finished item', hint: 'Paste a finished item, see how to make it.' },
  { id: 'upgrade', label: 'SSF upgrade', hint: 'Routes forward from the bow you have.' },
];
const IDLE = {
  design: 'Choose the affixes you want and press Plan item.',
  replan: 'Paste the item as it is now, keep the objective, and press Replan.',
  reverse: 'Paste a finished item and press Reverse item, or load the sample.',
  upgrade: 'Paste your current bow and press Plan upgrade, or load the sample.',
};

let mounts = 0;
const arr = (x) => (Array.isArray(x) ? x : []);
const dict = (x) => (x && typeof x === 'object' && !Array.isArray(x) ? Object.entries(x) : []);
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const human = (s) => String(s).replace(/_/g, ' ').replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/\s+/g, ' ').trim();
const total = (entries) => entries.reduce((t, [, n]) => t + (Number(n) || 0), 0);

function linkLabel(url) {
  try {
    const u = new URL(url);
    const site = u.hostname === 'poe2db.tw' ? 'PoE2DB' : u.hostname.endsWith('craftofexile.com') ? 'Craft of Exile' : '';
    if (site) {
      const tail = decodeURIComponent(u.pathname.split('/').filter(Boolean).pop() || '').replace(/_/g, ' ');
      return tail ? `${site}: ${tail}` : site;
    }
  } catch { /* plain text */ }
  return String(url);
}

function routeText(r, n) {
  const mats = dict(r.materials).map(([k, v]) => `  ${v} x ${k}`);
  const short = dict(r.shortfall).map(([k, v]) => `  ${v} x ${k}`);
  return [
    `Route ${n}${r.title ? ': ' + r.title : ''}`,
    r.grade || 'Research candidate',
    r.start ? `Start: ${r.start}` : null,
    ...arr(r.steps).map((s, i) => `${i + 1}. ${s}`),
    mats.length ? 'Materials:' : null, ...mats,
    short.length ? 'Short of stock:' : null, ...short,
    r.result ? `Result: ${r.result}` : null,
    r.risk ? `Risk: ${r.risk}` : null,
  ].filter((x) => x !== null).join('\n');
}

function shortCell(r) {
  if (r.shortfall === undefined || r.shortfall === null) return h('span', { class: 'muted' }, 'not reported');
  const s = dict(r.shortfall).filter(([, n]) => Number(n) > 0);
  return s.length ? chip(`${total(s)} short in ${plural(s.length, 'material')}`, 'block') : chip('none reported', 'ice');
}

function routeCard(r, n, many) {
  const steps = arr(r.steps).map(String);
  const mats = dict(r.materials);
  const short = new Map(dict(r.shortfall));
  const hasShort = r.shortfall !== undefined && r.shortfall !== null;
  const names = [...new Set([...mats.map(([k]) => k), ...short.keys()])];
  const need = new Map(mats);
  const links = arr(r.links).filter(Boolean).map(String);
  const copyBtn = h('button', { type: 'button', class: 'ghost pl-copy' }, 'Copy route');
  copyBtn.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(routeText(r, n));
      copyBtn.textContent = 'Copied';
    } catch {
      copyBtn.textContent = 'Copy not available';
    }
    setTimeout(() => { copyBtn.textContent = 'Copy route'; }, 1600);
  });

  return h('article', { class: 'card pl-route', tabindex: -1 },
    h('div', { class: 'card-head' },
      many ? chip(`Route ${n}`, 'ice') : null,
      chip(r.grade || 'Research candidate', 'warn'),
      h('h3', { class: 'pl-route-title' }, r.title ? String(r.title) : many ? 'Alternative route' : 'Route'),
      chip(plural(steps.length, 'step'), 'quiet'),
      mats.length ? chip(`${total(mats)} materials`, 'quiet') : null,
      hasShort ? shortCell(r) : null,
      copyBtn),
    h('dl', { class: 'pl-ends' },
      h('div', null, h('dt', null, 'Start'), h('dd', null, r.start ? String(r.start) : h('span', { class: 'muted' }, 'not stated'))),
      h('div', null, h('dt', null, 'Result'), h('dd', null, r.result ? String(r.result) : h('span', { class: 'muted' }, 'not stated')))),
    h('div', { class: 'pl-body' },
      h('div', { class: 'pl-steps-col' },
        h('p', { class: 'pl-label' }, 'Steps'),
        steps.length ? h('ol', { class: 'pl-steps' }, steps.map((s) => h('li', null, s)))
          : h('p', { class: 'muted' }, 'No steps were returned for this route.')),
      h('div', { class: 'pl-mats-col' },
        h('p', { class: 'pl-label' }, 'Materials'),
        names.length
          ? h('table', { class: 'grid pl-mats' },
            h('thead', null, h('tr', null,
              h('th', { scope: 'col' }, 'Material'), h('th', { scope: 'col', class: 'pl-n' }, 'Needed'),
              hasShort ? h('th', { scope: 'col', class: 'pl-n' }, 'Short by') : null)),
            h('tbody', null, names.map((name) => {
              const miss = Number(short.get(name)) || 0;
              return h('tr', { class: miss > 0 ? 'pl-short' : null },
                h('td', null, name),
                h('td', { class: 'num pl-n' }, need.has(name) ? String(need.get(name)) : ''),
                hasShort ? h('td', { class: 'num pl-n' }, miss > 0 ? String(miss) : '') : null);
            })))
          : h('p', { class: 'muted' }, 'None listed.'))),
    r.risk ? h('p', { class: 'pl-risk' }, h('strong', null, 'Risk '), String(r.risk)) : null,
    links.length ? h('p', { class: 'links pl-links' }, links.map((u) => link(u, linkLabel(u)) || h('span', { class: 'muted' }, u))) : null);
}

function basePanel(data) {
  if (!data || !arr(data.routes).length) return null;
  return h('details', {class:'card pl-analysis'},
    h('summary', null, 'Compare bases and item levels'),
    h('p', {class:'pl-summary'}, data.summary),
    arr(data.routes).map((r, i) => h('details', {class:'pl-base', open: i === 0},
      h('summary', null, r.title, r.min_ilvl ? ' · minimum item level ' + r.min_ilvl : ''),
      h('p', null, r.start),
      h('ul', null, arr(r.steps).map(step => h('li', null, step))),
      h('p', null, r.result),
      r.risk ? h('p', {class:'fine'}, r.risk) : null,
      h('div', {class:'links'}, arr(r.links).map(u => link(u, linkLabel(u)))))),
    arr(data.warnings).map(w => h('p', {class:'fine'}, w)));
}

function forgePanel(data) {
  if (!data) return null;
  return h('details', {class:'card pl-analysis'},
    h('summary', null, data.title + ' · conditional tier outcomes'),
    h('p', {class:'fine'}, data.note),
    h('div', {class:'scroll'}, h('table', {class:'grid'},
      h('thead', null, h('tr', null, ['Target', ...data.columns].map(x => h('th', {scope:'col'}, x)))),
      h('tbody', null, data.rows.map(row => h('tr', null, h('th', {scope:'row'}, row.label),
        row.cells.map(x => h('td', null, x))))))),
    data.differences.map(s => h('p', null, s)),
    h('p', {class:'pl-risk'}, data.caution),
    h('div', {class:'links'}, data.sources.map(u => link(u, linkLabel(u)))));
}

function renderResult(data, title, onMaterials) {
  data = data && typeof data === 'object' ? data : {};
  const routes = arr(data.routes).filter((r) => r && typeof r === 'object');
  const warnings = [...new Set(arr(data.warnings).map(String).filter(Boolean))];
  const many = routes.length > 1;
  const cards = routes.map((r, i) => {
    const card = routeCard(r, i + 1, many);
    if (!String(r.grade || '').startsWith('Experiment')) return card;
    return h('details', {class:'card pl-analysis', tabindex:-1},
      h('summary', null, 'Held experiment · ' + r.title),
      h('p', {class:'pl-risk'}, r.risk), card);
  });
  const names = [...new Set(routes.filter(r => !String(r.grade || '').startsWith('Experiment')).flatMap((r) => [...dict(r.materials), ...dict(r.shortfall)].map(([k]) => k)))];
  const jump = (i) => { cards[i].scrollIntoView({ block: 'start' }); cards[i].focus({ preventScroll: true }); };

  return h('div', { class: 'results' },
    h('section', { class: 'card' },
      h('div', { class: 'card-head' }, h('h3', null, title),
        chip(routes.length ? plural(routes.length, 'route') : 'no route', routes.length ? 'ice' : 'block'),
        warnings.length ? chip(plural(warnings.length, 'warning'), 'warn') : null),
      data.summary ? h('p', { class: 'pl-summary' }, String(data.summary)) : null,
      warnings.length ? h('ul', { class: 'blockers' }, warnings.map((w) =>
        h('li', { class: 'blocker blocker-check' }, h('span', { class: 'tag' }, 'Check'), h('span', null, w)))) : null,
      !routes.length ? h('p', { class: 'muted' }, 'No route was returned. Nothing here should be read as a recipe.') : null,
      h('p', { class: 'fine' }, 'Paths are hypotheses. Materials assume no misses. Ordering is not expected cost or likelihood of success.'),
      names.length ? h('div', { class: 'actions' },
        h('button', { type: 'button', onclick: () => onMaterials(names, true) }, 'Add these materials to my stock list')) : null),
    basePanel(data.bases),
    forgePanel(data.forge),
    many ? h('details', { class: 'card pl-analysis' },
      h('summary', null, 'Compare all routes side by side'),
      h('div', { class: 'scroll' }, h('table', { class: 'grid pl-over' },
        h('thead', null, h('tr', null, ['Route', 'Starts from', 'Steps', 'Materials', 'Short of stock', 'Risk']
          .map((t) => h('th', { scope: 'col' }, t)))),
        h('tbody', null, routes.map((r, i) => {
          const mats = dict(r.materials);
          return h('tr', null,
            h('th', { scope: 'row' }, h('button', { type: 'button', class: 'pl-jump', onclick: () => jump(i) },
              `Route ${i + 1}${r.title ? ': ' + r.title : ''}`)),
            h('td', null, r.start ? String(r.start) : ''),
            h('td', { class: 'num' }, String(arr(r.steps).length)),
            h('td', { class: 'num' }, mats.length ? `${total(mats)} in ${plural(mats.length, 'kind')}` : 'none'),
            h('td', null, shortCell(r)),
            h('td', { class: 'pl-over-risk' }, r.risk ? String(r.risk) : ''));
        }))))) : null,
    cards);
}

export function mountPlanner(root, ctx) {
  const uid = 'pl' + (++mounts);
  const state = { mode: 'design', catalog: null, slot: '', base: '', ilvl: 77, goals: [], stock: [], seen: new Set() };

  // ----- outputs, one per workflow so results survive switching -----
  const outs = {};
  for (const m of MODES) {
    const stale = h('p', { class: 'notice pl-stale', hidden: true }, 'Inputs changed since this result. Run it again to update.');
    const body = h('div', { class: 'pl-out-body' }, h('p', { class: 'empty' }, IDLE[m.id]));
    outs[m.id] = { stale, body, has: false, seq: 0, box: h('div', { class: 'output pl-out', hidden: true }, stale, body) };
  }
  const touch = (...modes) => { for (const m of modes) outs[m].stale.hidden = !outs[m].has; };

  async function run(mode, btn, busy, title, call) {
    const out = outs[mode];
    const seq = ++out.seq;
    btn.disabled = true;
    out.stale.hidden = true;
    clear(out.body).append(h('p', { class: 'empty' }, busy));
    try {
      const data = await call();
      if (seq !== out.seq) return;
      out.has = true;
      clear(out.body).append(renderResult(data, title, addMaterials));
      const names = arr(data && data.routes).flatMap((r) => [...dict(r && r.materials), ...dict(r && r.shortfall)].map(([k]) => k));
      addMaterials(names, false);
    } catch (err) {
      if (seq !== out.seq) return;
      out.has = false;
      clear(out.body).append(notice(err && err.message ? err.message : 'The request failed.', 'block'));
    } finally {
      if (seq === out.seq) btn.disabled = false;
    }
  }

  // ----- material stock, shared by design, replan and upgrade -----
  const matList = h('datalist', { id: uid + '-mats' });
  const stockRows = h('div', { class: 'pl-stock-rows' });
  const stockCount = h('span', { class: 'muted' });
  const stockBox = h('details', { class: 'pl-stock' },
    h('summary', null, 'Material stock ', h('span', { class: 'muted' }, '(optional) '), stockCount),
    h('p', { class: 'fine' }, 'List what you own so routes can report a shortfall. Leave it empty if you do not want that check.'),
    stockRows,
    h('div', { class: 'actions' },
      h('button', { type: 'button', onclick: () => { state.stock.push({ name: '', count: '' }); renderStock(state.stock.length - 1); } }, 'Add material'),
      h('button', { type: 'button', class: 'ghost', onclick: () => { state.stock = []; renderStock(); touch('design', 'replan', 'upgrade'); } }, 'Clear stock')),
    matList);

  function stockObject() {
    const o = Object.create(null);
    for (const row of state.stock) {
      const name = row.name.trim();
      const n = Number(row.count);
      if (name && row.count !== '' && Number.isInteger(n) && n >= 0) o[name] = (o[name] || 0) + n;
    }
    return o;
  }

  function renderStock(focusIndex) {
    const n = Object.keys(stockObject()).length;
    stockCount.textContent = n ? `· ${n} counted` : '· none listed';
    clear(stockRows).append(...state.stock.map((row, i) => h('div', { class: 'pl-stock-row' },
      h('input', { type: 'text', list: uid + '-mats', value: row.name, maxlength: 80, placeholder: 'Material name',
        'aria-label': `Material ${i + 1} name`, autocomplete: 'off', spellcheck: 'false',
        oninput: (e) => { row.name = e.target.value; stockChanged(); } }),
      h('input', { type: 'number', min: 0, max: 99999, step: 1, value: row.count, placeholder: 'Have',
        'aria-label': `Material ${i + 1} count owned`,
        oninput: (e) => { row.count = e.target.value; stockChanged(); } }),
      h('button', { type: 'button', class: 'ghost pl-x', 'aria-label': `Remove material ${i + 1}`, title: 'Remove',
        onclick: () => { state.stock.splice(i, 1); renderStock(); touch('design', 'replan', 'upgrade'); } }, '×'))));
    if (focusIndex !== undefined && stockRows.children[focusIndex]) stockRows.children[focusIndex].querySelector('input').focus();
  }
  function stockChanged() {
    const n = Object.keys(stockObject()).length;
    stockCount.textContent = n ? `· ${n} counted` : '· none listed';
    touch('design', 'replan', 'upgrade');
  }
  // Names seen in results feed the suggestions. With list=true they also become empty stock rows.
  function addMaterials(names, list) {
    for (const name of names) state.seen.add(String(name));
    clear(matList).append(...[...state.seen].sort().map((name) => h('option', { value: name })));
    if (!list) return;
    const have = new Set(state.stock.map((r) => r.name.trim()));
    const first = state.stock.length;
    for (const name of names) if (!have.has(name)) state.stock.push({ name, count: '' });
    stockBox.open = true;
    renderStock(first < state.stock.length ? first : undefined);
    const row = stockRows.children[first];
    if (row) { row.scrollIntoView({ block: 'center' }); row.querySelectorAll('input')[1].focus({ preventScroll: true }); }
  }

  // ----- objective editor (design and replan) -----
  const slotData = () => (state.catalog ? state.catalog.slots.find((s) => s.slot === state.slot) : null);
  const families = () => arr(slotData() && slotData().families);
  const tiersOf = (fam) => [...arr(fam && fam.tiers)].sort((a, b) => b.level - a.level);
  function defaultLevel(fam) {
    const tiers = tiersOf(fam);
    if (!tiers.length) return 1;
    const ok = tiers.find((t) => t.level <= state.ilvl);
    return (ok || tiers[tiers.length - 1]).level;
  }

  const planTitle = h('h2', null, 'Design an item');
  const presetSel = h('select', { id: uid + '-preset', onchange: () => {
    const p = state.catalog && state.catalog.presets[Number(presetSel.value)];
    if (p) { applyPreset(p); touch('design', 'replan'); }
  } });
  const slotSel = h('select', { id: uid + '-slot', onchange: () => {
    state.slot = slotSel.value;
    const sd = slotData();
    state.base = arr(sd && sd.bases).length ? sd.bases[0].id : '';
    const known = new Set(families().map((f) => f.family));
    state.goals = state.goals.filter((g) => known.has(g.family));
    renderHead(); renderGoals(); touch('design', 'replan');
  } });
  const baseSel = h('select', { id: uid + '-base', onchange: () => { state.base = baseSel.value; baseNote(); touch('design', 'replan'); } });
  const ilvlIn = h('input', { id: uid + '-ilvl', type: 'number', min: 1, max: 100, step: 1, value: state.ilvl, oninput: () => {
    const n = Number(ilvlIn.value);
    if (ilvlIn.value !== '' && Number.isInteger(n) && n >= 1 && n <= 100) { state.ilvl = n; baseNote(); renderGoals(); }
    touch('design', 'replan');
  } });
  const baseInfo = h('p', { class: 'fine pl-base-note' });
  const goalHead = h('div', { class: 'pl-goal-head' });
  const goalList = h('div', { class: 'pl-goals' });
  const addBtn = h('button', { type: 'button', onclick: () => {
    const used = new Set(state.goals.map((g) => g.family));
    const fam = families().find((f) => !used.has(f.family));
    if (!fam || state.goals.length >= MAX_GOALS) return;
    state.goals.push({ family: fam.family, level: defaultLevel(fam), optional: false });
    renderGoals('f' + (state.goals.length - 1)); touch('design', 'replan');
  } }, 'Add affix');
  const editor = h('div', { class: 'pl-editor', hidden: true },
    h('div', { class: 'pl-fields' },
      h('div', { class: 'pl-f-wide' }, h('label', { for: uid + '-preset' }, 'Preset'), presetSel),
      h('div', null, h('label', { for: uid + '-slot' }, 'Slot'), slotSel),
      h('div', null, h('label', { for: uid + '-base' }, 'Base'), baseSel),
      h('div', { class: 'pl-f-num' }, h('label', { for: uid + '-ilvl' }, 'Item level'), ilvlIn)),
    baseInfo,
    goalHead,
    goalList,
    h('div', { class: 'actions' }, addBtn));
  const loadBox = h('div', { class: 'pl-load' }, h('p', { class: 'empty' }, 'Loading the catalogue…'));

  function baseNote() {
    const sd = slotData();
    const b = arr(sd && sd.bases).find((x) => x.id === state.base);
    clear(baseInfo);
    if (!b) { baseInfo.append('No base is available for this slot.'); return; }
    baseInfo.append(b.implicit ? `Implicit: ${b.implicit}` : 'No implicit listed.');
    if (b.drop !== null && b.drop !== undefined) {
      baseInfo.append(` · Drop level ${b.drop}`);
      if (b.drop > state.ilvl) baseInfo.append(' ', chip('above the item level set here', 'warn'));
    }
  }

  function renderHead() {
    const cat = state.catalog;
    const sd = slotData();
    clear(slotSel).append(...cat.slots.map((s) => h('option', { value: s.slot }, tableName(s.slot))));
    slotSel.value = state.slot;
    clear(baseSel).append(...arr(sd && sd.bases).map((b) => h('option', { value: b.id }, b.name)));
    baseSel.value = state.base;
    ilvlIn.value = state.ilvl;
    baseNote();
  }

  function goalRow(g, i, used) {
    const fams = families();
    const fam = fams.find((f) => f.family === g.family);
    const tiers = tiersOf(fam);
    const exact = tiers.some((t) => t.level === g.level);
    const floor = [...tiers].reverse().find((t) => t.level >= g.level);
    const group = (side) => {
      const list = fams.filter((f) => (side === 'other' ? f.side !== 'P' && f.side !== 'S' : f.side === side))
        .sort((a, b) => human(a.family).localeCompare(human(b.family)));
      return list.length ? h('optgroup', { label: sideName(side) + 'es'.slice(side === 'other' ? 2 : 0) }, list.map((f) =>
        h('option', { value: f.family, disabled: used.has(f.family) && f.family !== g.family, title: f.family }, human(f.family)))) : null;
    };
    const famSel = h('select', { 'data-k': 'f' + i, 'aria-label': `Affix ${i + 1} family`, onchange: (e) => {
      g.family = e.target.value;
      g.level = defaultLevel(fams.find((f) => f.family === g.family));
      renderGoals('f' + i); touch('design', 'replan');
    } }, fam ? null : h('option', { value: g.family }, `${human(g.family)} (not in this slot)`), group('P'), group('S'), group('other'));
    famSel.value = g.family;
    const tierSel = h('select', { 'data-k': 't' + i, 'aria-label': `Affix ${i + 1} minimum tier`, onchange: (e) => {
      g.level = Number(e.target.value);
      renderGoals('t' + i); touch('design', 'replan');
    } },
    exact ? null : h('option', { value: g.level }, `Minimum level ${g.level}`),
    tiers.map((t) => h('option', { value: t.level },
      `${t.name} · level ${t.level} · ${t.effect}${t.level > state.ilvl ? ' (above item level)' : ''}`)));
    tierSel.value = String(g.level);
    const check = h('input', { type: 'checkbox', 'data-k': 'o' + i, checked: g.optional, onchange: (e) => {
      g.optional = e.target.checked;
      renderGoals('o' + i); touch('design', 'replan');
    } });
    check.checked = !!g.optional;
    return h('div', { class: 'pl-goal' + (g.optional ? ' pl-goal-opt' : '') },
      chip(fam ? sideName(fam.side) : 'Unknown', fam && fam.side === 'P' ? 'ice' : fam ? 'quiet' : 'block'),
      famSel,
      h('button', { type: 'button', class: 'ghost pl-x', 'data-k': 'x' + i, 'aria-label': `Remove affix ${i + 1}`, title: 'Remove', onclick: () => {
        state.goals.splice(i, 1);
        renderGoals(state.goals.length ? 'x' + Math.min(i, state.goals.length - 1) : null); touch('design', 'replan');
      } }, '×'),
      h('span', { class: 'pl-min muted' }, 'at least'),
      tierSel,
      h('label', { class: 'pl-check' }, check, 'Optional'),
      h('p', { class: 'pl-effect' },
        floor ? floor.effect : h('span', { class: 'muted' }, `No tier at or above level ${g.level} in this family.`),
        floor && floor.level > state.ilvl ? chip(`needs level ${floor.level}`, 'warn') : null,
        h('span', { class: 'muted' }, g.optional ? ' · nice to have' : ' · must have')));
  }

  function renderGoals(focusKey) {
    const fams = families();
    const used = new Set(state.goals.map((g) => g.family));
    const side = (code) => state.goals.filter((g) => (fams.find((f) => f.family === g.family) || {}).side === code).length;
    const p = side('P');
    const s = side('S');
    const must = state.goals.filter((g) => !g.optional).length;
    const n = state.goals.length;
    clear(goalHead).append(
      h('h3', null, 'Affixes'),
      chip(`${n} of ${MAX_GOALS}`, n >= MIN_GOALS && n <= MAX_GOALS ? 'quiet' : 'block'),
      chip(`Prefixes ${p}/${SIDE_LIMIT}`, p > SIDE_LIMIT ? 'block' : 'quiet'),
      chip(`Suffixes ${s}/${SIDE_LIMIT}`, s > SIDE_LIMIT ? 'block' : 'quiet'),
      chip(`${must} must have · ${n - must} optional`, 'quiet'));
    clear(goalList).append(...(n ? state.goals.map((g, i) => goalRow(g, i, used))
      : [h('p', { class: 'empty' }, 'No affixes yet. Add one, or load a preset.')]));
    addBtn.disabled = n >= MAX_GOALS || used.size >= fams.length;
    if (focusKey) {
      const el = goalList.querySelector(`[data-k="${focusKey}"]`);
      if (el) el.focus(); else addBtn.focus();
    } else if (focusKey === null) addBtn.focus();
  }

  function applyPreset(p) {
    const cat = state.catalog;
    const sd = cat.slots.find((s) => s.slot === p.slot) || cat.slots[0];
    if (!sd) return;
    state.slot = sd.slot;
    state.base = (arr(sd.bases).find((b) => b.id === p.base) || arr(sd.bases)[0] || { id: '' }).id;
    if (Number.isInteger(p.ilvl) && p.ilvl >= 1 && p.ilvl <= 100) state.ilvl = p.ilvl;
    const known = new Set(arr(sd.families).map((f) => f.family));
    const seen = new Set();
    state.goals = arr(p.goals).filter((g) => g && known.has(g.family) && !seen.has(g.family) && seen.add(g.family))
      .slice(0, MAX_GOALS).map((g) => ({ family: g.family, level: Number(g.level) || 1, optional: !!g.optional }));
    renderHead(); renderGoals();
  }

  function checkObjective() {
    if (!state.catalog) return 'The catalogue has not loaded yet.';
    if (!state.slot || !state.base) return 'Choose a slot and a base first.';
    const n = Number(ilvlIn.value);
    if (ilvlIn.value === '' || !Number.isInteger(n) || n < 1 || n > 100) return 'Item level must be a whole number from 1 to 100.';
    if (state.goals.length < MIN_GOALS || state.goals.length > MAX_GOALS) return `Choose ${MIN_GOALS} to ${MAX_GOALS} affixes. There are ${state.goals.length} now.`;
    return '';
  }

  const planNote = h('div', { class: 'pl-note' });
  const planGo = h('button', { type: 'submit', class: 'primary', disabled: true }, 'Plan item');
  const currentText = h('textarea', { id: uid + '-current', rows: 8, spellcheck: 'false', maxlength: MAX_TEXT,
    placeholder: 'Paste complete English Path of Building text with the correct Implicits count.',
    oninput: () => touch('replan') });
  function loadQuiver(lines) {
    if (!state.catalog) return;
    const i = state.catalog.presets.findIndex(p => p.slot === 'Quivers' && p.ilvl === 65);
    if (i < 0) return;
    presetSel.value = String(i);
    applyPreset(state.catalog.presets[i]);
    currentText.value = [
      ...(lines.length ? ['Rarity: Rare', 'Practice quiver'] : ['Rarity: Magic']),
      'Primed Quiver', 'Item Level: 65', 'Implicits: 1', '7% increased Attack Speed',
      'Adds 1 to 3 Physical Damage to Attacks', '+1 to Level of all Projectile Skills', ...lines,
    ].join('\n');
    touch('replan');
    runPlan('replan');
  }
  const currentBlock = h('div', { class: 'pl-current', hidden: true },
    h('label', { for: uid + '-current' }, 'Current item'),
    currentText,
    h('div', { class: 'actions' },
      h('button', { type: 'button', onclick: () => { if (!state.catalog) return; presetSel.value='0'; applyPreset(state.catalog.presets[0]); currentText.value = SAMPLE_CURRENT; touch('replan'); } }, 'Load four-affix bow scenario'),
      h('button', { type: 'button', class: 'ghost', onclick: () => { currentText.value = ''; touch('replan'); currentText.focus(); } }, 'Clear')),
    h('details', {class:'pl-analysis'},
      h('summary', null, 'Try a quiver before and after a Regal'),
      h('p', {class:'fine'}, 'Synthetic examples. Each loads the same four targets and replans. Compare the two Regal outcomes before spending anything.'),
      h('div', {class:'actions'}, [
        ['Magic start', []],
        ['Regal hit · attack speed', ['12% increased Attack Speed']],
        ['Regal miss · accuracy', ['+200 to Accuracy Rating']],
        ['Three target suffixes', ['12% increased Attack Speed','27% increased Critical Hit Chance for Attacks']],
      ].map(([label, lines]) => h('button', {type:'button', onclick:() => loadQuiver(lines)}, label)))),
    h('p', { class: 'fine' }, 'For your own item, paste its English PoB text with the Implicits count. Match its base and item level below.'));
  const planStock = h('div', { class: 'pl-stock-slot' });

  function runPlan(mode) {
    const problem = mode === 'replan' && !currentText.value.trim() ? 'Paste the current item or load the example before replanning.' : checkObjective();
    clear(planNote);
    if (problem) { planNote.append(notice(problem, 'block')); return; }
    const payload = {
      slot: state.slot, base: state.base, ilvl: state.ilvl,
      goals: state.goals.map((g) => ({ family: g.family, level: g.level, optional: !!g.optional })),
      current: mode === 'replan' ? currentText.value.trim() : '',
      stock: stockObject(),
    };
    run(mode, planGo, mode === 'replan' ? 'Replanning…' : 'Planning…', mode === 'replan' ? 'Replan' : 'Plan', () => ctx.api.plan(payload));
  }

  const planForm = h('form', { class: 'card pl-form', novalidate: true, onsubmit: (e) => { e.preventDefault(); runPlan(state.mode === 'replan' ? 'replan' : 'design'); } },
    planTitle,
    currentBlock,
    loadBox,
    editor,
    planStock,
    planNote,
    h('div', { class: 'actions' }, planGo));

  async function loadCatalog() {
    clear(loadBox).append(h('p', { class: 'empty' }, 'Loading the catalogue…'));
    loadBox.hidden = false;
    try {
      const cat = await ctx.api.catalog();
      if (!cat || !Array.isArray(cat.slots) || !cat.slots.length) throw new Error('The catalogue came back empty.');
      cat.presets = arr(cat.presets);
      state.catalog = cat;
    } catch (err) {
      clear(loadBox).append(notice(err && err.message ? err.message : 'The catalogue did not load.', 'block'),
        h('div', { class: 'actions' }, h('button', { type: 'button', onclick: loadCatalog }, 'Try again')));
      return;
    }
    const cat = state.catalog;
    clear(presetSel).append(...(cat.presets.length
      ? cat.presets.map((p, i) => h('option', { value: i }, p.label))
      : [h('option', { value: '' }, 'No presets available')]));
    const isBow = (p) => /bow/i.test(p.slot) && !/cross/i.test(p.slot);
    const pick = cat.presets.find((p) => isBow(p) && arr(p.goals).length === 4) || cat.presets.find(isBow) || cat.presets[0];
    if (pick) {
      presetSel.value = String(cat.presets.indexOf(pick));
      applyPreset(pick);
    } else {
      state.slot = cat.slots[0].slot;
      state.base = (arr(cat.slots[0].bases)[0] || { id: '' }).id;
      renderHead(); renderGoals();
    }
    loadBox.hidden = true;
    editor.hidden = false;
    planGo.disabled = false;
    if (pick && !checkObjective()) runPlan('design');
  }

  // ----- reverse -----
  const revText = h('textarea', { id: uid + '-rev', rows: 12, spellcheck: 'false', maxlength: MAX_TEXT,
    placeholder: 'Paste English Path of Building item text with Item Level and Implicits. Keep source tags when available.',
    oninput: () => touch('reverse') });
  const revNote = h('div', { class: 'pl-note' });
  const revGo = h('button', { type: 'submit', class: 'primary' }, 'Reverse item');
  const revForm = h('form', { class: 'card pl-form', hidden: true, novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    clear(revNote);
    const text = revText.value.trim();
    if (!text) { revNote.append(notice('Paste one finished item first, or load the sample.', 'block')); return; }
    run('reverse', revGo, 'Reversing…', 'Reverse', () => ctx.api.reverse({ text }));
  } },
  h('h2', null, 'Reverse a finished item'),
  h('label', { for: uid + '-rev' }, 'Finished item'),
  revText,
  revNote,
  h('div', { class: 'actions' },
    revGo,
    h('button', { type: 'button', onclick: () => { revText.value = SAMPLE_REVERSE; touch('reverse'); } }, 'Load sample bow'),
    h('button', { type: 'button', class: 'ghost', onclick: () => { revText.value = ''; touch('reverse'); revText.focus(); } }, 'Clear')),
  h('p', { class: 'fine' }, 'One item at a time. Tags such as {crafted} are kept as pasted. The routes are ways the item could be made, not a record of how it was made.'));

  // ----- SSF upgrade -----
  const upText = h('textarea', { id: uid + '-up', rows: 10, spellcheck: 'false', maxlength: MAX_TEXT,
    placeholder: 'Paste the bow you use now: Ctrl+C in game, or the item text from Path of Building.',
    oninput: () => touch('upgrade') });
  const numField = (key, label, value, min, max) => {
    const input = h('input', { id: `${uid}-${key}`, type: 'number', min, max, step: 1, value, oninput: () => touch('upgrade') });
    return { input, label, min, max, field: h('div', null, h('label', { for: `${uid}-${key}` }, label), input) };
  };
  const upMap = numField('map', 'Map tier', 10, 1, 16);
  const upIlvl = numField('max', 'Highest item level', 82, 1, 100);
  const upQual = numField('qual', 'Quality %', 0, 0, 20);
  const upNote = h('div', { class: 'pl-note' });
  const upGo = h('button', { type: 'submit', class: 'primary' }, 'Plan upgrade');
  const upStock = h('div', { class: 'pl-stock-slot' });
  const upForm = h('form', { class: 'card pl-form', hidden: true, novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    clear(upNote);
    const current = upText.value.trim();
    if (!current) { upNote.append(notice('Paste your current bow first, or load the sample.', 'block')); return; }
    const values = {};
    for (const [key, f] of [['map_tier', upMap], ['max_ilvl', upIlvl], ['quality', upQual]]) {
      const n = Number(f.input.value);
      if (f.input.value === '' || !Number.isInteger(n) || n < f.min || n > f.max) {
        upNote.append(notice(`${f.label} must be a whole number from ${f.min} to ${f.max}.`, 'block'));
        f.input.focus();
        return;
      }
      values[key] = n;
    }
    run('upgrade', upGo, 'Planning the upgrade…', 'Upgrade', () => ctx.api.progression({ current, ...values, stock: stockObject() }));
  } },
  h('h2', null, 'SSF upgrade from your bow'),
  h('label', { for: uid + '-up' }, 'Current bow'),
  upText,
  h('div', { class: 'pl-fields pl-fields-3' }, upMap.field, upIlvl.field, upQual.field),
  upStock,
  upNote,
  h('div', { class: 'actions' },
    upGo,
    h('button', { type: 'button', onclick: () => { upText.value = SAMPLE_DISPLAY; touch('upgrade'); } }, 'Load sample bow'),
    h('button', { type: 'button', class: 'ghost', onclick: () => { upText.value = ''; touch('upgrade'); upText.focus(); } }, 'Clear')),
  h('p', { class: 'fine' }, 'Map tier sets context. Enter the item level of bases you can actually use. This compares weapon inputs, not character DPS.'));

  // ----- workflow switcher -----
  const modeBtns = MODES.map((m) => h('button', { type: 'button', class: 'pl-mode', 'aria-pressed': 'false', onclick: () => setMode(m.id) },
    h('span', { class: 'pl-mode-label' }, m.label), h('span', { class: 'pl-mode-hint' }, m.hint)));

  function setMode(id) {
    state.mode = id;
    MODES.forEach((m, i) => modeBtns[i].setAttribute('aria-pressed', String(m.id === id)));
    const planning = id === 'design' || id === 'replan';
    planForm.hidden = !planning;
    revForm.hidden = id !== 'reverse';
    upForm.hidden = id !== 'upgrade';
    currentBlock.hidden = id !== 'replan';
    planTitle.textContent = id === 'replan' ? 'Replan after a miss' : 'Design an item';
    planGo.textContent = id === 'replan' ? 'Replan' : 'Plan item';
    clear(planNote);
    if (planning) planStock.append(stockBox);
    else if (id === 'upgrade') upStock.append(stockBox);
    for (const m of MODES) outs[m.id].box.hidden = m.id !== id;
  }

  root.append(h('div', { class: 'planner' },
    h('div', { class: 'pl-modes', role: 'group', 'aria-label': 'Planner workflow' }, modeBtns),
    h('div', { class: 'pl-split' },
      h('div', { class: 'pl-forms' }, planForm, revForm, upForm),
      h('div', { class: 'pl-outs', 'aria-live': 'polite' }, MODES.map((m) => outs[m.id].box)))));

  renderStock();
  setMode('design');
  loadCatalog();
}
