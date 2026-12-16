// Craft guide: the best next click for the item in hand, then the next one after whatever rolled.
// Every figure comes from ctx.api.guide. Nothing is estimated here.
import { h, clear, icon, action, popup, notice, sideName, link } from './dom.js';
import { currencyLine, itemState, rarityAfter, statText } from './step-view.js';
import { emblem } from './art.js';

const BASE = 'Fresh base';
const STALE = Symbol('superseded');
const VERDICT = {
  done: ['Finished', 'check'], keep: ['Worth keeping', 'check'], up: ['Closer', 'trend'], same: ['No change', 'rotate'],
  down: ['Setback', 'caution'], over: ['Start over', 'close'],
};
const STATE = { missing: 'Missing', have: 'On the item', low: 'Tier too low', crafted: 'Crafted', locked: 'Fractured' };
// Preferences for this tab only. They follow the player from one target to the next.
const settings = { area: null, on: new Set(), off: new Set(), scarcity: new Map() };

function amount(n) {
  if (!n) return '0';
  if (n >= 1e6) return (n / 1e6).toFixed(1) + ' million';
  if (n >= 10) return Math.round(n).toLocaleString('en-US');
  return n >= .01 ? String(Number(n.toFixed(n >= 1 ? 1 : 2))) : '<0.01';
}
function percent(x) {
  const p = x * 100;
  if (p <= 0) return '0%';
  if (p >= 99.95) return p > 99.9999 ? '100%' : '>99.9%';
  return p >= 10 ? p.toFixed(0) + '%' : p >= .01 ? Number(p.toPrecision(2)) + '%' : '<0.01%';
}
const plural = (n, word) => amount(n) + ' ' + word + (amount(n) === '1' ? '' : 's');

// ----- item state: rarity and slot use, as the step cards show it -----
function stateOf(item, targets) {
  const used = (side) => item.other[side][0] + item.other[side][1]
    + targets.filter((t) => t.side === side && item.targets[t.family] !== 'missing').length;
  return { rarity: item.rarity, P: used('P'), S: used('S') };
}
// What one click leaves behind before its result is known. The side is given only where the rules fix it.
const GROWS = { transmute: 1, augment: 1, regal: 1, exalt: 1, annul: -1 };
function clicked(was, kind, names) {
  const rarity = rarityAfter(was.rarity, names);
  if (kind === 'fracture' || kind === 'restart') return { ...was, rarity };
  const change = kind === 'essence' ? Number(rarity !== was.rarity) : GROWS[kind] || 0;
  const side = names.some((n) => /Sinistral (Exaltation|Annulment)/.test(n)) ? 'P'
    : names.some((n) => /Dextral (Exaltation|Annulment)/.test(n)) ? 'S'
      : kind === 'augment' && was.P + was.S === 1 ? (was.P ? 'S' : 'P') : null;
  if (change && side) return { ...was, rarity, [side]: was[side] + change };
  return { rarity, mods: was.P + was.S + change };
}

// A solve cannot be interrupted, so while one runs only the newest request waits behind it.
let busy = false;
let waiting = null;
function solve(api, body) {
  return new Promise((resolve, reject) => {
    waiting?.reject(STALE);
    waiting = { body, resolve, reject };
    if (!busy) pump(api);
  });
}
async function pump(api) {
  busy = true;
  while (waiting) {
    const job = waiting;
    waiting = null;
    try { job.resolve(await api.guide(job.body)); } catch (err) { job.reject(err); }
  }
  busy = false;
}

