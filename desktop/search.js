// Gear search panel. Ordinary affix catalogue lookup by table, side, item level and literal text.
import { h, clear, link, chip, chips, notice, sideName, tableName } from './dom.js';

export function renderSearch(data) {
  const groups = new Map();
  for (const row of data.rows) {
    const key = row.family + '|' + row.side;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  const head = h('div', { class: 'card-head' },
    h('h3', null, `${tableName(data.slot)} · item level ${data.ilvl}`),
    chip(`${data.rows.length} rows`, 'ice'),
    chip(`${groups.size} families`, 'quiet'),
    data.truncated ? chip(`first ${data.rows.length} only`, 'warn') : null,
    data.above_item_level ? chip(`${data.above_item_level} more need a higher item level`, 'warn') : null);
  if (!data.rows.length) {
    return h('section', { class: 'card' }, head,
      h('p', { class: 'muted' }, 'No ordinary row matches. The search is literal, so try a shorter word such as "cold" or "attack speed".'),
      h('p', { class: 'fine' }, data.scope));
  }
  const body = [];
  for (const rows of groups.values()) {
    const first = rows[0];
    body.push(h('tr', { class: 'group' }, h('th', { colspan: 4, scope: 'colgroup' },
      h('span', { class: 'family-name' }, first.family),
      chip(sideName(first.side), 'quiet'),
      chips(first.tags, 'tag'),
      link(first.url, 'PoE2DB'))));
    for (const row of rows) {
      body.push(h('tr', null,
        h('td', { class: 'num' }, String(row.level)),
        h('td', null, sideName(row.side)),
        h('td', null, h('span', { class: 'mod-name' }, row.name)),
        h('td', { class: 'effect' }, row.effect)));
    }
  }
  return h('section', { class: 'card' }, head,
    h('p', { class: 'fine' }, data.scope),
    h('div', { class: 'scroll' }, h('table', { class: 'grid' },
      h('thead', null, h('tr', null, ['Mod level', 'Side', 'Name', 'Catalogue range'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, body))));
}

export function mountSearch(root, ctx) {
  const slots = (ctx.options && ctx.options.slots) || [];
  const sides = (ctx.options && ctx.options.sides) || [{ id: '', label: 'Any side' }];
  const slot = h('select', { id: 'search-slot' },
    slots.map((s) => h('option', { value: s, selected: s === 'Bows' }, tableName(s))));
  const side = h('select', { id: 'search-side' }, sides.map((s) => h('option', { value: s.id }, s.label)));
  const ilvl = h('input', { id: 'search-ilvl', type: 'number', min: 1, max: 100, step: 1, value: 70, inputmode: 'numeric' });
  const query = h('input', { id: 'search-text', type: 'search', maxlength: 80, autocomplete: 'off', spellcheck: 'false',
    placeholder: 'cold damage, attack speed, Dexterity…' });
  const go = h('button', { type: 'submit', class: 'primary' }, 'Search');
  const out = h('div', { class: 'output', 'aria-live': 'polite' },
    h('p', { class: 'empty' }, 'Pick a table and an item level. Leave the text empty to list every ordinary row the level allows.'));

  async function run(event) {
    event.preventDefault();
    const level = Number(ilvl.value);
    if (!Number.isInteger(level) || level < 1 || level > 100) {
      clear(out).append(notice('Item level must be a whole number from 1 to 100.', 'block'));
      return;
    }
    go.disabled = true;
    try {
      const data = await ctx.api.search({ slot: slot.value, side: side.value, ilvl: level, query: query.value });
      clear(out).append(renderSearch(data));
    } catch (err) {
      clear(out).append(notice(err.message, 'block'));
    } finally {
      go.disabled = false;
    }
  }

  const field = (label, control) => h('div', { class: 'field' }, h('label', { for: control.id }, label), control);
  root.append(
    h('form', { class: 'card filters', onsubmit: run, novalidate: true },
      h('h2', null, 'Gear search'),
      h('div', { class: 'filter-row' },
        field('Equipment table', slot),
        field('Side', side),
        field('Item level', ilvl),
        h('div', { class: 'field grow' }, h('label', { for: query.id }, 'Literal text'), query),
        go),
      h('p', { class: 'fine' }, 'Matches the exact text in a modifier name, effect, family or tag. Ordinary pool only: no essence, desecrated, mark or corruption rows.')),
    out);
}
