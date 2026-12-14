// Planner panel: design or replan an item, reverse a finished item, or plan an SSF upgrade.
// Everything shown comes from ctx.api. No odds are computed or estimated here.
import { h, clear, link, chip, notice, sideName, icon, popup, action } from './dom.js';
import { illustration } from './art.js';

const MIN_GOALS = 3;
const MAX_GOALS = 6;
const SIDE_LIMIT = 3;
const MAX_TEXT = 24000;

const SAMPLE_REVERSE = [
  'Rarity: Rare', 'Gale Song', 'Warmonger Bow', 'Item Level: 77', 'Implicits: 0',
  '162% increased Physical Damage', '{crafted}Adds 20 to 35 Physical Damage', '18% increased Attack Speed',
].join('\n');
const SAMPLE_CURRENT = [
  'Rarity: Rare', 'Practice bow', 'Ironwood Shortbow', 'Item Level: 70', 'Implicits: 0',
  '140% increased Physical Damage', '{crafted}Adds 20 to 35 Physical Damage', '15% increased Attack Speed',
  'Gain 15 Mana per enemy killed',
].join('\n');
const SAMPLE_DISPLAY = [
  'Item Class: Bows', 'Rarity: Rare', 'Starter bow', 'Ironwood Shortbow', '--------',
  'Physical Damage: 85-130', 'Attacks per Second: 1.25', '--------', 'Item Level: 70',
].join('\n');
const MODES = [
  { id: 'design', label: 'Design an item', hint: 'Select three to six modifiers.' },
  { id: 'replan', label: 'Replan after a miss', hint: 'Same objective, from the item as it is now.' },
  { id: 'reverse', label: 'Reverse a finished item', hint: 'Paste a finished item, see how to make it.' },
  { id: 'upgrade', label: 'SSF upgrade', hint: 'Routes forward from the bow you have.' },
];
const IDLE = {
  design: 'Choose three to six modifiers to see a plan.',
  replan: 'Paste the item as it is now, keep the objective, and press Replan.',
  reverse: 'Paste a finished item or load the example to see possible recipes.',
  upgrade: 'Paste your current bow and press Plan upgrade, or load the sample.',
};

let mounts = 0;
const arr = (x) => (Array.isArray(x) ? x : []);
const dict = (x) => (x && typeof x === 'object' && !Array.isArray(x) ? Object.entries(x) : []);
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const human = (s) => String(s).replace(/_/g, ' ').replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/\s+/g, ' ').trim();
const total = (entries) => entries.reduce((t, [, n]) => t + (Number(n) || 0), 0);

function linkLabel(url) {
  try {
    const u = new URL(url);
    const site = u.hostname === 'poe2db.tw' ? 'PoE2DB' : u.hostname.endsWith('craftofexile.com') ? 'Craft of Exile' : '';
    if (site) {
      const tail = decodeURIComponent(u.pathname.split('/').filter(Boolean).pop() || '').replace(/_/g, ' ');
      return tail ? `${site}: ${tail}` : site;
    }
  } catch { /* plain text */ }
  return String(url);
}

function routeText(r, n) {
  const mats = dict(r.materials).map(([k, v]) => `  ${v} x ${k}`);
  const short = dict(r.shortfall).map(([k, v]) => `  ${v} x ${k}`);
  return [
    `Route ${n}${r.title ? ': ' + r.title : ''}`,
    r.grade || 'Research candidate',
    r.start ? `Start: ${r.start}` : null,
    ...arr(r.steps).map((s, i) => `${i + 1}. ${s}`),
    mats.length ? 'Materials:' : null, ...mats,
    short.length ? 'Short of stock:' : null, ...short,
    r.result ? `Result: ${r.result}` : null,
    r.risk ? `Risk: ${r.risk}` : null,
  ].filter((x) => x !== null).join('\n');
}

function routeCard(r,n) {
  const copy=action(/Held|Experiment/.test(r.grade)?'Copy notes':'Copy recipe', 'layers', async()=>{
    try{await navigator.clipboard.writeText(routeText(r,n));copy.textContent='Copied';}
    catch{copy.textContent='Copy unavailable';}
    setTimeout(()=>{copy.textContent=/Held|Experiment/.test(r.grade)?'Copy notes':'Copy recipe';},1800);
  });
  const o=r.outline;
  const start=o&&!o.owned?h('div',null,h('p',null,'Find a '+o.rarity+' '+o.base+' with these modifiers together or better.'),
    h('ul',null,o.start.map(line=>h('li',null,line))),h('p',{class:'fine'},r.start.split('. ')[0])):h('p',null,r.start);
  const materialList=dict(r.materials).map(([name,count])=>
    h('li',null,count+' × '+name,r.shortfall?.[name]?h('strong',{class:'roll-text'},' · missing '+r.shortfall[name]):null));
  const clean=s=>String(s).replace(/(\d)P\s*\/?\s*(\d)S\b/g,(_,a,b)=>plural(+a,'prefix').replace('prefixs','prefixes')+' and '+plural(+b,'suffix').replace('suffixs','suffixes'));
  return h('section',{class:'flow instructions'},
    h('div',{class:'row'},h('h3',null,r.title||'Possible route'),copy),
    h('div',null,h('h4',null,'Starting item'),start),
    materialList.length?h('div',null,h('h4',null,'Materials for one attempt'),h('ul',null,materialList)):null,
    h('div',{class:'pl-risk'},h('strong',null,'Before you spend'),h('p',null,r.risk||'This route is still under review.')),
    h('div',null,h('h4',null,'Steps'),h('ol',{class:'guide'},r.steps.map(step=>h('li',null,clean(step))))),
    h('details',{class:'more'},h('summary',null,'Expected result and sources'),
      h('p',null,r.result),h('div',{class:'links'},arr(r.links).map(u=>link(u,linkLabel(u))))));
}

