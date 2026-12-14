// Item reader panel. Shows what item_reader.inspect found, with nothing added.
import { h, clear, link, chip, chips, notice, sideName, tableName } from './dom.js';

const KIND = {
  candidate: ['Candidate match', 'ice'],
  unresolved: ['Unresolved', 'block'],
  separate: ['Not an explicit line', 'quiet'],
};
const STATUS_KIND = {
  'ordinary threshold met': 'ice',
  'below ordinary threshold': 'block',
  'ordinary level unknown': 'warn',
  'special source, check legality': 'warn',
};
const IRON_KIND = { 'meets floor only': 'ice', 'conflict with floor': 'block' };
const STRUCTURE_LABEL = {
  held: ['held', 'warn'],
  candidate: ['hypotheses only', 'warn'],
  truncated: ['hypotheses only, list cut short', 'warn'],
};

function fact(label, value) {
  return h('div', { class: 'fact' }, h('dt', null, label), h('dd', null, value));
}

function summary(data) {
  const { item, counts } = data;
  const b = item.base;
  return h('section', { class: 'card' },
    h('div', { class: 'card-head' },
      h('h3', null, b.name),
      chip(item.rarity, 'quiet'),
      chip(b.status === 'ordinary' ? 'ordinary base' : `base: ${b.status || 'unaudited'}`, b.status === 'ordinary' ? 'ice' : 'warn'),
      item.flags.map((f) => chip(f, 'warn'))),
    h('dl', { class: 'facts' },
      fact('Item level', String(item.ilvl)),
      fact('Affix table', tableName(item.slot)),
      fact('Base type', [b.category, b.subtype].filter(Boolean).join(' · ')),
      fact('Base drop level', b.db_drop_level || 'unaudited'),
      fact('Patch snapshot', item.patch),
      fact('Lines read', `${counts.lines} (${counts.candidate} matched, ${counts.unresolved} unresolved, ${counts.separate} separate)`)),
    h('p', { class: 'id' }, b.base_id),
    h('p', { class: 'links' }, link(b.db_page, 'Base on PoE2DB')),
    h('p', { class: 'fine' }, item.scope));
}

function blockers(data) {
  const list = data.blockers;
  return h('section', { class: 'card' },
    h('div', { class: 'card-head' }, h('h3', null, 'Blockers and checks'),
      chip(String(list.length), list.some((b) => b.level === 'block') ? 'block' : list.length ? 'warn' : 'quiet')),
    list.length
      ? h('ul', { class: 'blockers' }, list.map((b) => h('li', { class: 'blocker blocker-' + b.level },
        h('span', { class: 'tag' }, b.level === 'block' ? 'Blocks' : 'Check'), h('span', null, b.text))))
      : h('p', { class: 'muted' }, 'None raised by the reader. This is not approval of the item or of any craft.'));
}

function match(m) {
  return h('tr', null,
    h('td', null, chip(m.status, STATUS_KIND[m.status] || 'warn')),
    h('td', null, m.pool === 'normal' ? 'ordinary' : m.pool),
    h('td', null, sideName(m.side)),
    h('td', { class: 'num' }, String(m.level)),
    h('td', null, h('span', { class: 'mod-name' }, m.name), h('span', { class: 'family' }, m.family)),
    h('td', { class: 'effect' }, m.effect),
    h('td', null, chips(m.tags, 'tag')),
    h('td', null, link(m.url, 'PoE2DB')));
}

