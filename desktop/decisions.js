// Conditional comparisons are kept separate from the selected recipe and its material list.
import { action, h, link, notice, popup } from './dom.js';
import {currencyLine, odds, rule, targetLine} from './step-view.js';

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
  if(!options.length){
    // One box, however many reasons. A reason per box reads as a wall of errors.
    const reasons=data.warnings||[];
    return h('div',{class:'flow'},reasons.length>1?h('details',{class:'more'},
      h('summary',null,'Not offered as an editable target ('+reasons.length+' reasons)'),reasons.map(w=>h('p',{class:'fine'},w)))
      :reasons.map(w=>notice(w,'warn')));
  }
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
  return h('div',{class:'transfer'},action(data.action||(options.length===1?'Edit this target':'Choose a tier combination'),'edit',select,'plain full'),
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
export function quantity(p){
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
export function loopSummary(loop){
  if(!loop || loop.root==null)return null;
  return h('div',{class:'loop-summary'},stat('All required tiers · no misses',chance(loop.finish)),
    h('p',{class:'fine'},'From the stated start · '+(loop.tier_only?'Exact roll odds unknown. ':'' )+'Conditional pool model.'));
}
function policyWalk(model,x,targets){
  const panel=h('div',{class:'flow decision-case','aria-live':'polite'});
  const path=[];
  function render(id){
    const row=(x.nodes||model.nodes)[id];
    const undo=path.length?action('Back one roll','rotate',()=>render(path.pop()),'subtle'):null;
    if(!row){
      panel.replaceChildren(...(undo?[undo]:[]),notice('All target tiers are present. Check the rolled values and stop.'));
      return;
    }
    const rate=w=>fmt(100*w/row.total)+'%';
    function advance(edge){
      path.push(id);
      render(edge.next);
      panel.querySelector('button')?.focus({preventScroll:true});
    }
    const retry=row.retry.length?h('details',{class:'more'},
      h('summary',null,'Used a spare slot? Choose the unrelated modifier · '+rate(row.retry.reduce((a,v)=>a+v.weight,0))),
      h('p',{class:'fine'},'Match the stat, regardless of its tier. Example values identify the family. The next roll excludes that family.'),
      row.retry.map(edge=>action(model.families[edge.family]+' · '+rate(edge.weight),null,()=>advance(edge),'choice'))):null;
    const choose=edge=>{
      const pick=action(null,null,()=>advance(edge),'choice hit-target');
      const target=targets.find(t=>t.family===edge.family);
      const rank=target?.rank?target.rank-(edge.levels_above_min||0):null;
      pick.append(targetLine({side:row.side,effect:edge.effect,name:edge.names,rank},{minimum:true}),
        h('strong',null,rate(edge.weight)+' →'));
      return pick;
    };
    panel.replaceChildren(...(undo?[undo]:[]),
      h('div',{class:'row'},h('h3',null,'Roll '+(path.length+1)+' · hit a '+row.side),
        odds(rate(row.keep.reduce((a,v)=>a+v.weight,0)),'Strategy model')),
      ...row.keep.map(choose),currencyLine([row.omen,row.orb||x.per_side[row.side]]),
      rule('Hit','Select your result above. The range shows the lowest qualifying tier.','hit'),
      rule('Miss',retry?'Only unrelated modifiers can use the spare. A low tier blocks its family.':'Stop. Any miss ends this attempt.','miss'),
      ...(retry?[retry]:[]),
      ...(row.brick!=null?[stat('Bricks the add-only target',rate(row.brick))]:
        [stat('Stop under this strategy',rate(row.stop))]),
      stat('Finish from this point',fmt(100*row.finish)+'%'),
      ...(row.spend?[h('details',{class:'more'},h('summary',null,'Cost from this roll'),
        h('h4',null,'Mean spend on this item'),
        Object.entries(row.spend).map(([m,n])=>stat(m,fmt(n))),
        h('h4',null,'Mean per finish with identical replacement starts'),
        Object.entries(row.repeat).map(([m,n])=>stat(m,fmt(n))),
        h('p',{class:'fine'},'Earlier costs and obtaining another item at this stage are excluded.'))]:[]));
  }
  render(x.root);
  return panel;
}

export function adaptivePanel(model,targets,afterHit=false){
  if(afterHit&&model?.adaptive){
    const missing=targets.map(t=>t.family).sort();
    const adaptive=model.adaptive.flatMap(x=>{
      const state=x.roots.find(s=>s.remaining.length===missing.length&&s.remaining.every((k,i)=>k===missing[i]));
      return state?[{...x,root:state.root,p:x.nodes[state.root].finish,static_best:null}]:[];
    });
    model={...model,adaptive};
  }
  if(!model?.adaptive?.length||(model.after_regal&&!afterHit))return null;
  const options=model.adaptive;
  const select=h('select',{'aria-label':'Below-floor family rule'},
    options.map((x,i)=>h('option',{value:String(i)},x.rule==='highest'?'Keep highest available tier':'Keep all eligible tiers')));
  const walk=h('div',{class:'flow'});
  function render(){
    const x=options[Number(select.value)];
    const summary=stat('Finish from this rare start',fmt(x.p*100)+'%');
    const baseline=!x.static_best?'Earlier rolls are excluded.':Math.abs(x.p/x.static_best-1)>1e-8?
      fmt(x.p/x.static_best,4)+'× the best fixed order tested (fixed orders use at most one spare).':'Matches the best fixed order tested.';
    walk.replaceChildren(summary,h('p',{class:'fine'},baseline+' Lock each hit below to see the next currency and remaining spend.'),
      policyWalk(model,x,targets));
  }
  select.addEventListener('change',render);render();
  return h('details',{class:'more adaptive-plan'},
    h('summary',null,'Optimize each roll from the rare item'),
    h('p',null,(afterHit?'Continue from your last locked hit. ':model.opening_essence?'Start after '+model.opening_essence+'. ':'')+
      'Choose the actual roll each time. Use every spare that leaves room for all targets.'),
    notice('Model estimates only. Repeat costs assume identical replacement starts and exclude obtaining them.','warn'),
    ...(model.losses||[]).filter((_,i)=>targets.some(t=>t.family===model.filtered[i])).map(msg=>notice(msg,'warn')),
    options.length>1?h('label',null,'If every tier in a family is below the floor',select):null,
    h('details',{class:'more'},h('summary',null,'Which moves are compared?'),
      h('p',null,'Maximizes finish chance among single Exalts aimed at a side that still needs a target. Ties favor fewer directional Omens, then fewer Perfect, Greater and plain Exalts. Deliberate filler rolls, other actions and inventory limits are excluded.'),
      h('p',{class:'fine'},model.assumption+'. '+(options.length>1?'Changing the floor assumption resets this walkthrough.':'')),
      h('div',{class:'links'},(model.links||[]).map(source))),walk);
}

export function magicPair(pair){
  if(pair.uniform)return h('details',{class:'more'},h('summary',null,'Magic pair · actual odds unknown'),
    notice('No usable tier weights. This example gives each eligible row equal weight. Do not use it as a currency budget.','warn'),
    h('p',null,'In this example the prefix is one of '+pair.rows.P+' eligible rows and the suffix is one of '+pair.rows.S+'. Either order counts.'),
    stat('Equal-weight example only',fmt(100*pair.example)+'%'));
  const price=pair.costs?.expected;
  return h('section',{class:'brief flow'},h('h3',null,'Roll both magic tiers · '+chance(pair.chance)),
    h('p',null,'Keep either named tier on Transmutation. Augment only on that hit. The second roll must hit the other tier. Start over on a miss.'),
    stat('Target prefix, given a prefix',chance(pair.parts.P)),
    stat('Target suffix, given a suffix',chance(pair.parts.S)),
    price?stat('Mean fresh bases and Transmutations',quantity(price['Orb of Transmutation'])):null,
    price?stat('Mean Augmentations',quantity(price['Orb of Augmentation'])):null,
    h('p',{class:'fine'},'Either order counts. The first side is unknown. Assumes independent sides and PoE2DB raw weights. Excludes exact values, quality, socketing and corruption. Server rates are unverified.'));
}

export function policyPanel(model,targets=[]){
  if(!model)return null;
  const list=model.choices;
  const boundsFor=x=>{
    const peers=list.filter(y=>y.orb===x.orb&&y.spare===x.spare&&y.order.join()===x.order.join());
    return [Math.min(...peers.map(y=>y.p)),Math.max(...peers.map(y=>y.p))];
  };
  const compared=list.map(x=>[x,...boundsFor(x)]);
  const robust=compared.reduce((a,b)=>a[1]>=b[1]?a:b);
  const [pick,low,high]=robust;
  const title=x=>[x.orb,x.order.join(' → '),x.spare?'allow one miss':'clean hits',x.exception?'exception · '+x.exception:null].filter(Boolean).join(' / ');
  const select=h('select',{'aria-label':'Compare crafting strategies'},list.map((x,i)=>h('option',{value:String(i)},title(x))));
  select.value=String(list.indexOf(pick));
  const result=h('div',{class:'strategy-grid'});
  function show(){
    const x=list[Number(select.value)];
    const baseline=list.find(y=>y.orb==='Exalted Orb'&&x.spare===y.spare&&x.order.join()===y.order.join());
    const [min,max]=boundsFor(x);
    const estimates=h('div',{class:'flow estimates'},
      h('div',{class:'loop-summary'},stat('Finish from this start',fmt(100*x.p)+'%'),
        stat('Mean starts per finish',fmt(x.tries))),
      baseline&&x.orb!=='Exalted Orb'?h('p',null,'Compared with plain Exalts in the same order and with the same miss rule · '+fmt(min/baseline.p,3)+(min===max?'':'–'+fmt(max/baseline.p,3))+'× the finish chance across floor assumptions.'):h('p',null,'Plain Exalt baseline for this miss rule.'),
      h('h3',null,'Average currency including failed starts'),
      ...Object.entries(x.spent).map(([name,n])=>stat(name,fmt(n))),
      model.opening?h('details',{class:'more'},h('summary',null,'Starting from normal bases instead'),
        h('p',null,'Transmute each new base. Augment only if the first modifier is one of the two starting targets at the right tier or better. The opposite side must hit next. Discard misses from this attempt.'),
        stat('Given a prefix',fmt(100*model.opening.prefix)+'%'),
        stat('Given a suffix',fmt(100*model.opening.suffix)+'%'),
        stat('Make the pair in either order',fmt(100*model.opening.pair)+'%'),
        stat('From normal base to all target tiers',fmt(100*model.opening.pair*x.p)+'%'),
        stat('Mean bases and Transmutations per finish',fmt(x.tries/model.opening.pair)),
        stat('Mean Augmentations per finish',fmt(x.tries/Math.max(model.opening.prefix,model.opening.suffix))+'–'+fmt(x.tries/Math.min(model.opening.prefix,model.opening.suffix))),
        h('p',{class:'fine'},'The initial side split is unknown. The pair chance assumes independent sides, ordinary tiers and one fresh base per Transmutation. These costs are added to the finishing materials above.')):h('span'),
      stat('Median starts',fmt(x.median)),stat('90% finish within',fmt(x.p90)+' starts'),
      x.paired?h('details',{class:'more'},h('summary',null,'What if I double the Exalt?'),
        notice('Experiment only. This assumes two sequential draws without replacement. The actual joint weights are unknown.','warn'),
        h('p',null,'Combine rolls '+x.paired.at+' and '+(x.paired.at+1)+' with one Omen of Greater Exaltation. Use one Exalt and the first roll’s side control. Both hits are required. You lose the option to stop after the first miss.'),
        ...Object.entries(x.paired.spent).map(([mat,v])=>stat(mat+' · hypothetical mean',fmt(v)))):h('span'));
    const walkthrough=h('div',{class:'flow walkthrough'},
      h('p',null,'Roll in this order · '+x.order.map(s=>x.per_side[s]+' for a '+s).join(' → ')+'. If both sides have room, use Sinistral Exaltation for prefixes or Dextral for suffixes. If the other side is full, skip the Omen.'),
      h('p',null,x.spare?'On the first unrelated roll, retry that same side only if every target still fits. A low tier of a needed family ends the attempt. Stop on a second miss.':'Restart on the first miss.'),
      policyWalk(model,x,targets),
      h('details',{class:'more'},h('summary',null,'Average reach and hit rate by roll'),
        x.stages.map((row,i)=>h('p',null,'Roll '+(i+1)+' · '+fmt(100*row.reach)+'% of attempts get here. Of those, '+fmt(100*row.hit)+'% hit a target and '+fmt(100*row.retry)+'% use a spare.'))),
    );
    result.replaceChildren(estimates,walkthrough);
  }
  select.addEventListener('change',show);show();

  return h('details',{class:'pl-analysis loop-costs strategies'},
    h('summary',null,'Compare orbs, roll order and recovery'),
    notice('What-if calculation only. Actual odds are unknown. Starting items are excluded.'+
      (model.owned?' A miss assumes you can replace the current item.':''),'warn'),
    ...model.losses.map(msg=>notice(msg,'warn')),
    h('details',{class:'more'},h('summary',null,'Model assumptions and initial selection'),
      h('p',null,model.assumption+'. Same opening each time. No currency conversion.'),
      h('p',null,'Initial selection maximizes the lower modeled finish rate across the two floor readings · '+fmt(100*low)+(low===high?'':'–'+fmt(100*high))+'%. It may use more scarce materials.'),
      h('p',{class:'fine'},'Greater and Perfect use minimum modifier levels 35 and 50. When every eligible tier of a family is below the floor, compare keeping all tiers versus only its highest. Neither interpretation is confirmed. Each case assumes independent draws from the remaining weighted tiers.'),
      h('div',{class:'links'},model.links.map(source))),
    adaptivePanel(model,targets),h('h3',null,'Compare fixed orders'),select,result);

}

export function craftingLoop(loop,openingTarget){
  if(!loop)return null;
  const container=h('section',{class:'craft-loop flow'});
  const root=loop.root;
  const hasDraw=root!=null;
  const footnote='PoE2DB · '+loop.patch+' · Item level '+loop.ilvl+'. Estimates assume ordinary rolls weighted by eligible tier, removing occupied families. A ≤ value is an optimistic ceiling in that model. Unresolved weights or unknown side chances prevent a point estimate. These are not verified server rates.';
  const incomplete=loop.finish.lo===0 && loop.finish.hi===1;
  if(hasDraw&&!['Bows','Quivers'].includes(loop.slot))container.append(notice('Scenario only. This class uses raw PoE2DB weights without an independent audit.','warn'));
  if(hasDraw)container.append(h('div',{class:'loop-summary'},
    stat('Finish with no misses',chance(loop.finish)),
    !incomplete&&loop.restarts?stat('Mean matching starts per finish',quantity(loop.restarts.attempts)):null,
    h('p',{class:'fine'},'Starting item already in hand. One failed roll ends this attempt. '+(loop.tier_only?'Tier odds only. Your minimum roll can be harder. ':'')+'Estimates use a conditional model.')));
  if(!loop.acquired && loop.setup){
    const a=loop.setup;
    const parts=a.parts||[];
    container.append(h('details',{class:'more'},
      h('summary',null,(a.single?'Rolling the starting modifier · ':'Rolling the starting pair · ')+chance(a.chance)),
      h('p',null,a.single?
        'From a fresh normal base every time, model one Orb of Transmutation per attempt.':
        'From a fresh normal base every time, model one Transmutation and one Augmentation per attempt. The magic pair needs both hits.'),
      parts.length?parts.map(x=>stat(tier(x.target)+' · given a '+x.target.side,chance(x.chance))):
        a.given_side?stat('Target tier · given that side',chance(a.given_side)):null,
      h('p',{class:'fine'},a.single?
        'Assumes the ordinary pool and a fresh normal base on each attempt. No drop odds.':
        'Assumes each side uses the ordinary pool and the second roll takes the other side. No drop odds. This policy spends both orbs every time, even on a bad first roll.'),
      a.attempts && !(a.chance.lo===0&&a.chance.hi===1)?stat(a.single?'Mean bases and Transmutations for one start':'Mean base pairs tried for one start',quantity(a.attempts.attempts)):null,
      loop.from_normal && loop.from_normal.chance.hi<1?stat('Normal base to completed tiers',chance(loop.from_normal.chance)):null,
      loop.from_normal?.cost && loop.from_normal.chance.hi<1?stat(a.single?'Mean fresh bases and Transmutations per finish':'Mean fresh bases and each opening orb per finish',quantity(loop.from_normal.cost.attempts)):null));
  }
  if(loop.opening){
    const e=loop.opening;
    container.append(h('div',{class:'decision-case flow'},h('div',{class:'row'},
      targetLine(openingTarget||{effect:e.effect,side:e.target.side}),odds('Guaranteed')),currencyLine([e.name]),
      h('p',{class:'fine'},e.after_augment?
        'Applied after Orb of Augmentation hits. Conditional on a legal Essence start. Keep the existing modifiers. The exact values can vary. Confirm the new line before continuing.':
        'Conditional on a legal Essence start. Keep the existing modifiers. The exact values can vary. Confirm the new line before continuing.')));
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
      area.append(h('div',{class:'row'},h('h3',null,'Roll '+n.step+' · choose your hit'),odds(chance(n.hit))),h('p',{class:'fine'},occ.prefix+' prefix'+(occ.prefix===1?'':'es')+' · '+occ.suffix+' suffix'+(occ.suffix===1?'':'es')+' before this roll. '+(n.sides.length>1?'The side can vary. Odds below are conditional on that side.':'The side is fixed. The modifier is random.')),
        h('h4',null,'Which modifier did you hit?'));
      for(const s of n.sides){
        area.append(h('div',{class:'loop-side'},s.side+' · '+chance(s.hit)+' to hit a target on this side'));
        if(!s.targets.length)area.append(h('p',null,'No target remains on this side. Stop and check the item.'));
        for(const t of s.targets){
          const jump=action(null,null,()=>{trail.push(id);draw(t.next);area.querySelector('button')?.focus({preventScroll:true});},'choice hit-target');
          jump.append(targetLine(t,{minimum:true}),h('strong',null,chance(t.chance)+' →'));
          area.append(jump);
        }
        area.append(h('p',{class:'fine'},s.spare>0?
          'Other '+s.side+' family? There is spare room. Paste the result to check whether you can continue.':
          'Other '+s.side+' family? The remaining targets no longer fit by addition alone. Keep this item and compare a fresh start.'));
      }
      area.append(currencyLine([...n.materials].reverse()));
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