function basePanel(data) {
  if (!data || !arr(data.routes).length) return null;
  return h('details', {class:'card pl-analysis'},
    h('summary', null, 'Compare bases and item levels'),
    h('p', {class:'pl-summary'}, data.summary),
    arr(data.routes).map((r, i) => h('details', {class:'pl-base', open: i === 0},
      h('summary', null, r.title, r.excludes?.length ? ' · misses a target' : r.min_ilvl ? ' · minimum item level ' + r.min_ilvl : ''),
      h('p', null, r.start),
      h('ul', null, arr(r.steps).map(step => h('li', null, step))),
      h('p', null, r.result),
      r.risk ? h('p', {class:'fine'}, r.risk) : null,
      h('div', {class:'links'}, arr(r.links).map(u => link(u, linkLabel(u)))))),
    arr(data.warnings).map(w => h('p', {class:'fine'}, w)));
}

function forgePanel(data) {
  if (!data) return null;
  return h('details', {class:'card pl-analysis'},
    h('summary', null, 'Compare Forgemarks'),
    h('p', {class:'fine'}, data.note),
    h('div', {class:'scroll'}, h('table', {class:'grid'},
      h('thead', null, h('tr', null, ['Target', ...data.columns].map(x => h('th', {scope:'col'}, x)))),
      h('tbody', null, data.rows.map(row => h('tr', null, h('th', {scope:'row'}, row.label),
        row.cells.map(x => h('td', null, x))))))),
    data.differences.map(s => h('p', null, s)),
    h('p', {class:'pl-risk'}, data.caution),
    h('div', {class:'links'}, data.sources.map(u => link(u, linkLabel(u)))));
}