/** payload: slot, base, ilvl, goals, plus item or text. alive() turns false once the target has changed. */
export function craftGuide({ api, payload, alive, notes = [] }) {
  const root = h('div', { class: 'craft-guide', 'aria-live': 'off' });
  let data = null;
  let start = null;
  let history = [];
  let failure = '';
  const compared = new Map();

  const toolbox = () => ({
    ...(settings.area ? { area: settings.area } : {}), on: [...settings.on], off: [...settings.off],
    scarcity: Object.fromEntries(settings.scarcity),
  });
  const target = { slot: payload.slot, base: payload.base, ilvl: payload.ilvl, goals: payload.goals };
  const request = (extra) => ({ ...target, toolbox: toolbox(), ...extra });

  async function load(extra, focus = false) {
    failure = '';
    let timer;
    if (data && !data.ask) {
      root.setAttribute('aria-busy', 'true');
      root.inert = true;
    } else {
      const wait = h('p', { class: 'empty', role: 'status' }, 'Working out the best click…');
      clear(root).append(wait);
      const since = Date.now();
      timer = setInterval(() => {
        if (!alive()) { clearInterval(timer); return; }
        const s = Math.round((Date.now() - since) / 1000);
        wait.textContent = 'Comparing every click from every item state… ' + s + ' s';
        if (s >= 8) wait.append(h('small', null, 'Items with five or six targets take the longest.'));
      }, 1000);
    }
    try {
      const next = await solve(api, request(extra));
      if (!alive()) return;
      data = next;
      if (data.item && !start) start = data.item;
    } catch (err) {
      if (err === STALE || !alive()) return;
      failure = err?.message || 'The guide did not answer.';
    } finally {
      clearInterval(timer);
      root.removeAttribute('aria-busy');
      root.inert = false;
    }
    render();
    if (focus) focusHead();
  }
  function focusHead() {
    const panel = root.querySelector('.next-click');
    if (!panel) return;
    panel.querySelector('h2').focus({ preventScroll: true });
    const top = panel.getBoundingClientRect().top;
    if (top < 0 || top > innerHeight / 2) panel.scrollIntoView({ block: 'start' });
  }
  const again = () => load({ item: data?.item || start || undefined });

  // ----- following the craft -----
  function take(outcome) {
    const names = data.best.names;
    const over = outcome.verdict === 'over';
    history.push({ item: data.item, names: over ? [...names, BASE] : names });
    if (outcome.verdict === 'done') {
      data = { ...data, finished: true };
      render();
      focusHead();
    } else load(over ? {} : { item: outcome.item }, true);
  }
  function undo() {
    const last = history.pop();
    if (last) load({ item: last.item }, true);
  }
  function tally() {
    const count = new Map();
    for (const step of history) for (const name of step.names) count.set(name, (count.get(name) || 0) + 1);
    return [...count];
  }

  // ----- next click -----
  function outcomeButton(o, label) {
    const [word, symbol] = VERDICT[o.verdict];
    return h('button', { type: 'button', class: 'roll roll-' + o.verdict, onclick: () => take(o) },
      h('span', { class: 'roll-label' }, statText(label)),
      h('span', { class: 'roll-verdict' }, icon(symbol), word),
      h('b', { class: 'roll-chance' }, percent(o.chance)));
  }
  // A replacement has two results. Ask for them one at a time instead of listing every pair.
  function rolls(best) {
    const list = h('div', { class: 'rolls-list' });
    const pairs = best.outcomes.some((o) => o.removed && o.added);
    const removed = [...new Set(best.outcomes.map((o) => o.removed))];
    function added(gone) {
      const own = best.outcomes.filter((o) => o.removed === gone);
      const total = own.reduce((sum, o) => sum + o.chance, 0);
      clear(list).append(
        h('p', { class: 'fine' }, h('b', null, removed.length > 1 ? 'Removed' : 'Always removes'), statText(gone),
          removed.length > 1 ? action('Change', 'rotate', first, 'subtle') : ''),
        h('h3', null, 'What was added?'),
        ...own.map((o) => outcomeButton({ ...o, chance: o.chance / total }, o.added)));
    }
    function first() {
      clear(list).append(h('h3', null, 'Which modifier left the item?'));
      for (const gone of removed) {
        const total = best.outcomes.filter((o) => o.removed === gone).reduce((sum, o) => sum + o.chance, 0);
        list.append(h('button', { type: 'button', class: 'roll roll-ask',
          onclick: () => { added(gone); list.querySelector('.roll')?.focus({ preventScroll: true }); } },
        h('span', { class: 'roll-label' }, statText(gone)), icon('next'), h('b', { class: 'roll-chance' }, percent(total))));
      }
    }
    if (!pairs) {
      list.append(h('h3', null, 'What did you roll?'),
        ...best.outcomes.map((o) => outcomeButton(o, o.removed ? 'Removed ' + o.removed : o.added)));
    } else if (removed.length > 1) first();
    else added(removed[0]);
    return list;
  }
  function nextClick() {
    const head = (title, symbol) => h('div', { class: 'row plan-cap' },
      h('h2', { tabindex: -1 }, icon(symbol), title),
      history.length ? h('div', { class: 'guide-undo' }, action('Undo', 'rotate', undo, 'subtle'),
        action('Restart', 'close', () => { history = []; load({ item: start || undefined }, true); }, 'subtle')) : null);
    const spent = tally();
    const strip = spent.length ? h('p', { class: 'spent' }, h('b', null, 'Spent so far'),
      spent.map(([name, n]) => h('span', null, n + ' × ' + name))) : null;
    const now = stateOf(data.item, data.target);
    // Where every result of the click leaves the same rarity and slot counts, show them. Otherwise the total.
    const settled = (was, best) => {
      const ends = best.outcomes.map((o) => o.item && stateOf(o.item, data.target));
      const same = ends.length && ends.every((s) => s && s.rarity === ends[0].rarity && s.P === ends[0].P && s.S === ends[0].S);
      return same ? ends[0] : clicked(was, best.kind, best.names);
    };
    const holding = (after) => h('div', { class: 'click-state' },
      h('span', { class: 'eyebrow' }, 'Your item'), itemState(now, after));
    if (data.finished) {
      return h('section', { class: 'shell route-panel next-click' }, head('Finished', 'check'),
        h('div', { class: 'route-body' }, holding(),
          h('p', { class: 'guide-done' }, 'Every required target is on the item. Stop spending here.'), strip));
    }
    const best = data.best;
    const aside = best.kind === 'restart';
    const rival = data.others[0];
    const facts = rival?.extra < .01 ? [...best.facts, 'Close call: ' + rival.names.join(' + ') + ' costs '
      + (rival.extra < .0005 ? 'about the same.' : 'only ' + percent(rival.extra) + ' more.')] : best.facts;
    return h('section', { class: 'shell route-panel next-click' },
      head(aside ? 'Set this item aside' : 'Next click', 'target'),
      h('div', { class: 'route-body' },
        holding(aside ? null : settled(now, best)),
        aside ? null : currencyLine(best.names),
        aside ? h('p', null, best.how) : null,
        facts.length ? h('ul', { class: 'facts-list' }, facts.map((f) => h('li', null, f))) : null,
        aside ? action('I have a fresh base', 'next', () => { history.push({ item: data.item, names: [BASE] }); load({}, true); }, 'primary')
          : rolls(best),
        strip,
        data.others.length ? h('details', { class: 'more' }, h('summary', null, 'Other clicks compared'),
          h('ul', { class: 'others' }, data.others.map((o) => h('li', null, h('span', null, o.names.join(' + ')),
            h('b', null, o.extra < .0005 ? 'about equal' : '+' + percent(o.extra) + ' effort')))),
          h('p', { class: 'fine' }, 'Extra expected effort if you make that click once, then follow the guide.')) : null));
  }

  // ----- the route when it goes well -----
  const AIM = { hit: 'Land', locked: 'Lock', cleared: 'Clear', miss: 'Fill a slot', lost: 'Give up', low: 'Take' };
  const aim = (s) => AIM[s.event] + ': ' + s.gain;
  const rate = (s) => (s.chance > .9995 ? 'Guaranteed.' : percent(s.chance) + ' per click'
    + (s.useful > .9995 ? ', and every other result helps too.' : s.useful > s.chance * 1.02 ? ', or ' + percent(s.useful) + ' counting every useful result.' : '.'));
  const otherwise = (s) => (s.repair.length ? ' Otherwise ' + s.repair.map((r) => r.title).join(' or ') + '.' : '');
  // The item before each click, and after it when the listed result lands.
  function stepState(s, i) {
    const was = stateOf(s.item, data.target);
    const next = data.route[i + 1];
    if (next) return itemState(was, stateOf(next.item, data.target));
    // The last click has no state after it in the route. A landed target names its own side.
    const landed = s.event === 'hit' && s.kind !== 'chaos' && s.kind !== 'swap' ? data.target.find((t) => t.label === s.gain) : null;
    const after = clicked(was, s.kind, s.names);
    return itemState(was, landed && after.mods === was.P + was.S + 1 ? { ...was, rarity: after.rarity, [landed.side]: was[landed.side] + 1 } : after);
  }
  function route() {
    if (!data.route?.length || data.finished) return null;
    const whole = data.item.rarity === 'normal' || data.best.kind === 'restart';
    return h('section', { class: 'shell route-panel' },
      h('div', { class: 'row plan-cap' },
        h('h2', null, icon('route'), whole ? 'The whole craft at a glance' : 'From here at a glance'),
        action('Copy plan', 'copy', copy, 'subtle')),
      h('div', { class: 'route-body' },
        h('p', { class: 'fine' }, 'The most valuable result of each click, in order, and what to do after any other result.'),
        h('ol', { class: 'glance' },
          data.route.map((s, i) => h('li', null, h('span', { class: 'bullet' }, i + 1),
            h('div', null, stepState(s, i),
              h('h3', null, h('span', { class: 'aim aim-' + s.event }, AIM[s.event]), statText(s.gain)),
              h('p', { class: 'glance-click' }, s.names.map((n) => h('span', null, emblem(n), n))),
              h('p', { class: 'fine' }, rate(s) + otherwise(s)
                + (s.over > .0005 ? ' ' + percent(s.over) + ' start over.' : ''))))),
          data.complete ? null : h('li', null, h('span', { class: 'bullet' }, '…'),
            h('p', { class: 'fine' }, 'Follow the guide from there.')))));
  }
  async function copy(event) {
    const label = event.currentTarget.lastChild;
    const lines = [data.base.name + ', item level ' + data.base.ilvl,
      'Targets: ' + data.target.map((t) => t.effect).join(' / '), '',
      ...data.route.map((s, i) => (i + 1) + '. ' + aim(s) + '. ' + s.names.join(' + ') + '. ' + rate(s) + otherwise(s)), '',
      'Expected from here: ' + data.bill.materials.map((m) => amount(m.mean) + ' × ' + m.name).join(', '),
      'Modelled from snapshot weights, patch 1.0.0b. Not verified server rates.'];
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      label.textContent = 'Copied';
    } catch { label.textContent = 'Copy blocked'; }
  }

  // ----- item tracker -----
  function tracker() {
    const item = structuredClone(data.item);
    const send = () => { history = []; load({ item }); };
    const normal = item.rarity === 'normal';
    const fracture = data.tools.some((t) => t.name === 'Fracturing Orb' && t.on);
    const rarity = h('select', { 'aria-label': 'Item rarity', onchange: (e) => {
      item.rarity = e.target.value;
      if (item.rarity === 'normal') {
        for (const family in item.targets) item.targets[family] = 'missing';
        item.other = { P: [0, 0], S: [0, 0] };
      }
      send();
    } }, ['normal', 'magic', 'rare'].map((v) => h('option', { value: v, selected: v === item.rarity }, v[0].toUpperCase() + v.slice(1))));
    // A modifier on a normal item makes it magic, and a second one on the same side makes it rare.
    function raise(side) {
      const used = item.other[side][0] + item.other[side][1]
        + data.target.filter((t) => t.side === side && item.targets[t.family] !== 'missing').length;
      if (used > 1) item.rarity = 'rare';
      else if (item.rarity === 'normal' && used) item.rarity = 'magic';
    }
    function other(side) {
      const name = 'Other ' + sideName(side).toLowerCase() + 'es';
      const field = (i, label) => h('label', null, label, h('input', { type: 'number', min: 0, max: 3, step: 1, value: item.other[side][i],
        onchange: (e) => {
          const n = Number(e.target.value);
          if (!Number.isInteger(n) || n < 0 || n > 3) { e.target.value = item.other[side][i]; return; }
          item.other[side][i] = n;
          raise(side);
          send();
        } }));
      return h('div', { class: 'other-lines' }, data.split
        ? [field(0, name + ' below level ' + data.split), field(1, name + ' from level ' + data.split)] : field(1, name));
    }
    return h('section', { class: 'shell tracker', 'data-rarity': item.rarity },
      h('div', { class: 'row' }, h('h2', null, 'Your item'), rarity),
      itemState(stateOf(item, data.target)),
      ['P', 'S'].map((side) => [
        data.target.filter((t) => t.side === side).map((t) => h('label', { class: 'track group-' + side },
          h('span', null, statText(t.effect)),
          h('select', { class: 'is-' + item.targets[t.family],
            onchange: (e) => { item.targets[t.family] = e.target.value; raise(side); send(); } },
          Object.entries(STATE).filter(([k]) => k === item.targets[t.family] || k !== 'locked' || (fracture && !normal))
            .map(([k, v]) => h('option', { value: k, selected: k === item.targets[t.family] }, v))))),
        other(side)]),
      h('p', { class: 'fine' }, 'Follows your rolls. Change anything that differs from the item in your hand.'));
  }

  // ----- cost -----
  const symbolFor = (name) => (name === BASE ? icon('box') : emblem(name));
  function costs() {
    if (data.finished) return null;
    const fresh = data.item.rarity === 'normal';
    const top = data.bill.materials.slice(0, 9);
    const rest = data.bill.materials.length - top.length;
    return h('section', { class: 'shell outlook guide-cost' },
      h('h2', null, fresh ? 'Expected per finished item' : 'Expected from here'),
      h('p', { class: 'probability' }, plural(data.bill.clicks, 'click')),
      h('p', null, percent(data.finish) + (fresh ? ' of bases get finished. ' : ' chance to finish on this item. '),
        data.bill.bases >= .05 ? 'About ' + plural(data.bill.bases, 'fresh base') + ' on average.' : 'No replacement base expected.'),
      top.map((m) => h('div', { class: 'cost' }, symbolFor(m.name), h('span', null, m.name), h('b', null, amount(m.mean)))),
      rest > 0 ? h('p', { class: 'fine' }, 'And ' + rest + ' more in small amounts.') : null,
      h('p', { class: 'fine' }, 'Averages. A single craft can take several times as much.'));
  }
  const METHODS = [['add', 'Add only', 'Never repair. Start over on a miss.'],
    ['plain', 'Repair without Omens', 'Chaos and Annulment, no Omens or fracturing.'],
    ['full', 'Your whole toolbox', 'What this guide plays.']];
  function compare() {
    const key = JSON.stringify(toolbox());
    if (!compared.has(key)) compared.set(key, {});
    const cache = compared.get(key);
    const rows = METHODS.map(([id, name, text]) => {
      const row = { id, text, value: h('b', null, '…'), bar: h('i'), line: h('small', null, text) };
      row.el = h('div', { class: 'method' + (id === 'full' ? ' is-full' : '') },
        h('div', { class: 'row' }, h('span', null, name), row.value), h('div', { class: 'meter' }, row.bar), row.line);
      return row;
    });
    const paint = () => {
      const worst = Math.max(...rows.map((r) => cache[r.id]?.cost || 0));
      for (const row of rows) {
        const r = cache[row.id];
        if (!r) continue;
        row.value.textContent = r.error ? 'Not possible' : r.unreachable ? 'Out of reach' : amount(r.cost) + ' effort';
        row.bar.style.width = r.cost ? Math.max(1.5, 100 * r.cost / worst) + '%' : r.unreachable ? '100%' : '0';
        row.bar.classList.toggle('beyond', !!r.unreachable);
        if (r.cost) row.line.textContent = row.text + ' ' + plural(r.bases, 'base') + ', ' + plural(r.clicks, 'click') + '.';
      }
    };
    (async () => {
      for (const [id] of METHODS) {
        if (!cache[id]) {
          let r;
          try { r = await api.guide(request({ view: 'variant', variant: { method: id } })); } catch (err) { r = { error: err?.message || 'failed' }; }
          cache[id] = r;
          if (!alive()) return;
        }
        paint();
      }
    })();
    return h('section', { class: 'shell methods' }, h('h2', null, 'Ways to work'),
      h('p', { class: 'fine' }, 'Effort adds up currency by your scarcity settings. A Common orb counts 1. Each bar is one finished item from a fresh base.'),
      rows.map((r) => r.el));
  }

  // ----- tools -----
  function toolboxSheet() {
    const flipped = new Map();
    const scarcity = new Map();
    const area = h('input', { type: 'number', min: 1, max: 100, step: 1, value: data.area, required: true });
    const row = (t) => {
      const listed = data.steps.some((s) => s.value === t.scarcity);
      return h('div', { class: 'tool' + (t.on ? '' : ' is-off') },
        h('input', { type: 'checkbox', checked: t.on, disabled: t.blocked || t.name === BASE, 'aria-label': 'Allow ' + t.name,
          onchange: (e) => flipped.set(t.name, e.target.checked) }),
        symbolFor(t.name),
        h('div', null, h('strong', null, t.name), h('small', null, t.why || t.text.replace(/\.$/, '') + '.'
          + (t.floor ? ' Level ' + t.floor + ' or higher.' : ''), ' ', t.url ? link(t.url, 'PoE2DB') : null)),
        h('select', { 'aria-label': 'Scarcity of ' + t.name, onchange: (e) => scarcity.set(t.name, Number(e.target.value)) },
          data.steps.map((s) => h('option', { value: s.value, selected: s.value === t.scarcity }, s.label + ' · ' + s.value)),
          listed ? null : h('option', { value: t.scarcity, selected: true }, 'Custom · ' + t.scarcity)));
    };
    const finish = () => { d.close(); again(); };
    const d = popup('Toolbox and scarcity', h('div', { class: 'flow' },
      h('p', null, 'Switch off what you do not have. Scarcity says how much you mind spending one: the guide trades a scarce orb for common ones at that rate.'),
      notice('Starting values follow orb grade and listed drop level. They are not market prices or drop rates. Set them to match your stash.'),
      h('label', null, 'Area level you farm', area),
      h('p', { class: 'fine' }, 'Currency with a higher listed drop level starts switched off.'),
      h('div', { class: 'tools' }, data.tools.map(row)),
      h('div', { class: 'actions tool-actions' },
        action('Apply', 'check', () => {
          if (!area.reportValidity()) return;
          if (Number(area.value) !== data.area) settings.area = Number(area.value);
          for (const [name, on] of flipped) {
            settings.on.delete(name);
            settings.off.delete(name);
            (on ? settings.on : settings.off).add(name);
          }
          for (const t of data.tools) {
            if (!scarcity.has(t.name)) continue;
            if (scarcity.get(t.name) === t.default) settings.scarcity.delete(t.name);
            else settings.scarcity.set(t.name, scarcity.get(t.name));
          }
          finish();
        }, 'primary'),
        action('Reset', 'rotate', () => {
          settings.area = null;
          settings.on.clear();
          settings.off.clear();
          settings.scarcity.clear();
          finish();
        }))), 'wide');
  }
  // A heading that starts with # sits over numbers.
  function table(...heads) {
    const body = h('tbody');
    return { body, el: h('div', { class: 'scroll' }, h('table', { class: 'grid' },
      h('thead', null, h('tr', null, heads.map((t) => (t[0] === '#' ? h('th', { class: 'num' }, t.slice(1)) : h('th', null, t))))), body)) };
  }
  const variant = (change, extra) => api.guide(request({ view: 'variant', variant: change, ...extra }));
  const change = (cost, base) => (Math.abs(cost / base - 1) < .0005 ? 'no change'
    : cost < base ? '−' + percent(1 - cost / base) : '+' + percent(cost / base - 1));

  function drivers() {
    const { body, el } = table('Target', '#One tier lower', '#Without it');
    const status = h('p', { class: 'fine', role: 'status' });
    const d = popup('What makes this expensive?', h('div', { class: 'flow' },
      h('p', null, 'Each cell changes one target and solves the craft again. Use it to decide which compromise buys the most.'), el, status), 'wide');
    const base = data.cost?.fresh;
    const rows = data.target.map((t) => {
      const cells = { family: t.family, relax: h('td', { class: 'num' }, '…'), drop: h('td', { class: 'num' }, '…') };
      body.append(h('tr', null, h('td', null, statText(t.effect)), cells.relax, cells.drop));
      return cells;
    });
    const text = (r) => (r.unavailable ? 'lowest tier' : r.unreachable ? 'out of reach' : base ? change(r.cost, base) : amount(r.cost) + ' effort');
    (async () => {
      let priced = 0;
      const jobs = ['drop', 'relax'].flatMap((kind) => rows.map((row) => [kind, row]));
      for (const [i, [kind, row]] of jobs.entries()) {
        if (!d.open || !alive()) return;
        if (kind === 'drop' && rows.length === 1) { row.drop.textContent = '—'; continue; }
        status.textContent = 'Solving ' + (i + 1) + ' of ' + jobs.length + '…';
        try {
          const r = await variant({ [kind]: row.family });
          priced += !!r.cost;
          clear(row[kind]).append(h('b', null, text(r)), r.tier ? h('small', null, r.tier) : '');
        } catch (err) { row[kind].textContent = err?.message || 'failed'; }
      }
      status.textContent = !priced ? 'No single compromise brings this within reach. Give up two targets, or allow stronger currency.'
        : (base ? 'Change in expected effort' : 'Expected effort') + ' for one finished item from a fresh base.';
    })();
  }
  function stress() {
    const { body, el } = table('If instead…', 'Next click', '#Effort from here');
    const status = h('p', { class: 'fine', role: 'status' }, 'Solving…');
    const d = popup('Does the advice survive other rules?', h('div', { class: 'flow' },
      h('p', null, 'Two rules of the game are not published. The guide uses one reading of each. This solves your item again under the other.'), el, status), 'wide');
    const cases = [['even', 'A new modifier picks prefix or suffix evenly', 'The guide weighs both pools together.'],
      ['all', 'A minimum level keeps every tier of an exempt family', 'The guide keeps only its highest tier.']];
    (async () => {
      let same = 0;
      for (const [id, title, text] of cases) {
        if (!d.open || !alive()) return;
        let cells;
        try {
          const r = await variant({ assume: id }, { item: data.item });
          const agrees = !r.unreachable && r.next.names.join() === data.best.names.join();
          same += agrees;
          cells = [h('td', null, r.unreachable ? 'Out of reach' : agrees ? 'Same click' : r.next.names.join(' + ')),
            h('td', { class: 'num' }, r.unreachable ? '—' : change(r.here, data.cost.here))];
        } catch (err) { cells = [h('td', { colspan: 2 }, err?.message || 'failed')]; }
        body.append(h('tr', null, h('td', null, h('b', null, title), h('small', null, text)), cells));
      }
      status.textContent = same === cases.length ? 'The next click holds under both readings.'
        : 'The next click depends on an unpublished rule. Treat it as a judgement call.';
    })();
  }
  function stash() {
    const names = data.bill.materials.slice(0, 10).map((m) => m.name);
    const inputs = names.map(() => h('input', { type: 'number', min: 0, max: 999999, step: 1, placeholder: 'No limit' }));
    const out = h('div', { class: 'flow', role: 'status' });
    const go = action('Replay this craft', 'dice', async () => {
      if (inputs.some((i) => !i.reportValidity())) return;
      const limits = Object.fromEntries(names.map((n, i) => [n, inputs[i].value]).filter(([, v]) => v !== '').map(([n, v]) => [n, Number(v)]));
      go.disabled = true;
      clear(out).append(h('p', { class: 'fine' }, 'Replaying click by click…'));
      try {
        const r = await api.guide(request({ item: data.item, view: 'stash', stash: limits }));
        const { body, el } = table('Used per replay', '#Half used up to', '#9 in 10 used up to');
        body.append(...names.filter((n) => r.materials[n]).map((n) => h('tr', null, h('td', null, n),
          h('td', { class: 'num' }, amount(r.materials[n].p50)), h('td', { class: 'num' }, amount(r.materials[n].p90)))));
        clear(out).append(h('p', { class: 'probability' }, percent(r.finished / r.runs)),
          h('p', null, r.finished + ' of ' + r.runs + ' replays finished' + (r.limited.length ? ' before something ran out' : '')
            + '. Replay noise alone puts the share between ' + percent(r.low) + ' and ' + percent(r.high) + '.'), el,
          h('p', { class: 'fine' }, 'Replays follow each modifier family on its own, so they also check the averages above. They use the same weights, which are not verified server rates.'));
      } catch (err) { clear(out).append(notice(err?.message || 'The replay failed.', 'block')); }
      go.disabled = false;
    }, 'primary');
    popup('Can I finish with my stash?', h('div', { class: 'flow' },
      h('p', null, 'Enter what you are willing to spend. Leave a field blank for no limit.'),
      h('div', { class: 'stash-grid' }, names.map((n, i) => h('label', null, h('span', null, n), inputs[i]))), go, out), 'wide');
  }
  function evidence() {
    const e = data.evidence;
    const line = (label, text) => h('li', null, h('b', null, label + ' '), text);
    return h('details', { class: 'pl-analysis' }, h('summary', null, 'How sure is this?'),
      h('ul', { class: 'facts-list' },
        line('Published:', 'what each orb and Omen does, its minimum modifier level and its listed drop level. Read from PoE2DB for patch 1.0.0b.'),
        line('Estimated:', 'every percentage. They use ' + e.pool + ' modifier tiers weighted from the local snapshot. These are not verified server rates.'),
        e.beta.length ? line('Weaker data:', e.beta.length + ' of those weights come from the Craft of Exile beta.') : null,
        e.unresolved.length ? line('Missing:', e.unresolved.length + ' tiers have no weight and are left out.') : null,
        line('Assumed:', 'a new modifier picks its side by pool weight. The stress test shows what changes otherwise.'),
        data.limits ? line('Simplified:', 'unwanted modifiers are counted per side, not by name. '
          + (data.limits.unwanted ? 'Items with more than ' + data.limits.unwanted + ' of them are set aside. ' : '')
          + 'An unwanted fractured modifier counts as a lost item.') : null,
        line('Left out:', 'desecration, Forgemarks, Orb of Alchemy, annulling magic items and the exact roll inside a tier.')));
  }
  function tools() {
    const card = (label, text, symbol, fn) => h('button', { type: 'button', class: 'tool-card', onclick: fn }, icon(symbol),
      h('span', null, h('strong', null, label), h('small', null, text)));
    const off = data.tools.filter((t) => !t.on && t.why?.startsWith('Listed')).length;
    const solved = !data.unreachable && !data.finished;
    return h('section', { class: 'guide-tools', 'aria-label': 'Guide tools' },
      card('Toolbox and scarcity', off ? off + ' currencies are off at area level ' + data.area : 'Assumes you can farm area level ' + data.area, 'hammer', toolboxSheet),
      card('Cost drivers', 'See which target to compromise on', 'chart', drivers),
      solved ? card('My stash', 'Chance to finish with what you have', 'box', stash) : null,
      solved ? card('Stress test', 'Check the advice under other rules', 'scan', stress) : null);
  }

  function render() {
    clear(root);
    if (failure) root.append(notice(failure, 'block'));
    if (!data) {
      root.append(h('p', { class: 'fine' }, 'Adjust the target, or open Fixed routes above.'));
      return;
    }
    if (data.ask) {
      root.append(h('section', { class: 'card flow' }, h('h2', null, data.ask.title), h('p', null, data.ask.warnings[0]),
        data.ask.readings.map((r) => action(r.label, 'gem', () => load({ text: payload.text, reading: r.value }), 'choice'))));
      return;
    }
    if (data.unreachable) {
      root.append(h('section', { class: 'card flow' }, h('h2', null, 'Out of reach with this currency'),
        h('p', null, 'The best plan would take millions of clicks, so the guide stops here instead of quoting a number nobody can follow.'),
        h('p', null, 'Allow stronger currency in the toolbox, or use Cost drivers to find the target worth compromising on.')), tools(), evidence());
      return;
    }
    const hints = data.optional.length ? [...notes, 'Optional targets are left out of the guide: ' + data.optional.join(' / ') + '.'] : notes;
    root.append(...hints.map((t) => notice(t)),
      h('div', { class: 'guide-grid' },
        h('div', { class: 'guide-main' }, nextClick(), route(), tools(), evidence()),
        h('aside', { class: 'guide-side', 'aria-label': 'Item and cost' }, tracker(), costs(), compare())));
  }

  load(payload.text ? { text: payload.text } : payload.item ? { item: payload.item } : {});
  return root;
}
