// DOM helpers. Text always goes in as text nodes. Nothing here parses HTML.
const LINK_HOSTS = new Set(['poe2db.tw', 'craftofexile.com', 'www.craftofexile.com']);

export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? '' : String(value));
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(typeof kid === 'object' ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

export function clear(el) {
  el.replaceChildren();
  return el;
}

// A link only for https pages on the reference sites. Anything else stays plain text.
export function link(url, label) {
  try {
    const u = new URL(url);
    if (u.protocol === 'https:' && LINK_HOSTS.has(u.hostname)) {
      return h('a', { href: u.href, target: '_blank', rel: 'noopener noreferrer', class: 'src' }, label);
    }
  } catch { /* not a URL */ }
  return url ? h('span', { class: 'muted' }, label + ' (no link)') : null;
}

export function chip(text, kind) {
  return h('span', { class: 'chip' + (kind ? ' chip-' + kind : '') }, text);
}

export function chips(list, kind) {
  return list && list.length ? h('span', { class: 'chips' }, list.map((t) => chip(t, kind))) : null;
}

export function notice(text, kind) {
  return h('p', { class: 'notice notice-' + (kind || 'info'), role: kind === 'block' ? 'alert' : null }, text);
}

export const SIDE = { P: 'Prefix', S: 'Suffix', other: 'Other' };
export const sideName = (side) => SIDE[side] || String(side);
export const tableName = (slot) => String(slot).replaceAll('_', ' ');
