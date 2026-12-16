// Item reader panel. Shows what item_reader.inspect found, with nothing added.
import { h, clear, link, chip, chips, notice, rarityPill, sideName, tableName } from './dom.js';

const KIND = {
  candidate: ['Possible match', 'ice'],
  unresolved: ['No match', 'block'],
  separate: ['Set aside', 'quiet'],
};
// Technical data sits behind a labelled native disclosure.
const more = (label, ...kids) => h('details', { class: 'more' }, h('summary', null, label), kids);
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
  const ordinary = b.status === 'ordinary';
  return h('section', { class: 'card' },
    h('div', { class: 'card-head' },
      h('h3', null, b.name),
      rarityPill(item.rarity),
      ordinary ? null : chip(`base: ${b.status || 'unaudited'}`, 'warn'),
      item.flags.map((f) => chip(f, 'warn'))),
    h('dl', { class: 'facts' },
      fact('Item level', String(item.ilvl)),
      fact('Item type', tableName(item.slot)),
      fact('Lines read', String(counts.lines)),
      fact('Possible matches', String(counts.candidate)),
      fact('No match', String(counts.unresolved)),
      fact('Set aside', String(counts.separate))),
    more('Item data and limits of this reading',
      h('dl', { class: 'facts' },
        fact('Base type', [b.category, b.subtype].filter(Boolean).join(' · ')),
        fact('Base status', b.status || 'unaudited'),
        fact('Base drop level', b.db_drop_level || 'unaudited'),
        fact('Patch snapshot', item.patch)),
      h('p', { class: 'id' }, b.base_id),
      h('p', { class: 'links' }, link(b.db_page, 'Base on PoE2DB')),
      h('p', { class: 'fine' }, item.scope)));
}

function blockers(data) {
  const list = data.blockers;
  return h('section', { class: 'card' },
    h('div', { class: 'card-head' }, h('h3', null, 'Things to check'),
      chip(String(list.length), list.some((b) => b.level === 'block') ? 'block' : list.length ? 'warn' : 'quiet')),
    list.length
      ? h('ul', { class: 'blockers' }, list.map((b) => h('li', { class: 'blocker blocker-' + b.level },
        h('span', { class: 'tag' }, b.level === 'block' ? 'Blocks' : 'Check'), h('span', null, b.text))))
      : h('p', { class: 'muted' }, 'Nothing was flagged. That is not approval of the item or of any craft.'));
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
  const n = row.matches.length;
  const only = n === 1 ? row.matches[0] : null;
  // Any level-gate status other than a plain pass stays visible on the line itself.
  const flags = [...new Set(row.matches.map((m) => m.status))].filter((s) => STATUS_KIND[s] !== 'ice');
  return h('article', { class: 'line line-' + row.kind },
    h('div', { class: 'line-head' },
      h('p', { class: 'line-text' }, row.text),
      chips(row.tags, 'warn'),
      chip(label, kind),
      flags.map((s) => chip(s, STATUS_KIND[s] || 'warn'))),
    only && h('p', { class: 'fine' }, `${only.name} · ${sideName(only.side)} · modifier level ${only.level}`),
    a && h('p', { class: 'ambiguity' },
      h('strong', null, `${a.records} possible modifiers. `),
      'The text alone cannot say which one this line is.'),
    row.kind === 'unresolved' && h('p', { class: 'fine' },
      'No single modifier matches this text. It may combine two modifiers, use advanced text, be a special effect, or not be covered.'),
    row.kind === 'separate' && h('p', { class: 'fine' }, 'Implicit, enchant or rune line. Not matched against explicit modifiers.'),
    n > 0 && more(n === 1 ? 'Modifier details' : `Show all ${n} possible modifiers`,
      a && h('p', { class: 'fine' },
        `Modifier levels ${a.levels.join(', ')}. Sources: ${a.pools.map((p) => (p === 'normal' ? 'ordinary' : p)).join(', ')}. `,
        a.families.length > 1 ? `Families: ${a.families.join(', ')}.` : ''),
      h('div', { class: 'scroll' }, h('table', { class: 'grid' },
        h('thead', null, h('tr', null, ['Level check', 'Source', 'Side', 'Modifier level', 'Name and family', 'Catalogue range', 'Tags', 'Link']
          .map((t) => h('th', { scope: 'col' }, t)))),
        h('tbody', null, row.matches.map(match))))));
}

