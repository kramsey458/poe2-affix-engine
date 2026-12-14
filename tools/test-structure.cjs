// Renders desktop/item.js against a small DOM stub, using the real local inspect API shape.
// Run from the repository root: node tools/test-structure.cjs
// Read only. No server and no network: the fixtures come from desktop.api_inspect in a child Python process.
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm'), assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const root = path.resolve(__dirname, '..');

class Node {
  constructor(tag, text) { this.tagName = tag; this.text = text; this.children = []; this.attrs = {}; this.className = ''; }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener() {}
  append(...xs) { this.children.push(...xs); }
  replaceChildren(...xs) { this.children = xs; }
  get textContent() { return this.tagName === '#text' ? this.text : this.children.map((c) => c.textContent).join(' '); }
  all(test, out = []) { if (test(this)) out.push(this); for (const c of this.children) c.all(test, out); return out; }
  cls(name) { return this.all((n) => n.className.split(' ').includes(name)); }
  tag(name) { return this.all((n) => n.tagName === name); }
}
const document = { createElement: (t) => new Node(t), createTextNode: (t) => new Node('#text', t) };
const strip = (file) => fs.readFileSync(path.join(root, 'desktop', file), 'utf8')
  .replace(/^import .*$/gm, '').replace(/^export /gm, '');
const sandbox = { document, URL };
vm.runInNewContext(strip('dom.js') + strip('item.js') + '\nthis.renderItem = renderItem;', sandbox);
const render = (data) => sandbox.renderItem(data);
const flat = (node) => node.textContent.replace(/\s+/g, ' ');

// Real API shape: the same function the local server calls for POST /api/inspect.
const PY = `
import json, sys
from contextlib import closing
sys.path.insert(0, 'tools')
import desktop, test_reconstruct as t
items = dict(
    rare=t.RARE, magic=t.MAGIC, sample=desktop.SAMPLE,
    tiers='Rarity: Magic\\nIronwood Shortbow\\nItem Level: 70\\nImplicits: 0\\nAdds 8 to 15 Physical Damage',
    noboundary=t.MAGIC.replace('Implicits: 1\\n', ''),
    conflict=t.RARE + '\\n+15 to Dexterity')
with closing(desktop.open_db()) as c:
    out = {k: desktop.api_inspect(c, dict(text=v)) for k, v in items.items()}
sys.stdout.buffer.write(json.dumps(out).encode('utf8'))
`;
const run = spawnSync('python', ['-c', PY], { cwd: root, encoding: 'utf8', maxBuffer: 64 << 20 });
assert.equal(run.status, 0, run.stderr);
const api = JSON.parse(run.stdout);
const card = (data) => render(data).cls('card').find((c) => flat(c).startsWith('Structural hypotheses'));
const section = (c, title) => c.cls('iron').find((d) => flat(d).startsWith(title));
const FORBIDDEN = ['recipe', 'essence_leads', 'natural_lines', 'essence lead', 'step 1', 'then use', 'guaranteed', 'recommended', 'you can add', 'best'];
const clean = (c) => { for (const p of FORBIDDEN) assert.ok(!flat(c).toLowerCase().includes(p), p); };
let n = 0;
const ok = (name, fn) => { fn(); n += 1; console.log('ok ' + name); };

