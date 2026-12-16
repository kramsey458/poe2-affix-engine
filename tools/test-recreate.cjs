// Renders the Recreate readout and route steps against a small DOM stub, with the real local API shape.
// Run from the repository root: node tools/test-recreate.cjs
// Read only. No server and no network: the fixtures come from desktop.api_reverse in a child Python process.
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm'), assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const root = path.resolve(__dirname, '..');

class Node {
  constructor(tag, text) {
    this.tagName = tag; this.text = text; this.children = []; this.attrs = {}; this.className = ''; this.dataset = {}; this.style = {};
    this.classList = { add: (c) => { this.className += ' ' + c; }, toggle: () => {}, contains: (c) => this.className.split(' ').includes(c) };
  }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener() {}
  append(...xs) { this.children.push(...xs); }
  replaceChildren(...xs) { this.children = xs; }
  // Class selectors only: all this view asks for.
  querySelectorAll(sel) { const name = /^\.([\w-]+)$/.exec(sel)?.[1]; return name ? this.cls(name).filter((x) => x !== this) : []; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  focus() {}
  scrollIntoView() {}
  get textContent() { return this.tagName === '#text' ? this.text : this.children.map((c) => c.textContent).join(' '); }
  all(test, out = []) { if (test(this)) out.push(this); for (const c of this.children) c.all(test, out); return out; }
  cls(name) { return this.all((n) => n.className.split(' ').includes(name)); }
}
const document = { createElement: (t) => new Node(t), createElementNS: (_, t) => new Node(t), createTextNode: (t) => new Node('#text', t) };

// Each module keeps its own scope. Imports and exports become reads and writes of one table.
const mods = {};
function load(file) {
  if (mods[file]) return mods[file];
  const names = [];
  const src = fs.readFileSync(path.join(root, 'desktop', file), 'utf8')
    .replace(/^import\s*\{([^}]*)\}\s*from\s*'\.\/([^']+)';?\s*$/gm, (_, list, dep) => `const {${list}}=__load('${dep}');`)
    .replace(/^export (function|const|let) (\w+)/gm, (_, kind, name) => { names.push(name); return `${kind} ${name}`; });
  const out = {};
  mods[file] = out;
  Object.assign(out, vm.runInNewContext(`(function(){${src}\nreturn {${names.join(',')}};})()`, { document, URL, __load: load, console }, { filename: file }));
  return out;
}
const { matchedItem, readingNotes, sourceSteps } = load('steps.js');
const { importedTarget } = load('decisions.js');
const flat = (node) => node.textContent.replace(/\s+/g, ' ');

const PY = `
import json, sys
from contextlib import closing
sys.path.insert(0, 'tools')
import desktop, test_legacy_items as t
items = dict(pob=t.STINGER_POB, ninja=t.STINGER_NINJA, now=t.STINGER_NOW,
             unknown=t.STINGER_NOW + '\\n17% increased Imaginary Damage',
             count=t.STINGER_NOW.replace('Implicits: 1', 'Implicits: 2'))
with closing(desktop.open_db()) as c:
    out = {k: desktop.api_reverse(c, dict(text=v)) for k, v in items.items()}
sys.stdout.buffer.write(json.dumps(out).encode('utf8'))
`;
const run = spawnSync('python', ['-c', PY], { cwd: root, encoding: 'utf8', maxBuffer: 64 << 20 });
assert.equal(run.status, 0, run.stderr);
const api = JSON.parse(run.stdout);

// The view of one route, as planner.js puts it together for Recreate.
function view(data, index = 0) {
  const r = data.routes[index], page = new Node('main');
  page.append(matchedItem(data, r, () => {}, () => {}));
  if (data.target) page.append(importedTarget(data.target, { slots: [] }, () => {}));
  page.append(...readingNotes(data, r));
  if (r.source_mods) page.append(sourceSteps(r, new Map(), () => {}, r, { step: -1, path: [], opened: false }, () => {}));
  return page;
}
let n = 0;
const ok = (name, fn) => { fn(); n += 1; console.log('ok ' + name); };