// Floor checks for fractured lines. Nothing is shown when the reader ran none.
function iron(checks) {
  if (!checks.length) return null;
  return h('section', { class: 'card' },
    h('div', { class: 'card-head' }, h('h3', null, 'Fractured line floor checks'), chip('tier gate only', 'warn')),
    h('p', { class: 'fine' }, 'Checks one thing: whether the modifier level meets each material\'s floor for a hypothetical single reveal. It says nothing about where the line came from.'),
    checks.map((c) => h('div', { class: 'iron' },
      h('p', { class: 'line-text' }, c.text),
      h('p', { class: 'hyp' }, c.checks.map((e) => chip(`${e.mark}: ${e.result}`, IRON_KIND[e.result] || 'warn'))),
      more('Floor details',
        h('p', { class: 'fine' }, `${c.family} · modifier level ${c.mod_level}. ${c.assumption}`),
        h('div', { class: 'scroll' }, h('table', { class: 'grid' },
          h('thead', null, h('tr', null, ['Material', 'Floor', 'Family tiers at or above floor', 'Result', 'Links']
            .map((t) => h('th', { scope: 'col' }, t)))),
          h('tbody', null, c.checks.map((e) => h('tr', null,
            h('td', null, e.mark),
            h('td', { class: 'num' }, String(e.floor)),
            h('td', { class: 'num' }, e.tiers_at_or_above_floor.length ? e.tiers_at_or_above_floor.join(', ') : 'none'),
            h('td', null, chip(e.result, IRON_KIND[e.result] || 'warn')),
            h('td', null, link(e.source, 'Material'), ' ', link(e.rule, 'Floor rule')))))))))));
}

const POOL = { normal: 'ordinary', essence: 'essence', perfect_essence: 'perfect essence', desecrated: 'desecrated' };
const SIDE_CODE = { prefix: 'P', suffix: 'S' };
// How the reader's model reads each source tag. Both columns are stated as hypotheses.
const TAG_ORIGIN = {
  fractured: ['ordinary pool', 'Assumed for a lone fracture. The tag does not say what the line was before it was fractured.'],
  crafted: ['essence or perfect essence pool', 'The tag does not name the essence. Legality on this base is not checked here.'],
  desecrated: ['desecrated pool', 'The tag does not name the record. Legality on this base is not checked here.'],
};
const FIT_NOTE = {
  truncated: ['Partial', 'check', 'The ordinary search stopped early. The list is incomplete, so "shared" means shared by the hypotheses shown, and nothing is ruled out.'],
  impossible: ['Held', 'block', 'The untagged lines have no complete ordinary decomposition in this model. A special source, a missing line or a wrong item level can change that.'],
  no_match: ['Held', 'block', 'The untagged lines have no ordinary decomposition here. This table is not fully cross-checked, so no impossibility follows.'],
  unsupported: ['Held', 'block', 'The ordinary fit does not support this input. Nothing is decomposed.'],
  invalid_input: ['Held', 'block', 'The ordinary fit rejected the input. Nothing is decomposed.'],
};

const arr = (x) => (Array.isArray(x) ? x : []);
const num = (x) => Math.round(Number(x) * 1000) / 1000;
const span = (r) => (num(r[0]) === num(r[1]) ? String(num(r[0])) : `${num(r[0])}–${num(r[1])}`);
const spans = (list) => arr(list).filter(Array.isArray).map(span).join(' / ');
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const sumRanges = (list) => arr(list[0]).map((_, k) => [0, 1].map((j) => list.reduce((t, r) => t + Number((arr(r)[k] || [])[j] || 0), 0)));

function note(tag, level, text) {
  return h('li', { class: 'blocker blocker-' + level }, h('span', { class: 'tag' }, tag), h('span', null, text));
}

