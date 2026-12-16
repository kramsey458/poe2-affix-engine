import { api } from './api.js';
import { h, clear, notice, icon, popup, action } from './dom.js';
import { mountItem } from './item.js';
import { mountSearch } from './search.js';
import { mountCompare } from './compare.js';
import { mountPlanner } from './planner.js';

const pages = [
  ['design','Design an item','Choose a base and target modifiers. Your plan updates as you edit.','hammer'],
  ['reverse','Recreate an item','Paste an item or a Path of Building export to explore possible crafting orders.','layers'],
  ['replan','Continue a craft','Check what you can still make with your current item and design targets.','rotate'],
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
  ['Recreate an item','Paste an English tooltip or a Path of Building export in Recreate. Pasting runs the analysis. For typed text, press Ctrl+Enter. Compare any alternate tiers against the advanced tooltip.'],
  ['Choose your modifiers','Click a stat to change its minimum tier or make it optional. Each prefix and suffix uses a slot. Choose one to six modifiers within the slot limits.'],
  ['Follow the craft guide','Make the click it shows, then press what you rolled. It picks the next click for that exact item, including repairs and when to start over. Use the toolbox to switch off currency you do not have.'],
  ['Compare fixed routes','Each route is one order of steps. Check what must already be on the item. The material list assumes each roll succeeds.'],
  ['Continue from a paste','Use Continue a craft to keep the same target and paste the item as it is now. If a step is uncertain, keep your item and check the evidence first.']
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
  const tools=h('details',{class:'tool-menu'},h('summary',null,icon('grid'),'Tools',icon('down')),h('div',{class:'tools-list'}));
  const labels={design:'Design',replan:'Continue',reverse:'Recreate',upgrade:'Upgrade'};
  for(const [id,name,,symbol] of pages){
    const b=action(labels[id]||name,symbol,()=>navigate(id),'nav-link');
    b.setAttribute('aria-label',name);
    b.title=name;
    buttons[id]=b;
    (labels[id]?$('tabs'):tools.lastChild).append(b);
  }
  $('tabs').append(tools);
  document.addEventListener('click',event=>{if(!tools.contains(event.target))tools.open=false;});
  document.addEventListener('keydown',event=>{
    if(event.key!=='Escape'||document.querySelector('dialog[open]'))return;
    if(tools.open){tools.open=false;tools.firstChild.focus();}
    else if(menu.getAttribute('aria-expanded')==='true'){menu.click();menu.focus();}
  });
  const info=()=>popup('About Affix Workbench', h('div',{class:'flow'},
      h('p',null,'This workbench runs locally. Your item text and material counts stay on this computer and clear when you reload.'),
      h('h3',null,'Research snapshot'),h('p',null,'Patch '+status.patch+' · '+String(status.checked).slice(0,10)+' · '+status.catalogue.rows.toLocaleString('en')+' modifier records.'),
      h('p',null,'Crafts are projections. Starting items can be difficult to find, and no success rates have been verified. Check each step before using currency.'),
      ...status.review_gate.map(g=>h('p',{class:'fine'},g.notes))));
  const help=action(null,'help',()=>popup('How it works',h('ol',{class:'guide'},instructions.map(([a,b])=>h('li',null,h('strong',null,a),h('p',null,b))))),'bare');
  help.setAttribute('aria-label','How it works');help.title='How it works';
  const patch=action('Patch '+status.patch,null,info,'version');
  patch.prepend(h('i'));patch.title='About this local research snapshot';
  $('status').append(patch,help);
  function navigate(id,save=true) {
    tools.open=false;
    const page=pages.find(p=>p[0]===id)||pages[0];
    const key=page[0]; const pane=sections[key]?key:'planner';
    for(const [tab,b] of Object.entries(buttons)){
      if(tab===key)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
    }
    for(const [k,section] of Object.entries(sections))section.hidden=k!==pane;
    if(menu.getAttribute('aria-expanded')==='true')menu.click();
    $('title').textContent=page[1];$('intro').textContent=page[2];document.title=page[1]+' · Affix Workbench';
    tools.classList.toggle('active',!labels[key]);
    document.body.dataset.view=key;
    if(save && location.hash!=='#'+key)history.pushState(null,'','#'+key);
    clear(ctx.actions);
    if(pane==='planner')ctx.changeMode?.(key);
    window.scrollTo({top:0});
  }
  const route=()=>navigate(location.hash.slice(1),false);
  window.addEventListener('popstate',route);route();
}
start();
