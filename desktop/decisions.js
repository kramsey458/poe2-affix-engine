// Conditional comparisons are kept separate from the selected recipe and its material list.
import { action, h, link, notice, popup } from './dom.js';

const materials = obj => Object.entries(obj).map(([key,n])=>n+' × '+key).join(' · ');
const omenCount = n => n+' Omen'+(n===1?'':'s');
const source = u => link(u, u.split('/').pop().replaceAll('_',' '));

export function sideComparison(model){
  const {used,targets,after,fixed,branches,minimum,maximum}=model;
  const lo=fixed.omens-maximum, hi=fixed.omens-minimum;
  const saving=lo===hi?omenCount(lo):lo===0?'up to '+omenCount(hi):lo+'–'+hi+' Omens';
  function branch(item,label){
    return h('section',{class:'decision-case'},
      h('div',{class:'row'},h('h3',null,label),h('strong',null,omenCount(item.omens))),
      h('ol',null,item.actions.map(a=>h('li',null,
        a.omen?a.omen+' + Exalted Orb':'Plain Exalted Orb',
        h('span',{class:'fine'},' → '+a.side+(a.why==='full'?' (other side full)':a.why==='either'?' (if it hits)':' (side selected)'))))),
      model.stock_checked?h('p',{class:'fine'},Object.keys(item.shortfall).length?
        'Missing for these additions · '+materials(item.shortfall):'You have the materials for these additions.'):null);
  }
  const body=h('div',{class:'flow'},
    h('p',null,'Waiting could save '+saving+' on a clean finish. Both approaches use '+fixed.actions.length+' Exalted Orbs if every roll hits.'),
    notice('This compares material counts only. The chance of finishing can change with the order. Stop at the first unwanted modifier or low tier.','warn'),
    h('div',null,h('h3',null,after?'After '+after:'On this rare item'),
      h('p',{class:'fine'},used.prefix+' of 3 prefixes · '+used.suffix+' of 3 suffixes. Earlier costs are excluded.'),
      h('ul',null,Object.entries(targets).map(([side,lines])=>h('li',null,'Still need a '+side+' · '+lines.join(' and '))))),
    branch(fixed,'Choose the order up front'),
    h('div',null,h('h3',null,'Wait for the first hit'),
      h('p',null,'While both sides still have a target, try a plain Exalt. Once only one side is useful, check whether the other side is full. If it has room, selecting the useful side takes the matching Omen.')),
    branches.map(b=>branch(b,b.actions.map(a=>a.side).join(' → '))),
    h('p',{class:'fine'},'These are possible sequences of successful sides. They have no assigned probabilities. A chosen side can still roll the wrong family or tier. An Omen needed after the first roll might be missing from your stock.'),
    h('p',{class:'fine'},'Conditional deduction · Patch '+model.patch+' · No in-game verification'),
    h('div',{class:'links'},model.sources.map(source)));
  popup('Spend an Omen now or wait?',body,'wide');
}

// Explicit choice before replacing the shared Design / Continue target.
export function importedTarget(data, catalog, accept){
  const options=data.options||[];
  if(!options.length)return h('div',{class:'flow'},(data.warnings||[]).map(w=>notice(w,'warn')));
  const select=()=>{
    const list=h('div',{class:'flow'},
      h('p',null,'This replaces your design and clears the item in Continue a craft. Your original paste stays in Recreate an item.'),
      h('p',{class:'fine'},'The new target uses the same or higher ordinary tiers. Exact rolls and the original crafting method may differ.'),
      options.length>1?notice('Several tier combinations fit. Check the advanced modifier names on the original item before choosing.','warn'):null,
      (data.warnings||[]).map(w=>h('p',{class:'fine'},w)));
    const d=popup('Choose your target',list,'wide');
    for(const o of options){
      const slot=catalog?.slots.find(row=>row.slot===o.slot);
      const base=slot?.bases.find(b=>b.id===o.base);
      const lines=o.goals.map(g=>{
        const family=slot?.families.find(f=>f.family===g.family);
        const tier=family?.tiers.find(t=>t.level===g.level);
        return tier?h('li',null,tier.effect,h('span',{class:'fine'},' · '+tier.name+' · '+(family.side==='P'?'prefix':'suffix'))):null;
      });
      if(!base||lines.some(x=>!x)){
        list.append(notice('This reading is unavailable in the current catalogue.','block'));
        continue;
      }
      list.append(h('section',{class:'decision-case flow'},
        h('h3',null,base.name+' · Item level '+o.ilvl),
        h('p',{class:'fine'},o.label),h('ul',null,lines),
        (o.notes||[]).map(n=>h('p',{class:'fine'},n)),
        action('Use these '+lines.length+' modifiers','check',()=>{d.close();accept(o);},'primary')));
    }
  };
  return h('div',{class:'transfer'},action(options.length===1?'Edit this target':'Choose a tier combination','edit',select,'plain full'),
    options.length>1?h('p',{class:'fine'},options.length+' readings fit this item. Choose one to plan the full craft.'):null);
}