function table(heads, ...body) {
  return h('div', { class: 'scroll' }, h('table', { class: 'grid' },
    h('thead', null, h('tr', null, heads.map((t) => h('th', { scope: 'col' }, t)))),
    h('tbody', null, body)));
}

function group(cols, ...kids) {
  return h('tr', { class: 'group' }, h('th', { colspan: cols, scope: 'colgroup' }, kids));
}

// One hypothesis as plain rows: every modifier with the item lines it would explain.
function modsOf(e, s, item) {
  const rowOf = arr(s.ordinary_row_indices);
  const rows = arr(item.rows);
  const marked = new Set(arr(e.fracture_families));
  const ordinary = arr(e.ordinary).map((m) => ({
    pool: 'normal', side: SIDE_CODE[m.side] || m.side, level: m.mod_level, name: m.name || '', family: m.family || '',
    tier: m.tier, url: m.source, fractured: marked.has(m.family),
    parts: arr(m.contributions).map((x) => ({ index: x.line_index, row: rowOf[x.line_index], line: x.line || '', range: x.tier_range, roll: x.possible_roll })),
  }));
  const special = arr(e.special).map((m) => ({
    pool: m.pool || 'special', tag: m.tag, side: m.side, level: m.level, name: m.name || '', family: m.family || '',
    url: m.url, parts: [{ row: m.row, line: (rows[m.row] || {}).text || '', effect: m.effect || '' }],
  }));
  const mods = [...ordinary, ...special];
  for (const m of mods) {
    m.key = [m.pool, m.side, m.family, m.name, m.level].join('|');
    m.rolls = JSON.stringify(m.parts.map((p) => p.roll || null));
  }
  return mods;
}

// Ordinary contributions grouped by displayed line, with the summed catalogue range.
function linesOf(mods) {
  const map = new Map();
  for (const m of mods) {
    if (m.pool !== 'normal') continue;
    for (const p of m.parts) {
      if (!map.has(p.index)) map.set(p.index, []);
      map.get(p.index).push({ m, p });
    }
  }
  return [...map].sort((a, b) => a[0] - b[0]).map(([index, list]) => ({
    index, line: list[0].p.line, list, merged: list.length > 1,
    sum: sumRanges(list.map((x) => x.p.range)),
    sig: JSON.stringify(list.map((x) => [x.m.key, x.p.range, x.p.roll])),
  }));
}

function origin(m) {
  if (m.pool !== 'normal') {
    return [chip(`${POOL[m.pool] || m.pool} pool`, 'warn'), h('span', { class: 'family' }, `from the ${m.tag || 'source'} tag, legality unchecked`)];
  }
  return [chip('ordinary pool', 'quiet'), m.fractured ? chip('fractured marker', 'warn') : null,
    h('span', { class: 'family' }, m.fractured ? 'assumed for a lone fracture' : 'assumed, the line is untagged')];
}

function tierCell(m, ilvl) {
  const t = m.tier;
  if (!t || !t.tiers_in_family) return h('span', { class: 'muted' }, 'not ranked');
  return [`${t.rank_from_top} of ${t.tiers_in_family} from the top`,
    h('span', { class: 'family' }, `${t.tiers_at_item_level} at or below item level ${ilvl}`)];
}

function partCell(m, variable) {
  return m.parts.map((p) => h('div', null,
    h('span', { class: 'mod-name' }, p.line || '(line not found)'),
    h('span', { class: 'family' }, p.range
      ? `catalogue ${spans(p.range)} · roll window ${variable ? 'differs by hypothesis' : spans(p.roll)}`
      : `catalogue ${p.effect || 'range not given'} · roll not decomposed`)));
}

const MOD_HEADS = ['Origin (hypothesis)', 'Side', 'Mod level', 'Tier', 'Name and family', 'Lines explained', 'Link'];

