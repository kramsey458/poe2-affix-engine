// Shell: research status, tabs and the panel registry.
// To add a panel: write a module with mount(root, ctx), add it to MOUNTS under the id
// the server lists in PANELS, and add its file to ASSETS in tools/desktop.py.
import { api } from './api.js';
import { h, clear, chip, notice } from './dom.js';
import { mountItem } from './item.js';
import { mountSearch } from './search.js';

import {mountCompare} from './compare.js';

import { mountPlanner } from './planner.js';
const MOUNTS = { planner: mountPlanner, compare: mountCompare, item: mountItem, search: mountSearch };
const FALLBACK_PANELS = [
  { id: 'item', label: 'Item reader', state: 'available' },
  { id: 'search', label: 'Gear search', state: 'available' },
];

function mountPending(root, panel) {
  root.append(h('section', { class: 'card pending' },
    h('div', { class: 'card-head' }, h('h2', null, panel.label), chip('pending', 'warn')),
    h('p', null, panel.note || 'Not built yet.'),
    h('p', { class: 'fine' }, 'This view has no results. Nothing here should be read as a plan or a recipe.')));
}

function showStatus(status) {
  const box = clear(document.getElementById('status'));
  box.append(chip('Internal candidate', 'warn'));
  if (status.error) box.append(chip(status.error, 'block'));
  else box.append(chip(`Patch ${status.patch}`, 'ice'), chip(`Snapshot ${String(status.checked).slice(0, 10)}`, 'quiet'));
  for (const gate of status.review_gate) {
    box.append(h('span', { class: 'chip chip-warn', title: gate.notes }, `Review gate: ${gate.status}`));
  }
  box.append(chip(`${status.catalogue.rows.toLocaleString('en')} rows · ${status.catalogue.slots} tables`, 'quiet'));
  const notes = status.review_gate.map((g) => g.notes).filter(Boolean).join(' ');
  document.getElementById('scope').textContent = [status.scope, notes].filter(Boolean).join(' ');
}

function buildTabs(panels, ctx) {
  const tabs = clear(document.getElementById('tabs'));
  const host = clear(document.getElementById('panels'));
  const entries = panels.map((panel) => {
    const ready = panel.state === 'available' && MOUNTS[panel.id];
    const tab = h('button', { type: 'button', role: 'tab', id: 'tab-' + panel.id, 'aria-controls': 'panel-' + panel.id,
      'aria-selected': 'false', tabindex: -1, class: 'tab' + (ready ? '' : ' tab-pending') },
    panel.label, ready ? null : h('span', { class: 'tab-note' }, 'pending'));
    const section = h('section', { role: 'tabpanel', id: 'panel-' + panel.id, 'aria-labelledby': 'tab-' + panel.id,
      class: 'panel', hidden: true });
    try {
      if (ready) MOUNTS[panel.id](section, ctx);
      else mountPending(section, panel);
    } catch {
      clear(section).append(notice('This view failed to load.', 'block'));
    }
    tabs.append(tab);
    host.append(section);
    return { tab, section };
  });
  const select = (index, focus) => {
    entries.forEach((e, i) => {
      e.tab.setAttribute('aria-selected', String(i === index));
      e.tab.tabIndex = i === index ? 0 : -1;
      e.section.hidden = i !== index;
    });
    if (focus) entries[index].tab.focus();
  };
  entries.forEach((e, i) => {
    e.tab.addEventListener('click', () => select(i));
    e.tab.addEventListener('keydown', (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      select((i + step + entries.length) % entries.length, true);
    });
  });
  if (entries.length) select(0);
}

async function start() {
  const ctx = { api, options: null };
  let panels = FALLBACK_PANELS;
  try {
    const [status, options] = await Promise.all([api.status(), api.options()]);
    ctx.options = options;
    panels = status.panels;
    showStatus(status);
  } catch (err) {
    clear(document.getElementById('status')).append(chip('Internal candidate', 'warn'), chip('Status unavailable', 'block'));
    document.getElementById('scope').textContent = err.message;
  }
  buildTabs(panels, ctx);
}

start();