// Single source for the state transitions in each replay. Never count routes as odds.
export function replaySteps(replay){
  if(!replay)return null;
  const rows=replay.steps||[];
  const limits=Array.isArray(replay.limits)?replay.limits:[replay.limits].filter(Boolean);
  return h('details',{class:'more replay'},h('summary',null,'What changes after each step?'),
    h('div',{class:'flow'},
      notice('Conditional model. Check your item after each step. Stop if it differs from the expected result.','warn'),
      limits.map(s=>h('p',{class:'fine'},s)),
      rows.map((step,i)=>h('section',{class:'decision-case flow'},
        h('h3',null,(i+1)+'. '+step.action),
        h('p',{class:'fine'},materials(step.materials||{})),
        h('dl',{class:'decision-state'},[
          ['Before',step.before],['Needs',step.requires],['Controls',step.control],
          ['After',step.after],['On a hit',step.on_hit],['On a miss',step.on_miss]
        ].filter(([,value])=>value).map(([label,value])=>[
          h('dt',null,label),h('dd',null,value)
        ])),
        h('div',{class:'links'},(step.evidence||[]).map(source))))));
}

function fmt(n, digits=4, roundingMode='halfExpand'){
  if(n==null)return 'unknown';
  return n.toLocaleString('en',{maximumSignificantDigits:digits,roundingMode});
}
export function chance(p){
  if(!p||(p.lo===0&&p.hi===1))return 'Odds unknown';
  if(p.lo===p.hi)return fmt(100*p.lo)+'%';
  if(!p.lo)return '≤ '+fmt(100*p.hi,4,'ceil')+'%';
  return fmt(100*p.lo,4,'floor')+'–'+fmt(100*p.hi,4,'ceil')+'%';
}
function quantity(p){
  if(!p)return 'Unknown';
  if(p.hi==null)return '≥ '+fmt(p.lo,4,'floor');
  return p.lo===p.hi?fmt(p.lo):fmt(p.lo,4,'floor')+'–'+fmt(p.hi,4,'ceil');
}
function tier(t){
  return (t.rank?'T'+t.rank+'+ · ':'')+t.tier;
}
function stat(k,v){
  return h('div',{class:'loop-stat'},h('span',null,k),h('strong',null,v));
}
function goal(t){
  return h('div',{class:'loop-goal'},h('b',null,tier(t)),h('span',null,t.effect));
}
export function loopSummary(loop){
  if(!loop || loop.root==null)return null;
  return h('div',{class:'loop-summary'},stat('All required tiers · no misses',chance(loop.finish)),
    h('p',{class:'fine'},'From the stated start · '+(loop.tier_only?'Exact roll odds unknown. ':'' )+'Pool model only. Open the loop for each roll and restart costs.'));
}
function policyPanel(model){
  if(!model)return null;
  const list=model.choices.slice().sort((a,b)=>b.p-a.p||a.exalts-b.exalts);
  const title=x=>[x.orb,x.order.join(' → '),x.spare?'allow one miss':'clean hits',x.exception?'exception · '+x.exception:null].filter(Boolean).join(' / ');
  const select=h('select',{'aria-label':'Compare crafting strategies'},list.map((x,i)=>h('option',{value:String(i)},title(x))));
  const result=h('div',{class:'flow'});
  function show(){
    const x=list[Number(select.value)];
    result.replaceChildren(
      h('div',{class:'loop-summary'},stat('Finish from this start',fmt(100*x.p)+'%'),
        stat('Mean starts per finish',fmt(x.tries))),
      h('p',null,'Roll in this order · '+x.order.map(s=>x.per_side[s]+' for a '+s).join(' → ')+'. If both sides have room, use Sinistral Exaltation for prefixes or Dextral for suffixes. If the other side is full, skip the Omen.'),
      h('p',null,x.spare?'On the first unrelated roll, retry that same side only if every target still fits. A low tier of a needed family ends the attempt. Stop on a second miss.':'Restart on the first miss.'),
      h('strong',null,'First roll · keep any of these tiers or better'),
      ...x.first.map(t=>stat(t.name+' · '+t.effect,fmt(100*t.p)+'%')),
      h('strong',null,'Average currency across failed starts and the finish'),
      ...Object.entries(x.spent).map(([name,n])=>stat(name,fmt(n))),
      stat('Median starts',fmt(x.median)),stat('90% finish within',fmt(x.p90)+' starts'));
  }
  select.addEventListener('change',show);show();
  const best=list.reduce((a,x)=>a.p>x.p?a:x);
  const plain=list.find(x=>x.orb==='Exalted Orb'&&!x.spare);
  return h('details',{class:'more loop-costs'},h('summary',null,'Compare orbs, roll order and recovery'),
    h('div',{class:'flow'},
      notice('What-if calculation only. '+model.assumption+'. Exact game odds are unknown.','warn'),
      h('p',null,'Same opening each time. Starting items are excluded.'+(model.owned?' This assumes you can replace your current item after a miss.':'')+' No currency conversion.'),
      plain&&best.p>plain.p?h('p',null,'Highest modeled finish rate in these cases · '+title(best)+' · '+fmt(best.p/plain.p,3)+'× the clean plain-orb chance.'):null,
      h('p',{class:'fine'},'Greater and Perfect use minimum modifier levels 35 and 50. When every eligible tier of a family is below the floor, compare keeping all tiers versus only its highest. Neither interpretation is confirmed. Each case assumes independent draws from the remaining weighted tiers.'),
      ...model.losses.map(msg=>notice(msg,'warn')),select,result,
      h('div',{class:'links'},model.links.map(source))));
}

