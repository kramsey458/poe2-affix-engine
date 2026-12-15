// The visible route uses the same targets and branch IDs as the detailed model.
import {action, h, icon, sideName} from './dom.js';
import {chance, magicPair} from './decisions.js';
import {currencyLine, odds, rule, step, targetLine} from './step-view.js';
import {illustration} from './art.js';

export function affixGroup(side,rows,limit){
  return h('section',{class:'group-'+side},
    h('div',{class:'row group-head'},h('h3',null,icon('gem'),sideName(side)+'es'),
      h('span',{class:'count'},limit?rows.length+' / '+limit:String(rows.length))),rows);
}

// A tooltip can fit more than one named tier. Surface the ambiguous line itself.
function alternativeTiers(item,mod){
  if(!item?.complete||item.readings.length<2)return null;
  const labels=new Set();
  for(const reading of item.readings){
    const other=reading.find(x=>x.family===mod.family&&x.side===mod.side&&x.level!==mod.level);
    if(other?.tier)labels.add('T'+other.tier+' · '+other.name);
  }
  return labels.size?h('p',{class:'other-tiers'},'Also fits '+[...labels].join(' / ')):null;
}

export function matchedItem(data,r,edit){
  const item=data.reconstruction;
  const mods=r.source_mods||item?.readings?.[0]||[];
  const result=h('div',{class:'matched flow'});
  if(item){
    result.append(h('div',{class:'base-hero'},illustration(item.slot),
      h('div',{class:'hero-copy'},h('div',{class:'eyebrow'},item.rarity+' item'),
        h('h2',null,item.base),h('p',null,item.slot.replaceAll('_',' '),h('span',{class:'dot'},'·'),'Item level '+item.level),
        action('Edit paste','edit',edit,'glass'))));
  }
  if(mods.length)result.append(h('div',{class:'goals shell'},
    h('div',{class:'row'},h('h2',null,r.substitution?'Alternative modifiers':'Matched modifiers'),
      h('span',{class:'fine'},item?.complete?mods.length+' matched':'Check reading')),
    ['P','S'].map(side=>{
      const rows=mods.filter(m=>m.side===side).map(m=>h('div',{class:'read-mod'},
        h('div',{class:'affix-meta'},m.tier?h('b',{class:'tier-tag'},'T'+m.tier):null,m.name,
          m.tags.map(t=>h('span',{class:'source-tag'},t))),
        m.lines.map(line=>h('p',null,line)),alternativeTiers(item,m)));
      return rows.length?affixGroup(side,rows):null;
    })));
  return result;
}

const title=text=>h('h3',null,text);
const hint=text=>text?h('p',{class:'step-hint'},text):null;
const before=text=>rule('First',text);
const hit=text=>rule('Hit',text,'hit');
const miss=text=>rule('Miss',text,'miss');
const stop=text=>rule('Stop',text,'miss');
const keep=text=>rule('Keep',text,'hit');
const required=(m,r)=>targetLine(m,{minimum:true,floor:r.minimums?.[m.family]});
const lines=list=>h('div',{class:'line-stack'},list);
const goAgain=fn=>action('Continue from my result','rotate',fn,'subtle replan-link');
const sideWord=side=>sideName(side).toLowerCase();
const sourceTarget=m=>targetLine(m,{source:true});
const ordinaryTarget=m=>sourceTarget({...m,tags:m.tags?.filter(tag=>tag!=='fractured')});
const startOdds=()=>odds(null,'Acquisition odds');

function opening(r){
  const {outline:o,loop}=r;
  const label=o.rarity+' '+o.base+(o.ilvl?' · item level '+o.ilvl:'');
  const goals=loop?.start||o.starting_targets||[];
  if(o.owned){
    return step(1,title('Keep your '+label),null,
      h('ul',{class:'kept-stats'},o.start.map(line=>h('li',null,line))),
      goals.length?h('details',{class:'basis'},h('summary',null,'Target tiers already covered'),
        lines(goals.map(m=>required(m,r)))):null);
  }
  return step(1,lines(goals.length?goals.map(m=>required(m,r)):o.start.map(title)),startOdds(),
    rule('Find',label[0].toUpperCase()+label.slice(1)+(goals.length>1?' with both modifiers together.':'.'),'hit'),
    loop?.setup?h('details',{class:'basis'},h('summary',null,'Roll both tiers from normal · '+chance(loop.setup.chance)),
      currencyLine(['Orb of Transmutation','Orb of Augmentation']),
      hint('Separate cost per fresh base. This model spends both orbs each attempt. Keep only the pair.')):null);
}

