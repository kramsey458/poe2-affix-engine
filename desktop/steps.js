// The visible route uses the same targets and branch IDs as the detailed model.
import {action, h, icon, notice, sideName} from './dom.js';
import {chance, magicPair} from './decisions.js';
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

// Unit ranges should wrap as one token, including decimal values.
export function statText(text){
  return text.split(/([+-]?\([\d.]+[—–-][\d.]+\)%?)/g).map((x,i)=>i%2?h('span',{class:'range'},x):x);
}

const words={prefix:'P',suffix:'S'};
function effect(text,side,rank){
  return h('div',{class:'effect-line'+(side?' group-'+words[side]:'')},
    side?h('span',{class:'affix-role'},icon('gem'),rank?'T'+rank+(rank>1?'+':''):side):icon('gem'),h('span',null,statText(text)));
}
const hint=s=>s?h('p',{class:'step-hint'},s):null;
const miss=s=>s?h('p',{class:'miss'},icon('caution'),h('span',null,s)):null;
const badge=(text,kind='')=>h('span',{class:'step-badge '+kind},kind==='roll'?icon('dice'):null,text);
function stage(no,title,tag,...body){
  return h('section',{class:'stage'},h('span',{class:'bullet'},no),
    h('div',{class:'step-copy'},h('div',{class:'step-cap'},h('h3',null,title),tag),body));
}
function actionName(names){
  const material=names.at(-1);
  const article=/ Orb$/.test(material)?(/^[AEIOU]/.test(material)?'an ':'a '):'';
  const first=names.length>1?'Activate '+names.slice(0,-1).join(' + ')+', then use ':'Use ';
  return first+article+material;
}

export function designSteps(r,replan){
  const {outline:o,loop}=r;
  const road=h('div',{class:'road'});
  let number=1;
  road.append(stage(number++,o.owned?'Keep your existing modifiers':'Find a '+o.rarity+' '+o.base,
    badge(o.owned?'Owned':'Starting item'),
    hint(o.owned?'Confirm these lines before continuing.':o.start.length>1?'Both modifiers must be on the same item at these tiers or better.':'Start with the required tier or better.'),
    o.start.length?o.start.map(line=>{
      const t=loop?.start.find(x=>x.effect===line);
      return effect(line,t?.side,t?.rank);
    }):hint(r.start)));
  if(o.via)road.append(stage(number++,'Apply '+o.via,badge('Fixed tier','fixed'),
    effect(o.added,loop?.opening?.target.side),hint('Keep the starting modifiers. Check the new rare item and its exact roll.')));
  if(!o.random.length){
    if(!o.via)road.append(stage(number,'Target reached',null,hint('No further additions needed.')));
    return road;
  }
  if(loop?.root==null){
    road.append(stage(number,'Roll for the remaining modifiers',badge('Odds unknown'),
      hint(o.order.join(' → ')),o.random.map(line=>effect(line)),miss('Stop on a miss and check the result.')));
    return road;
  }

  // A branch belongs only to this view of this route. Changing targets or route resets it.
  const rolls=h('div',{class:'rolls'});
  const path=[];
  function draw(id,move=false){
    const history=path.map(({node,target},i)=>stage(number+i,actionName([...node.materials].reverse()),
      action('Change hit','rotate',()=>{path.length=i;draw(node.id,true);},'subtle'),
      effect(target.effect,target.side,target.rank)));
    rolls.replaceChildren(...history);
    if(id==null){
      rolls.append(stage(number+path.length,'All target tiers reached',badge('Done','fixed'),
        hint('Check the actual values before you stop.'),action('Continue from my result','rotate',replan,'subtle replan-link')));
    }else{
      const node=loop.nodes[id];
      const targets=node.sides.flatMap(s=>s.targets);
      const split=node.sides.length>1;
      const rollsLeft=node.remaining.length;
      const text=split?'Either side can roll. Select a hit to update the remaining steps.':
        'Check the new '+node.sides[0].side+'. Select a hit to continue.';
      const choices=targets.map(t=>{
        const pick=action(null,null,()=>{path.push({node,target:t});draw(t.next,true);},'roll-choice');
        pick.append(effect(t.effect,t.side,t.rank));
        if(split||targets.length>1)pick.append(h('span',{class:'conditional'},(split?'If '+t.side+' · ':'')+chance(t.chance)));
        pick.append(icon('next'));
        pick.title='Record this hit · '+t.tier+' or better';
        return pick;
      });
      const next=node.remaining.filter(t=>!targets.some(x=>x.family===t.family));
      const extra=next.length?h('div',{class:'later'},h('p',null,'Still needed after this roll'),next.map(t=>effect(t.effect,t.side,t.rank))):null;
      const heading=stage(number+path.length,actionName([...node.materials].reverse()),
        badge(chance(node.hit),'roll'),
        hint((rollsLeft>1?rollsLeft+' hits needed. ':'')+text),choices,extra,
        miss('On a miss, stop. A lower tier can block the modifier.'),
        action('Continue from my result','rotate',replan,'subtle replan-link'));
      rolls.append(heading);
    }
    if(move){
      const current=rolls.lastElementChild;
      current.tabIndex=-1;
      current.focus({preventScroll:true});
      current.scrollIntoView({block:'nearest'});
    }
  }
  draw(loop.root);
  road.append(rolls);
  return road;
}

