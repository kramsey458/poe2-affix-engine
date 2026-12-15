import { api } from './api.js';
import { h, clear, notice, icon, popup, action } from './dom.js';
import { mountItem } from './item.js';
import { mountSearch } from './search.js';
import { mountCompare } from './compare.js';
import { mountPlanner } from './planner.js';

const pages = [
  ['design','Design an item','Choose a base and the modifiers you want. Your plan updates as you edit.','hammer'],
  ['replan','Continue a craft','Paste your work in progress and check what you can still make.','rotate'],
  ['reverse','Recreate an item','Find possible starting items and see how closely you can match the original.','layers'],
  ['upgrade','Upgrade my bow','Compare your bow with SSF options for Ice Shot.','trend'],
  ['item','Inspect an item','Check modifier tiers, possible sources and open slots.','scan'],
  ['compare','Compare bows','See what changes for Ice Shot when you switch bows.','compare'],
  ['search','Browse modifiers','Look up available prefixes, suffixes and their item level requirements.','book'],
];
const $ = id => document.getElementById(id);
const menu = $('menu');
menu.onclick = () => {
  const show = menu.getAttribute('aria-expanded') !== 'true';
  menu.setAttribute('aria-expanded',show);
  menu.setAttribute('aria-label',show?'Close navigation':'Open navigation');
  menu.textContent = show ? 'Close' : 'Menu';
  $('rail').classList.toggle('expanded',show);
};
const instructions = [
  ['Choose an item','Start with an example or change the base. Item level is the number printed on the item, separate from the character level needed to equip it.'],
  ['Choose your modifiers','Click a stat to change its minimum tier or make it optional. Each prefix and suffix uses a slot. Choose one to six modifiers within the slot limits.'],
  ['Read a plan','Check what must already be on the item. Look for the random steps. The material list assumes each roll succeeds.'],
  ['After a miss','Use Continue a craft to keep the same target and paste the actual result. If a step is uncertain, keep your item and check the evidence first.']
];
async function start(){
  const ctx = {api, options:null, go:id=>navigate(id), actions:$('page-actions')};
  let status;
  try {
    [status,ctx.options]=await Promise.all([api.status(),api.options()]);
  } catch(err) { $('panels').append(notice(err.message,'block')); return; }
  if(status.error || !status.patch){
    $('title').textContent='Crafting plans paused';
    $('intro').textContent='The local patch data could not be verified.';
    $('panels').append(notice(status.error || 'Check the local snapshot and reload the workbench.', 'block'));
    return;
  }
  const sections={}, buttons={};
  for (const [id,mount] of Object.entries({planner:mountPlanner,item:mountItem,compare:mountCompare,search:mountSearch})) {
    const section = h('section',{class:'panel',hidden:true,id:'panel-'+id});
    sections[id]=section;
    $('panels').append(section);
    try {mount(section,ctx);} catch(e){section.append(notice('This view could not open. '+e.message,'block'));}
  }
  for(const [id,name,,symbol] of pages){
    if(id==='design'||id==='item')$('tabs').append(h('p',{class:'nav-caption'},id==='design'?'Crafting':'Reference'));
    const b=action(name,symbol,()=>navigate(id),'nav-link');
    buttons[id]=b; $('tabs').append(b);
  }
  const info=()=>popup('About this prototype', h('div',{class:'flow'},
      h('p',null,'This workbench runs locally. Your item text and material counts stay on this computer and clear when you reload.'),
      h('h3',null,'Research snapshot'),h('p',null,'Patch '+status.patch+' · '+String(status.checked).slice(0,10)+' · '+status.catalogue.rows.toLocaleString('en')+' modifier records.'),
      h('p',null,'Crafts are projections. Starting items can be difficult to find, and no success rates have been verified. Check each step before using currency.'),
      ...status.review_gate.map(g=>h('p',{class:'fine'},g.notes))));
  $('status').append(action('How it works','help',()=>popup('How it works',h('ol',{class:'guide'},instructions.map(([a,b])=>h('li',null,h('strong',null,a),h('p',null,b))))),'nav-link'),
    action('Research preview','info',info,'nav-link'),
    h('p',{class:'version'},h('i'), 'Local · Patch '+status.patch));
  function navigate(id) {
    const page=pages.find(p=>p[0]===id)||pages[0];
    const key=page[0]; const pane=sections[key]?key:'planner';
    for(const [tab,b] of Object.entries(buttons)){
      if(tab===key)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
    }
    for(const [k,section] of Object.entries(sections))section.hidden=k!==pane;
    if(menu.getAttribute('aria-expanded')==='true')menu.click();
    $('title').textContent=page[1];$('intro').textContent=page[2];document.title=page[1]+' · Affix Workbench';
    clear(ctx.actions);
    if(pane==='planner')ctx.changeMode?.(key);
    window.scrollTo({top:0});
  }
  navigate('design');
}
start();