function focusRoll(rolls){
  const current=rolls.lastElementChild;
  current.tabIndex=-1;
  current.focus({preventScroll:true});
  current.scrollIntoView({block:'nearest'});
}

function pickHit(target,r,node,choose){
  const conditional=node.sides.length>1;
  const pick=action(null,null,choose,'roll-choice');
  pick.append(required(target,r));
  if(conditional||node.sides.some(s=>s.targets.length>1)){
    pick.append(h('span',{class:'conditional'},chance(target.chance),
      conditional?h('small',null,'If '+target.side):null));
  }
  pick.append(icon('next'));
  pick.title='Record a hit on '+target.tier+' or better';
  return pick;
}

export function designSteps(r,replan){
  const {outline:o,loop}=r;
  const road=h('div',{class:'road'},opening(r));
  let number=2;
  if(o.via){
    const t=o.opening_target||loop?.opening?.target;
    const floor=r.minimums?.[loop?.opening?.target.family];
    road.append(step(number++,t?targetLine(t,{floor}):title(o.added),odds('Fixed tier'),
      before('Check that the crafted slot is free.'),currencyLine([o.via]),
      hit('Keep the starting lines. Check the new rare item.'),stop('If the roll falls short.')));
  }
  if(!o.random.length){
    if(!o.via)road.append(step(number,title('Target reached'),null,keep('Check exact values. No additions needed.')));
    return road;
  }
  if(loop?.root==null){
    road.append(step(number,lines(o.random.map(title)),odds(null),hint(o.order.join(' → ')),
      miss('Stop and check the result.'),goAgain(replan)));
    return road;
  }
  const rolls=h('div',{class:'rolls'});
  const path=[];
  function draw(id,move=false){
    const history=path.map(({node,target},i)=>step(number+i,required(target,r),
      action('Change hit','rotate',()=>{path.length=i;draw(node.id,true);},'subtle'),
      currencyLine([...node.materials].reverse()),hit('Recorded. Check the next roll.')));
    rolls.replaceChildren(...history);
    if(id==null){
      rolls.append(step(number+path.length,title('All target tiers reached'),null,
        keep('Check exact values before you stop.'),goAgain(replan)));
    }else{
      const node=loop.nodes[id];
      const targets=node.sides.flatMap(s=>s.targets);
      const split=node.sides.length>1;
      const multi=targets.length>1;
      const next=node.remaining.filter(t=>!targets.some(x=>x.family===t.family));
      const choose=target=>{path.push({node,target});draw(target.next,true);};
      const single=!split&&!multi&&targets.length===1;
      const left=node.remaining.length;
      const group=single?required(targets[0],r):title(multi?'Hit any one of these modifiers':'Hit the required modifier');
      const picks=single?null:targets.map(t=>pickHit(t,r,node,()=>choose(t)));
      const basis=multi?'Any target':null;
      const rate=chance(node.hit);
      const meaning=basis?(rate.startsWith('≤')?'Any hit · bound':rate==='Odds unknown'?'Any hit chance':'Any hit · model'):null;
      const failure=node.sides.some(s=>s.spare>0)?'Stop and replan. A lower tier can block the family.':'Stop. An unwanted modifier leaves too few slots.';
      rolls.append(step(number+path.length,group,odds(rate,meaning),picks,
        split?hint('Either side can roll. Each row shows the chance given that side.'):null,
        currencyLine([...node.materials].reverse()),
        hit((single?'Check the tier and values.':'Select the modifier you rolled.')+(left>1?' '+(left-1)+' more '+(left===2?'hit':'hits')+' needed.':'')),
        miss(failure),
        next.length?h('div',{class:'later'},hint('Still needed on a later roll'),lines(next.map(t=>required(t,r)))):null,
        h('div',{class:'branch-actions'},single?action('I hit this tier','check',()=>choose(targets[0]),'roll-choice confirm-hit'):null,goAgain(replan))));
    }
    if(move)focusRoll(rolls);
  }
  draw(loop.root);
  road.append(rolls);
  return road;
}

function sourceStart(r){
  const info=r.start_info;
  if(!info)return step(1,title(r.start),null);
  const {rarity,base,level,targets,disposable}=info;
  const label=rarity+' '+base+' · item level '+level;
  const checks=disposable?'Exactly one disposable '+sideWord(disposable)+' outside all target families. No prior craft.':
    targets.length>1?'Find these modifiers together.':null;
  return step(1,targets.length?lines(targets.map(ordinaryTarget)):title(label),startOdds(),
    r.title.startsWith('Possible base')?hint(r.title):null,
    info.conversion?hint('At the Runeforging bench, convert '+info.conversion.base+' at item level '+level+'. Verify the result.'):null,
    info.conversion?currencyLine({Verisium:info.conversion.verisium}):null,
    targets.length?rule('Find',label,'hit'):null,
    before(checks));
}