ok('rare: shared against changed', () => {
  const s = api.rare.item.structure, c = card(api.rare);
  assert.equal(s.status, 'candidate'); assert.equal(s.explanations.length, 2);
  const shared = section(c, 'Shared by all 2 hypotheses shown');
  const names = shared.tag('tbody')[0].children.map((tr) => flat(tr.children[4]));
  assert.equal(names.length, 5);
  for (const x of ["Champion's", 'Bloodthirsty', 'of Consumption', 'of Ulaman', 'Perfect Essence of Battle']) assert.ok(names.some((t) => t.startsWith(x)), x);
  assert.ok(!flat(shared).includes('Honed') && !flat(shared).includes('Polished'));
  const changed = section(c, 'Changes between hypotheses');
  assert.ok(flat(changed).includes('2 alternate modifiers'));
  const groups = changed.cls('group');
  assert.deepEqual(groups.map((g) => flat(g)), ['Hypothesis 1 1 not shared', 'Hypothesis 2 1 not shared']);
  const body = changed.tag('tbody')[0].children;
  assert.deepEqual(body.map((tr) => (tr.className === 'group' ? 'G' : flat(tr.children[4]).split(' ')[0])), ['G', 'Honed', 'G', 'Polished']);
  assert.ok(flat(body[1]).includes('6 of 9 from the top') && flat(body[1]).includes('6 at or below item level 58'));
  assert.ok(flat(body[1]).includes('catalogue 8–12 / 14–21 · roll window 8 / 15'));
  assert.ok(flat(body[3]).includes('catalogue 6–9 / 11–16 · roll window 8 / 15'));
  clean(c);
});

ok('rare: occupancy, tiers, origins', () => {
  const c = card(api.rare), occ = section(c, 'Prefix and suffix occupancy');
  assert.ok(flat(occ).includes('limit 3 per side'));
  const rows = occ.tag('tbody')[0].children;
  assert.equal(rows.length, 2);
  assert.deepEqual(rows[0].children.map(flat), ['Hypothesis 1', '3 of 3, full', '3 of 3, full', 'Honed (level 33)', 'ManaGainedFromEnemyDeath']);
  assert.equal(flat(rows[1].children[3]), 'Polished (level 16)');
  assert.ok(flat(occ).includes('not a ranking'));
  const shared = section(c, 'Shared by all');
  const row = (name) => shared.tag('tr').find((tr) => tr.children[4] && flat(tr.children[4]).startsWith(name));
  assert.ok(flat(row('of Consumption').children[0]).includes('fractured marker'));
  assert.ok(flat(row('of Consumption').children[0]).includes('assumed for a lone fracture'));
  assert.ok(flat(row('Bloodthirsty').children[0]).includes('assumed, the line is untagged'));
  assert.equal(flat(row('Bloodthirsty').children[3]), '4 of 8 from the top 5 at or below item level 58');
  assert.ok(flat(row('of Ulaman').children[0]).includes('desecrated pool') && flat(row('of Ulaman').children[0]).includes('legality unchecked'));
  assert.ok(flat(row('Perfect Essence').children[0]).includes('perfect essence pool'));
  assert.equal(flat(row('of Ulaman').children[3]), 'not ranked');
  assert.equal(flat(row('of Ulaman').children[1]), 'Suffix');
  assert.ok(flat(row('of Ulaman').children[5]).includes('Projectile Attacks have a 13% chance'));
  assert.ok(flat(row('of Ulaman').children[5]).includes('roll not decomposed'));
  assert.equal(row("Champion's").children[6].tagName === 'td' && row("Champion's").tag('a')[0].attrs.href, 'https://poe2db.tw/us/Bows#ModifiersCalc');
});

