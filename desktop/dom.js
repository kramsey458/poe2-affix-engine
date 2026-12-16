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

// Item rarity in the game's own colours. One pill, wherever an item state is shown.
const RARITY = { normal: 'Normal', magic: 'Magic', rare: 'Rare', unique: 'Unique', corrupted: 'Corrupted' };
export function rarityPill(value) {
  const key = String(value || '').toLowerCase();
  return h('span', { class: 'rarity rarity-' + (RARITY[key] ? key : 'other') }, RARITY[key] || String(value));
}

export function notice(text, kind) {
  return h('p', { class: 'notice notice-' + (kind || 'info'), role: kind === 'block' ? 'alert' : null }, text);
}

export const SIDE = { P: 'Prefix', S: 'Suffix', other: 'Other' };
export const sideName = (side) => SIDE[side] || String(side);
export const tableName = (slot) => String(slot).replaceAll('_', ' ');

const paths={
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
  unlock:'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0M12 14v3',
  copy:'M8 8h13v13H8zM16 5V3H3v13h2',
  caution:'M12 3 2 21h20L12 3Zm0 6v5m0 3h.01',
  target:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0Zm-5 0a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM12 12h.01',
  route:'M6 8a2.5 2.5 0 1 1 0-5 2.5 2.5 0 1 1 0 5ZM18 21a2.5 2.5 0 1 1 0-5 2.5 2.5 0 1 1 0 5ZM9 5.5h9a3.25 3.25 0 0 1 0 6.5H6a3.25 3.25 0 0 0 0 6.5h9',
  chart:'M4 19V9m6 10V4m6 15v-7m5 7H2',
  hammer:'m14 3 7 7-4 4-2-2-9 9-3-3 9-9-2-2 4-4ZM7 5l2-2 4 1m4 7 2 4',
  rotate:'M3 5v6h6M3 11A9 9 0 1 1 6 19',
  layers:'m3 7 9-5 9 5-9 5-9-5Zm0 5 9 5 9-5M3 17l9 5 9-5',
  trend:'M3 18 10 11l4 4 7-9m-7 0h7v7',
  scan:'M8 3H3v5m13-5h5v5M3 16v5h5m8 0h5v-5M12 7l4 5-4 5-4-5Z',
  compare:'M7 3v18M3 7l4-4 4 4m6 14V3m-4 14 4 4 4-4',
  book:'M12 6C9 4 5 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-3-1-7-1-10 1v14',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2m0 3h.1',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 16v-5m0-4h.01',
  arrow:'M4 12h16m-6-6 6 6-6 6', next:'m9 6 6 6-6 6',down:'m6 9 6 6 6-6',
  close:'M6 6l12 12M6 18 18 6',plus:'M5 12h14M12 5v14',
  edit:'m15 5 4 4M4 20l5-1 12-12-4-4L5 15Z',check:'m4 12 5 5L20 6',
  box:'m3 7 9-5 9 5v10l-9 5-9-5ZM3 7l9 5 9-5M12 12v10M7 5l9 5',
  gem:'m12 2 8 10-8 10L4 12ZM12 6l4 6-4 6-4-6Z',
  list:'M9 5h12M9 12h12M9 19h12M3 5h1m-1 7h1m-1 7h1',
  dice:'m6 3 15 3-3 15-15-3ZM9 8h.3M12 12h.3m2.7 4h.3',
  swap:'M3 7h17l-4-4M21 17H4l4 4',
  grid:'M3 3h7v7H3Zm11 0h7v7h-7ZM3 14h7v7H3Zm11 0h7v7h-7Z',
  bookmark:'M6 3h12v18l-6-4-6 4Z'
};
export function icon(key){
  const ns='http:'+'/'+'/www.w3.org/2000/svg';
  const svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
  for(const [k,v] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':'1.7','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true',class:'ico'}))svg.setAttribute(k,v);
  path.setAttribute('d',paths[key]||paths.gem);svg.append(path);return svg;
}
export function action(label,symbol,fn,cls='plain'){
  return h('button',{type:'button',class:cls,onclick:fn},symbol?icon(symbol):null,label);
}
let dialogs=0;
export function popup(title,content,kind=''){
  const id='sheet-'+(++dialogs);
  const close=h('button',{type:'button',class:'bare','aria-label':'Close',onclick:()=>d.close()},icon('close'));
  const d=h('dialog',{class:'sheet '+kind,'aria-labelledby':id},
    h('header',null,h('h2',{id},title),close),h('div',{class:'sheet-body'},content));
  d.addEventListener('close',()=>d.remove(),{once:true});
  d.addEventListener('click',e=>{if(e.target===d){
    const r=d.getBoundingClientRect(); if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();
  }});
  document.body.append(d);d.showModal();return d;
}