function modRow(m, ilvl, variable) {
  return h('tr', null,
    h('td', null, origin(m)),
    h('td', null, sideName(m.side)),
    h('td', { class: 'num' }, String(m.level ?? '')),
    h('td', null, tierCell(m, ilvl)),
    h('td', null, h('span', { class: 'mod-name' }, m.name), h('span', { class: 'family' }, m.family)),
    h('td', { class: 'effect' }, partCell(m, variable)),
    h('td', null, link(m.url, 'PoE2DB')));
}

const LINE_HEADS = ['Displayed line', 'Modifier', 'Catalogue range', 'Roll window'];

function lineRows(l) {
  const rows = l.list.map((x, i) => h('tr', null,
    h('td', { class: 'effect' }, i === 0 ? [h('span', { class: 'mod-name' }, l.line), l.merged ? chip('merged total', 'warn') : null] : null),
    h('td', null, h('span', { class: 'mod-name' }, x.m.name), h('span', { class: 'family' }, x.m.family)),
    h('td', { class: 'num' }, spans(x.p.range)),
    h('td', { class: 'num' }, spans(x.p.roll))));
  if (l.merged) {
    rows.push(h('tr', null,
      h('td', null),
      h('td', null, h('span', { class: 'mod-name' }, `Sum of ${l.list.length} modifiers`), chip('coupled', 'warn')),
      h('td', { class: 'num' }, spans(l.sum)),
      h('td', null, 'must add up to the displayed value')));
  }
  return rows;
}

function occupancy(used, limit) {
  if (!limit) return String(used);
  const open = limit - used;
  return `${used} of ${limit}, ${open > 0 ? `${open} unoccupied` : open === 0 ? 'full' : 'over the limit'}`;
}

// Source tags on the item's own lines, read as origin hypotheses.
function tagOrigins(item, s) {
  const explicit = arr(item.rows).filter((r) => r.kind !== 'separate');
  const tagged = explicit.filter((r) => arr(r.tags).length);
  const untagged = explicit.length - tagged.length;
  return h('div', { class: 'iron' },
    h('p', { class: 'hyp' }, 'Source tags as origin hypotheses', chip(plural(tagged.length, 'tagged line'), 'quiet')),
    h('p', { class: 'fine' }, `${plural(untagged, 'untagged line')} modelled as ordinary. No tag is not proof of an ordinary roll: `
      + 'an essence result can use an ordinary family and then looks the same. A tag marks a source, not when or in what order it was applied.'),
    tagged.length > 0 && table(['Displayed line', 'Tag', 'Modelled origin (hypothesis)', 'What the tag does not establish'],
      tagged.map((r) => {
        const known = r.tags.length === 1 && TAG_ORIGIN[r.tags[0]];
        return h('tr', null,
          h('td', { class: 'effect' }, r.text),
          h('td', null, chips(r.tags, 'warn')),
          h('td', null, known ? known[0] : h('span', { class: 'muted' }, 'not modelled, manual review')),
          h('td', null, known ? known[1] : 'Multiple, repeated or unsupported tags are outside this model.'));
      })),
    arr(s.explanations).length === 0 && tagged.length > 0
      && h('p', { class: 'fine' }, 'No hypothesis is shown, so these readings were not tested against the item.'));
}