ok('rare: summed contributions, per-line ranges, coupled caveat', () => {
  const c = card(api.rare), lines = section(c, 'Per-line ranges and summed contributions');
  assert.equal(lines.cls('ambiguity').length, 1);
  assert.ok(flat(lines.cls('ambiguity')[0]).includes('must add up to the displayed value'));
  const rows = lines.tag('tbody')[0].children.map((tr) => tr.children.map(flat));
  assert.deepEqual(rows[0], ['Same in every hypothesis']);
  const at = rows.findIndex((r) => r[0].startsWith('168% increased Physical Damage'));
  assert.deepEqual(rows[at], ['168% increased Physical Damage merged total', "Champion's LocalIncreasedPhysicalDamagePercentAndAccuracyRating", '45–54', '45–54']);
  assert.deepEqual(rows[at + 1], ['', 'Bloodthirsty LocalPhysicalDamagePercent', '110–134', '114–123']);
  assert.deepEqual(rows[at + 2], ['', 'Sum of 2 modifiers coupled', '155–188', 'must add up to the displayed value']);
  assert.ok(rows.some((r) => r[0] === '+104 to Accuracy Rating' && r[2] === '98–123' && r[3] === '104'));
  const h1 = rows.findIndex((r) => r[0] === 'Hypothesis 1'), h2 = rows.findIndex((r) => r[0] === 'Hypothesis 2');
  assert.deepEqual(rows[h1 + 1], ['Adds 8 to 15 Physical Damage', 'Honed PhysicalDamage', '8–12 / 14–21', '8 / 15']);
  assert.deepEqual(rows[h2 + 1], ['Adds 8 to 15 Physical Damage', 'Polished PhysicalDamage', '6–9 / 11–16', '8 / 15']);
  // The sums are recomputed from the API numbers, not copied from text.
  for (const e of api.rare.item.structure.explanations) {
    const parts = e.ordinary.flatMap((m) => m.contributions).filter((x) => x.line_index === 1);
    assert.equal(parts.reduce((t, x) => t + x.tier_range[0][0], 0), 155);
    assert.equal(parts.reduce((t, x) => t + x.tier_range[0][1], 0), 188);
  }
});

ok('rare: tag origins are hypotheses', () => {
  const c = card(api.rare), tags = section(c, 'Source tags as origin hypotheses');
  assert.ok(flat(tags).includes('3 tagged lines') && flat(tags).includes('3 untagged lines modelled as ordinary'));
  assert.ok(flat(tags).includes('No tag is not proof of an ordinary roll'));
  const rows = tags.tag('tbody')[0].children.map((tr) => tr.children.map(flat));
  assert.deepEqual(rows.map((r) => [r[1], r[2]]), [['fractured', 'ordinary pool'], ['desecrated', 'desecrated pool'], ['crafted', 'essence or perfect essence pool']]);
  assert.ok(!flat(tags).includes('Targets can be affected'), 'implicit line stays out');
  assert.ok(tags.tag('th').some((t) => flat(t) === 'Modelled origin (hypothesis)'));
});

ok('magic: withholding preserved, no route', () => {
  const s = api.magic.item.structure, c = card(api.magic);
  assert.equal(s.magic_start_withheld, true); assert.ok(!('magic_start' in s));
  assert.ok(flat(c).includes('The reader also produced a magic-start record. This prototype does not show it.'));
  const occ = section(c, 'Prefix and suffix occupancy');
  assert.ok(flat(occ).includes('limit 1 per side'));
  assert.deepEqual(occ.tag('tbody')[0].children[0].children.slice(1, 4).map(flat), ['0 of 1, 1 unoccupied', '1 of 1, full', 'nothing to compare']);
  assert.ok(flat(c).includes('It is not a statement about what can be added'));
  assert.ok(section(c, 'The one hypothesis shown') && !section(c, 'Changes between hypotheses'));
  clean(c);
  // Even if a response carried the record, the view never reads it.
  const leaked = JSON.parse(JSON.stringify(api.magic));
  leaked.item.structure.magic_start = { base: 'LEAKBASE', essence_leads: ['LEAKLEAD'], natural_lines: { S: { level: 5, name: 'LEAKLINE' } } };
  const text = flat(render(leaked));
  for (const word of ['LEAKBASE', 'LEAKLEAD', 'LEAKLINE']) assert.ok(!text.includes(word), word);
});

ok('magic, unresolved tier: two hypotheses, one side', () => {
  const c = card(api.tiers), s = api.tiers.item.structure;
  assert.equal(s.explanations.length, 2); assert.ok(!s.magic_start_withheld);
  assert.ok(!flat(c).includes('magic-start record'));
  assert.ok(flat(section(c, 'Shared by all 2 hypotheses shown')).includes('No modifier is common to every hypothesis.'));
  assert.equal(section(c, 'Changes between hypotheses').cls('group').length, 2);
  assert.equal(section(c, 'Per-line').cls('ambiguity').length, 0, 'no merged line, no coupled caveat');
  assert.deepEqual(section(c, 'Prefix and suffix occupancy').tag('tbody')[0].children.map((tr) => flat(tr.children[1])), ['1 of 1, full', '1 of 1, full']);
});