function renderResult(data,title,addMaterials,ctx,chooseReading) {
  if(data.readings?.length){
    return h('section',{class:'card flow'},h('h2',null,data.summary),
      h('p',null,data.warnings[0]),
      data.readings.map(entry=>action(entry.label,'gem',()=>chooseReading(entry.value),'choice')));
  }
  const routes=arr(data.routes), warnings=arr(data.warnings);
  const wrap=h('div',{class:'results'});
  const other=h('div',{class:'support'});
  if(data.bases)other.append(basePanel(data.bases));
  if(data.forge)other.append(forgePanel(data.forge));
  const notes=h('div',{class:'flow'},h('p',null,data.summary),warnings.map(w=>h('p',null,w)));
  const check=action('Assumptions and limits','info',()=>popup('Assumptions and limits',notes),'subtle');
  if(!routes.length){
    wrap.append(h('div',{class:'card flow'},h('h2',null,'No matching route'),notes),other);return wrap;
  }
  const panel=h('section',{class:'card route-panel'});
  const heading=r=>r.title?.split(' · roll ')[0]||'Possible craft';
  function compare(){
    const contents=h('div',{class:'flow'},h('p',{class:'fine'},'Compare the starting item and the rolls still needed. Order does not indicate success rate.'));
    const d=popup('Choose a route',contents);
    routes.forEach((r,i)=>{
      const o=r.outline;
      const entry=h('button',{type:'button',class:'pick-route',onclick:()=>{show(i);d.close();panel.querySelector('.compare-all')?.focus({preventScroll:true});}},
        h('strong',null,(i+1)+'. '+heading(r)),
        o?h('span',null,(o.owned?'Already on your item':'Start with')+' · '+(o.start.join('  /  ')||o.base)):h('span',null,r.start),
        o?.random.length?h('span',{class:'roll-text'},'Roll for '+o.random.join('  /  ')):null,
        h('small',null,[r.grade||'Research only',...dict(r.materials).map(([k,n])=>n+' × '+k)].join(' · ')));
      contents.append(entry);
    });
  }
  function show(i){
    const r=routes[i], o=r.outline, count=routes.length;
    const mats=dict(r.materials), short=dict(r.shortfall).filter(([k,n])=>n>0);
    const held=/Experiment|Held/.test(r.grade||'');
    const stop=r.grade==='Stop'||!mats.length;
    const body=h('div',{class:'road'});
    function stage(label,items,type=''){
      body.append(h('div',{class:'stage '+type},
        h('div',{class:'bullet'},type==='random'?icon('dice'):String(body.children.length+1)),
        h('div',null,h('h3',null,label),items.map(s=>h('p',null,s)))));
    }
    if(o){
      stage(o.owned?'Keep your existing modifiers':'Find a '+o.rarity+' '+o.base,o.start.length?o.start:[r.start]);
      if(!o.owned)body.lastElementChild.lastElementChild.append(h('small',{class:'start-cost'},'You need '+(o.start.length>1?'these stats together':'this stat')+' before starting. Finding the base is extra.'));
      if(o.via)stage('Use '+o.via,[o.added]);
      if(o.random.length){
        stage('Roll for '+plural(o.random.length,'remaining modifier'),o.random,'random');
        if(o.order?.length)body.lastElementChild.lastElementChild.append(h('small',{class:'start-cost'},o.order.join(' → ')+'. Stop on a miss.'));
      }
      if(!o.random.length&&!o.via)stage('Target reached',['No further additions needed.']);
    }else if(r.preview){
      const a=r.preview;
      const word=a.total_only?'Cold damage unknown':({UPGRADE:'Higher Ice Shot damage from the bow',WORSE:'Lower Ice Shot damage from the bow',DEPENDS:'Depends on the rolls'})[a.verdict];
      body.append(h('div',{class:'brief flow'},h('h3',null,word),h('p',null,'Start with '+a.start+'.'),
        h('p',{class:'fine'},'Item level '+a.ilvl+' or higher · '+a.tiers.join(' + ')),
        h('p',null,'Finish with '+a.finisher+'. Comparison assumes '+a.quality+'% quality.'),
        a.lost?.length?notice('Not valued in this comparison. You may lose '+a.lost.join(' · '),'warn'):null,
        h('div',{class:'scroll'},h('table',{class:'grid metrics'},h('thead',null,h('tr',null,['Per second','Current','Candidate'].map(x=>h('th',null,x)))),
          h('tbody',null,a.rows.map(([name,cur,next])=>h('tr',null,h('td',null,name.replace('Ice Shot arrow cold input/s','Arrow cold').replace('Ice Shot one-shard cold input/s','One shard cold').replace('weapon pDPS','Physical DPS').replace('weapon total DPS','Total DPS')),h('td',null,cur),h('td',null,next)))))),
        h('p',{class:'fine'},'Weapon contribution only. Your character and other gear can change the result.')));
    }else{
      const rebuilt=r.result?.match(/Rebuilds [^.]+\./)?.[0];
      body.append(h('div',{class:'brief'},h('h3',null,stop?(/^Stop/.test(r.title)?'Stop this route':'Keep your item'):heading(r)),h('p',null,r.start),
        h('p',null,stop?r.steps[0]:/^Partial/.test(r.title)?r.result:rebuilt||r.result)));
      if(held)body.append(notice(r.risk,'warn'));
    }
    const full=()=>{
      const details=h('div',{class:'planner flow'},
        routeCard(r,i+1,false),h('details',{class:'more'},h('summary',null,'Assumptions and limits'),notes.cloneNode(true)));
      const d=popup(held?'Experiment details':stop?'Decision details':'Full recipe',details,'wide');
      if(mats.length&&title!=='Reverse'&&!held)details.append(action('Check my materials','box',()=>{
        d.close();addMaterials(mats.map(([k])=>k),true);
      }));
      if(title==='Plan'&&!held)details.append(action('Continue from my result','rotate',()=>{d.close();ctx.go('replan');}));
    };
    const nav=(dir,sym,label)=>h('button',{type:'button',class:'bare','aria-label':label,onclick:()=>{show((i+dir+count)%count);panel.querySelector('[aria-label="'+label+'"]')?.focus({preventScroll:true});}},icon(sym));
    const requiredOnly=routes.findIndex(x=>x.title?.startsWith('Mandatory targets only'));
    const rollCount=o?.random.length;
    const caption=held?'Held experiment. Do not spend on a keeper.':stop?'No material spend suggested.':
      rollCount>1?'Unverified. You need '+rollCount+' hits in a row. Stop on the first miss and replan.':rollCount>0?'Unverified plan. A miss can cost extra materials or force a restart.':
      o?'Unverified plan. The model fixes the tier, but exact values can vary.':'Research only. Check the full details before spending.';
    clear(panel).append(...[
      h('div',{class:'row plan-cap'},h('h2',null,title==='Upgrade'?'Bow upgrade':title==='Reverse'?'Ways to match it':'Crafting plan'),
        count>1?h('div',{class:'pager'},nav(-1,'next','Previous route'),h('button',{type:'button',class:'bare',onclick:compare},(i+1)+' of '+count),nav(1,'next','Next route')):null),
      title==='Upgrade'?h('details',{class:'more'},h('summary',null,'Your bow and the comparison'),h('p',null,data.summary),warnings.map(x=>h('p',null,x))):null,
      /^Restart on a spare|^Mandatory targets only|^Tier-equivalent target/.test(r.title||'') ?
        notice(r.title.startsWith('Restart')?'Start again on a spare. Keep your current item.':r.title.startsWith('Mandatory')?'This plan skips your optional modifiers.':'Alternative source. Tiers can match with different rolls.', 'warn') : null,
      body,
      mats.length?h('section',{class:'supplies'},h('h3',null,'Materials for one attempt'),mats.map(([name,n])=>
        h('div',{class:'cost'},icon('gem'),h('span',null,name),h('b',null,'× '+n))),
        short.length?h('p',{class:'roll-text'},'Missing '+short.map(([k,n])=>n+' × '+k).join(', ')):null):null,
      h('div',{class:'advice'},icon('info'),h('span',null,caption)),
      h('button',{type:'button',class:'primary full',onclick:full},held?'Inspect experiment':stop?'See why':'View full recipe',icon('arrow')),
      requiredOnly>=0 && count>1?action(i===requiredOnly?'Show all targets':'Skip optional modifiers','layers',()=>{
        show(i===requiredOnly?0:requiredOnly);panel.querySelector('.optional-plan')?.focus({preventScroll:true});
      },'subtle optional-plan'):null,
      count>1?action('Compare all '+count+' routes','layers',compare,'subtle compare-all'):null].filter(Boolean));
  }
  show(0);wrap.append(panel,other,check);return wrap;
}