export function craftingLoop(loop){
  if(!loop)return null;
  const container=h('section',{class:'craft-loop flow'});
  const stepTitle=(k,v)=>h('div',{class:'row'},h('h3',null,k),h('strong',{class:'loop-odds'},v));
  const root=loop.root;
  const hasDraw=root!=null;
  const footnote='PoE2DB · '+loop.patch+' · Item level '+loop.ilvl+'. Estimates assume ordinary rolls weighted by eligible tier, removing occupied families. A ≤ value is an optimistic ceiling in that model. Unresolved weights or unknown side chances prevent a point estimate. These are not verified server rates.';
  const incomplete=loop.finish.lo===0 && loop.finish.hi===1;
  if(hasDraw)container.append(h('div',{class:'loop-summary'},
    stat('Finish with no misses',chance(loop.finish)),
    !incomplete&&loop.restarts?stat('Mean matching starts per finish',quantity(loop.restarts.attempts)):null,
    h('p',{class:'fine'},'Starting item already in hand. One failed roll ends this attempt. '+(loop.tier_only?'Tier odds only. Your minimum roll can be harder. ':'')+'Estimates use a conditional model.')));
  if(!loop.acquired && loop.setup){
    const a=loop.setup;
    container.append(h('details',{class:'more'},
      h('summary',null,'Rolling the starting pair · '+chance(a.chance)),
      h('p',null,'From a fresh normal base every time, model one Transmutation and one Augmentation per attempt. The magic pair needs both hits.'),
      a.parts.map(x=>stat(tier(x.target)+' · given a '+x.target.side,chance(x.chance))),
      h('p',{class:'fine'},'Assumes each side uses the ordinary pool and the second roll takes the other side. No drop odds. This policy spends both orbs every time, even on a bad first roll.'),
      a.attempts && !(a.chance.lo===0&&a.chance.hi===1)?stat('Mean base pairs tried for one start',quantity(a.attempts.attempts)):null,
      loop.from_normal && loop.from_normal.chance.hi<1?stat('Normal base to completed tiers',chance(loop.from_normal.chance)):null,
      loop.from_normal?.cost && loop.from_normal.chance.hi<1?stat('Mean fresh bases and each opening orb per finish',quantity(loop.from_normal.cost.attempts)):null));
  }
  if(loop.opening){
    const e=loop.opening;
    container.append(h('div',{class:'decision-case flow'},stepTitle('Use '+e.name,'Fixed tier'),
      h('p',null,e.effect),h('p',{class:'fine'},'Conditional on a legal Essence start. Keep the existing modifiers. The exact values can vary. Confirm the new line before continuing.')));
  }
  if(hasDraw){
    const area=h('div',{class:'flow'}),trail=[];
    function draw(id){
      area.replaceChildren();
      if(trail.length)area.append(action('Back one roll','rotate',()=>draw(trail.pop()),'subtle'));
      if(id==null){
        area.append(notice('All selected tiers reached on this branch. Check exact values and stop.'));return;
      }
      const n=loop.nodes[id];
      const occ=n.before;
      const title='Roll '+n.step+' · '+[...n.materials].reverse().join(' → ');
      area.append(stepTitle(title,chance(n.hit)),h('p',{class:'fine'},occ.prefix+' prefix'+(occ.prefix===1?'':'es')+' · '+occ.suffix+' suffix'+(occ.suffix===1?'':'es')+' before this roll. '+(n.sides.length>1?'The side can vary. Odds below are conditional on that side.':'The side is fixed. The modifier is random.')),
        h('h4',null,'Which modifier did you hit?'));
      for(const s of n.sides){
        area.append(h('div',{class:'loop-side'},s.side+' · '+chance(s.hit)+' to hit a target on this side'));
        if(!s.targets.length)area.append(h('p',null,'No target remains on this side. Stop and check the item.'));
        for(const t of s.targets){
          const jump=action(null,null,()=>{trail.push(id);draw(t.next);area.querySelector('button')?.focus({preventScroll:true});},'choice hit-target');
          jump.append(goal(t),h('strong',null,chance(t.chance)+' →'));
          area.append(jump);
        }
        area.append(h('p',{class:'fine'},s.spare>0?
          'Other '+s.side+' family? There is spare room. Paste the result to check whether you can continue.':
          'Other '+s.side+' family? The remaining targets no longer fit by addition alone. Keep this item and compare a fresh start.'));
      }
      area.append(notice('Wrong tier in a needed family? Stop. Another addition cannot overwrite it. Use Continue from my result before spending more.','warn'));
      area.append(h('details',{class:'more'},h('summary',null,'How this roll was calculated'),
        n.sides.map(s=>h('p',null,s.side+' · '+s.pool+' eligible tiers · '+s.hit_weight+' known target weight / '+s.known_weight+' known total weight.'+(s.unknown.length?' Unresolved families · '+s.unknown.join(', '):''))),
        h('p',null,footnote)));
    }
    draw(root);container.append(area);
    if(loop.compare?.length){
      container.append(h('details',{class:'more loop-costs',open:true},
        h('summary',null,'What makes this target hard?'),
        h('p',{class:'fine'},'Same starting modifiers and opening. Select a useful side on every roll, using an Omen if necessary. Any hit order counts. Each row changes one requirement.'),
        stat('Keep all remaining targets',chance(loop.controlled)),
        loop.compare.map(row=>stat('Skip '+tier(row.goal)+' · '+row.goal.effect,chance(row.finish))),
        loop.use_spares?stat('Keep all targets and use spare slots',chance(loop.use_spares)):null,
        loop.use_spares?h('p',{class:'fine'},'A spare lets you continue after an unrelated modifier if the remaining targets still fit. A low roll in a needed family still stops the attempt. This alternative can consume extra orbs and Omens.'):null,
        h('p',{class:'fine'},'These comparisons exclude the starting pair and opening action. Two probability ceilings alone cannot tell you the true improvement.')));
    }
    if(loop.policies)container.append(policyPanel(loop.policies));
    const a=loop.restarts;
    if(a&&!incomplete){
      const quant=q=>quantity({lo:q[0],hi:q[1]});
      container.append(h('details',{class:'more loop-costs',open:true},
        h('summary',null,'Estimated materials until a clean finish'),
        h('p',{class:'fine'},'Restart on a fresh equivalent item at the first miss. Each material is charged only if its step is reached. No repair, salvage or start acquisition included.'),
        Object.entries(a.expected).map(([key,val])=>stat(key+' · mean',val.hi==null&&val.lo===0?'Unknown':quantity(val))),
        stat('Median attempts',quant(a.median)),stat('90th percentile attempts',quant(a.p90)),
        !loop.finish.lo?h('p',{class:'fine'},'Only lower bounds are known. Actual spending could be much higher.'):null));
    }else container.append(h('p',{class:'fine'},'Expected total spend is unknown. One attempt’s materials do not cover repeated failures.'));
  }
  container.append(h('p',{class:'fine'},footnote));
  return container;
}