ok('held and unsupported inputs warn and show no decomposition', () => {
  for (const key of ['sample', 'noboundary', 'conflict']) {
    const s = api[key].item.structure, c = card(api[key]);
    assert.equal(s.explanations.length, 0, key);
    const notes = c.cls('blocker').map(flat);
    assert.ok(notes[0].startsWith('Held No decomposition is shown.'), key);
    for (const w of s.warnings) assert.ok(notes.includes('Check ' + w), key + ': ' + w);
    assert.ok(!section(c, 'Prefix and suffix occupancy') && !section(c, 'Shared by') && !section(c, 'Per-line'), key);
    assert.ok(section(c, 'Source tags as origin hypotheses'), key);
    clean(c);
  }
  const fitStatus = api.conflict.item.structure.ordinary_fit_status;
  if (fitStatus && fitStatus !== 'matched') {
    assert.ok(card(api.conflict).cls('blocker-block').length >= 2, 'ordinary fit status is surfaced: ' + fitStatus);
  }
  assert.ok(flat(card(api.sample)).includes('these readings were not tested against the item'));
  console.log('   statuses: ' + ['sample', 'noboundary', 'conflict'].map((k) => `${k}=${api[k].item.structure.status}/${api[k].item.structure.ordinary_fit_status || 'no fit run'}`).join(', '));
});

ok('synthetic: truncated, odd fit status, uncovered line, malformed', () => {
  const data = JSON.parse(JSON.stringify(api.rare));
  data.item.structure.status = 'truncated';
  data.item.structure.ordinary_fit_status = 'truncated';
  data.item.structure.explanations[1].special.pop();
  let c = card(data);
  assert.ok(flat(c).includes('hypotheses only, list cut short'));
  assert.ok(c.cls('blocker').some((b) => flat(b).startsWith('Partial The ordinary search stopped early.')));
  assert.ok(flat(section(c, 'Changes between')).includes('Perfect Essence of Battle'), 'a modifier missing from one hypothesis is not shared');
  assert.deepEqual(section(c, 'Prefix and suffix occupancy').tag('tbody')[0].children.map((tr) => flat(tr.children[3])),
    ['Honed (level 33), Perfect Essence of Battle (level 72)', 'Polished (level 16)']);
  data.item.structure.ordinary_fit_status = 'matched';
  assert.ok(card(data).cls('blocker').some((b) => flat(b).startsWith('Partial The list is cut short.')));
  data.item.structure.explanations.forEach((e) => { e.special = []; });
  c = card(data);
  assert.equal(c.cls('blocker').filter((b) => flat(b).includes('is not explained by any hypothesis shown')).length, 2);
  for (const status of ['impossible', 'no_match', 'unsupported', 'invalid_input']) {
    const held = JSON.parse(JSON.stringify(api.sample));
    held.item.structure.ordinary_fit_status = status;
    assert.equal(card(held).cls('blocker-block').length, 2, status);
  }
  for (const bad of [null, undefined, 'text', {}, { status: 'held' }, { status: 'candidate', explanations: [null, {}] }, { status: 'new', explanations: [{ ordinary: [{}], special: [{}] }], warnings: 'x' }]) {
    const d = JSON.parse(JSON.stringify(api.rare));
    d.item.structure = bad;
    render(d);
  }
  const bare = JSON.parse(JSON.stringify(api.rare));
  delete bare.item.structure.ordinary_row_indices;
  bare.item.structure.explanations.forEach((e) => e.ordinary.forEach((m) => { delete m.tier; delete m.contributions; }));
  assert.ok(flat(card(bare)).includes('not ranked'));
});

console.log(`PASS ${n} structure view checks against the real local inspect shape`);