for (const format of ['pob', 'ninja']) {
  ok(format + ': the pre-1.0 bow shows no warning and one provenance block', () => {
    const data = api[format], page = view(data), text = flat(page);
    assert.equal(page.cls('notice-warn').length, 0);
    assert.equal(page.cls('notice-block').length, 0);
    assert.equal(page.cls('provenance').length, 1);
    assert.ok(flat(page.cls('provenance')[0]).includes('Made before patch 1.0.0'));
    assert.ok(text.includes('What 1.0.0b changed ( 3 )') || text.includes('What 1.0.0b changed (3)'));
    assert.equal(page.cls('reading-notes').length, 1);
  });
  ok(format + ': every part of the item names its source', () => {
    const page = view(api[format]), text = flat(page);
    for (const word of ['Greater Essence of Seeking, used on the magic item', 'Desecrated prefix', 'Preserved Jawbone',
      'Ordinary prefix', 'Ordinary suffix', "Countess Seske's Rune of Archery", "Saqawal's Rune of the Sky",
      'Base, sockets and quality', '2 sockets', '+20%', 'Finish the item', 'Plan the 1.0.0b counterpart in the Craft Guide'])
      assert.ok(text.includes(word), word);
    assert.equal(page.cls('made').length, 1);
    assert.equal(page.cls('origin').length, 6 + 1 + 5);  // six modifiers, one changed Essence, five other parts
  });
}
ok('a current item shows no provenance block and no warning', () => {
  const page = view(api.now);
  assert.equal(api.now.era, undefined);
  assert.equal(page.cls('provenance').length, 0);
  assert.deepEqual(page.cls('notice-warn').map(flat), []);
  assert.deepEqual(api.now.notes.map((x) => x.slice(0, 18)), ['Multiple tiers fit']);
  assert.equal(page.cls('reading-notes').length, 1);  // folded, never a box
});
ok('one unread line is one box, and the other lines keep their steps', () => {
  const page = view(api.unknown), boxes = page.cls('notice-warn');
  assert.equal(boxes.length, 1);
  assert.equal(boxes[0].all((x) => x.tagName === 'li').length, 0);  // said once
  assert.ok(flat(boxes[0]).includes('17% increased Imaginary Damage'));
  assert.ok(flat(page).includes('Tyrannical'));
});
ok('a wrong implicit count is one box', () => {
  for (let i = 0; i < api.count.routes.length; i += 1) assert.ok(view(api.count, i).cls('notice-warn').length <= 1);
  assert.ok(api.count.warnings.length >= 1);
});
ok('every step shows the item rarity, and a change of rarity as a change', () => {
  const route = api.now.routes[0], stages = view(api.now).cls('stage');
  const pills = (stage) => stage.cls('stage-head')[0].cls('rarity').map((x) => flat(x).trim());
  assert.equal(stages.length, route.steps.length + 1);
  for (const stage of stages) assert.equal(stage.cls('stage-head')[0].cls('item-state').length, 1);
  assert.deepEqual(route.actions.slice(0, 2).map((a) => a.kind), ['essence', 'exalt']);
  assert.deepEqual(pills(stages[0]), ['Magic']);           // the start to find
  assert.deepEqual(pills(stages[1]), ['Magic', 'Rare']);   // a Greater Essence makes the magic item rare
  assert.deepEqual(pills(stages[2]), ['Rare']);
  assert.equal(stages[0].attrs['data-rarity'], 'magic');
  assert.equal(stages[1].attrs['data-rarity'], 'rare');
  assert.equal(stages[1].cls('rarity-shift')[0].attrs['aria-label'], 'Magic item becomes Rare');
  assert.equal(stages[2].cls('slots')[0].attrs['aria-label'], '1 prefix and 2 suffixes, then 2 prefixes and 2 suffixes');
});
console.log('PASS ' + n + ' Recreate view checks');