function comparison(s, item, list) {
  const n = list.length;
  const limit = { magic: 1, rare: 3 }[item.rarity];
  const sets = list.map((e) => modsOf(e, s, item));
  const inAll = (m) => sets.every((set) => set.some((x) => x.key === m.key));
  const shared = sets[0].filter(inAll);
  const variable = new Set(shared.filter((m) => sets.some((set) => set.find((x) => x.key === m.key).rolls !== m.rolls)).map((m) => m.key));
  const changed = sets.map((set) => set.filter((m) => !inAll(m)));
  const lines = sets.map(linesOf);
  const sameLine = (l) => lines.every((ls) => ls.some((x) => x.sig === l.sig));
  const coupled = sets.some((set) => set.some((m) => m.pool === 'normal' && m.parts.length > 1)) || lines.some((ls) => ls.some((l) => l.merged));
  const covered = new Set(sets.flatMap((set) => set.flatMap((m) => m.parts.map((p) => p.row))));
  const loose = arr(item.rows).filter((r, i) => r.kind !== 'separate' && !covered.has(i));

  return {
    loose: loose.length > 0 && h('ul', { class: 'blockers' }, loose.map((r) =>
      note('Check', 'check', `"${r.text}" is not explained by any hypothesis shown.`))),
    plain: n > 1
      ? `${n} possible readings shown. ${plural(shared.length, 'modifier')} ${shared.length === 1 ? 'is' : 'are'} the same in all of them.`
      : `One possible reading shown, with ${plural(shared.length, 'modifier')}.`,
    parts: [
    h('div', { class: 'iron' },
      h('p', { class: 'hyp' }, 'Prefix and suffix occupancy', limit ? chip(`limit ${limit} per side`, 'quiet') : chip('limit not known', 'warn')),
      table(['Hypothesis', 'Prefixes', 'Suffixes', 'Differs from the others in', 'Fractured marker on'],
        list.map((e, i) => h('tr', null,
          h('th', { scope: 'row' }, `Hypothesis ${i + 1}`),
          h('td', null, occupancy(Number(e.prefixes) || 0, limit)),
          h('td', null, occupancy(Number(e.suffixes) || 0, limit)),
          h('td', null, changed[i].length ? changed[i].map((m) => `${m.name} (level ${m.level})`).join(', ')
            : h('span', { class: 'muted' }, n > 1 ? 'roll windows only' : 'nothing to compare')),
          h('td', null, arr(e.fracture_families).length ? chips(e.fracture_families, 'warn') : h('span', { class: 'muted' }, 'none'))))),
      h('p', { class: 'fine' }, `Counts are the modifiers in each hypothesis against the reader's limit for a ${item.rarity} item on this table. `
        + 'An unoccupied side is a count inside that hypothesis. It is not a statement about what can be added. Numbering is list order, not a ranking.')),

    h('div', { class: 'iron' },
      h('p', { class: 'hyp' }, n > 1 ? `Shared by all ${n} hypotheses shown` : 'The one hypothesis shown', chip(plural(shared.length, 'modifier'), 'ice')),
      shared.length ? table(MOD_HEADS, shared.map((m) => modRow(m, item.ilvl, variable.has(m.key))))
        : h('p', { class: 'muted' }, 'No modifier is common to every hypothesis.')),

    n > 1 && h('div', { class: 'iron' },
      h('p', { class: 'hyp' }, 'Changes between hypotheses', chip(plural(new Set(changed.flat().map((m) => m.key)).size, 'alternate modifier'), 'warn')),
      changed.some((c) => c.length)
        ? table(MOD_HEADS, changed.map((mods, i) => [
          group(MOD_HEADS.length, `Hypothesis ${i + 1}`, chip(mods.length ? `${mods.length} not shared` : 'no modifier of its own', 'quiet')),
          mods.map((m) => modRow(m, item.ilvl, false))]))
        : h('p', { class: 'muted' }, 'The same modifiers in every hypothesis. Only roll windows differ, shown below.')),

    h('div', { class: 'iron' },
      h('p', { class: 'hyp' }, 'Per-line ranges and summed contributions'),
      h('p', { class: 'fine' }, 'Catalogue range is the tier\'s full range. Roll window is what that modifier could have rolled given the displayed number. Special-source lines are not decomposed.'),
      coupled && h('p', { class: 'ambiguity' }, h('strong', null, 'Coupled rolls. '),
        'On a merged total the windows are not independent: the rolls must add up to the displayed value, so one roll fixes the others. '
        + 'A modifier with several lines is one modifier, and its lines cannot be assigned to different sources. '
        + 'The model also treats each of its stats as rolling independently, which is an assumption.'),
      table(LINE_HEADS,
        n > 1 && group(LINE_HEADS.length, 'Same in every hypothesis'),
        lines[0].filter(sameLine).map(lineRows),
        n > 1 && lines.map((ls, i) => {
          const own = ls.filter((l) => !sameLine(l));
          return own.length ? [group(LINE_HEADS.length, `Hypothesis ${i + 1}`), own.map(lineRows)] : null;
        }))),
    ],
  };
}