export function mountPlanner(root, ctx) {
  const uid = 'pl' + (++mounts);
  const state = { mode: 'design', catalog: null, slot: '', base: '', ilvl: 77, goals: [], stock: [], seen: new Set() };

  // ----- outputs, one per workflow so results survive switching -----
  const outs = {};
  for (const m of MODES) {
    const stale = h('p', { class: 'notice pl-stale', hidden: true }, 'Inputs changed. Submit the form to get an updated plan.');
    const body = h('div', { class: 'pl-out-body' }, h('div',{class:'empty'},icon('layers'),h('p',null,IDLE[m.id])));
    outs[m.id] = { stale, body, has: false, seq: 0, box: h('div', { class: 'output pl-out', hidden: true }, stale, body) };
  }
  const touch = (...modes) => { for (const m of modes) { const o=outs[m];o.seq++;o.stale.hidden=!o.has;if(!o.has)clear(o.body).append(h('p',{class:'empty'},IDLE[m])); } if(state.mode!=='design')root.querySelectorAll('button[type=submit]').forEach(b=>b.disabled=false); };

  async function run(mode, btn, busy, title, call) {
    const out = outs[mode];
    const seq = ++out.seq;
    const note={reverse:revNote,replan:planNote,upgrade:upNote}[mode];
    btn.disabled = true;
    out.stale.hidden = true;
    clear(out.body).append(h('p', { class: 'empty' }, busy));
    try {
      const data = await call();
      if (seq !== out.seq) return;
      out.has = true;
      clear(out.body).append(renderResult(data, title, addMaterials, ctx, reading=>runPlan('replan',reading)));
      const names = arr(data && data.routes).flatMap((r) => [...dict(r && r.materials), ...dict(r && r.shortfall)].map(([k]) => k));
      addMaterials(names, false);
    } catch (err) {
      if (seq !== out.seq) return;
      out.has = false;
      const message=notice(err?.message || 'The request failed.', 'block');
      if(note && window.innerWidth<=820 && mode===state.mode){
        clear(note).append(message);
        clear(out.body).append(h('p',{class:'empty'},IDLE[mode]));
        note.scrollIntoView({block:'nearest'});
      }else clear(out.body).append(message);
    } finally {
      if (seq === out.seq) {
        btn.disabled=false;
        if(out.has && mode!=='design' && mode===state.mode && window.innerWidth<=820 && !stockBox.contains(document.activeElement))
          out.box.scrollIntoView({block:'start'});
      }
    }
  }

  // ----- material stock, shared by design, replan and upgrade -----
  const matList = h('datalist', { id: uid + '-mats' });
  const stockRows = h('div', { class: 'pl-stock-rows' });
  const stockCount = h('span', { class: 'muted' });
  const stockBox = h('details', { class: 'pl-stock' },
    h('summary', null, 'My materials ', h('span', { class: 'muted' }, '(optional) '), stockCount),
    h('p', { class: 'fine' }, 'Leave blank to skip the stock check. Once you enter a count, materials you leave out count as zero.'),
    stockRows,
    h('div', { class: 'actions' },
      h('button', { type: 'button', onclick: () => { state.stock.push({ name: '', count: '' }); renderStock(state.stock.length - 1); } }, 'Add material'),
      h('button', { type: 'button', class: 'ghost', onclick: () => { state.stock = []; renderStock(); stockChanged(); } }, 'Clear stock')),
    matList);

  function stockObject() {
    const o = Object.create(null);
    for (const row of state.stock) {
      const name = row.name.trim();
      const n = Number(row.count);
      if (name && row.count !== '' && Number.isInteger(n) && n >= 0) o[name] = (o[name] || 0) + n;
    }
    return o;
  }

  function renderStock(focusIndex) {
    const n = Object.keys(stockObject()).length;
    stockCount.textContent = n ? `· ${n} counted` : '';
    clear(stockRows).append(...state.stock.map((row, i) => h('div', { class: 'pl-stock-row' },
      h('input', { type: 'text', list: uid + '-mats', value: row.name, maxlength: 80, placeholder: 'Material name',
        'aria-label': `Material ${i + 1} name`, autocomplete: 'off', spellcheck: 'false',
        oninput: (e) => { row.name = e.target.value; stockChanged(); } }),
      h('input', { type: 'number', min: 0, max: 99999, step: 1, value: row.count, placeholder: 'Have',
        'aria-label': `Material ${i + 1} count owned`,
        oninput: (e) => { row.count = e.target.value; stockChanged(); } }),
      h('button', { type: 'button', class: 'ghost pl-x', 'aria-label': `Remove material ${i + 1}`, title: 'Remove',
        onclick: () => { state.stock.splice(i, 1); renderStock(); stockChanged(); } }, '×'))));
    if (focusIndex !== undefined && stockRows.children[focusIndex]) stockRows.children[focusIndex].querySelector('input').focus();
  }
  let stockTimer,lastStockSeq,lastStockMode;
  function stockChanged() {
    const n = Object.keys(stockObject()).length;
    stockCount.textContent = n ? `· ${n} counted` : '· none listed';
    const mode=state.mode;
    const canRefresh=outs[mode].has && (outs[mode].stale.hidden || (stockTimer && lastStockSeq===outs[mode].seq && lastStockMode===mode));
    clearTimeout(stockTimer);
    touch('design', 'replan', 'upgrade');
    if(mode==='design')updateDesign();
    else if(canRefresh && ['replan','upgrade'].includes(mode)){
      const seq=outs[mode].seq;
      lastStockSeq=seq;lastStockMode=mode;
      stockTimer=setTimeout(()=>{
        stockTimer=null;
        if(mode===state.mode && seq===outs[mode].seq)
          (mode==='replan'?planForm:upForm).requestSubmit();
      },400);
    }
  }
  // Names seen in results feed the suggestions. With list=true they also become empty stock rows.
  function addMaterials(names, list) {
    for (const name of names) state.seen.add(String(name));
    clear(matList).append(...[...state.seen].sort().map((name) => h('option', { value: name })));
    if (!list) return;
    const have = new Set(state.stock.map((r) => r.name.trim()));
    const first = state.stock.length;
    for (const name of names) if (!have.has(name)) state.stock.push({ name, count: '' });
    stockBox.open = true;
    renderStock(first < state.stock.length ? first : undefined);
    const row = stockRows.children[first] || stockRows.children[state.stock.findIndex(r=>names.includes(r.name.trim()))];
    if (row) { row.scrollIntoView({ block: 'center' }); row.querySelectorAll('input')[1].focus({ preventScroll: true }); }
  }

  // ----- objective editor (design and replan) -----
  const slotData = () => (state.catalog ? state.catalog.slots.find((s) => s.slot === state.slot) : null);
  const families = () => arr(slotData() && slotData().families);
  const tiersOf = (fam) => [...arr(fam && fam.tiers)].sort((a, b) => b.level - a.level);
  function defaultLevel(fam) {
    const tiers = tiersOf(fam);
    if (!tiers.length) return 1;
    const ok = tiers.find((t) => t.level <= state.ilvl);
    return (ok || tiers[tiers.length - 1]).level;
  }

  const baseHero=h('div',{class:'base-hero'});
  const goalList=h('div',{class:'goals'});
  const typeName=s=>s.replace('Body_Armours','Body armour').replaceAll('_',' ').replace(/\b(dex|int|str)\b/g,m=>m[0].toUpperCase()+m.slice(1)).replace(' Dex Int',' · Dex / Int').replace(/ (Dex|Int)$/,' · $1');
  const preset=action('Load example','grid',()=>{
    if(!state.catalog)return;
    const list=h('div',{class:'choices'},h('p',{class:'fine'},'Loading an example replaces the shared target and clears the current item in Continue a craft.'));
    const d=popup('Example items',list);
    state.catalog.presets.forEach(p=>list.append(h('button',{type:'button',class:'choice',onclick:()=>{applyPreset(p);d.close();changed();}},
      h('span',null,h('strong',null,p.label),h('small',null,typeName(p.slot)+' · Item level '+p.ilvl)),icon('next'))));
  },'plain');
  const loadBox = h('div',{class:'empty'},'Loading available items…');
  const editor = h('div',{class:'pl-editor',hidden:true},baseHero,goalList);
  const currentBase=()=>slotData()?.bases.find(b=>b.id===state.base);
  const baseStats=b=>dict(b.defences).filter(([,v])=>v).map(([k,v])=>v+' '+human(k).toLowerCase()).join(' · ');
  function variant(b,options){
    if(!b||!options.some(x=>x.name===b.name&&x.id!==b.id))return '';
    return baseStats(b)||b.implicit||b.id.split('/').pop();
  }
  function changeBase(){
    const slot=h('select',{id:uid+'-slot'},state.catalog.slots.map(s=>h('option',{value:s.slot},typeName(s.slot))));
    const base=h('select',{id:uid+'-base'});
    const level=h('input',{type:'number',min:1,max:100,id:uid+'-ilvl',required:true,value:state.ilvl});
    const note=h('div',{class:'base-facts'});
    const reason=h('div');
    const selected=()=>state.catalog.slots.find(s=>s.slot===slot.value);
    slot.value=state.slot;
    const info=()=>{
      const b=selected().bases.find(b=>b.id===base.value);
      clear(note);
      if(b){
        const requirements=[b.base_level?'Level '+b.base_level:'',...dict(b.attributes).map(([key,val])=>val+' '+key.toUpperCase())].filter(Boolean);
        const fact=(label,value)=>note.append(h('div',null,h('span',null,label),h('strong',null,value)));
        if(b.drop)fact('Drop level',b.drop);
        if(requirements.length)fact('Base requirements',requirements.join(' · '));
        if(baseStats(b))fact('Base defences',baseStats(b));
        if(b.implicit)fact('Built-in modifier',b.implicit.split('\n')[0]);
        if(!b.verified)note.append(notice('Unverified base. Comparison only.','warn'));
      }
      clear(reason);
      if(slot.value!==state.slot)reason.append(notice('Changing item type clears your current modifiers. You can pick new ones after saving.','warn'));
      if(b?.drop>Number(level.value))reason.append(notice('Choose item level '+b.drop+' or higher for this base.','block'));
    };
    function populate(){
      const options=selected().bases;
      clear(base).append(...options.map(b=>h('option',{value:b.id},[b.name,variant(b,options),b.drop?'Drop '+b.drop:'',b.verified?'':'Comparison only'].filter(Boolean).join(' · '))));
      base.value=slot.value===state.slot?state.base:(options.find(b=>b.verified&&b.drop<=Number(level.value))||options[0])?.id||'';
      info();
    }
    slot.onchange=populate;base.onchange=info;level.oninput=info;populate();
    const field=(label,node)=>h('div',null,h('label',{for:node.id},label),node);
    const form=h('form',{class:'flow',onsubmit:e=>{
      e.preventDefault();
      if(!base.value||selected().bases.find(b=>b.id===base.value)?.drop>Number(level.value)){level.focus();return;}
      if(slot.value!==state.slot)state.goals=[];
      state.example=false;state.slot=slot.value;state.base=base.value;state.ilvl=Number(level.value);
      renderHead();renderGoals();d.close();changed();baseHero.querySelector('button')?.focus({preventScroll:true});
    }},field('Item type',slot),field('Base',base),field('Item level',level),
       h('p',{class:'fine'},'Enter the item level on your gear. Modifiers may raise the character level required to equip it.'),note,reason,
       h('button',{class:'primary full',type:'submit'},'Use this base',icon('check')));
    const d=popup('Choose your base',form);
  }
  function renderHead(){
    const b=currentBase();
    clear(baseHero).append(illustration(state.slot),
      h('div',{class:'hero-copy'},h('div',{class:'eyebrow'},state.example?'Example item':'Base item'),
        h('h2',null,b?.name||'Choose a base'),
        h('p',null,typeName(state.slot),h('span',{class:'dot'},'·'),'Item level '+state.ilvl),
        variant(b,slotData().bases)?h('p',{class:'variant'},variant(b,slotData().bases)):null,
        action('Change base','swap',changeBase,'glass')));
  }

  function modifier(side,index){
    const old=state.goals[index];
    const taken=new Set(state.goals.filter((g,i)=>i!==index).map(g=>g.family));
    const fams=families().filter(f=>f.side===side&&!taken.has(f.family));
    const content=h('div',{class:'flow'});
    const d=popup((old?'Edit ':'Add ')+sideName(side).toLowerCase(),content);
    const available=f=>tiersOf(f).find(t=>t.level<=state.ilvl);
    function choose(){
      const list=h('div',{class:'choices'});
      const search=h('input',{type:'search',placeholder:'Search damage, speed, life…','aria-label':'Find a modifier',oninput:draw});
      function draw(){
        const q=search.value.trim().toLowerCase();
        const opts=fams.filter(f=>[human(f.family),...f.tiers.map(t=>t.effect+' '+t.name)].join(' ').toLowerCase().includes(q));
        clear(list).append(...opts.map(f=>{
          const t=available(f)||f.tiers[0];
          return h('button',{type:'button',class:'choice',disabled:!available(f),onclick:()=>edit(f)},
            h('span',null,h('strong',null,t.effect),h('small',null,available(f)?'Choose minimum tier':'Needs item level '+t.level)),icon('next'));
        }));
        if(!opts.length)list.append(h('p',{class:'fine'},'No matching '+sideName(side).toLowerCase()+' found. Try a different search.'));
      }
      clear(content).append(search,list);draw();search.focus();
    }
    function edit(f){
      const selected=old?.family===f.family?old.level:defaultLevel(f);
      const optional=h('input',{type:'checkbox',checked:old?.optional});
      const choices=h('div',{class:'tiers'});
      let pick=selected;
      for(const t of tiersOf(f)){
        const input=h('input',{type:'radio',name:'tier',checked:pick===t.level,disabled:t.level>state.ilvl,onchange:()=>{pick=t.level;save.disabled=false;}});
        choices.append(h('label',{class:'choice tier'},input,h('span',null,h('strong',null,t.effect),h('small',null,t.name+' · Item level '+t.level+(t.level>state.ilvl?' required':' and above')))));
      }
      const save=action(old?'Save modifier':'Add modifier','check',()=>{
        const g={family:f.family,level:pick,optional:optional.checked};
        if(old)state.goals[index]=g;else state.goals.push(g);
        state.example=false;renderHead();d.close();renderGoals();changed();
        goalList.querySelectorAll('.group-'+side+' .mod-edit')[state.goals.filter(x=>families().find(y=>y.family===x.family)?.side===side).indexOf(g)]?.focus({preventScroll:true});
      },'primary full');
      save.disabled=pick>state.ilvl;
      clear(content).append(action('Choose a different modifier','swap',choose,'subtle'),
        h('h3',null,'Minimum acceptable tier'),choices,
        h('label',{class:'optional'},optional,'Optional · also show a plan without it'),save);
      choices.querySelector('input:checked')?.scrollIntoView({block:'nearest'});
    }
    if(old)edit(fams.find(f=>f.family===old.family));else choose();
  }
  function renderGoals(){
    const fams=families();
    const groups=['P','S'].map(side=>{
      const name=sideName(side).toLowerCase();
      const rows=[];
      state.goals.forEach((g,i)=>{
        const f=fams.find(x=>x.family===g.family);if(f?.side!==side)return;
        const t=f.tiers.find(x=>x.level===g.level);
        const bad=!t||t.level>state.ilvl;
        const label=t?.effect||human(g.family);
        const remove=h('button',{type:'button',class:'bare remove','aria-label':'Remove '+label,title:'Remove modifier',onclick:()=>{
          state.example=false;renderHead();state.goals.splice(i,1);renderGoals();changed();
        }},icon('close'));
        rows.push(h('div',{class:'mod-row'+(bad?' invalid':'')},
          h('button',{type:'button',class:'mod-edit',onclick:()=>modifier(side,i),'aria-label':'Edit '+label},
            h('span',{class:'mod-label'},label,bad?h('small',null,'Choose a valid tier for this level'):g.optional?h('small',null,'Optional'):null),
            h('span',{class:'tiername'},t?.name||'Edit',icon('down'))),remove));
      });
      return h('section',{class:'group-'+side},
        h('div',{class:'row group-head'},h('h3',null,icon('gem'),sideName(side)+'es'),
          h('span',{class:'count'},rows.length+' / 3')),
        rows,rows.length<3?action('Add '+name,'plus',()=>modifier(side,-1),'add-mod'):null);
    });
    clear(goalList).append(h('div',{class:'row'},h('h2',null,'Target modifiers'),h('span',{class:'fine'},state.goals.length+' of 6 selected')),
      ...groups);
  }
  function applyPreset(p,initial=false){
    clearTimeout(refresh);
    if(!initial)currentText.value='';
    clear(planNote);
    touch('design','replan');
    state.example=true;state.slot=p.slot;state.base=p.base;state.ilvl=p.ilvl;state.goals=p.goals.map(g=>({...g}));
    renderHead();renderGoals();
  }
  function checkObjective(){
    if(!state.catalog)return 'Loading available items…';
    if(state.goals.length && state.goals.every(g=>g.optional))return 'Keep at least one modifier required.';
    if(state.goals.length<3)return 'Choose at least three modifiers to see a plan.';
    if(state.goals.some(g=>g.level>state.ilvl))return 'Change the highlighted tiers or increase the item level.';
    return '';
  }
  let refresh;
  function changed(){
    touch('design','replan');
    if(state.mode==='design')updateDesign();
  }
  function updateDesign(){
    clearTimeout(refresh);
    const out=outs.design;
    ++out.seq;out.has=false;out.stale.hidden=true;
    const message=checkObjective();
    clear(out.body).append(h('p',{class:'empty'},message||'Updating your plan…'));
    if(!message)refresh=setTimeout(()=>runPlan('design'),100);
  }

  const planNote = h('div', { class: 'pl-note' });
  const planGo = h('button', { type: 'submit', class: 'primary', disabled: true }, 'Plan item');
  const currentText = h('textarea', { id: uid + '-current', rows: 8, spellcheck: 'false', maxlength: MAX_TEXT,
    placeholder: 'Paste the full English Ctrl+C text or Path of Building item, including all modifiers.',
    oninput: () => touch('replan') });
  function loadQuiver(lines) {
    if (!state.catalog) return;
    const i = state.catalog.presets.findIndex(p => p.slot === 'Quivers' && p.ilvl === 65);
    if (i < 0) return;

    applyPreset(state.catalog.presets[i]);
    currentText.value = [
      ...(lines.length ? ['Rarity: Rare', 'Practice quiver'] : ['Rarity: Magic']),
      'Primed Quiver', 'Item Level: 65', 'Implicits: 1', '7% increased Attack Speed',
      'Adds 1 to 3 Physical Damage to Attacks', '+1 to Level of all Projectile Skills', ...lines,
    ].join('\n');
    touch('replan');
    runPlan('replan');
  }
  const currentBlock = h('div', { class: 'pl-current', hidden: true },
    h('label', { for: uid + '-current' }, 'Current item'),
    currentText,planNote,
    h('div', { class: 'actions' },planGo,
      h('button', { type: 'button', onclick: () => { if (!state.catalog) return; applyPreset(state.catalog.presets[0]); currentText.value = SAMPLE_CURRENT; runPlan('replan'); } }, 'Load four-affix bow scenario'),
      h('button', { type: 'button', class: 'ghost', onclick: () => { currentText.value = ''; touch('replan'); currentText.focus(); } }, 'Clear')),
    h('details', {class:'pl-analysis'},
      h('summary', null, 'Try a quiver before and after a Regal'),
      h('p', {class:'fine'}, 'Synthetic examples. Each loads the same four targets and replans. Compare the two Regal outcomes before spending anything.'),
      h('div', {class:'actions'}, [
        ['Magic start', []],
        ['Regal hit · attack speed', ['12% increased Attack Speed']],
        ['Regal miss · accuracy', ['+200 to Accuracy Rating']],
        ['Three target suffixes', ['12% increased Attack Speed','27% increased Critical Hit Chance for Attacks']],
      ].map(([label, lines]) => h('button', {type:'button', onclick:() => loadQuiver(lines)}, label)))),
    h('p', { class: 'fine' }, 'This uses the same target as Design an item. Check that the base and item level match. Loading a scenario replaces both the target and pasted item.'));
  const planStock = h('div', { class: 'pl-stock-slot' });

  function runPlan(mode,reading) {
    const problem = mode === 'replan' && !currentText.value.trim() ? 'Paste the current item or load the example before replanning.' : checkObjective();
    clear(planNote);
    if (problem) { planNote.append(notice(problem, 'block')); return; }
    const payload = {
      slot: state.slot, base: state.base, ilvl: state.ilvl, reading,
      goals: state.goals.map((g) => ({ family: g.family, level: g.level, optional: !!g.optional })),
      current: mode === 'replan' ? currentText.value.trim() : '',
      stock: stockObject(),
    };
    run(mode, planGo, mode === 'replan' ? 'Replanning…' : 'Planning…', mode === 'replan' ? 'Replan' : 'Plan', () => ctx.api.plan(payload));
  }

  const planForm = h('form', { class: 'pl-form editor-form', novalidate: true, onsubmit: (e) => { e.preventDefault(); runPlan(state.mode === 'replan' ? 'replan' : 'design'); } },
    currentBlock,
    loadBox,
    editor,
    planStock);

  async function loadCatalog() {
    clear(loadBox).append(h('p', { class: 'empty' }, 'Loading the catalogue…'));
    loadBox.hidden = false;
    try {
      const cat = await ctx.api.catalog();
      if (!cat || !Array.isArray(cat.slots) || !cat.slots.length) throw new Error('The catalogue came back empty.');
      cat.presets = arr(cat.presets);
      state.catalog = cat;
    } catch (err) {
      clear(loadBox).append(notice(err && err.message ? err.message : 'The catalogue did not load.', 'block'),
        h('div', { class: 'actions' }, h('button', { type: 'button', onclick: loadCatalog }, 'Try again')));
      return;
    }
    const cat = state.catalog;
    const isBow = (p) => /bow/i.test(p.slot) && !/cross/i.test(p.slot);
    const pick = cat.presets.find((p) => isBow(p) && arr(p.goals).length === 4) || cat.presets.find(isBow) || cat.presets[0];
    if (pick) {

      applyPreset(pick,true);
    } else {
      state.slot = cat.slots[0].slot;
      state.base = (arr(cat.slots[0].bases)[0] || { id: '' }).id;
      renderHead(); renderGoals();
    }
    loadBox.hidden = true;
    editor.hidden = false;
    planGo.disabled = false;
    if (pick && state.mode==='design') updateDesign();
  }

  // ----- reverse -----
  const revText = h('textarea', { id: uid + '-rev', rows: 12, spellcheck: 'false', maxlength: MAX_TEXT,
    placeholder: 'Paste the full English Ctrl+C text for a bow or quiver, or a Path of Building item. Keep the source tags.',
    oninput: () => touch('reverse') });
  const revNote = h('div', { class: 'pl-note' });
  const revGo = h('button', { type: 'submit', class: 'primary' }, 'Find recipes');
  const revForm = h('form', { class: 'card pl-form', hidden: true, novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    clear(revNote);
    const text = revText.value.trim();
    if (!text) { revNote.append(notice('Paste one finished item first, or load the sample.', 'block')); return; }
    run('reverse', revGo, 'Reversing…', 'Reverse', () => ctx.api.reverse({ text }));
  } },

  h('label', { for: uid + '-rev' }, 'Finished item'),
  revText,
  revNote,
  h('div', { class: 'actions' },
    revGo,
    h('button', { type: 'button', onclick: () => { revText.value = SAMPLE_REVERSE; touch('reverse'); } }, 'Load sample bow'),
    h('button', { type: 'button', class: 'ghost', onclick: () => { revText.value = ''; touch('reverse'); revText.focus(); } }, 'Clear')),
  h('p', { class: 'fine' }, 'One item at a time. Tags such as {crafted} are kept as pasted. The routes are ways the item could be made, not a record of how it was made.'));

  // ----- SSF upgrade -----
  const upText = h('textarea', { id: uid + '-up', rows: 10, spellcheck: 'false', maxlength: MAX_TEXT,
    placeholder: 'Paste the in-game bow text with damage, attacks per second and item level.',
    oninput: () => touch('upgrade') });
  const numField = (key, label, value, min, max) => {
    const input = h('input', { id: `${uid}-${key}`, type: 'number', min, max, step: 1, value, oninput: () => touch('upgrade') });
    return { input, label, min, max, field: h('div', null, h('label', { for: `${uid}-${key}` }, label), input) };
  };
  const upMap = numField('map', 'Map tier', 10, 1, 16);
  const upIlvl = numField('max', 'Available item level', '', 1, 100);
  upIlvl.input.placeholder='Required';
  const upQual = numField('qual', 'Quality %', 0, 0, 20);
  const upNote = h('div', { class: 'pl-note' });
  const upGo = h('button', { type: 'submit', class: 'primary' }, 'Plan upgrade');
  const upStock = h('div', { class: 'pl-stock-slot' });
  const upForm = h('form', { class: 'card pl-form', hidden: true, novalidate: true, onsubmit: (e) => {
    e.preventDefault();
    clear(upNote);
    const current = upText.value.trim();
    if (!current) { upNote.append(notice('Paste your current bow first, or load the example.', 'block')); return; }
    const values = {};
    for (const [key, f] of [['map_tier', upMap], ['max_ilvl', upIlvl], ['quality', upQual]]) {
      const n = Number(f.input.value);
      if (f.input.value === '' || !Number.isInteger(n) || n < f.min || n > f.max) {
        upNote.append(notice(`${f.label} must be a whole number from ${f.min} to ${f.max}.`, 'block'));
        f.input.focus();
        return;
      }
      values[key] = n;
    }
    run('upgrade', upGo, 'Planning the upgrade…', 'Upgrade', () => ctx.api.progression({ current, ...values, stock: stockObject() }));
  } },

  h('label', { for: uid + '-up' }, 'Current bow'),
  upText,
  h('div', { class: 'pl-fields pl-fields-3' }, upMap.field, upIlvl.field, upQual.field),
  upStock,
  upNote,
  h('div', { class: 'actions' },
    upGo,
    h('button', { type: 'button', onclick: () => { upText.value = SAMPLE_DISPLAY; upIlvl.input.value='70'; touch('upgrade'); } }, 'Load sample bow'),
    h('button', { type: 'button', class: 'ghost', onclick: () => { upText.value = ''; upIlvl.input.value=''; touch('upgrade'); upText.focus(); } }, 'Clear')),
  h('p', { class: 'fine' }, 'Map tier adds context only. Your available item level controls which bases and modifiers appear.'));

  // ----- workflow switcher -----
  function setMode(id) {
    if(id!=='design')clearTimeout(refresh);
    state.mode = id;

    const planning = id === 'design' || id === 'replan';
    planForm.hidden = !planning;
    revForm.hidden = id !== 'reverse';
    upForm.hidden = id !== 'upgrade';
    currentBlock.hidden = id !== 'replan';
    jump.hidden = !planning;
    if(planning)ctx.actions.replaceChildren(preset);
    planGo.disabled=false;planGo.textContent='Replan';
    if(id==='design' && state.catalog && (!outs.design.has||!outs.design.stale.hidden))updateDesign();
    clear(planNote);
    if (planning) planStock.append(stockBox);
    else if (id === 'upgrade') upStock.append(stockBox);
    for (const m of MODES) outs[m.id].box.hidden = m.id !== id;
  }

  const jump=action('Jump to plan','down',()=>outs[state.mode].box.scrollIntoView({block:'start',behavior:'smooth'}),'mobile-jump');
  root.append(h('div', { class: 'planner' },jump,
    h('div', { class: 'pl-split' },
      h('div', { class: 'pl-forms' }, planForm, revForm, upForm),
      h('div', { class: 'pl-outs', 'aria-live': 'polite' }, MODES.map((m) => outs[m.id].box)))));

  renderStock();
  ctx.changeMode=setMode;
  loadCatalog();
}
