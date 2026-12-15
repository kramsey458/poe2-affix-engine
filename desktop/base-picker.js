// Base picker: one dialog to browse, compare and choose a base and its item level.
// It reads only the catalogue it is given. Nothing is fetched and no odds are computed here.
import { h, clear, chip, notice, icon, popup } from './dom.js';

const arr = (x) => (Array.isArray(x) ? x : []);
const dict = (x) => (x && typeof x === 'object' && !Array.isArray(x) ? Object.entries(x) : []);
const num = (v) => {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  return typeof v === 'string' && v.trim() !== '' && Number.isFinite(Number(v)) ? Number(v) : null;
};
const level = (v) => { const n = num(v); return Number.isInteger(n) && n >= 1 && n <= 100 ? n : null; };
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const human = (s) => String(s).replace(/_/g, ' ').replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/\s+/g, ' ').trim();
const fold = (s) => String(s).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

const GROUPS = ['Weapons and quivers', 'Armour', 'Jewellery', 'Other'];
const GROUP_OF = { Bows: 0, Crossbows: 0, Quivers: 0, Body_Armours: 1, Helmets: 1, Gloves: 1, Boots: 1, Shields: 1, Amulets: 2, Rings: 2, Belts: 2 };
const TYPE_LABEL = { Body_Armours: 'Body armour' };
const DEFENCES = { armour: ['Armour', 'Armour'], evasion: ['Evasion', 'Evasion'], energy_shield: ['ES', 'Energy shield'] };
const UNVERIFIED = 'Unverified base. Ordinary availability is not confirmed in the local audit. Comparison only.';
let opened = 0;

// The stored implicit uses a literal backslash-n or a real newline between lines, and {variant:n} for alternatives.
function implicitLines(text) {
  const plain = [], variants = [];
  for (const line of String(text || '').split(/\\n|\r?\n/).map((s) => s.trim()).filter(Boolean)) {
    const m = /^\{variant:[^}]*\}\s*(.*)$/.exec(line);
    if (m) variants.push(m[1]); else plain.push(line);
  }
  if (variants.length === 1) plain.push(variants[0]);
  if (variants.length > 1) {
    let stem = variants[0];
    for (const v of variants) while (stem && !v.startsWith(stem)) stem = stem.slice(0, -1);
    stem = stem.slice(0, stem.lastIndexOf(' ') + 1);
    plain.push(`${stem}one of ${variants.length}: ${variants.map((v) => v.slice(stem.length)).join(' / ')}`);
  }
  return plain;
}

function columns(type) {
  const rows = type.rows, cols = [];
  const metric = (key, label, name, title, track, value, fmt, show) => {
    if (!rows.some((r) => value(r) !== null)) return;
    cols.push({ kind: 'metric', key, label, name, title, track, value, fmt, show: show || ((r) => fmt(value(r))), delta: !show, numeric: true, first: -1 });
  };
  metric('pdps', 'pDPS', 'pDPS', 'Physical damage per second of the plain base', '58px', (r) => r.native.pdps, (v) => v.toFixed(1));
  metric('phys', 'Physical', 'Physical damage', 'Physical damage of the plain base. Sorted by the average.', '76px',
    (r) => (r.native.min === null || r.native.max === null ? null : (r.native.min + r.native.max) / 2), null, (r) => `${r.native.min}–${r.native.max}`);
  metric('aps', 'APS', 'Attacks per second', 'Attacks per second of the plain base', '50px', (r) => r.native.aps, (v) => v.toFixed(2));
  metric('crit', 'Crit', 'Critical hit chance', 'Critical hit chance of the plain base', '54px', (r) => r.native.crit, (v) => Number(v.toFixed(2)) + '%');
  const keys = [...new Set(rows.flatMap((r) => Object.keys(r.defences)))];
  keys.sort((a, b) => (a in DEFENCES ? Object.keys(DEFENCES).indexOf(a) : 9) - (b in DEFENCES ? Object.keys(DEFENCES).indexOf(b) : 9) || a.localeCompare(b));
  for (const k of keys) {
    const [label, name] = DEFENCES[k] || [cap(human(k)), cap(human(k))];
    metric('def-' + k, label, name, name + ' of the plain base', '78px', (r) => r.defences[k] ?? null, (v) => String(Math.round(v * 10) / 10));
  }
  const wide = !cols.length;
  type.implicitCol = wide;
  return [
    { kind: 'name', key: 'name', label: 'Base', name: 'name', track: wide ? 'minmax(140px,.8fr)' : 'minmax(160px,1fr)', value: (r) => fold(r.name), first: 1 },
    ...(wide ? [{ kind: 'implicit', key: 'implicit', label: 'Implicit', name: 'implicit', track: 'minmax(160px,1.5fr)', value: (r) => (r.implicit.length ? fold(r.implicit.join(' ')) : null), first: 1 }] : []),
    ...cols,
    { kind: 'drop', key: 'drop', label: 'Drop', name: 'drop level', title: 'Drop level. No copy of this base has a lower item level.', track: '50px', value: (r) => r.drop, numeric: true, first: -1 },
    { kind: 'req', key: 'req', label: 'Requires', name: 'required level', title: 'Requirement of the plain base. Modifiers can raise the level needed to equip it.', track: '118px', value: (r) => r.level ?? 0, first: -1 },
    { kind: 'fit', key: 'fit', label: 'Item level', track: '142px' },
  ];
}