function line(row) {
  const [label, kind] = KIND[row.kind] || [row.kind, 'warn'];
  const a = row.ambiguity;
  return h('article', { class: 'line line-' + row.kind },
    h('div', { class: 'line-head' },
      h('p', { class: 'line-text' }, row.text),
      chips(row.tags, 'warn'),
      chip(label, kind)),
    a && h('p', { class: 'ambiguity' },
      h('strong', null, `Ambiguous: ${a.records} candidate records. `),
      `Modifier levels ${a.levels.join(', ')}. Sources: ${a.pools.map((p) => (p === 'normal' ? 'ordinary' : p)).join(', ')}. `,
      a.families.length > 1 ? `Families: ${a.families.join(', ')}. ` : '',
      'The text alone cannot say which one this line is.'),
    row.kind === 'unresolved' && h('p', { class: 'fine' },
      'No single catalogue record matches this text. It may be merged from two modifiers, advanced text, a special effect or unsupported.'),
    row.kind === 'separate' && h('p', { class: 'fine' }, 'Implicit, enchant or rune line. Kept out of explicit affix matching.'),
    row.matches.length > 0 && h('div', { class: 'scroll' }, h('table', { class: 'grid' },
      h('thead', null, h('tr', null, ['Level gate', 'Source', 'Side', 'Mod level', 'Name and family', 'Catalogue range', 'Tags', 'Link']
        .map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', null, row.matches.map(match)))));
}

function iron(checks) {
  if (!checks.length) {
    return h('section', { class: 'card' },
      h('div', { class: 'card-head' }, h('h3', null, 'Iron and mark floor checks'), chip('none', 'quiet')),
      h('p', { class: 'muted' }, 'Runs only for lines tagged fractured that match an ordinary tier on an ordinary base.'));
  }
  return h('section', { class: 'card' },
    h('div', { class: 'card-head' }, h('h3', null, 'Iron and mark floor checks'), chip('tier gate only', 'warn')),
    h('p', { class: 'fine' }, 'Tests the modifier level floor for a hypothetical single reveal. It says nothing about where the line came from.'),
    checks.map((c) => h('div', { class: 'iron' },
      h('p', { class: 'line-text' }, c.text),
      h('p', { class: 'fine' }, `${c.family} · modifier level ${c.mod_level}. ${c.assumption}`),
      h('div', { class: 'scroll' }, h('table', { class: 'grid' },
        h('thead', null, h('tr', null, ['Material', 'Floor', 'Family tiers at or above floor', 'Result', 'Links']
          .map((t) => h('th', { scope: 'col' }, t)))),
        h('tbody', null, c.checks.map((e) => h('tr', null,
          h('td', null, e.mark),
          h('td', { class: 'num' }, String(e.floor)),
          h('td', { class: 'num' }, e.tiers_at_or_above_floor.length ? e.tiers_at_or_above_floor.join(', ') : 'none'),
          h('td', null, chip(e.result, IRON_KIND[e.result] || 'warn')),
          h('td', null, link(e.source, 'Material'), ' ', link(e.rule, 'Floor rule'))))))))));
}

function modRow(m, source) {
  const explained = Array.isArray(m.contributions) ? m.contributions.map((x) => x.line).filter(Boolean) : [];
  return h('tr', null,
    h('td', null, source),
    h('td', null, sideName({ prefix: 'P', suffix: 'S' }[m.side] || m.side)),
    h('td', { class: 'num' }, String(m.mod_level ?? m.level ?? '')),
    h('td', null, h('span', { class: 'mod-name' }, m.name || ''), h('span', { class: 'family' }, m.family || '')),
    h('td', { class: 'effect' }, explained.length ? explained.join(' + ') : (m.effect || '')));
}

// Output of the reader's structural model. Shown as stated, never as a crafting history.
function structure(s) {
  if (!s || typeof s !== 'object') return null;
  const [label, kind] = STRUCTURE_LABEL[s.status] || [String(s.status), 'warn'];
  const list = Array.isArray(s.explanations) ? s.explanations : [];
  return h('section', { class: 'card' },
    h('div', { class: 'card-head' }, h('h3', null, 'Structural hypotheses'), chip(label, kind),
      list.length ? chip(`${list.length} shown`, 'quiet') : null),
    h('p', { class: 'fine' }, 'Ways the displayed lines could divide into modifiers under the reader\'s model. Not a crafting history, an order or a plan.'),
    (s.warnings || []).length > 0 && h('ul', { class: 'blockers' }, s.warnings.map((w) =>
      h('li', { class: 'blocker blocker-check' }, h('span', { class: 'tag' }, 'Check'), h('span', null, w)))),
    s.magic_start_withheld && h('p', { class: 'fine' }, 'The reader also produced a magic-start record. This prototype does not show it.'),
    list.map((e, i) => h('div', { class: 'iron' },
      h('p', { class: 'hyp' }, `Hypothesis ${i + 1}`, chip(`${e.prefixes} prefix`, 'quiet'), chip(`${e.suffixes} suffix`, 'quiet'),
        (e.fracture_families || []).map((f) => chip(`fractured: ${f}`, 'warn'))),
      h('div', { class: 'scroll' }, h('table', { class: 'grid' },
        h('thead', null, h('tr', null, ['Source', 'Side', 'Mod level', 'Name and family', 'Lines explained']
          .map((t) => h('th', { scope: 'col' }, t)))),
        h('tbody', null,
          (e.ordinary || []).map((m) => modRow(m, 'ordinary')),
          (e.special || []).map((m) => modRow(m, m.pool || m.tag || 'special'))))))));
}

export function renderItem(data) {
  return h('div', { class: 'results' },
    summary(data),
    blockers(data),
    h('section', { class: 'card' },
      h('div', { class: 'card-head' }, h('h3', null, 'Identified lines'),
        data.counts.ambiguous ? chip(`${data.counts.ambiguous} ambiguous`, 'warn') : null),
      data.item.rows.length ? data.item.rows.map(line) : h('p', { class: 'muted' }, 'No modifier lines after the item level.')),
    structure(data.item.structure),
    iron(data.item.mark_checks || data.item.iron_checks || []));
}

export function mountItem(root, ctx) {
  const text = h('textarea', { id: 'item-text', rows: 16, spellcheck: 'false', maxlength: 24000,
    placeholder: 'Paste one item in English. Copy it in game with Ctrl+C, or from Path of Building.' });
  const baseId = h('input', { id: 'item-base', type: 'text', maxlength: 200, autocomplete: 'off', spellcheck: 'false',
    placeholder: 'Only if the reader reports an ambiguous base' });
  const sampleNote = h('p', { class: 'fine', hidden: true });
  const out = h('div', { class: 'output', 'aria-live': 'polite' },
    h('p', { class: 'empty' }, 'Paste an item and press Read item. Each line is matched on its own against the catalogue.'));
  const go = h('button', { type: 'submit', class: 'primary' }, 'Read item');

  async function read(event) {
    event.preventDefault();
    if (!text.value.trim()) {
      clear(out).append(notice('Paste one item in English first.', 'block'));
      return;
    }
    go.disabled = true;
    clear(out).append(h('p', { class: 'empty' }, 'Reading…'));
    try {
      const data = await ctx.api.inspect(text.value, baseId.value.trim());
      clear(out).append(renderItem(data));
    } catch (err) {
      clear(out).append(notice(err.message, 'block'));
    } finally {
      go.disabled = false;
    }
  }

  function sample() {
    const s = ctx.options && ctx.options.sample;
    if (!s) return;
    text.value = s.text;
    baseId.value = '';
    sampleNote.textContent = s.label;
    sampleNote.hidden = false;
  }

  function reset() {
    text.value = '';
    baseId.value = '';
    sampleNote.hidden = true;
    clear(out).append(h('p', { class: 'empty' }, 'Cleared. Nothing was saved.'));
    text.focus();
  }

  text.addEventListener('input', () => { sampleNote.hidden = true; });
  root.append(h('div', { class: 'split' },
    h('form', { class: 'card input', onsubmit: read, novalidate: true },
      h('h2', null, 'Item reader'),
      h('label', { for: 'item-text' }, 'Item text'),
      text,
      sampleNote,
      h('label', { for: 'item-base' }, 'Base metadata ID ', h('span', { class: 'muted' }, '(optional)')),
      baseId,
      h('div', { class: 'actions' },
        go,
        h('button', { type: 'button', onclick: sample }, 'Load synthetic sample'),
        h('button', { type: 'button', class: 'ghost', onclick: reset }, 'Clear')),
      h('p', { class: 'fine' }, 'English only. One item at a time. Displayed totals can combine several modifiers, so a match is a candidate, never a history.')),
    out));
}
