// Modifier browser. Ordinary affix catalogue lookup by table, side, item level and literal text.
import { h, clear, link, chip, chips, notice, sideName, tableName } from './dom.js';

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const more = (label, ...kids) => h('details', { class: 'more' }, h('summary', null, label), kids);

export function renderSearch(data) {
  const groups = new Map();
  for (const row of data.rows) {
    const key = row.family + '|' + row.side;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  const head = h('div', { class: 'card-head' },
    h('h3', null, `${tableName(data.slot)} · item level ${data.ilvl}`),
    chip(plural(groups.size, 'modifier'), 'ice'),
    chip(plural(data.rows.length, 'tier'), 'quiet'),
    data.truncated ? chip(`List cut short: first ${data.rows.length} tiers only`, 'warn') : null,
    data.above_item_level ? chip(`${data.above_item_level} more need a higher item level`, 'warn') : null);
  const about = more('About these results', h('p', { class: 'fine' }, data.scope));
  if (!data.rows.length) {
    return h('section', { class: 'card' }, head,
      h('p', { class: 'muted' }, 'Nothing matches. The search looks for your exact words, so try something shorter such as "cold" or "attack speed".'),
      about);
  }
  const body = [];
  for (const rows of groups.values()) {
    const first = rows[0];
    body.push(h('tr', { class: 'group' }, h('th', { colspan: 3, scope: 'colgroup' },
      h('span', { class: 'family-name' }, first.family),
      chip(sideName(first.side), first.side === 'P' ? 'ice' : first.side === 'S' ? 'violet' : 'quiet'),
      chips(first.tags, 'tag'),
      link(first.url, 'PoE2DB'))));
    for (const row of rows) {
      body.push(h('tr', null,
        h('td', { class: 'effect' }, row.effect),
        h('td', null, h('span', { class: 'mod-name' }, row.name)),
        h('td', { class: 'num' }, String(row.level))));
    }
  }
  return h('section', { class: 'card' }, head,
    h('div', { class: 'scroll' }, h('table', { class: 'grid' },
      h('thead', null, h('tr', null, ['What it gives', 'Tier name', 'Item level needed'].map((t, i) => h('th', { scope: 'col', class: i === 2 ? 'num' : null }, t)))),
      h('tbody', null, body))),
    about);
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
  const go = h('button', { type: 'submit', class: 'primary' }, 'Show modifiers');
  const out = h('div', { class: 'output', 'aria-live': 'polite' },
    h('p', { class: 'empty' }, 'Choose an item type and item level, then press Show modifiers.'));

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
      h('div', { class: 'filter-row' },
        field('Item type', slot),
        field('Prefix or suffix', side),
        field('Item level', ilvl),
        h('div', { class: 'field grow' }, h('label', { for: query.id }, 'Search words ', h('span', { class: 'muted' }, '(optional)')), query),
        go),
      h('p', { class: 'fine' }, 'Leave the search empty to list everything the item level allows.'),
      h('p', { class: 'fine' }, 'Regular modifiers only. Essence, desecrated, mark and corruption modifiers are not listed.'),
      more('How the search matches',
        h('p', { class: 'fine' }, 'It looks for your exact words in a modifier\'s name, effect, family or tags. It does not guess at spelling or similar words.'))),
    out);
}