function build(catalog) {
  const types = new Map(), slots = new Map(), rows = [];
  for (const s of arr(catalog && catalog.slots)) {
    if (!s || typeof s.slot !== 'string' || slots.has(s.slot)) continue;
    const m = /^(.+?)((?:_(?:str|dex|int))+)$/.exec(s.slot);
    const key = m ? m[1] : s.slot, attrs = m ? m[2].slice(1).split('_') : [];
    let type = types.get(key);
    if (!type) types.set(key, type = { key, label: TYPE_LABEL[key] || key.replaceAll('_', ' '), slots: [], rows: [] });
    const info = { slot: s.slot, type, label: attrs.map(cap).join(' / '), families: arr(s.families) };
    type.slots.push(info);
    slots.set(s.slot, info);
    for (const b of arr(s.bases)) {
      if (!b || typeof b.id !== 'string' || !b.id) continue;
      const n = b.native && typeof b.native === 'object' ? b.native : {};
      const tail = b.id.split('/').pop();
      const row = {
        key: 'b' + rows.length, id: b.id, slot: s.slot, info, type, tail, name: String(b.name || tail),
        drop: num(b.drop), level: num(b.base_level), verified: b.verified === true, implicit: implicitLines(b.implicit),
        attrs: dict(b.attributes).map(([k, v]) => [k, num(v)]).filter(([, v]) => v),
        defences: Object.fromEntries(dict(b.defences).map(([k, v]) => [k, num(v)]).filter(([, v]) => v)),
        native: { pdps: num(n.pdps), min: num(n.physical_min), max: num(n.physical_max), aps: num(n.aps), crit: num(n.crit) },
      };
      row.hay = fold([row.name, row.implicit.join(' '), type.label, info.label, tail].join(' '));
      type.rows.push(row);
      rows.push(row);
    }
  }
  const list = [...types.values()].filter((t) => t.rows.length);
  for (const type of list) {
    const seen = new Map();
    for (const r of type.rows) seen.set(r.name, (seen.get(r.name) || 0) + 1);
    for (const r of type.rows) r.dup = seen.get(r.name) > 1;
    type.cols = columns(type);
    type.group = GROUP_OF[type.key] ?? (type.rows.some((r) => r.native.pdps !== null || r.native.aps !== null) ? 0 : type.rows.some((r) => Object.keys(r.defences).length) ? 1 : 3);
  }
  return { types: list, slots, rows };
}