function sourceAction(r,s,index){
  const number=index+2;
  const a=r.actions?.find(x=>x.step===index+1);
  const entry=r.ledger?.steps.find(x=>x.step===index+1);
  if(!a||a.kind==='check')return step(number,title('Check before continuing'),null,hint(s));
  if(a.kind==='separate')return step(number,title('Check implicits and sockets'),null,
    h('ul',{class:'kept-stats'},a.lines.map(line=>h('li',null,line))),
    hint('Acquisition and activation are outside the affix cost.'));
  if(a.kind==='retry')return step(number,title('Optional retry at the Well of Souls'),odds(null,'Reveal odds'),
    lines(a.targets.map(sourceTarget)),
    before('Extra costs only. If no option works, confirm a disposable choice.'),
    rule('Remove','Target only the desecrated line.'),
    currencyLine(['Omen of Light','Orb of Annulment']),
    rule('Retry','Confirm the slot reopened, then repeat step '+(number-1)+'.','hit'),
    stop('Never use a plain annulment here.'));
  const target=a.targets[0];
  const side=target&&sideWord(target.side);
  const fixed=entry?.chance?.lo===1;
  const price=entry?.materials||a.materials;
  const pair=r.magic_pair&&['transmute','augment'].includes(a.kind)?r.magic_pair:null;
  const tag=pair?(a.kind==='transmute'?odds(chance(pair.reach),'Either first hit'):null):
    fixed?odds('Fixed tier'):odds(chance(entry?.chance),a.kind==='well'?'Reveal odds':null);
  const detail=entry?h('details',{class:'basis'},
    h('summary',null,entry.given_side?chance(entry.given_side)+' if '+side+' · side chance unknown':'Chance details'),
    hint(entry.basis)):null;
  const after=a.after?' · '+a.after:'';
  let first,success,failure,extra;
  switch(a.kind){
    case 'transmute':
      first=a.targets.length>1?'Either named tier can land first.':null;
      success=a.targets.length>1?'Keep this tier and roll for the other one.':'Check exact values and stop.';
      failure='Start again on a fresh normal base.';
      break;
    case 'augment':
      first='Only the missing tier on the empty side counts.';
      success='Check both rolls and stop.';
      failure='Restart with a fresh normal base.';
      break;
    case 'regal':
      success='Keep the new rare item'+after+'.';
      failure='Replan if another target lands. Otherwise stop.';
      break;
    case 'reserved_regal':
      success='Keep the rare item with just one disposable '+sideWord(a.reserved)+'.';
      failure='Stop on any other tier or side. Do not use the Essence.';
      break;
    case 'exchange':
      first='Exactly one removable '+sideWord(a.reserved)+', disposable. Free crafted slot and no family conflict.';
      success='Replace only that '+sideWord(a.reserved)+after+'.';
      failure='Stop if another line is at risk or the result differs.';
      break;
    case 'essence':
      first='Use on the magic start with the crafted slot free.';
      success='Keep the original lines'+after+'. Check the exact roll.';
      failure='Stop if the new line differs.';
      break;
    case 'exalt':
      success='Keep this tier'+after+'.';
      failure='Stop. A different tier can block the family.';
      break;
    case 'well':
      first='Leave the '+side+' slot open for the bone.';
      extra=h('div',null,
        h('div',{class:'optional-spend'},
          rule('Optional','For one reroll, activate before revealing. Excluded from route cost.'),
          currencyLine(['Omen of Abyssal Echoes'])),
        rule('Reveal','At the Well of Souls, look for the named tier.'));
      success='Choose it'+after+'.';
      failure='Reroll once if Echoes was active. If still absent, stop or see step '+(number+1)+'.';
      break;
    case 'fracture':
      first='Use a spare with at least four confirmed fracturable modifiers.';
      success='Confirm this modifier is locked.';
      failure='Stop if a different line locks.';
      break;
    case 'bloodmark':
      first='Unfractured rare, reserved disposable suffix, no other mark. Reforge once.';
      success='Confirm the new suffix fractured.';
      failure='Restart on a fresh base.';
      break;
    case 'replace_all':
      first='Destructive. Replaces every explicit modifier and corrupts the base.';
      success='Reveal the entire set at the Well of Souls. Match every tier.';
      failure='Start over with another base.';
      break;
    case 'upgrade_mark':
      first='Mark '+a.precursor.name+' · '+a.precursor.effect+' on an unfractured rare.';
      extra=hint('Wait for all marks before reforging.');
      break;
    case 'reforge':
      first='After placing all marks, Reforge once.';
      success='Verify every upgraded and retained line.';
      failure='Stop. Fracture prevents another pass.';
      break;
    default:
      extra=hint(s);
  }
  const display=['regal','reserved_regal','exalt'].includes(a.kind)?ordinaryTarget:sourceTarget;
  const goals=a.targets.map(m=>pair?h('div',null,display(m),
    hint(chance(pair.parts[m.side])+' if rolling a '+sideWord(m.side))):display(m));
  return step(number,lines(goals),tag,
    entry?.given_side?detail:null,before(first),currencyLine(price),extra,hit(success),miss(failure),
    entry?.given_side?null:detail);
}

