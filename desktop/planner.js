import { affixGroup, matchedItem, designSteps, sourceSteps, recoverySteps, tierSuggestion, readingNotes, checkList } from './steps.js';
import { currencyLine, itemLine, rarityAfter, rarityNamed, statText, step } from './step-view.js';
import { pickBase } from './base-picker.js';
// Planner panel: design or replan an item, reverse a finished item, or plan an SSF upgrade.
// Everything shown comes from ctx.api. No odds are computed or estimated here.
import { h, clear, link, notice, rarityPill, sideName, icon, popup, action } from './dom.js';
import { chance, quantity, adaptivePanel, policyPanel, sideComparison, importedTarget, replaySteps, loopSummary, craftingLoop, magicPair } from './decisions.js';
import { retryPanel, utilitySteps } from './retry.js';
import { illustration, emblem } from './art.js';
import { craftGuide } from './guide.js';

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
  design: 'Choose one to six modifiers to see a plan.',
  replan: 'Paste the item as it is now, keep the objective, and press Replan.',
  reverse: 'Paste a finished item or load the example to see possible recipes.',
  upgrade: 'Paste your current bow and press Plan upgrade, or load the sample.',
};

let mounts = 0;
const arr = (x) => (Array.isArray(x) ? x : []);
const dict = (x) => (x && typeof x === 'object' && !Array.isArray(x) ? Object.entries(x) : []);
const human = (s) => String(s).replace(/_/g, ' ').replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/\s+/g, ' ').trim();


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

function adjusted(r){
  return r.flex?.rows.filter(row=>row.selected!=null)||[];
}