// Output of the reader's structural model. Shown as stated, never as a crafting history.
// The magic-start record is never read here, even if a response were to carry one.
function structure(s, item) {
  if (!s || typeof s !== 'object') return null;
  item = item && typeof item === 'object' ? item : {};
  const [label, kind] = STRUCTURE_LABEL[s.status] || [String(s.status), 'warn'];
  const list = arr(s.explanations).filter((e) => e && typeof e === 'object');
  const fitNote = FIT_NOTE[s.ordinary_fit_status];
  const cut = s.status === 'truncated' && s.ordinary_fit_status !== 'truncated';
  const view = list.length > 0 ? comparison(s, item, list) : null;
  return h('section', { class: 'card' },
    h('div', { class: 'card-head' }, h('h3', null, 'Structural hypotheses'), chip(label, kind),
      list.length ? chip(`${list.length} shown`, 'quiet') : null),
    h('p', { class: 'fine' }, 'Possible ways the lines on this item split into modifiers. Not a crafting history, an order or a plan.'),
    h('ul', { class: 'blockers' },
      !list.length && note('Held', 'block', 'No decomposition is shown. The reader held this item or found no complete assignment. Other origins remain open.'),
      fitNote && note(...fitNote),
      cut && note('Partial', 'check', 'The list is cut short. "Shared" means shared by the hypotheses shown.'),
      [...new Set(arr(s.warnings))].map((w) => note('Check', 'check', w))),
    s.magic_start_withheld && h('p', { class: 'fine' }, 'The reader also produced a magic-start record. This prototype does not show it.'),
    view && view.loose,
    view && h('p', null, view.plain),
    more(view ? 'Technical breakdown: slots used, tiers and roll ranges' : 'Technical breakdown: source tags',
      view && view.parts,
      tagOrigins(item, s)));
}

export function renderItem(data) {
  return h('div', { class: 'results' },
    summary(data),
    blockers(data),
    h('section', { class: 'card' },
      h('div', { class: 'card-head' }, h('h3', null, 'Line by line'),
        data.counts.ambiguous ? chip(`${data.counts.ambiguous} ambiguous`, 'warn') : null),
      data.item.rows.length ? data.item.rows.map(line) : h('p', { class: 'muted' }, 'No modifier lines after the item level.')),
    structure(data.item.structure, data.item),
    iron(data.item.mark_checks || data.item.iron_checks || []));
}

export function mountItem(root, ctx) {
  const text = h('textarea', { id: 'item-text', rows: 16, spellcheck: 'false', maxlength: 24000,
    placeholder: 'Hover the item in game, press Ctrl+C, then paste here. Path of Building item text also works.' });
  const baseId = h('input', { id: 'item-base', type: 'text', maxlength: 200, autocomplete: 'off', spellcheck: 'false',
    placeholder: 'Base metadata ID' });
  const sampleNote = h('p', { class: 'fine', hidden: true });
  const out = h('div', { class: 'output', 'aria-live': 'polite' },
    h('p', { class: 'empty' }, 'Paste an item, then press Inspect item.'));
  const go = h('button', { type: 'submit', class: 'primary' }, 'Inspect item');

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
      h('label', { for: 'item-text' }, 'Item text'),
      text,
      sampleNote,
      h('div', { class: 'actions' },
        go,
        h('button', { type: 'button', onclick: sample }, 'Try an example'),
        h('button', { type: 'button', class: 'ghost', onclick: reset }, 'Clear')),
      h('p', { class: 'fine' }, 'English only, one item at a time. One line can combine several modifiers, so a match is a possibility, never a history of the item.'),
      more('Base not recognised?',
        h('p', { class: 'fine' }, 'Only needed when the result says the base is ambiguous. Enter the base metadata ID it lists.'),
        h('label', { for: 'item-base' }, 'Base metadata ID ', h('span', { class: 'muted' }, '(optional)')),
        baseId)),
    out));
}