export function sourceSteps(r){
  const road=h('div',{class:'road'},sourceStart(r));
  r.steps.forEach((s,i)=>road.append(sourceAction(r,s,i)));
  if(r.magic_pair)road.append(magicPair(r.magic_pair));
  return road;
}

// No probability model for experimental removals. Follow only confirmed hits.
export function recoverySteps(r,replan){
  const road=h('div',{class:'road'});
  const x=r.replacement;
  const y=r.removal;
  const side=sideWord((x||y).side);
  let remaining,actions;
  if(y){
    remaining=y.missing;
    actions=y.actions.map(([orb,direction])=>({
      side:direction,materials:[direction?'Omen of '+(direction==='P'?'Sinistral':'Dextral')+' Exaltation':null,orb]
    }));
    road.append(step(1,title('Remove the low '+side+' blocking this target'),null,
      required(y.target,r),before('Only one removable '+side+'. Stop if you want to keep it.'),
      currencyLine([y.omen,'Orb of Annulment']),
      hit('Confirm '+y.after.P+' prefixes and '+y.after.S+' suffixes before rolling.'),
      stop('If any other line changes.')));
  }else{
    const label=(x.magic?'Magic ':'Rare ')+x.base+' · item level '+x.level;
    road.append(step(1,x.kept.length?lines(x.kept.map(m=>required(m,r))):title(label),x.owned?null:startOdds(),
      x.kept.length?rule(x.owned?'Keep':'Find',label,'hit'):null,
      before('No crafts, marks or fractures. Only one extra line, a disposable '+side+(x.owned?': ':' such as ')+x.disposable+'.')));
    remaining=x.remaining||[];
    actions=remaining.map((_,i)=>({materials:i===0&&x.magic?['Regal Orb']:[x.directed,'Exalted Orb']}));
  }
  const rolls=h('div',{class:'rolls'});
  road.append(rolls);
  const history=[];
  function draw(move=false){
    const i=history.length;
    const pending=remaining.filter(m=>!history.includes(m));
    rolls.replaceChildren(...history.map((m,k)=>step(k+2,required(m,r),
      action('Change hit','rotate',()=>{history.length=k;draw(true);},'subtle'),
      currencyLine(actions[k].materials),hit('Recorded.'))));
    if(actions[i]){
      const choices=pending.filter(m=>!actions[i].side||m.side===actions[i].side);
      const single=choices.length===1;
      const choose=m=>{history.push(m);draw(true);};
      const picks=choices.map(m=>{
        const pick=action(null,null,()=>choose(m),'roll-choice');
        pick.append(required(m,r),icon('next'));
        return pick;
      });
      rolls.append(step(i+2,single?required(choices[0],r):title('Hit any one of these modifiers'),odds(null),
        single?null:picks,currencyLine(actions[i].materials),
        hit(single?'Check the tier and values.':'Select the modifier you rolled.'),
        miss(x?'Stop. Keep the partial item and save the finishing pair.':'Stop and replan before spending more.'),
        h('div',{class:'branch-actions'},single?action('I hit this tier','check',()=>choose(choices[0]),'roll-choice confirm-hit'):null,goAgain(replan))));
    }else if(x){
      rolls.append(step(i+2,targetLine(x.target),odds(null,'Unverified'),
        before('Rare item. Only one removable '+side+', no target family conflict and no crafted line.'),
        currencyLine([x.omen,x.essence]),hit('Check the new roll and all retained lines. Stop here.'),
        stop('If any other line is at risk.')));
    }else rolls.append(step(i+2,title('All target tiers reached'),null,keep('Check exact values before you stop.')));
    if(move)focusRoll(rolls);
  }
  draw();
  return road;
}