function routeText(r, n) {
  const mats = dict(r.materials).map(([k, v]) => `  ${v} x ${k}`);
  const short = dict(r.shortfall).map(([k, v]) => `  ${v} x ${k}`);
  return [
    `Route ${n}${r.title ? ': ' + r.title : ''}`,
    r.grade || 'Research candidate',
    ...arr(r.roll_notes),
    adjusted(r).length?'Pasted modifiers (original reading):':null,
    ...arr(r.source_mods).map(modText),
    adjusted(r).length?'Minimums for this route (other tiers remain exact):':null,
    ...adjusted(r).map(row=>{
      const opt=row.options.find(t=>t.tier===row.selected);
      return r.source_mods[row.index].name+' → T'+row.selected+(row.source==='essence'?' fixed · ':' or better · ')+opt.name+' · '+opt.effect;
    }),
    r.start ? `Start: ${r.start}` : null,
    ...arr(r.steps).map((s, i) => `${i + 1}. ${s}`),
    mats.length ? 'Materials:' : null, ...mats,
    short.length ? 'Short of stock:' : null, ...short,
    r.result ? `Result: ${r.result}` : null,
    r.risk ? `Risk: ${r.risk}` : null,
  ].filter((x) => x !== null).join('\n');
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

function modText(m){
  return [m.side==='P'?'Prefix':'Suffix',m.tier?'T'+m.tier:null,m.name,...m.tags,m.lines.join(' + ')].filter(Boolean).join(' · ');
}
function copyButton(r,n){
  const label=/Held|Experiment/.test(r.grade)?'Copy notes':'Copy recipe';
  const copy=action(label,'copy',async()=>{
    try{await navigator.clipboard.writeText(routeText(r,n));copy.replaceChildren(icon('check'),'Copied');}
    catch{copy.textContent='Copy unavailable';}
    setTimeout(()=>copy.replaceChildren(icon('copy'),label),1800);
  },'plain full');
  return copy;
}
function routeNotes(r){
  const clean=s=>String(s).replace(/(\d)P\s*\/?\s*(\d)S\b/g,(_,a,b)=>a+' prefix'+(+a===1?'':'es')+' and '+b+' suffix'+(+b===1?'':'es'));
  return h('details',{class:'pl-analysis instructions'},
    h('summary',null,'Route notes and sources'),
    h('h3',null,r.title||'Possible route'),
    h('p',null,r.start),
    h('ol',{class:'guide'},r.steps.map(step=>h('li',null,clean(step)))),
    notice(r.risk||'This route is still under review.','warn'),
    replaySteps(r.replay),h('p',null,r.result),
    h('div',{class:'links'},arr(r.links).map(u=>link(u,linkLabel(u)))));
}

function outlook(r,held,stop,change){
  const changed=adjusted(r).length;
  const loop=r.loop,ledger=r.ledger;
  const pair=r.magic_pair;
  const fixed=((r.outline?.via&&!r.outline.random.length&&!r.outline.augment_side&&!loop?.opening?.after_augment&&!(r.randoms>0))||ledger?.finish?.lo===1);
  const setupChance=!loop?.acquired&&loop?.setup?.chance?loop.setup.chance:null;
  const normalChance=!loop?.acquired&&loop?.from_normal?.chance?loop.from_normal.chance:null;
  const rate=pair?pair.chance:loop?.root!=null?loop.finish:ledger?.finish;
  const cost=ledger?.costs;
  const live=loop?.acquired?loop.nodes[loop.root]:null;
  // A pre-1.0 order is shown without odds: the 1.0.0b weights do not describe the old pools.
  const value=stop?'No spend':r.era?'Not rated':fixed?(loop?.acquired?'Guaranteed':'Guaranteed (if legal)'):chance(rate);
  const normalRate=stop||(!setupChance&&!normalChance)?null:fixed?setupChance:normalChance||setupChance;
  const normalLine=stop||(!setupChance&&!normalChance)?null:
    fixed&&setupChance?'From a normal base · '+chance(setupChance):
    normalChance?'From a normal base · '+chance(normalChance):
    loop?.setup?.single?'Start from normal (Transmute) · '+chance(setupChance):
    'Magic start from normal · '+chance(setupChance);
  const explanation=r.era&&!stop?'Pre-1.0 order. The 1.0.0b weights do not describe the pre-1.0 pools.':fixed?(loop?.acquired?
    'From your current item. The Essence adds the exact tier (numeric roll inside the tier still varies).':
    'Once you have the required starting item, the remaining step is guaranteed if legal (numeric roll still varies).'):
    stop?'Check the item state before continuing.':
    changed?(pair?'Both accepted magic tiers, in either order.':'Accepted tiers in this order, from the required start.'):
    pair?'Both named magic tiers, in either order.':
    ledger?'Exact named tiers in this order. Other orders or higher tiers may also work.':
    loop?'All required tiers from the stated start, with no misses.':'No finish rate is available for this route.';
  const poolEstimate=!stop&&((!fixed&&rate&&rate.lo>0)||(normalRate&&normalRate.lo>0));
  const upperBound=!stop&&((!fixed&&rate&&rate.lo===0&&rate.hi<1)||(normalRate&&normalRate.lo===0&&normalRate.hi<1));
  return h('section',{class:'shell outlook'},
    h('div',{class:'row'},h('h2',null,stop?'Decision':'Finish chance'),h('span',{class:'review'},icon('info'),held?'Experiment':'Unverified')),
    h('div',{class:'probability'+(value==='Odds unknown'||value==='Not rated'?' unknown':'')},value),
    normalLine?h('p',{class:'original-rate normal-base-rate'},normalLine):null,
    changed?h('p',{class:'original-rate'},'Exact route · '+(r.flex.original_finish?.lo===1?'Guaranteed (if legal)':chance(r.flex.original_finish))):null,
    h('p',null,explanation),
    poolEstimate?h('p',{class:'ceiling'},'Pool model estimate. Actual odds unverified.'):null,
    upperBound?h('p',{class:'ceiling'},'Upper bound only. Actual odds unknown.'):null,
    loop?.tier_only?h('p',{class:'ceiling'},'Exact roll odds are unknown.'):null,
    live?h('details',{class:'more'},h('summary',null,'Expected spend from this item'),
      h('p',{class:'fine'},'Until the first miss or completion. No past cost.'),
      loop.opening&&!loop.opening.after_augment?h('p',null,loop.opening.name+' · 1'):null,
      dict(live.spend).map(([name,v])=>h('p',null,name+' · '+quantity(v))),
      loop.opening?.after_augment?h('p',null,loop.opening.name+' · 1 (if Augmentation hits)'):null,
      live.restart&&!(rate?.lo===0&&rate?.hi===1)?h('div',null,
        h('h3',null,'Repeating on identical starts'),
        h('p',{class:'fine'},'Replacement items excluded. ≥ is a lower bound only.'),
        h('p',null,'Mean starts · '+quantity(live.restart.attempts)),
        loop.opening&&!loop.opening.after_augment?h('p',null,loop.opening.name+' · '+quantity(live.restart.attempts)):null,
        dict(live.restart.expected).map(([name,v])=>h('p',null,name+' · '+quantity(v))),
        loop.opening?.after_augment?h('p',null,loop.opening.name+' · only spent on Augmentation hits'):null):null):null,
    cost?h('details',{class:'more'},h('summary',null,'Mean cost until success'),
      dict(cost.expected).map(([name,v])=>h('p',null,name+' · '+quantity(v)))):null,
    ledger&&!cost?h('p',{class:'fine'},'Total cost across retries is unknown.'):null,
    tierSuggestion(r,change));
}

function checkpointSummary(point,r,reset){
  const summary=h('section',{class:'shell outlook from-here','aria-live':'polite'},
    h('div',{class:'row'},h('h2',null,icon('lock'),'From here'),reset));
  if(point.failedAt!=null){
    summary.append(notice('Stop at step '+(point.failedAt+1)+'. The recorded tier misses the target. Change the minimum or correct the roll before spending more.','block'));
    return summary;
  }
  const bill=dict(point.bill),done=!bill.length;
  const label=point.step===0&&!point.utility?'Starting item confirmed':'Locked through step '+(point.step+1);
  const finish=point.finish;
  const unknown=finish.lo===0&&finish.hi===1;
  const line=([name,n])=>h('div',{class:'cost'},emblem(name),h('span',null,name),h('b',null,typeof n==='number'?'× '+n:quantity(n)));
  summary.append(h('p',{class:'locked-label'},label),
    h('div',{class:'probability'+(unknown?' unknown':'')},done?'Targets reached':chance(finish)),
    h('p',null,done?'Check the actual rolls, sockets and implicits. No more affix currency needed.':
      'Chance of finishing from this point with no misses. Earlier hits and costs are excluded.'),
    h('p',{class:'fine'},'Model only. A lock records progress and gives no in-game protection.'));
  if(done)return summary;
  if(point.tierOnly)summary.append(notice('Tier odds only. Check the exact rolls separately.','warn'));
  if(!finish.lo)summary.append(notice(unknown?'A remaining step has unknown odds.':'Upper bound only. The true rate could be lower.','warn'));
  if(point.until){
    const reach=point.until;
    const next=({well:'the Well',corrupt:'corruption',fracture:'the fracture',bloodmark:'the Bloodmark'})[reach.kind]||'step '+(reach.step+1);
    summary.append(h('details',{class:'more',open:true},h('summary',null,'Reach '+next+' · '+chance(reach.chance)),
      h('p',{class:'fine'},'The last number before an unknown roll. These costs only get you to that step.'),
      reach.restart?h('div',null,h('p',null,'Mean spend to get there on identical starts'),
        dict(reach.restart.expected).map(line)):null));
  }
  summary.append(h('h3',null,'Still needed · clean path'),...bill.map(line));
  if(point.spend)summary.append(h('details',{class:'more'},h('summary',null,'Mean spend on this item'),
    h('p',{class:'fine'},'Stop at the first miss. Later currency is spent only if you reach that step.'),dict(point.spend).map(line)));
  if(point.restart&&!unknown&&!point.tierOnly&&!point.until){
    const repeat=point.restart;
    summary.append(h('details',{class:'more'},h('summary',null,'If you can replace this exact start'),
      h('p',null,'Mean matching starts per finish · '+quantity(repeat.attempts)),
      h('p',{class:'fine'},'Includes failed attempts. Excludes obtaining replacement items. A ≥ figure is a floor with no known upper cost.'),
      dict(repeat.expected).map(line)));
  }
  if(r.flex?.suggestion?.step>point.step)summary.append(h('p',{class:'fine'},'A lower tier on step '+(r.flex.suggestion.step+1)+' accepts more rolls. Adjust “Aim for” on that step.'));
  return summary;
}

function renderResult(data,title,addMaterials,ctx,chooseReading,reverse) {
  if(data.readings?.length){
    return h('section',{class:'card flow'},h('h2',null,data.summary),
      h('p',null,data.warnings[0]),
      data.readings.map(entry=>action(entry.label,'gem',()=>chooseReading(entry.value),'choice')));
  }
  // Retain one exact snapshot. Each adjustment returns all readings but only
  // replaces its own route. Never merge the other response entries into this view.
  const exact=arr(data.routes), routes=exact.slice(), warnings=arr(data.warnings);
  const rolls=routes.map(()=>new Map());
  const progress=routes.map(()=>({step:-1,path:[],opened:false}));
  let request=0,pending;
  const wrap=h('div',{class:'results'});
  const notes=h('details',{class:'pl-analysis'},h('summary',null,'Assumptions and limits'),
    h('p',null,data.summary),warnings.map(w=>h('p',null,w)),arr(data.notes).map(w=>h('p',null,w)));
  const other=h('div',{class:'support flow'},basePanel(data.bases),forgePanel(data.forge));
  if(!routes.length){
    wrap.append(h('div',{class:'card flow'},h('h2',null,data.target?.options?.length?'Choose an editable target':'No matching route'),
      h('p',null,data.summary),readingNotes(data),
      data.target?importedTarget(data.target,ctx.planCatalogue,ctx.importTarget):null),other);
    return wrap;
  }
  const center=h('div',{class:'center flow'});
  const panel=h('section',{class:'shell route-panel'});
  const side=h('aside',{class:'summary flow','aria-label':'Route summary'});
  const heading=r=>r.title?.split(' · roll ')[0]||'Possible craft';
  const replan=()=>{ctx.go('replan');ctx.focusCurrent();};
  function compare(){
    const contents=h('div',{class:'flow'},h('p',{class:'fine'},'Compare the starting item and the rolls still needed. Order does not indicate success rate.'));
    const d=popup('Choose a route',contents,'wide');
    routes.forEach((r,i)=>{
      const o=r.outline;
      const entry=h('button',{type:'button',class:'pick-route',onclick:()=>{show(i);d.close();panel.querySelector('.pager button')?.focus({preventScroll:true});panel.scrollIntoView({block:'nearest'});}},
        h('strong',null,(i+1)+'. '+heading(r)),
        o?h('span',null,(o.owned?'Already on your item':'Start with')+' · '+(o.start.join('  /  ')||o.base)):h('span',null,r.start),
        r.source_mods?h('span',null,r.source_mods.map((m,index)=>{
          const row=adjusted(r).find(x=>x.index===index);
          return row?'T'+row.selected+(row.source==='essence'?' fixed · ':' or better · ')+row.options.find(t=>t.tier===row.selected).name:(m.tier?'T'+m.tier+' ':'')+m.name;
        }).join(' / ')):null,
        loopSummary(r.loop),
        o?.random.length?h('span',{class:'roll-text'},'Roll for '+o.random.join('  / ')):null,
        h('small',null,[r.grade||'Research only',...dict(r.materials).map(([k,n])=>n+' × '+k)].join(' · ')));
      contents.append(entry);
    });
  }
  async function adjust(i,values,key,patch=false){
    if(!reverse?.current())return;
    const id=++request;
    const flex=routes[i].flex;
    const minimums=patch?{...(pending||flex.minimums),...values}:{...values};
    for(const k in minimums)if(minimums[k]==null)delete minimums[k];
    pending=minimums;
    const status=reverse.readout.querySelector('.tier-status');
    status.classList.remove('error');
    status.textContent='Updating this route…';
    const origin=document.activeElement;
    const previous=origin?.getBoundingClientRect().top;
    const restore=origin?.dataset.flexKey===key;
    wrap.setAttribute('aria-busy','true');
    wrap.inert=true;
    let error;
    try{
      let next=exact[i];
      if(dict(minimums).length){
        const response=await reverse.calculate({reading:flex.reading,minimums});
        if(!reverse.current()||request!==id)return;
        next=response.routes?.[i];
        if(next?.flex?.reading!==flex.reading)throw Error('Could not verify this reading. Try again.');
      }
      routes[i]=next;
      const point=progress[i];
      if(key==='reset'||flex.rows.some(row=>row.step<=point.step&&flex.minimums[row.index]!==minimums[row.index]))point.step=-1;
      if(key==='reset')rolls[i].clear();
    }catch(err){
      error=err.message||'Could not update this route.';
    }
    if(!reverse.current()||id!==request)return;
    pending=null;
    wrap.removeAttribute('aria-busy');
    wrap.inert=false;
    show(i);
    const message=reverse.readout.querySelector('.tier-status');
    if(error){
      message.classList.add('error');
      message.textContent=error+' Previous settings restored.';
    }
    if(restore&&(document.activeElement===document.body||document.activeElement===origin)&&wrap.closest('.pl-out:not([hidden])')){
      const selector='[data-flex-key="'+key+'"]';
      const target=reverse.readout.querySelector(selector)||wrap.querySelector(selector)||
        (key.startsWith('check-')?panel.querySelectorAll('.stage')[Number(key.split('-')[1])-1]?.querySelector('.check-roll select'):null);
      if(target){
        target.focus({preventScroll:true});
        if(window.innerWidth<=1150)window.scrollBy(0,target.getBoundingClientRect().top-previous);
      }
    }
  }

  function show(i){
    const change=(...args)=>adjust(i,...args);
    const r=routes[i], o=r.outline, count=routes.length;
    const mats=dict(r.materials), short=dict(r.shortfall).filter(([,n])=>n>0);
    const held=/Experiment|Held|Partial/.test(r.grade||'');
    const stop=r.grade==='Stop'||!mats.length;
    const body=h('div',{class:'route-body'});
    const nav=(dir,label)=>h('button',{type:'button',class:'bare','aria-label':label,onclick:()=>{
      show((i+dir+count)%count);panel.querySelector('[aria-label="'+label+'"]')?.focus({preventScroll:true});
    }},icon('next'));
    const requiredOnly=routes.findIndex(x=>x.title?.startsWith('Mandatory targets only'));
    const sub=r.title||'';
    const headingText=r.equivalent?'Same tiers, different sources':r.substitution?r.title:r.conditions?.length?'Conditional crafting order':r.anchor?'Finish an existing rare':r.corruption?'Corruption experiment':title==='Upgrade'?'Bow upgrade':title==='Reverse'?'Possible crafting order':'Crafting plan';
    const header=h('div',{class:'row plan-cap'},h('h2',null,icon('route'),headingText),
      count>1?h('div',{class:'pager'},nav(-1,'Previous route'),
        h('button',{class:'bare',type:'button',onclick:compare,'aria-label':'Choose route '+(i+1)+' of '+count},'Route '+(i+1)+' of '+count),
        nav(1,'Next route')):null);
    const alternative=r.anchor?r.parent_reading:routes.findIndex(v=>v.anchor&&v.parent_reading===i);
    const sibling=r.equivalent?r.parent_reading:routes.findIndex(v=>v.equivalent&&v.parent_reading===i);
    if(sibling>=0)body.append(action(r.equivalent?'Show original source requirements':'Match the stats without these source tags','swap',()=>show(sibling),'subtle full'));
    if(r.substitution)body.append(notice(r.substitution,'warn'));
    if(r.conditions?.length)body.append(checkList('This order holds only if you confirm '+r.conditions.length+' things',r.conditions));
    if(r.anchor)body.append(notice('Requires every tagged line below, including any crafted modifier. Only later additions are priced.','warn'));
    if(alternative>=0)body.append(action(r.anchor?'See how the special lines might be made':'Already have the special lines? Start with that rare','swap',()=>show(alternative),'subtle full'));
    if(title==='Reverse'){
      ctx.readout(data,r,change);
      if(!data.reconstruction)body.append(h('p',null,data.summary));
      body.append(...readingNotes(data,r));
    }
    if(title==='Upgrade')body.append(h('details',{class:'more'},h('summary',null,'Your bow and the comparison'),h('p',null,data.summary),warnings.map(x=>h('p',null,x))));
    if(/^Restart on a spare|^Mandatory targets only|^Tier-equivalent target/.test(sub))
      body.append(notice(sub.startsWith('Restart')?'Start again on a spare. Keep your current item.':sub.startsWith('Mandatory')?'This plan skips your optional modifiers.':'Alternative source. Tiers can match with different rolls.','warn'));
    for(const n of arr(r.roll_notes))body.append(notice(n,'warn'));
    const generalRisk=r.source_mods&&!r.gaps?.length&&(r.risk?.startsWith('This is a possible order.')||adjusted(r).length);
    if(r.replacement)body.append(notice('Experimental replacement. Use a spare. Save the Essence until all required lines are in place.','warn'));
    else if(r.removal)body.append(notice('Irreversible removal. Use a spare. The replacement may be worse.','warn'));
    // Recreate already lists a route's gaps once, with the reader's own blockers.
    else if(!r.substitution&&!r.conditions?.length&&(data.utility||held||r.gaps?.length||(!o&&!r.preview))&&!generalRisk
      &&!(title==='Reverse'&&r.gaps?.length&&r.risk===r.gaps.join(' ')))body.append(notice(r.risk||r.grade,'warn'));
    let ready=false,point=null;
    function update(value){
      point=value;
      if(ready)refreshSummary();
    }
    if(r.source_mods)body.append(sourceSteps(r,rolls[i],change,exact[i],progress[i],update));
    else if(data.utility&&r.ledger)body.append(utilitySteps(r,progress[i],update));
    else if(o)body.append(designSteps(r,replan,progress[i],update));
    else if(r.replacement||r.removal)body.append(recoverySteps(r,replan));
    else if(r.preview){
      const a=r.preview;
      const word=a.total_only?'Cold damage unknown':({UPGRADE:'Higher Ice Shot damage from the bow',WORSE:'Lower Ice Shot damage from the bow',DEPENDS:'Depends on the rolls'})[a.verdict];
      // Two clicks: the start to find, then the finisher. The start line names its rarity.
      const from=rarityNamed(a.start);
      const made=from&&rarityAfter(from,[a.finisher]);
      body.append(h('div',{class:'brief flow'},h('h3',{class:'verdict verdict-'+(a.total_only?'depends':a.verdict.toLowerCase())},word),
        h('div',{class:'road'},
          step(1,h('h3',null,'Start with this bow'),null,{state:[{rarity:from}],
            act:itemLine('Find',a.start[0].toUpperCase()+a.start.slice(1)),
            more:h('p',{class:'step-hint'},'Item level '+a.ilvl+' or higher · '+a.tiers.join(' + '))}),
          step(2,h('h3',null,'Finish with '+a.finisher),null,{state:[{rarity:from},{rarity:made}],
            act:currencyLine([a.finisher]),
            more:h('p',{class:'step-hint'},'Comparison assumes '+a.quality+'% quality.')})),
        a.lost?.length?notice('Not valued in this comparison. You may lose '+a.lost.join(' · '),'warn'):null,
        h('div',{class:'scroll'},h('table',{class:'grid metrics'},h('thead',null,h('tr',null,['Per second','Current','Candidate'].map(x=>h('th',null,x)))),
          h('tbody',null,a.rows.map(([name,cur,next])=>h('tr',null,h('td',null,name.replace('Ice Shot arrow cold input/s','Arrow cold').replace('Ice Shot one-shard cold input/s','One shard cold').replace('weapon pDPS','Physical DPS').replace('weapon total DPS','Total DPS')),h('td',null,cur),h('td',null,next)))))),
        h('p',{class:'fine'},'Weapon contribution only. Your character and other gear can change the result.')));
    }else{
      const from=rarityNamed(r.start);
      body.append(h('div',{class:'brief flow'},h('h3',null,heading(r)),h('p',{class:'start-line'},from?rarityPill(from):null,r.start),
        h('ol',{class:'guide'},r.steps.map(s=>h('li',null,s))),h('p',null,r.result),
        r.magic_pair?magicPair(r.magic_pair):null));
    }
    const footer=h('div',{class:'plan-actions'});
    if(count>1)footer.append(action('Compare all '+count+' routes','layers',compare,'subtle compare-all'));
    if(r.side_choices&&!held)footer.append(action('Can I save an Omen?','swap',()=>sideComparison(r.side_choices),'subtle'));
    if(requiredOnly>=0&&count>1)footer.append(action(i===requiredOnly?'Show all targets':'Skip optional modifiers','layers',()=>{
      show(i===requiredOnly?0:requiredOnly);panel.querySelector('.optional-plan')?.focus({preventScroll:true});
    },'subtle optional-plan'));
    panel.replaceChildren(header,body,footer);
    const recipe=routeNotes(r);
    const analysis=r.loop?h('details',{class:'pl-analysis analysis'},
      h('summary',null,'Crafting loop and odds'),craftingLoop(r.loop,o?.opening_target)):null;
    const policies=policyPanel(r.loop?.policies,r.loop?.nodes[0]?.remaining);
    const jumpTo=dest=>{
      dest.open=true;
      dest.firstChild.focus({preventScroll:true});
      dest.scrollIntoView({block:'start'});
    };
    center.replaceChildren(...[panel,analysis,recipe,other,notes].filter(Boolean));
    wrap.querySelector('.strategies')?.remove();
    wrap.querySelector('.discovery-panel')?.remove();
    if(policies)wrap.append(policies);
    let discovery=null;
    const disc=data.discoveries;
    if(disc){
      const cap=disc.capacity_manipulation;
      const showCap=!!(cap&&(cap.saves_target_omens??cap.dominates_total_omens));
      const items=[];
      for(const w of disc.ilvl_windows||[])items.push(h('p',null,h('strong',null,'Item-level window · '),w.summary));
      for(const g of (disc.grade_dominance||[]).slice(0,3))items.push(h('p',null,h('strong',null,'Lower-grade advantage · '),g.summary));
      if(showCap)items.push(h('p',null,h('strong',null,'Capacity manipulation (Omen trade-off) · '),cap.summary));
      for(const fb of disc.family_blocking||[]){
        const top=fb.top_blockers?.[0];
        if(top)items.push(h('p',null,h('strong',null,'Top '+fb.side+' blocker · '),top.family+(top.compound?' (compound)':'')+' removes '+(Math.round(top.weight_share_removed*1000)/10)+'% of pool weight ('+(Math.round(top.relative_gain*100)/100)+'× hit rate).'));
      }
      if(items.length){
        const usedBeta=!!(
          disc.used_beta_sensitivity||
          (disc.ilvl_windows||[]).some(w=>w?.used_beta_sensitivity)||
          (disc.grade_dominance||[]).some(g=>g?.used_beta_sensitivity)||
          (disc.family_blocking||[]).some(fb=>fb?.used_beta_sensitivity)||
          (showCap&&cap?.used_beta_sensitivity)
        );
        discovery=h('details',{class:'shell discovery-panel'},
          h('summary',null,icon('chart'),'Discovered strategies & levers ('+items.length+')'),
          h('div',{class:'flow'},
            usedBeta?notice('Includes Craft of Exile beta sensitivity weights for PoE2DB raw=1 tiers (unverified server odds).','warn'):null,
            ...items,
            h('p',{class:'fine'},'Rule- and pool-derived levers for patch '+disc.patch+'.'+(usedBeta?' Craft of Exile beta sensitivity weights are used where PoE2DB records raw=1.':' PoE2DB raw tier weights only (no beta sensitivity fallback used).'))));
        wrap.append(discovery);
      }
    }
    const supplies=h('section',{class:'shell supplies'},
      h('div',{class:'row'},h('h2',null,icon('box'),'Materials'),h('span',{class:'fine'},'One attempt')),
      mats.map(([name,n])=>h('div',{class:'cost'},emblem(name),h('span',null,name),h('b',null,'× '+n))),
      short.length?h('p',{class:'roll-text'},'Missing '+short.map(([k,n])=>n+' × '+k).join(', ')):null,
      title!=='Reverse'&&!held?action('Check my materials','list',()=>addMaterials(mats.map(([k])=>k),true),'subtle check-stock'):null);
    const caution=adjusted(r).length?'Exact values and starting odds are unknown. Materials exclude retries. Check the item after each step.':generalRisk?r.risk:held?'Experimental order. Use a spare and verify the steps before spending.':
      stop?'No material spend suggested.':(o?.random.length||o?.augment_side)?'Stop at the first miss. Retries and starting items cost extra.':
      'Check the starting conditions and exact rolls before spending.';
    const cta=action(policies?'Optimize & compare strategies':analysis?'View crafting loop & odds':held?'Review route notes':'View full recipe',
      policies?'chart':analysis?'dice':'book',()=>{
        const adaptive=policies?.querySelector('.adaptive-plan');
        if(adaptive)adaptive.open=true;
        jumpTo(policies||analysis||recipe);
      },'primary full');
    cta.append(icon('arrow'));
    function refreshSummary(){
      const locked=point!=null;
      const retry=reverse&&point?.failedAt==null?retryPanel(r,i,point?.step??-1,reverse.price,point?.first):null;
      if(analysis)analysis.hidden=locked;
      if(policies)policies.hidden=locked;
      if(discovery)discovery.hidden=locked;
      recipe.hidden=locked;
      footer.hidden=locked&&count===1;
      if(locked){
        const reset=action('Reset progress','rotate',()=>{
          progress[i]={step:-1,path:[],opened:false};rolls[i].clear();show(i);
          panel.querySelector('.stage button')?.focus({preventScroll:true});
        },'subtle');
        side.replaceChildren(checkpointSummary(point,r,reset));
        if(retry)side.append(retry);
        if(point.remaining?.length){
          const opt=adaptivePanel(r.loop?.policies||r.loop?.post_regal,point.remaining,progress[i].path.length>0);
          if(opt)side.append(h('div',{class:'shell'},opt));
        }
        return;
      }
      side.replaceChildren(...[outlook(r,held,stop,change),retry,mats.length?supplies:null,
      h('div',{class:'route-tools'},h('div',{class:'advice'},icon('caution'),h('span',null,caution)),cta,
        copyButton(r,i+1),o&&!held&&!stop&&!o.random.length&&!o.augment_side?action('Continue from my result','rotate',replan,'subtle'):null)].filter(Boolean));
    }
    ready=true;
    refreshSummary();
  }
  wrap.classList.add('with-plan');
  wrap.append(center,side);
  show(0);
  return wrap;
}

export function mountPlanner(root, ctx) {
  const uid = 'pl' + (++mounts);
  const state = { view: 'guide', mode: 'design', catalog: null, slot: '', base: '', ilvl: 77, goals: [], stock: [], seen: new Set() };

  // ----- outputs, one per workflow so results survive switching -----
  const outs = {};
  // Keep the last tier and copy controls reachable when either column is
  // taller than the viewport. Let the page scroll the excess before pinning.
  const pinHeight=new ResizeObserver(entries=>{
    for(const entry of entries){
      entry.target.style.setProperty('--panel-height',entry.target.offsetHeight+'px');
    }
  });
  function emptyState(mode){
    const messages={
      reverse:['Recreate from a paste','Copy the full English item tooltip in game, or paste a Path of Building code.','Review matched prefixes and suffixes. If several tiers fit, compare them with the advanced tooltip.','Follow a possible crafting order and check which chances are still unknown.'],
      replan:['Continue from your roll','Paste the current item, including its modifiers.','Check the base, level and targets shared with Design.','Press Replan to get the best next click for that item.'],
      upgrade:['Check an Ice Shot upgrade','Paste the displayed damage and attack speed from your bow.','Set the highest item level you can obtain.','Compare possible upgrades and the materials for each one.']
    };
    const info=messages[mode];
    if(!info)return h('p',{class:'empty'},IDLE[mode]);
    return h('section',{class:'shell orientation flow'},h('h2',null,icon('route'),info[0]),
      h('ol',{class:'guide'},info.slice(1).map(t=>h('li',null,t))));
  }
  for (const m of MODES) {
    const stale = h('p', { class: 'notice pl-stale', hidden: true }, 'Inputs changed. Submit the form to get an updated plan.');
    const body = h('div', { class: 'pl-out-body' }, emptyState(m.id));
    outs[m.id] = { stale, body, has: false, seq: 0, box: h('div', { class: 'output pl-out', hidden: true }, stale, body) };
  }
  // The guide answers "what next, whatever I roll". Fixed routes list hit-or-stop orders to compare.
  const switches=['design','replan'].map(mode=>{
    const bar=h('div',{class:'view-switch',role:'group','aria-label':'Kind of plan'},
      [['guide','Craft guide'],['routes','Fixed routes']].map(([id,label])=>
        h('button',{type:'button','data-view':id,'aria-pressed':String(state.view===id),onclick:()=>{
          if(state.view===id)return;
          const had=outs.replan.has;
          state.view=id;
          for(const b of switches.flatMap(x=>[...x.children]))b.setAttribute('aria-pressed',String(b.dataset.view===id));
          planStock.hidden=id==='guide';
          touch('design','replan');
          if(state.mode==='design')updateDesign();
          else if(had)runPlan('replan');
        }},label)));
    outs[mode].box.prepend(bar);
    return bar;
  });
  const touch = (...modes) => { for (const m of modes) { const o=outs[m];o.seq++;o.stale.hidden=!o.has;if(!o.has)clear(o.body).append(emptyState(m)); } if(state.mode!=='design')root.querySelectorAll('button[type=submit]').forEach(b=>b.disabled=false); };

  async function run(mode, btn, busy, title, call) {
    const out = outs[mode];
    const seq = ++out.seq;
    const note={reverse:revNote,replan:planNote,upgrade:upNote}[mode];
    if(mode==='reverse'){
      pinHeight.disconnect();
      clear(readout);paste.hidden=false;repaste.hidden=true;
    }
    btn.disabled = true;
    out.stale.hidden = true;
    clear(out.body).append(h('p', { class: 'empty' }, busy));
    try {
      const data = await call();
      if (seq !== out.seq) return;
      out.has = true;
      const text=mode==='reverse'?revText.value.trim():null;
      const reverse=text?{readout,price:payload=>ctx.api.retry({text,...payload}),current:()=>seq===out.seq,
        calculate:adjust=>ctx.api.reverse({text,adjust})}:null;
      clear(out.body).append(renderResult(data, title, addMaterials, ctx, reading=>runPlan('replan',reading),reverse));
      if(reverse&&data.routes?.some(r=>r.flex)){
        pinHeight.observe(root.querySelector('.pl-forms'));
        pinHeight.observe(out.body.querySelector('.summary'));
      }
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
  const goalList=h('div',{class:'goals shell'});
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
    pickBase({catalog:state.catalog,slot:state.slot,base:state.base,ilvl:state.ilvl,goals:state.goals,
      onSave:({slot,base,ilvl})=>{
        if(slot!==state.slot)state.goals=[];
        if(base!==state.base||ilvl!==state.ilvl)state.goals.forEach(g=>delete g.locked);
        state.example=false;state.slot=slot;state.base=base;state.ilvl=ilvl;
        renderHead();renderGoals();changed();baseHero.querySelector('button')?.focus({preventScroll:true});
      }});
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
      const minimum=h('div',{class:'roll-input'});
      let inputs=[];
      function showMinimum(){
        clear(minimum);
        const tier=f.tiers.find(t=>t.level===pick);
        inputs=arr(tier?.controls).map((spec,i)=>{
          const value=old?.family===f.family && pick===old.level?old.roll_min?.[i]:undefined;
          const field=h('input',{type:'number',min:spec.min,max:spec.max,step:1,value:value??spec.min,required:true});
          minimum.append(h('label',null,spec.label+' · '+spec.min+' to '+spec.max,field));
          return field;
        });
        if(inputs.length){
          minimum.prepend(h('h3',null,'Minimum roll'));
          minimum.append(h('p',{class:'fine'},'A roll below your minimum can block this modifier, even in the right tier.'));
        }
      }
      showMinimum();
      for(const t of tiersOf(f)){
        const input=h('input',{type:'radio',name:'tier',checked:pick===t.level,disabled:t.level>state.ilvl&&state.ilvl>35,onchange:()=>{pick=t.level;save.disabled=false;showMinimum();}});
        choices.append(h('label',{class:'choice tier'},input,h('span',null,h('strong',null,t.effect),h('small',null,'T'+t.rank+' · '+t.name+' · Item level '+t.level+(t.level>state.ilvl?(state.ilvl<=35?' · check bench alternative':' required'):' and above')))));
      }
      const save=action(old?'Save modifier':'Add modifier','check',()=>{
        const g={family:f.family,level:pick,optional:optional.checked};
        if(inputs.some(el=>!el.reportValidity()))return;
        if(inputs.some(el=>el.valueAsNumber>Number(el.min)))g.roll_min=inputs.map(el=>el.valueAsNumber);
        if(old)state.goals[index]=g;else state.goals.push(g);
        state.example=false;renderHead();d.close();renderGoals();changed();
        goalList.querySelectorAll('.group-'+side+' .mod-edit')[state.goals.filter(x=>families().find(y=>y.family===x.family)?.side===side).indexOf(g)]?.focus({preventScroll:true});
      },'primary full');
      save.disabled=pick>state.ilvl&&state.ilvl>35;
      clear(content).append(action('Choose a different modifier','swap',choose,'subtle'),
        h('h3',null,'Minimum acceptable tier'),choices,minimum,
        h('label',{class:'optional'},optional,'Optional · also show a plan without it'),save);
      const active=choices.querySelector('input:checked:not(:disabled)')||choices.querySelector('input:enabled');
      active?.focus({preventScroll:true});
      active?.scrollIntoView({block:'nearest'});
    }
    if(old)edit(fams.find(f=>f.family===old.family));else choose();
  }
  const lockedGoals=()=>state.goals.filter(g=>g.locked);
  function lockBar(){
    if(state.mode!=='design')return '';
    const n=lockedGoals().length;
    if(!n)return h('p',{class:'own-help'},icon('unlock'),'Already have some of these? Lock each one to start there.');
    const rarity=h('select',{'aria-label':'Rarity of my starting item',onchange:e=>{
      state.rarity=e.target.value;changed();
    }},...['magic','rare'].map(v=>h('option',{value:v,selected:v===(state.rarity||'magic')},v==='magic'?'Magic':'Rare')));
    return h('div',{class:'own-bar'},
      h('div',{class:'row'},h('b',null,icon('lock'),n+' locked'),rarity,
        action('Clear locks',null,()=>{state.goals.forEach(g=>delete g.locked);renderGoals();changed();},'subtle')),
      h('p',null,'Assumes these are the only affixes on your '+(state.rarity||'magic')+' item. Check the rarity. Locks skip past costs and give no in-game protection.'),
      action('Have other lines? Paste in Continue','arrow',()=>{ctx.go('replan');ctx.focusCurrent();},'subtle'));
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
          goalList.querySelector('.group-'+side+' .add-mod')?.focus({preventScroll:true});
        }},icon('close'));
        const lock=state.mode==='design'?h('button',{type:'button',class:'own-toggle','aria-pressed':String(!!g.locked),
          'aria-label':(g.locked?'Unlock ':'Lock ')+label,title:g.locked?'Remove from my starting item':'Already on my item',
          onclick:()=>{
            g.locked=!g.locked;
            if(g.locked&&lockedGoals().length===1)state.rarity='magic';
            if(g.locked&&lockedGoals().filter(x=>fams.find(v=>v.family===x.family)?.side===side).length>1)
              state.rarity='rare';
            renderGoals();changed();
            goalList.querySelector('[data-own="'+i+'"]')?.focus({preventScroll:true});
          },'data-own':i},icon(g.locked?'lock':'unlock'),g.locked?'Locked':'Lock'):null;
        rows.push(h('div',{class:'mod-row'+(bad?' invalid':'')+(g.locked&&lock?' is-owned':'')},
          lock,
          h('button',{type:'button',class:'mod-edit',onclick:()=>modifier(side,i),'aria-label':'Edit '+label},
            h('span',{class:'mod-label'},statText(label),t?h('small',{class:'affix-name'},t.name):null,g.roll_min?h('small',null,'Minimum roll · '+g.roll_min.join(' to ')):null,bad?h('small',null,state.ilvl<=35?'Requires a bench check':'Choose a valid tier for this level'):g.optional?h('small',null,'Optional'):null),
            h('span',{class:'tiername'},t?h('b',{class:'tier-tag'},'T'+t.rank):'Edit',icon('down'))),remove));
      });
      const group=affixGroup(side,rows,SIDE_LIMIT);
      if(rows.length<SIDE_LIMIT)group.append(action('Add '+name,'plus',()=>modifier(side,-1),'add-mod'));
      return group;
    });
    clear(goalList).append(h('div',{class:'row'},h('h2',null,'Target modifiers'),h('span',{class:'fine'},state.goals.length+' of 6 selected')),
      lockBar(),...groups);
  }
  function applyPreset(p,initial=false){
    clearTimeout(refresh);
    if(!initial)currentText.value='';
    clear(planNote);
    touch('design','replan');
    state.example=!!p.label && !p.imported;state.slot=p.slot;state.base=p.base;state.ilvl=p.ilvl;state.goals=p.goals.map(g=>({...g}));
    renderHead();renderGoals();
  }
  function checkObjective(){
    if(!state.catalog)return 'Loading available items…';
    if(state.goals.length && state.goals.every(g=>g.optional))return 'Keep at least one modifier required.';
    if(!state.goals.length)return 'Choose at least one modifier to see a plan.';
    if(state.ilvl>35&&state.goals.some(g=>g.level>state.ilvl))return 'Change the highlighted tiers or increase the item level.';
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
  const planStock = h('div', { class: 'pl-stock-slot', hidden: true });   // The guide has its own stash check.

  function runPlan(mode,reading) {
    const problem = mode === 'replan' && !currentText.value.trim() ? 'Paste the current item or load the example before replanning.' : checkObjective();
    clear(planNote);
    if (problem) { planNote.append(notice(problem, 'block')); return; }
    if(state.view==='guide'){
      const out=outs[mode], seq=++out.seq, locked=mode==='design'?lockedGoals().filter(g=>!g.optional):[];
      out.has=true;out.stale.hidden=true;
      clear(out.body).append(craftGuide({api:ctx.api,alive:()=>seq===out.seq,
        notes:state.goals.some(g=>g.roll_min)?['The guide counts any roll of an accepted tier. Your minimum rolls are not part of its odds.']:[],
        payload:{slot:state.slot,base:state.base,ilvl:state.ilvl,
          goals:state.goals.map(g=>({family:g.family,level:g.level,optional:!!g.optional})),
          ...(mode==='replan'?{text:currentText.value.trim()}:
            locked.length?{item:{rarity:state.rarity||'magic',targets:Object.fromEntries(locked.map(g=>[g.family,'have']))}}:{})}}));
      if(mode==='replan'&&window.innerWidth<=820)out.box.scrollIntoView({block:'start'});
      return;
    }
    const payload = {
      slot: state.slot, base: state.base, ilvl: state.ilvl, reading,
      goals: state.goals.map((g) => ({ family: g.family, level: g.level, optional: !!g.optional, roll_min:g.roll_min })),
      current: mode === 'replan' ? currentText.value.trim() : '',
      ...(mode==='design'&&lockedGoals().length?{owned:{rarity:state.rarity||'magic',families:lockedGoals().map(g=>g.family)}}:{}),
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
      ctx.planCatalogue=cat;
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

  // Decode a PoB export in this tab. Only the chosen item goes to the loopback API.
  const revText = h('textarea', {id:uid+'-rev',rows:10,spellcheck:'false',maxlength:1500000,
    placeholder:'Paste item text or a PoB export code from poe.ninja',
    oninput:e=>{
      importId++;clear(character);clear(readout);clear(revNote);outs.reverse.has=false;jump.hidden=true;touch('reverse');
      if(e.inputType==='insertFromPaste'&&revText.value.trim())revForm.requestSubmit();
    }});
  const revNote=h('div',{class:'pl-note'});
  const revGo=h('button',{type:'submit',class:'primary'},'Find recipes');
  const character=h('div',{class:'flow'});
  let importId=0;
  async function loadCharacter(raw){
    const id=++importId;
    let xml=raw;
    if(!raw.startsWith('<')){
      const txt=raw.replace(/\s/g,'').replaceAll('-','+').replaceAll('_','/');
      if(!/^[a-zA-Z0-9+/]+=*$/.test(txt))throw Error('Paste an export code, not a profile link.');
      const bytes=Uint8Array.from(atob(txt),ch=>ch.charCodeAt(0));
      const reader=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate')).getReader();
      const decoder=new TextDecoder();xml='';
      for(;;){
        const {value,done}=await reader.read();if(done)break;
        xml+=decoder.decode(value,{stream:true});
        if(xml.length>6000000){await reader.cancel();throw Error('This export is too large.');}
      }
      xml+=decoder.decode();
    }
    if(/<!DOCTYPE|<!ENTITY/i.test(xml))throw Error('Unsupported XML.');
    const doc=new DOMParser().parseFromString(xml,'application/xml');
    const items=doc.querySelector('PathOfBuilding > Items, PathOfBuilding2 > Items');
    if(!items||doc.querySelector('parsererror'))throw Error('Check the Path of Building export.');
    const slots=new Map();
    for(const set of items.querySelectorAll('ItemSet')){
      if(set.id!==items.getAttribute('activeItemSet'))continue;
      for(const slot of set.querySelectorAll('Slot'))slots.set(slot.getAttribute('itemId'),slot.getAttribute('name'));
    }
    const gear=[];
    for(const item of items.querySelectorAll('Item')){
      const text=item.textContent.trim().replace(/^Unique ID:[^\n]*\n/gmi,'');
      if(!/^Rarity:\s*(rare|magic)\s*$/im.test(text))continue;
      const lines=text.split(/\r?\n/);
      const title=lines[1]+(/^Rarity:\s*rare$/i.test(lines[0])?' · '+lines[2]:'');
      gear.push({text,title,slot:slots.get(item.getAttribute('id'))||'Other gear'});
    }
    if(!gear.length)throw Error('No rare or magic gear found in this export.');
    if(id!==importId||revText.value.trim()!==raw)return;
    gear.sort((a,b)=>Number(a.slot==='Other gear')-Number(b.slot==='Other gear'));
    const select=h('select',{'aria-label':'Character gear'},gear.map((g,i)=>h('option',{value:String(i)},g.slot+' · '+g.title)));
    function choose(){
      revText.value=gear[Number(select.value)].text;
      touch('reverse');revForm.requestSubmit();
    }
    select.addEventListener('change',choose);
    clear(character).append(h('label',null,gear.length+' rare or magic items · includes swaps',select));
    choose();
  }
  const readout=h('div',{class:'flow'});
  const revForm=h('form',{class:'pl-form reverse-form',hidden:true,novalidate:true,onsubmit:async e=>{
    e.preventDefault();clear(revNote);
    const text=revText.value.trim();
    if(!text){revNote.append(notice('Paste an item or a character export first.','block'));return;}
    if(text.startsWith('<')||!/^Rarity:/im.test(text)){
      const id=importId+1;
      try{await loadCharacter(text);}
      catch(err){if(id===importId)revNote.append(notice('Cannot read the character. Use the full PoB code or XML. '+err.message,'block'));}
      return;
    }
    if(text.length>MAX_TEXT){revNote.append(notice('Item text is too long.','block'));return;}
    run('reverse',revGo,'Reversing…','Reverse',()=>ctx.api.reverse({text}));
  }},character,h('div',{class:'card paste'},h('label',{for:uid+'-rev'},'Item or character export'),revText,revNote,
  h('div',{class:'actions'},revGo,
    h('button',{type:'button',onclick:()=>{importId++;clear(character);revText.value=SAMPLE_REVERSE;touch('reverse');revForm.requestSubmit();}},'Load sample bow'),
    h('button',{type:'button',class:'ghost',onclick:()=>{importId++;clear(revNote);clear(character);clear(readout);revText.value='';outs.reverse.has=false;jump.hidden=true;touch('reverse');revText.focus();}},'Clear')),
  h('p',{class:'fine'},'Paste English item text or copy the Path of Building code from a poe.ninja profile. Character exports stay in this tab. Only the selected item goes to the local engine.')),readout);
  const repaste=action('Paste another item','edit',editPaste);
  repaste.hidden=true;
  const paste=revForm.querySelector('.paste');
  function editPaste(){
    paste.hidden=false;repaste.hidden=true;
    revText.focus();revText.select();
    revText.scrollIntoView({block:'nearest'});
  }
  ctx.readout=(data,r,change)=>{
    if(state.mode==='reverse')jump.hidden=false;
    paste.hidden=!!data.reconstruction;repaste.hidden=!paste.hidden;
    clear(readout);
    if(data.reconstruction||r.source_mods)readout.append(matchedItem(data,r,editPaste,change));
    if(data.target)readout.append(importedTarget(data.target,ctx.planCatalogue,ctx.importTarget));
  };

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
    jump.hidden = !(planning||id==='reverse'&&outs.reverse.has);
    if(planning&&state.catalog)renderGoals();
    if(planning)ctx.actions.replaceChildren(preset);
    if(id==='reverse')ctx.actions.replaceChildren(repaste);
    if(planning||id==='reverse')ctx.actions.append(jump);
    planGo.disabled=false;planGo.textContent='Replan';
    if(id==='design' && state.catalog && (!outs.design.has||!outs.design.stale.hidden))updateDesign();
    clear(planNote);
    if (planning) planStock.append(stockBox);
    else if (id === 'upgrade') upStock.append(stockBox);
    for (const m of MODES) outs[m.id].box.hidden = m.id !== id;
  }

  const jump=action('Jump to plan','down',()=>outs[state.mode].box.scrollIntoView({block:'start'}),'mobile-jump');
  root.append(h('div', { class: 'planner' },
    h('div', { class: 'pl-split' },
      h('div', { class: 'pl-forms' }, planForm, revForm, upForm),
      h('div', { class: 'pl-outs', 'aria-live': 'polite' }, MODES.map((m) => outs[m.id].box)))));

  for(const field of [revText,currentText,upText]){
    field.addEventListener('keydown',event=>{
      if(event.key==='Enter'&&(event.ctrlKey||event.metaKey)){
        event.preventDefault();field.form.requestSubmit();
      }
    });
  }
  renderStock();
  ctx.importTarget=option=>{
    applyPreset({...option,imported:true});
    ctx.go('design');
  };
  ctx.focusCurrent=()=>{currentText.focus();currentText.select();};
  ctx.changeMode=setMode;
  loadCatalog();
}