// Split known engine sentences only. Unrecognized instructions stay intact, including decimals.
// The original wording and all evidence remain available in the route notes.
function sourceStep(r,s,index){
  const entry=r.ledger?.steps.find(x=>x.step===index+1);
  const rate=entry?.chance;
  const tag=entry?(rate?.lo===1?badge('Fixed if legal','fixed'):badge(chance(rate),'roll')):null;
  const mats=Object.keys(entry?.materials||{});
  const lines=s.split(/\. (?=[A-Z])/);
  const target=r.source_mods.find(m=>s.includes(m.name+' · '+m.effect)||m.tags.includes('crafted')&&s.includes(m.effect)&&s.includes(m.name));
  const detail=entry?h('details',{class:'basis'},h('summary',null,'Chance details'),
    hint(entry.given_side?'Given the correct side · '+chance(entry.given_side):''),hint(entry.basis)):null;
  let title,goal;
  if(target&&mats.length&&lines.some(x=>x.includes(target.effect))&&/^(Regal for |Use a Regal Orb|Apply |Check for exactly one removable |Activate Omen of |use an Exalted Orb|The opposite side is full)/.test(s)){
    title=actionName(mats);
    const bone=s.includes('At the Well of Souls');
    if(bone){
      title+=' and reveal at the Well of Souls';
      if(lines[0].startsWith('Activate '+mats[0]))lines.shift();
    }
    goal=effect((target.name===mats.at(-1)?'':target.name+' · ')+target.effect,target.side==='P'?'prefix':'suffix');
    lines.splice(lines.findIndex(x=>x.includes(target.effect)),1);
    if(lines[0]==='Use a Regal Orb'||lines[0]==='Apply '+mats[0]+' to the magic start')lines.shift();
    if(bone){
      const use=lines.findIndex(x=>x.startsWith('Use '+mats.at(-1)));
      if(use>=0)lines[use]=lines[use].replace('Use '+mats.at(-1)+' for the open ','Open slot · ');
    }
  }else if(s.startsWith('Check implicits and socket effects separately · ')){
    title='Check implicits and socket effects';
    goal=h('ul',{class:'separate'},lines.shift().split(' · ').slice(1).join(' · ').split(' / ').map(x=>h('li',null,x)));
  }else{
    title=lines.shift();
  }
  if(s.startsWith('Optional retry loop.')){
    return [title,null,h('ol',{class:'separate'},lines.map(x=>h('li',null,x.endsWith('.')?x:x+'.')))];
  }
  if(s.startsWith('Transmute. Keep only a hit on ')){
    return [title,tag,hint(r.source_mods.length>1?'Keep a hit on either target.':'Keep only the target tier.'),
      r.source_mods.map(m=>effect(m.name+' · '+m.effect,m.side==='P'?'prefix':'suffix')),
      miss('On a miss, try a fresh base.'),detail];
  }
  const conditions=[],failures=[];
  for(const line of lines){
    const text=line.endsWith('.')?line:line+'.';
    (/^(Stop|Never|If |Otherwise|A miss|A second|A different|An unwanted)/.test(line)?failures:conditions).push(text);
  }
  return [title,tag,goal,hint(conditions.join(' ')),miss(failures.join(' ')),detail];
}

export function sourceSteps(r){
  const road=h('div',{class:'road'});
  let number=1;
  if(Object.keys(r.materials).length){
    const [title,...lines]=r.start.split(/\. (?=[A-Z])/);
    const mods=r.source_mods.filter(m=>lines.join(' ').includes(m.name+' · '+m.effect));
    const show=mods.length&&/^(Magic|Rare) /.test(title)&&/^(Keep |Find together · )/.test(lines[0]);
    // Keep placeholder families visible on routes that also require a disposable slot.
    if(show&&!lines[0].includes('Replaceable '))lines.shift();
    road.append(stage(number++,title,badge('Starting item'),
      show?mods.map(m=>effect(m.name+' · '+m.effect,m.side==='P'?'prefix':'suffix')):null,
      hint(lines.join('. '))));
  }else road.append(notice(r.start));
  for(const [i,s] of r.steps.entries())road.append(stage(number++,...sourceStep(r,s,i)));
  if(r.magic_pair)road.append(magicPair(r.magic_pair));
  return road;
}