// pickBase({catalog, slot, base, ilvl, goals, onSave}) opens the dialog and returns it.
// onSave({slot, base, ilvl}) runs once, after the dialog has closed, and only when something changed.
export function pickBase({ catalog, slot, base, ilvl, goals, onSave } = {}) {
  const model = build(catalog);
  if (!model.rows.length) return popup('Choose your base', notice('The catalogue has no bases to choose from.', 'block'));

  const uid = 'bp' + (++opened);
  const current = model.rows.find((r) => r.slot === slot && r.id === base) || null;
  const home = model.slots.get(slot) || null;
  const startLevel = level(ilvl);
  const families = new Map(arr(home && home.families).map((f) => [f.family, f]));
  const targets = (home ? arr(goals) : []).filter((g) => g && num(g.level) !== null).map((g) => {
    const tier = arr((families.get(g.family) || {}).tiers).find((t) => t.level === num(g.level));
    return { level: num(g.level), optional: !!g.optional, label: (tier && tier.effect) || human(g.family), tier: (tier && tier.name) || '' };
  }).sort((a, b) => a.level - b.level);
  const floor = targets.reduce((m, t) => Math.max(m, t.level), 0);
  const allTargets = targets.length === 1 ? 'your target' : 'all ' + targets.length + ' targets';

  const S = { type: (current && current.type) || (home && home.type) || model.types[0], attr: new Map(), q: [],
    sort: { key: 'drop', dir: -1 }, ilvl: startLevel, sel: current, fitOnly: false, verifiedOnly: false };
  if (home && home.type.slots.length > 1) S.attr.set(home.type, home.slot);
  let shown = [];
  let dialog = null;

  const tooLow = (r) => r.drop !== null && S.ilvl !== null && r.drop > S.ilvl;
  const passes = (r) => S.q.every((t) => r.hay.includes(t)) && !(S.fitOnly && tooLow(r)) && !(S.verifiedOnly && !r.verified);
  const inView = (r) => !S.attr.get(S.type) || r.slot === S.attr.get(S.type);
  const needOf = (r) => Math.max(r.drop ?? 1, r.slot === slot ? floor : 1);
  const rowOf = (r) => (r ? [...list.children].find((el) => el.getAttribute('data-key') === r.key) : null) || null;

  // ----- fixed parts -----
  const search = h('input', { type: 'search', class: 'bp-search', placeholder: 'Search name, implicit or attribute', 'aria-label': 'Search bases',
    autocomplete: 'off', spellcheck: 'false', enterkeyhint: 'search' });
  const levelInput = h('input', { type: 'number', class: 'bp-level', id: uid + '-ilvl', min: 1, max: 100, step: 1, inputmode: 'numeric', value: startLevel ?? '' });
  const stepBy = (d) => setLevel(Math.min(100, Math.max(1, (S.ilvl ?? startLevel ?? 1) + d)));
  const bar = h('div', { class: 'bp-bar' }, search,
    h('div', { class: 'bp-ilvl' },
      h('label', { for: uid + '-ilvl', title: 'The item level shown on your gear' }, h('span', { class: 'bp-long' }, 'Item level'), h('span', { class: 'bp-short' }, 'ilvl')),
      h('div', { class: 'bp-stepper' },
        h('button', { type: 'button', 'aria-label': 'Lower item level', onclick: () => stepBy(-1) }, '−'), levelInput,
        h('button', { type: 'button', 'aria-label': 'Raise item level', onclick: () => stepBy(1) }, '+'))));

  const rungs = [...new Set(targets.map((t) => t.level))].map((at) => {
    const upto = targets.filter((t) => t.level <= at).length;
    return { at, el: h('button', { type: 'button', class: 'bp-rung', title: targets.filter((t) => t.level === at).map((t) => t.label).join('\n'),
      'aria-label': `Set item level ${at}. Unlocks ${upto === targets.length ? allTargets : upto + ' of ' + targets.length + ' targets'}.`, onclick: () => setLevel(at) },
      'Item level ' + at, h('small', null, upto === targets.length ? allTargets : upto + ' of ' + targets.length)) };
  });
  const targetItems = targets.map((t) => ({ t, el: h('li', null, h('span', null, t.label),
    h('small', null, [t.tier, 'item level ' + t.level, t.optional ? 'optional' : ''].filter(Boolean).join(' · '))) }));
  const ladderText = h('span', { class: 'bp-ladder-text' });
  const ladder = h('div', { class: 'bp-ladder', hidden: !targets.length },
    h('span', { class: 'eyebrow' }, 'Targets unlock at'), rungs.map((x) => x.el), ladderText,
    h('details', { class: 'bp-targets' }, h('summary', null, 'Show ' + plural(targets.length, 'target')), h('ul', null, targetItems.map((x) => x.el))));

  const toggle = (label, title, key) => {
    const el = h('button', { type: 'button', class: 'bp-toggle', 'aria-pressed': 'false', title, onclick: () => {
      S[key] = !S[key];
      el.setAttribute('aria-pressed', String(S[key]));
      drawRail(); drawSegments(); drawList();
    } }, label);
    return el;
  };
  const fitToggle = toggle('Hide bases above item level', 'Hide bases whose drop level is above the item level', 'fitOnly');
  const verifiedToggle = model.rows.some((r) => !r.verified) ? toggle('Verified only', 'Hide bases whose ordinary availability is not confirmed', 'verifiedOnly') : null;
  const rail = h('nav', { class: 'bp-rail', 'aria-label': 'Equipment type' });
  const segments = h('div', { class: 'bp-seg', role: 'group', 'aria-label': 'Attribute type' });
  const count = h('p', { class: 'bp-count', 'aria-live': 'polite' });
  const head = h('div', { class: 'bp-head' });
  const list = h('div', { class: 'bp-list', role: 'listbox', 'aria-label': 'Bases', 'aria-orientation': 'vertical' });
  const empty = h('div', { class: 'bp-empty', hidden: true });
  const scroll = h('div', { class: 'bp-scroll' }, head, list, empty);
  const pane = h('div', { class: 'bp-pane' },
    h('div', { class: 'bp-subbar' }, segments, h('div', { class: 'bp-filters' }, fitToggle, verifiedToggle), count),
    scroll, h('p', { class: 'bp-hint' }, '↑ ↓ browse and compare · Enter uses the selected base · type to search'));
  const foot = h('div', { class: 'bp-foot' });
  const root = h('div', { class: 'bp-root' }, bar, ladder, h('div', { class: 'bp-main' }, rail, pane), foot);

  function keepFocus(box, fn) {
    const active = document.activeElement;
    const key = active && box.contains(active) ? active.getAttribute('data-key') : null;
    fn();
    if (key === null) return;
    const el = [...box.querySelectorAll('[data-key]')].find((x) => x.getAttribute('data-key') === key);
    if (el) el.focus({ preventScroll: true });
  }

  function mark(text) {
    const folded = fold(text);
    if (!S.q.length || folded.length !== text.length) return text;
    const hit = new Array(text.length).fill(false);
    for (const t of S.q) for (let i = folded.indexOf(t); i >= 0; i = folded.indexOf(t, i + t.length)) hit.fill(true, i, i + t.length);
    const out = [];
    for (let i = 0; i < text.length;) {
      let j = i;
      while (j < text.length && hit[j] === hit[i]) j++;
      out.push(hit[i] ? h('mark', null, text.slice(i, j)) : text.slice(i, j));
      i = j;
    }
    return out;
  }

  // What the chosen item level means for one base and the current targets.
  function status(r) {
    const n = targets.length, low = tooLow(r);
    if (r.drop === null) return { tone: 'quiet', main: 'Drop level unknown', sub: '' };
    if (n && r.slot !== slot) return { tone: 'warn', main: 'Clears ' + plural(n, 'target'), sub: low ? 'Needs item level ' + r.drop : 'Different modifier table' };
    if (!n) return low ? { tone: 'block', main: 'Needs item level ' + r.drop, sub: '' } : { tone: 'ok', main: 'Available', sub: 'From item level ' + r.drop };
    if (low) return { tone: 'block', main: 'Needs item level ' + r.drop, sub: floor > r.drop ? 'Targets need ' + floor : 'Then ' + allTargets };
    if (S.ilvl !== null && S.ilvl < floor) {
      return { tone: 'warn', main: targets.filter((t) => t.level <= S.ilvl).length + ' of ' + plural(n, 'target'), sub: 'All from item level ' + needOf(r) };
    }
    return { tone: 'ok', main: n === 1 ? 'Target fits' : 'All ' + n + ' targets', sub: 'From item level ' + needOf(r) };
  }

  function cell(c, r, ctx, st) {
    if (c.kind === 'name') {
      const tags = [r === current ? chip('Current', 'ice') : null, r.verified ? null : h('span', { class: 'chip chip-warn', title: UNVERIFIED }, 'Unverified'),
        ctx.mixed && r.info.label ? chip(r.info.label, 'quiet') : null].filter(Boolean);
      return h('span', { class: 'bp-c bp-name' },
        h('span', { class: 'bp-title' }, h('strong', null, mark(r.name)),
          r.dup ? h('code', { class: 'bp-var', title: 'Another base has this name. This one is ' + r.id }, r.tail) : null, tags),
        !ctx.implicitCol && r.implicit.length ? h('span', { class: 'bp-imp', title: r.implicit.join('\n') }, mark(r.implicit.join(' · '))) : null);
    }
    if (c.kind === 'implicit') {
      return h('span', { class: 'bp-c bp-impcol' + (r.implicit.length ? '' : ' bp-nil'), title: r.implicit.join('\n') || null }, r.implicit.length ? mark(r.implicit.join(' · ')) : 'No implicit');
    }
    if (c.kind === 'metric') {
      const v = c.value(r);
      if (v === null) return h('span', { class: 'bp-c bp-num bp-nil', 'data-label': c.label }, '—');
      const best = ctx.best.get(c.key) === v;
      const ref = c.delta && ctx.ref && ctx.ref !== r ? c.value(ctx.ref) : null;
      const d = ref === null ? 0 : v - ref, text = d ? c.fmt(Math.abs(d)) : '';
      return h('span', { class: 'bp-c bp-num' + (best ? ' bp-best' : ''), 'data-label': c.label, title: best ? 'Highest ' + c.name.toLowerCase() + ' in this list' : null },
        h('span', { class: 'bp-v' }, c.show(r)),
        d && parseFloat(text) ? h('span', { class: 'bp-d ' + (d > 0 ? 'up' : 'dn'), title: 'Compared with ' + ctx.ref.name }, (d > 0 ? '+' : '−') + text) : null);
    }
    if (c.kind === 'drop') return h('span', { class: 'bp-c bp-num' + (r.drop === null ? ' bp-nil' : ''), 'data-label': 'Drop' }, h('span', { class: 'bp-v' }, r.drop ?? '—'));
    if (c.kind === 'req') {
      return h('span', { class: 'bp-c bp-req', 'data-label': 'Requires' }, h('span', null, r.level !== null ? 'Level ' + r.level : r.attrs.length ? '' : 'None'),
        r.attrs.length ? h('span', { class: 'bp-small' }, r.attrs.map(([k, v]) => v + ' ' + cap(k)).join(' · ')) : null);
    }
    return h('span', { class: 'bp-c bp-fit bp-' + st.tone }, h('span', { class: 'bp-st' }, st.tone === 'ok' ? icon('check') : null, st.main),
      st.sub ? h('span', { class: 'bp-small' }, st.sub) : null);
  }

  function rowEl(r, ctx) {
    const st = status(r), on = S.sel === r;
    return h('button', { type: 'button', role: 'option', class: 'bp-row' + (tooLow(r) ? ' is-low' : '') + (on ? ' is-on' : ''),
      'aria-selected': String(on), tabindex: '-1', 'data-key': r.key, onclick: () => select(r), ondblclick: () => { select(r); commit(); } },
      S.type.cols.map((c) => cell(c, r, ctx, st)));
  }

  function sorted(rows) {
    const col = S.type.cols.find((c) => c.key === S.sort.key && c.value) || S.type.cols.find((c) => c.key === 'drop');
    return rows.sort((a, b) => {
      const x = col.value(a), y = col.value(b);
      if (x !== y) {
        if (x === null) return 1;
        if (y === null) return -1;
        return (typeof x === 'string' ? x.localeCompare(y) : x - y) * S.sort.dir;
      }
      return a.name.localeCompare(b.name) || (a.drop ?? 0) - (b.drop ?? 0) || a.id.localeCompare(b.id);
    });
  }

  function drawList() {
    const type = S.type;
    shown = sorted(type.rows.filter((r) => passes(r) && inView(r)));
    const best = new Map();
    for (const c of type.cols) {
      if (c.kind !== 'metric') continue;
      const values = shown.map(c.value).filter((v) => v !== null), top = Math.max(...values);
      if (values.length > 1 && values.some((v) => v !== top)) best.set(c.key, top);
    }
    const ctx = { best, ref: current && current.type === type ? current : null, implicitCol: type.implicitCol, mixed: type.slots.length > 1 && !S.attr.get(type) };
    pane.style.setProperty('--bp-cols', type.cols.map((c) => c.track).join(' '));
    keepFocus(list, () => clear(list).append(...shown.map((r) => rowEl(r, ctx))));
    rove();
    clear(count).append(shown.length === type.rows.length ? plural(shown.length, 'base') : shown.length + ' of ' + plural(type.rows.length, 'base'));
    clear(empty);
    empty.hidden = shown.length > 0;
    list.hidden = !shown.length;
    if (shown.length) return;
    const inType = type.rows.filter(passes).length;
    const reset = (label, fn) => h('button', { type: 'button', onclick: () => { fn(); draw(); search.focus(); } }, label);
    empty.append(h('p', null, 'No bases in ' + type.label.toLowerCase() + ' match these filters.'), h('div', { class: 'actions' },
      inType ? reset('Show all ' + plural(inType, 'match') + ' in ' + type.label.toLowerCase(), () => S.attr.delete(type)) : null,
      S.q.length ? reset('Clear search', () => { search.value = ''; S.q = []; }) : null,
      S.fitOnly ? reset('Show bases above item level', () => { S.fitOnly = false; fitToggle.setAttribute('aria-pressed', 'false'); }) : null,
      S.verifiedOnly ? reset('Show unverified bases', () => { S.verifiedOnly = false; verifiedToggle.setAttribute('aria-pressed', 'false'); }) : null,
      model.types.filter((t) => t !== type && t.rows.some(passes)).map((t) => reset(t.label + ' · ' + t.rows.filter(passes).length, () => openType(t, false)))));
  }

  function rove() {
    const els = [...list.children];
    const at = els.find((el) => S.sel && el.getAttribute('data-key') === S.sel.key) || els[0];
    for (const el of els) el.setAttribute('tabindex', el === at ? '0' : '-1');
  }

  function drawRail() {
    keepFocus(rail, () => {
      clear(rail);
      GROUPS.forEach((name, g) => {
        const types = model.types.filter((t) => t.group === g);
        if (!types.length) return;
        rail.append(h('div', { class: 'bp-group' }, h('div', { class: 'eyebrow' }, name), types.map((t) => {
          const n = t.rows.filter(passes).length, on = t === S.type, mine = home && home.type === t;
          return h('button', { type: 'button', class: 'bp-type' + (on ? ' is-on' : '') + (n ? '' : ' is-none'), 'aria-current': on ? 'true' : null, 'data-key': t.key,
            'aria-label': `${t.label}, ${plural(n, 'base')}${mine ? ', your current item type' : ''}`, onclick: () => openType(t) },
            h('span', null, t.label), mine ? h('span', { class: 'bp-dot', title: 'Your current item type' }) : null, h('span', { class: 'bp-n' }, n));
        })));
      });
    });
  }

  function drawSegments() {
    const type = S.type, pick = S.attr.get(type), rows = type.rows.filter(passes);
    segments.hidden = type.slots.length < 2;
    const seg = (label, value, n, mine) => h('button', { type: 'button', class: 'bp-toggle', 'aria-pressed': String(pick === value), 'data-key': value || 'all',
      title: mine ? 'Your current item type. Other types use a different modifier table.' : null,
      onclick: () => { if (value) S.attr.set(type, value); else S.attr.delete(type); drawSegments(); drawList(); scroll.scrollTop = 0; } },
      label, mine ? h('span', { class: 'bp-dot' }) : null, h('span', { class: 'bp-n' }, n));
    keepFocus(segments, () => clear(segments).append(seg('All', undefined, rows.length, false),
      ...type.slots.map((s) => seg(s.label || type.label, s.slot, rows.filter((r) => r.slot === s.slot).length, s === home))));
  }

  function drawHead() {
    keepFocus(head, () => clear(head).append(...S.type.cols.map((c) => {
      const cls = 'bp-th' + (c.numeric ? ' bp-num' : '');
      if (!c.value) return h('span', { class: cls }, targets.length ? 'Your targets' : 'Item level');
      const on = S.sort.key === c.key;
      return h('button', { type: 'button', class: cls + (on ? ' is-on' : ''), title: c.title || null, 'data-key': c.key, 'aria-pressed': String(on),
        'aria-label': 'Sort by ' + c.name + (on ? (S.sort.dir > 0 ? ', now ascending' : ', now descending') : ''),
        onclick: () => { S.sort = { key: c.key, dir: on ? -S.sort.dir : c.first }; drawHead(); drawList(); } },
        c.label, on ? h('span', { class: 'bp-arrow' + (S.sort.dir > 0 ? ' up' : '') }, icon('down')) : null);
    })));
  }

  function drawLadder() {
    if (!targets.length) return;
    const got = S.ilvl === null ? 0 : targets.filter((t) => t.level <= S.ilvl).length;
    for (const x of rungs) x.el.classList.toggle('is-met', S.ilvl !== null && x.at <= S.ilvl);
    for (const x of targetItems) x.el.classList.toggle('is-met', S.ilvl !== null && x.t.level <= S.ilvl);
    ladderText.classList.toggle('is-short', S.ilvl !== null && got < targets.length);
    clear(ladderText).append(S.ilvl === null ? 'Enter an item level.'
      : got === targets.length ? `Item level ${S.ilvl} unlocks ${allTargets}.`
        : `Item level ${S.ilvl} unlocks ${got} of ${targets.length}. Item level ${floor} unlocks ${allTargets}.`);
  }

  function trade(r) {
    if (!current || r === current) return null;
    const bits = [];
    if (r.type === current.type) {
      for (const c of r.type.cols) {
        if (c.kind !== 'metric') continue;
        const a = c.value(current), b = c.value(r);
        if (a === null || b === null || a === b) continue;
        if (!c.delta) { bits.push(chip(`${c.name} ${c.show(current)} → ${c.show(r)}`, 'quiet')); continue; }
        const text = c.fmt(Math.abs(b - a)), sign = b > a ? '+' : '−';
        if (parseFloat(text)) bits.push(chip(`${c.name} ${sign}${text}${a > 0 ? ` (${sign}${Math.round(Math.abs(b - a) / a * 100)}%)` : ''}`, b > a ? 'ice' : 'warn'));
      }
    }
    if (current.drop !== r.drop) bits.push(chip(`Drop level ${current.drop ?? 'unknown'} → ${r.drop ?? 'unknown'}`, 'quiet'));
    if (current.level !== r.level) bits.push(chip(`Required level ${current.level ?? 'none'} → ${r.level ?? 'none'}`, 'quiet'));
    const have = (x, k) => (x.attrs.find(([key]) => key === k) || [k, 0])[1];
    for (const k of new Set([...current.attrs, ...r.attrs].map(([key]) => key))) {
      if (have(current, k) !== have(r, k)) bits.push(chip(`${cap(k)} ${have(current, k)} → ${have(r, k)}`, 'quiet'));
    }
    return h('div', { class: 'bp-trade' }, h('span', { class: 'bp-vs' }, 'Versus ' + current.name + (current.dup ? ' ' + current.tail : '')),
      bits.length ? h('span', { class: 'chips' }, bits) : h('span', { class: 'bp-vs' }, '· same recorded stats and requirements'));
  }

  function drawFoot() {
    const r = S.sel, lvl = S.ilvl, low = !!r && tooLow(r), use = low ? r.drop : lvl, notes = [];
    let go = null;
    if (lvl === null) notes.push(notice('Enter an item level from 1 to 100.', 'block'));
    else if (r) {
      if (low) notes.push(notice(`No ${r.name} has an item level below ${r.drop}. Saving sets the item level to ${r.drop}.`, 'block'));
      if (targets.length && r.slot !== slot) {
        notes.push(notice(`Changing item type clears your ${plural(targets.length, 'target modifier')}. You can pick new ones after saving.`, 'warn'));
      } else if (targets.length && use < floor) {
        const short = targets.filter((t) => t.level > use).length, need = needOf(r);
        notes.push(h('p', { class: 'notice notice-warn' }, `${plural(short, 'target')} ${short === 1 ? 'needs' : 'need'} a higher item level than ${use} and will be flagged. `,
          h('button', { type: 'button', class: 'subtle', onclick: () => { setLevel(need); if (go) go.focus(); } }, 'Set item level ' + need)));
      }
      if (!r.verified) notes.push(notice(UNVERIFIED, 'warn'));
    }
    const same = !!r && r === current && lvl !== null && use === startLevel;
    go = h('button', { type: 'button', class: 'primary full', disabled: !r || lvl === null, onclick: commit },
      !r ? 'Choose a base' : same ? 'Keep current base' : low ? 'Use at item level ' + r.drop : r === current ? 'Use item level ' + lvl : 'Use this base', icon('check'));
    const before = current ? current.implicit.join(' · ') : '', after = r ? r.implicit.join(' · ') : '';
    const req = r ? [r.level !== null ? 'requires level ' + r.level : '', ...r.attrs.map(([k, v]) => v + ' ' + cap(k))].filter(Boolean).join(', ') : '';
    clear(foot).append(
      h('div', { class: 'bp-choice', 'aria-live': 'polite' }, r ? [
        h('div', { class: 'eyebrow' }, r === current ? 'Current base' : 'Selected base'),
        h('div', { class: 'bp-pick' }, r.name, r.dup ? h('code', { class: 'bp-var', title: r.id }, r.tail) : null),
        h('p', { class: 'bp-meta' }, [r.type.label + (r.info.label ? ' · ' + r.info.label : ''), use !== null ? 'Item level ' + use : '', r.drop !== null ? 'Drop level ' + r.drop : '', req].filter(Boolean).join(' · ')),
        current && r !== current && before !== after ? h('p', { class: 'bp-meta' }, 'Implicit: ' + (before || 'none') + ' → ' + (after || 'none'))
          : after ? h('p', { class: 'bp-meta' }, 'Implicit: ' + after) : null,
        trade(r),
      ] : h('p', { class: 'bp-meta' }, 'Pick a base from the list. Nothing changes until you confirm.')),
      h('div', { class: 'bp-go' }, notes, go));
  }

  function draw() { drawRail(); drawSegments(); drawHead(); drawList(); drawFoot(); }

  function select(r) {
    S.sel = r;
    for (const el of list.children) {
      const on = el.getAttribute('data-key') === r.key;
      el.classList.toggle('is-on', on);
      el.setAttribute('aria-selected', String(on));
      el.setAttribute('tabindex', on ? '0' : '-1');
    }
    drawFoot();
  }

  function openType(t, reveal = true) {
    S.type = t;
    if (!t.cols.some((c) => c.key === S.sort.key && c.value)) S.sort = { key: 'drop', dir: -1 };
    if (!t.rows.some((r) => passes(r) && inView(r))) S.attr.delete(t);
    if (!reveal) return;
    draw();
    scroll.scrollTop = 0;
  }

  function setLevel(v) {
    S.ilvl = level(v);
    levelInput.value = S.ilvl ?? '';
    levelChanged();
  }
  function levelChanged() {
    levelInput.setAttribute('aria-invalid', String(S.ilvl === null));
    drawLadder(); drawRail(); drawSegments(); drawList(); drawFoot();
  }

  // Saves the selection. A base whose drop level is above the item level is saved at its drop level, as the button says.
  function commit() {
    const r = S.sel;
    if (!r || S.ilvl === null) return;
    const use = tooLow(r) ? r.drop : S.ilvl;
    const same = r === current && use === startLevel;
    if (dialog) dialog.close();
    if (!same && typeof onSave === 'function') onSave({ slot: r.slot, base: r.id, ilvl: use });
  }

  // ----- input -----
  search.addEventListener('input', () => {
    S.q = fold(search.value).split(/\s+/).filter(Boolean);
    // Follow the search to wherever it matches, so one query covers the whole catalogue.
    if (S.q.length && !S.type.rows.some((r) => passes(r) && inView(r))) {
      if (S.type.rows.some(passes)) S.attr.delete(S.type);
      else { const t = model.types.find((x) => x.rows.some(passes)); if (t) openType(t, false); }
    }
    drawRail(); drawSegments(); drawHead(); drawList();
    scroll.scrollTop = 0;
  });
  search.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && search.value) {
      e.preventDefault();
      search.value = ''; S.q = [];
      drawRail(); drawSegments(); drawList();
    } else if (e.key === 'ArrowDown' && shown.length) {
      e.preventDefault();
      const r = shown.includes(S.sel) ? S.sel : shown[0];
      select(r);
      rowOf(r).focus();
    } else if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      const r = S.q.length ? shown[0] : S.sel;
      if (!r) return;
      if (r === S.sel) commit();
      else { select(r); const el = rowOf(r); if (el) el.scrollIntoView({ block: 'nearest' }); }
    }
  });
  levelInput.addEventListener('input', () => { S.ilvl = level(levelInput.value); levelChanged(); });
  levelInput.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) { e.preventDefault(); commit(); } });
  list.addEventListener('keydown', (e) => {
    const els = [...list.children], i = els.indexOf(e.target);
    if (i < 0 || e.ctrlKey || e.metaKey || e.altKey) return;
    const jump = { ArrowDown: i + 1, ArrowUp: i - 1, PageDown: i + 8, PageUp: i - 8, Home: 0, End: els.length - 1 }[e.key];
    if (jump !== undefined) {
      e.preventDefault();
      if (jump < 0 && e.key === 'ArrowUp') { search.focus(); return; }
      const j = Math.min(els.length - 1, Math.max(0, jump));
      select(shown[j]);
      els[j].focus();
    } else if (e.key === 'Enter' && shown[i] === S.sel) {
      e.preventDefault();
      commit();
    } else if (e.key.length === 1 && e.key !== ' ') {
      search.focus(); // the typed character lands in the search box
    }
  });
  root.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); commit(); } });

  drawLadder();
  draw();
  dialog = popup('Choose your base', root, 'bp');
  const picked = rowOf(S.sel);
  if (picked) picked.scrollIntoView({ block: 'center' });
  if (window.matchMedia('(hover: hover) and (pointer: fine)').matches) search.focus({ preventScroll: true });
  return dialog;
}
