// The visible route uses the same targets and branch IDs as the detailed model.
import {action, h, icon, notice, sideName} from './dom.js';
import {chance, magicPair} from './decisions.js';
import {currencyLine, odds, rule, step, targetLine, statText} from './step-view.js';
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

// Keep the pasted values intact. Tier ranks count down towards the best tier (T1).
const settings=row=>[...row.options].sort((a,b)=>a.tier-b.tier);
const allowed=tier=>'T'+tier+(tier===1?'':' or better');
const tierChoice=opt=>'T'+opt.tier+' · '+opt.name+' · '+opt.effect;
const flexKey=(el,key)=>{el.dataset.flexKey=key;return el;};

function tierControls(flex,change){
  const editable=flex.rows.filter(row=>row.options.length);
  const bulk=(label,key,choices)=>flexKey(action(label,null,()=>change(choices,key),'tier-preset'),key);
  const original={},lower={};
  for(const row of editable){
    const current=row.selected??row.original;
    if(row.source!=='essence')original[row.index]=row.original;
    lower[row.index]=settings(row).find(t=>t.tier>current)?.tier??row.selected;
  }
  const reset=flexKey(action('Reset exact','rotate',()=>change({},'reset'),'subtle'),'reset');
  const relax=bulk('Lower all by 1','lower',lower);
  relax.title='Move each target to the next available lower tier or Essence grade.';
  relax.disabled=!editable.some(row=>lower[row.index]>(row.selected??row.original));
  return h('div',{class:'tier-tools'},
    h('div',{class:'row'},h('h2',null,icon('target'),'Tier minimums'),reset),
    h('p',{class:'fine'},'T1 is strongest. Change what counts as a hit on this route.'),
    h('div',{class:'tier-presets'},bulk('Original or better','original',original),relax),
    h('p',{class:'tier-status',role:'status'}),
    h('div',{class:'row tier-columns'},'Pasted modifiers',h('span',null,'Accept')));
}

function tierSetting(m,row,change,number){
  if(!row?.options.length){
    const reason=row?.reason||'This source requires its original modifier.';
    if(number)return h('span',{class:'fixed-aim',title:reason},icon('target'),'Fixed source');
    return h('details',{class:'locked-tier'},h('summary',{title:reason},'Fixed source'),h('p',null,reason));
  }
  const essence=row.source==='essence';
  const key=(number?'aim-'+number+'-':'tier-')+row.index;
  const select=flexKey(h('select',{'aria-label':(number?'Aim for · step '+number+' · ':'Minimum tier for ')+m.name,
    class:'tier-select'+(row.selected!=null?' changed':''),
    onchange:e=>change({[row.index]:e.target.value?Number(e.target.value):null},key,true)},
    h('option',{value:''},'T'+row.original+' only'+(number?' · '+m.name+' (pasted)':'')),
    settings(row).filter(opt=>!essence||opt.tier!==row.original||row.selected===row.original).map(opt=>
      h('option',{value:String(opt.tier),title:tierChoice(opt),selected:row.selected===opt.tier},
        (essence?'T'+opt.tier+' fixed':'T'+opt.tier+' or better')+(number?' · '+opt.name:'')))),key);
  return number?h('label',{class:'aim-tier'},icon('target'),'Aim for',select):select;
}

export function tierSuggestion(r,change){
  const pick=r.flex?.suggestion;
  if(!pick)return null;
  const row=r.flex.rows.find(x=>x.index===pick.index);
  const opt=row&&settings(row).find(t=>t.tier===pick.tier);
  if(!opt)return null;
  const mod=row.options.find(t=>t.tier===(row.selected??row.original));
  return h('div',{class:'tier-suggestion'},
    h('h3',null,icon('trend'),'Suggested change · step '+(pick.step+1)),
    h('p',null,'T'+mod.tier+' '+mod.name+' → T'+opt.tier+' '+opt.name),
    h('strong',null,statText(opt.effect)),
    h('p',{class:'fine'},Number(pick.factor.toPrecision(3))+'× the accepted model weight on this step only.'),
    flexKey(action('Accept '+allowed(opt.tier),'check',()=>change({[pick.index]:pick.tier},'suggest',true),'full'),'suggest'));
}

export function matchedItem(data,r,edit,change){
  const item=data.reconstruction;
  const mods=r.source_mods||item?.readings?.[0]||[];
  const result=h('div',{class:'matched flow'});
  if(item){
    result.append(h('div',{class:'base-hero'},illustration(item.slot),
      h('div',{class:'hero-copy'},h('div',{class:'eyebrow'},item.rarity+' item'),
        h('h2',null,item.base),h('p',null,item.slot.replaceAll('_',' '),h('span',{class:'dot'},'·'),'Item level '+item.level),
        action('Edit paste','edit',edit,'glass'))));
  }
  const flex=r.flex?.rows.some(row=>row.options.length)?r.flex:null;
  if(mods.length)result.append(h('div',{class:'goals shell'+(flex?' tier-editor':'')},
    flex?tierControls(flex,change):h('div',{class:'row'},h('h2',null,r.substitution?'Alternative modifiers':'Matched modifiers'),
      h('span',{class:'fine'},item?.complete?mods.length+' matched':'Check reading')),
    ['P','S'].map(side=>{
      const rows=mods.flatMap((m,index)=>{
        if(m.side!==side)return [];
        const row=flex?.rows.find(x=>x.index===index);
        const changed=row?.options.find(opt=>opt.tier===row.selected&&opt.tier!==row.original);
        return h('div',{class:'read-mod'},
          h('div',{class:'pasted-lines'},h('div',{class:'affix-meta'},m.tier?h('b',{class:'tier-tag'},'T'+m.tier):null,m.name,
            m.tags.map(t=>h('span',{class:'source-tag'},t))),
            m.lines.map(line=>h('p',null,line)),
            m.origin?h('p',{class:'origin'},m.origin):null,
            m.legacy?h('p',{class:'origin'},m.legacy.text):null,alternativeTiers(item,m)),
          flex?tierSetting(m,row,change):null,
          changed?h('p',{class:'accepted-line'},icon('arrow'),h('span',null,changed.name+' · ',statText(changed.effect))):null);
      });
      return rows.length?affixGroup(side,rows):null;
    })));
  if(data.made?.length)result.append(madeParts(data.made));
  return result;
}

// Base, sockets, quality and final state: the parts of the item that are not affixes.
function madeParts(rows){
  return h('div',{class:'goals shell made'},h('div',{class:'row'},h('h2',null,'Base, sockets and quality')),
    rows.map(row=>h('div',{class:'read-mod'},
      h('div',{class:'affix-meta'},row.part),
      row.shows.map(line=>h('p',null,line)),
      h('p',{class:'origin'},row.how))));
}

// Several statements of one kind share one box.
export function checkList(heading,lines){
  if(!lines.length)return null;
  if(lines.length===1)return notice(lines[0],'warn');
  return h('div',{class:'notice notice-warn check-list'},h('b',null,heading),h('ul',null,lines.map(line=>h('li',null,line))));
}

// One provenance block, one list of real blockers, one folded list of remarks. Never a box per message.
export function readingNotes(data,r){
  // A partial route names its unread line itself. Do not say it twice.
  const blockers=[...new Set([...(data.warnings||[]).filter(w=>!(r?.partial&&w.startsWith('Unmatched stats'))),...(r?.gaps||[])])];
  const notes=data.notes||[];
  const out=[];
  if(data.era){
    const changes=data.era.changes||[];
    out.push(h('section',{class:'provenance flow'},h('h3',null,data.era.title||'Made before patch 1.0.0'),
      h('p',null,data.era.note),
      h('p',{class:'fine'},'No odds are shown. The 1.0.0b weights do not describe the pre-1.0 pools.'),
      changes.length?h('details',{class:'more'},h('summary',null,'What 1.0.0b changed ('+changes.length+')'),
        h('ul',null,changes.map(line=>h('li',null,line)))):null));
  }
  if(blockers.length)out.push(checkList('Check '+blockers.length+' things before you rely on this',blockers));
  if(notes.length)out.push(h('details',{class:'more reading-notes'},
    h('summary',null,notes.length===1?'1 reading note':notes.length+' reading notes'),notes.map(line=>h('p',null,line))));
  return out;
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
const sourceTarget=m=>targetLine(m,{source:true,minimum:m.minimum&&m.pool!=='essence'});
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
  const suffix=goals.length>1?' with both modifiers together.':goals.length===1?' with this modifier.':'.';
  return step(1,lines(goals.length?goals.map(m=>required(m,r)):o.start.map(title)),startOdds(),
    rule('Find',label[0].toUpperCase()+label.slice(1)+suffix,'hit'),
    loop?.setup?h('details',{class:'basis'},
      h('summary',null,(loop.setup.single?'Roll this tier from normal · ':'Roll both tiers from normal · ')+chance(loop.setup.chance)),
      currencyLine(loop.setup.single?['Orb of Transmutation']:['Orb of Transmutation','Orb of Augmentation']),
      hint(loop.setup.single?
        'Transmute a fresh normal base (side-conditional chance: '+chance(loop.setup.given_side)+'). Keep this modifier and move to Step 2.':
        'Separate cost per fresh base. This model spends both orbs each attempt. Keep only the pair.')):null);
}

function focusRoll(rolls,target){
  const current=target||rolls.lastElementChild;
  if(!current)return;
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

function brickRisk(risk){
  if(!risk)return null;
  const label=risk.brick?chance(risk.brick):null;
  return h('div',{class:'brick-risk'},
    h('div',{class:'row'},h('strong',null,icon('caution'),risk.head||'Bricks this path'),label?h('b',null,label):null),
    h('p',null,risk.text),
    risk.replan?.hi>0?h('p',{class:'spare-odds'},'Spare slot · '+chance(risk.replan)+' for an unrelated roll that still leaves room. Replan.'):null);
}
const addRisk=n=>brickRisk({...n,text:'A weak tier blocks its family. A wrong stat in a required slot leaves too little room. Existing affixes stay on the item.'});
const sourceRisk=(a,e)=>{
  if(e?.brick)return brickRisk({brick:e.brick,text:a.kind==='reserved_regal'?
    'Another line on the removal side breaks the forced swap. A wrong tier or a full side can also block this order. Keep the item and reassess.':
    'A needed family at the wrong tier or a lost slot blocks this order. Another useful hit may allow a different order. Existing lines stay.'});
  const risks={
    transmute:['Failed start','A miss costs this attempt. Use another normal base for the same route.'],
    augment:['Last magic slot','A miss closes that side on this magic item. Reassess before upgrading.'],
    upgrade_mark:['Line at risk','Confirm the exact line before marking. A wrong fractured result blocks another pass.'],
    exchange:['Removes an affix','Only proceed with one disposable line on the selected side. Another removable line could cost you a keeper.'],
    well:['Miss can be recoverable','The reveal can miss. Keep the other affixes out of the removal pool. Retry costs and odds are unknown.'],
    fracture:['Permanent lock','The wrong fracture ends this source match. Selection odds are unknown.'],
    reforge:['One reforge','An unwanted fracture can end the craft. Retained lines may be at risk.'],
    mark_batch:['Permanent changes','A wrong fracture can end the craft. Check all retained lines.'],
    bloodmark:['Permanent changes','A wrong replacement can lock in a miss.'],
    replace_all:['Entire item at risk','All explicit lines are replaced and the result is corrupted.'],
    essence:['Crafted slot used','The starting lines stay. A low value may miss your exact roll goal.']
  };
  const pair=risks[a.kind];
  return pair?brickRisk({head:pair[0],text:pair[1]}):null;
};

export function designSteps(r,replan,progress,update){
  const {outline:o,loop}=r;
  const road=h('div',{class:'road'},opening(r));
  const augBeforeEssence=Boolean(o.via&&(o.augment_side||loop?.opening?.after_augment));
  const essenceTarget=o.opening_target||loop?.opening?.target;
  const essenceFloor=r.minimums?.[loop?.opening?.target?.family];
  const makeEssence=(stepNum,firstText,...extra)=>step(stepNum,
    essenceTarget?targetLine(essenceTarget,{floor:essenceFloor}):title(o.added),odds('Guaranteed'),
    before(firstText),currencyLine([o.via]),
    hit('Keep the starting lines. Check the new rare item.'),
    rule('Risk','Uses the crafted slot. A low value can miss an exact roll goal.','miss'),...extra);
  const rollCard=(stepNum,node,choose)=>{
    const targets=node.sides.flatMap(s=>s.targets);
    const split=node.sides.length>1;
    const multi=targets.length>1;
    const next=node.remaining.filter(t=>!targets.some(x=>x.family===t.family));
    const single=!split&&!multi&&targets.length===1;
    const left=node.remaining.length;
    const group=single?required(targets[0],r):title(multi?'Hit any one of these modifiers':'Hit the required modifier');
    const picks=single?null:targets.map(t=>pickHit(t,r,node,()=>choose(t)));
    const basis=multi?'Any target':null;
    const rate=chance(node.hit);
    const meaning=basis?(rate.startsWith('≤')?'Any hit · bound':rate==='Odds unknown'?'Any hit chance':'Any hit · model'):null;
    return step(stepNum,group,odds(rate,meaning),picks,
      split?hint('Either side can roll. Each row shows the chance given that side.'):null,
      currencyLine([...node.materials].reverse()),
      hit((single?'Check the tier and values.':'Select the modifier you rolled to lock it.')+(left>1?' '+(left-1)+' more '+(left===2?'hit':'hits')+' needed.':'')),
      addRisk(node),
      next.length?h('div',{class:'later'},hint('Still needed on a later roll'),lines(next.map(t=>required(t,r)))):null,
      h('div',{class:'branch-actions'},single?action('Lock this hit','lock',()=>choose(targets[0]),'roll-choice confirm-hit'):null,goAgain(replan)));
  };

  if(augBeforeEssence&&loop?.root!=null){
    const rolls=h('div',{class:'rolls'});
    const path=progress.path;
    const withEssence=node=>{
      if(!node)return {bill:{[o.via]:1},finish:{lo:1,hi:1}};
      const bill=node.bill?.[o.via]?node.bill:{[o.via]:1,...(node.bill||{})};
      const spend=node.spend?(node.spend[o.via]?node.spend:{[o.via]:{lo:1,hi:1},...node.spend}):undefined;
      const restart=node.restart?{...node.restart,expected:node.restart.expected?.[o.via]?node.restart.expected:{[o.via]:node.restart.attempts,...(node.restart.expected||{})}}:undefined;
      return {...node,bill,spend,restart};
    };
    function draw(id,move=false){
      if(!path.length)progress.opened=false;
      const node=id!=null?loop.nodes[id]:null;
      const locked=path.length>0;
      const point=!locked?null:progress.opened?
        {...(node||{bill:{},finish:{lo:1,hi:1}}),step:path.length+1,tierOnly:loop.tier_only}:
        {...withEssence(node),step:path.length,tierOnly:loop.tier_only};
      update(point);

      const items=[];
      let focusTarget=null;
      if(!path.length){
        const augCard=rollCard(2,node,target=>{path.push({node,target});progress.opened=false;draw(target.next,true);});
        const preview=makeEssence(3,'Only apply after Step 2 hits. Check that the crafted slot is free.');
        items.push(augCard,preview);
        focusTarget=augCard;
      }else{
        const first=path[0];
        items.push(step(2,required(first.target,r),
          action('Change hit','rotate',()=>{path.length=0;progress.opened=false;draw(loop.root,true);},'subtle'),
          currencyLine([...first.node.materials].reverse()),hit('Recorded. Apply the Essence next.')));

        const hasLater=first.target.next!=null;
        const canUndoLater=path.length>1;
        const lockLabel=canUndoLater?'Undo Essence and later hits':progress.opened?(hasLater?'Undo Essence hit':'Undo hit'):'Lock Essence hit';
        const lockBtn=action(lockLabel,progress.opened?'rotate':'lock',()=>{
          if(canUndoLater){
            path.length=1;progress.opened=false;draw(first.target.next);
          }else{
            progress.opened=!progress.opened;draw(id);
          }
          rolls.querySelector('.lock-step')?.focus({preventScroll:true});
        },'subtle lock-step');
        const via=makeEssence(3,'Check that the crafted slot is free.',lockBtn);
        via.classList.toggle('locked-step',progress.opened);
        items.push(via);

        for(let i=1;i<path.length;i++){
          const entry=path[i];
          items.push(step(3+i,required(entry.target,r),
            action('Change hit','rotate',()=>{path.length=i;draw(entry.node.id,true);},'subtle'),
            currencyLine([...entry.node.materials].reverse()),hit('Recorded. Check the next roll.')));
        }

        if(id!=null){
          const nextCard=rollCard(3+path.length,node,target=>{progress.opened=true;path.push({node,target});draw(target.next,true);});
          items.push(nextCard);
          focusTarget=nextCard;
        }else if(progress.opened){
          const doneCard=step(3+path.length,title('All target tiers reached'),null,
            keep('Check exact values before you stop.'),goAgain(replan));
          items.push(doneCard);
          focusTarget=doneCard;
        }else{
          focusTarget=via;
        }
      }
      rolls.replaceChildren(...items);
      if(move)focusRoll(rolls,focusTarget);
    }
    draw(path.length?path.at(-1).target.next:loop.root);
    road.append(rolls);
    return road;
  }

  let number=2;
  if(augBeforeEssence&&o.random.length){
    road.append(step(number++,lines(o.random.map(title)),odds(null),hint(o.order.join(' → ')),
      miss('Stop and check the result.'),goAgain(replan)));
    road.append(makeEssence(number++,'Only apply after Step 2 hits. Check that the crafted slot is free.'));
    return road;
  }
  if(o.via){
    road.append(makeEssence(number++,'Check that the crafted slot is free.'));
  }
  if(!o.random.length){
    if(o.via){
      const via=road.lastElementChild;
      const lock=action(null,null,()=>{progress.opened=!progress.opened;refresh();},'subtle lock-step');
      function refresh(){
        via.classList.toggle('locked-step',progress.opened);
        lock.replaceChildren(icon(progress.opened?'rotate':'lock'),progress.opened?'Undo hit':'Lock Essence hit');
        update(progress.opened?{step:1,bill:{},finish:{lo:1,hi:1}}:null);
      }
      via.append(lock);refresh();
    }
    if(!o.via)road.append(step(number,title('Target reached'),null,keep('Check exact values. No additions needed.')));
    return road;
  }
  if(loop?.root==null){
    road.append(step(number,lines(o.random.map(title)),odds(null),hint(o.order.join(' → ')),
      miss('Stop and check the result.'),goAgain(replan)));
    return road;
  }
  const rolls=h('div',{class:'rolls'});
  const path=progress.path;
  const via=road.lastElementChild;
  function draw(id,move=false){
    if(o.via){
      via.querySelector('.lock-step')?.remove();
      via.classList.toggle('locked-step',progress.opened);
      via.append(action(progress.opened?'Undo Essence and later hits':'Lock Essence hit',progress.opened?'rotate':'lock',()=>{
        path.length=0;progress.opened=!progress.opened;draw(loop.root);
        via.querySelector('.lock-step').focus({preventScroll:true});
      },'subtle lock-step'));
    }
    const node=loop.nodes[id];
    const locked=path.length||progress.opened;
    update(locked?{...(node||{bill:{},finish:{lo:1,hi:1}}),step:path.length+(progress.opened?1:0),tierOnly:loop.tier_only}:null);

    const history=path.map(({node,target},i)=>step(number+i,required(target,r),
      action('Change hit','rotate',()=>{path.length=i;draw(node.id,true);},'subtle'),
      currencyLine([...node.materials].reverse()),hit('Recorded. Check the next roll.')));
    rolls.replaceChildren(...history);
    if(id==null){
      rolls.append(step(number+path.length,title('All target tiers reached'),null,
        keep('Check exact values before you stop.'),goAgain(replan)));
    }else{
      const choose=target=>{if(o.via)progress.opened=true;path.push({node,target});draw(target.next,true);};
      rolls.append(rollCard(number+path.length,node,choose));
    }
    if(move)focusRoll(rolls);
  }
  draw(path.length?path.at(-1).target.next:loop.root);
  road.append(rolls);
  return road;
}

function aimedTarget(r,mod,number,display,change){
  const target=display(mod);
  const row=r.flex?.rows.find(x=>x.index===mod.index);
  if(!row){
    if(mod.tags?.includes('crafted'))target.querySelector('.target-meta').append(
      h('span',{class:'fixed-aim'},icon('target'),'Fixed source'));
    return target;
  }
  const control=tierSetting(r.source_mods[row.index],row,change,number);
  if(!row.options.length){
    target.querySelector('.target-meta').append(control);
    return target;
  }
  return h('div',{class:'aimed-target'},target,control);
}

function sourceStart(r,change){
  const info=r.start_info;
  if(!info)return step(1,title(r.start),null);
  const {rarity,base,level,targets,disposable}=info;
  const label=rarity+' '+base+' · item level '+level;
  const checks=disposable?'Exactly one disposable '+sideWord(disposable)+' outside all target families. No prior craft.':
    targets.length>1?'Find these modifiers together.':null;
  return step(1,targets.length?lines(targets.map(m=>aimedTarget(r,m,1,info.anchor?sourceTarget:ordinaryTarget,change))):title(label),r.opening?odds(chance(r.opening.chance),'From normal'):startOdds(),
    r.opening?h('details',{class:'basis'},h('summary',null,'Roll this start from a normal base'),
      currencyLine(['Orb of Transmutation']),
      rule('Keep',targets.length+(disposable?1:0)===2?'Either required affix. Otherwise restart.':'Only this affix. Otherwise restart.','hit'),
      ...Object.entries(r.opening.sides).map(([s,p])=>hint(sideWord(s)+' hit given that side · '+chance(p))),
      Object.keys(r.opening.sides).length===2?h('div',null,currencyLine(['Orb of Augmentation']),
        rule('Next','Roll the missing side. Restart on a miss.')):null,
      hint('A fresh normal base is required after a miss. Include this opening in the retry budget.')):null,
    r.title.startsWith('Possible base')?hint(r.title):null,
    info.conversion?hint('At the Runeforging bench, convert '+info.conversion.base+' at item level '+level+'. Verify the result.'):null,
    info.conversion?currencyLine({Verisium:info.conversion.verisium}):null,
    targets.length?rule(info.anchor?'Already own': 'Find',label,'hit'):null,
    info.anchor?before('All tags must be present. No extra affixes, corruption or pending marks. Acquisition is excluded.'):null,
    before(checks));
}

function sourceAction(r,s,index,firstHit,original,change){
  const number=index+2;
  const a=r.actions?.find(x=>x.step===index+1);
  const entry=r.ledger?.steps.find(x=>x.step===index+1);
  if(!a||a.kind==='check')return step(number,title('Check before continuing'),null,hint(s));
  if(a.kind==='separate'&&a.finish?.length)return step(number,title('Finish the item'),null,
    h('ul',{class:'kept-stats'},a.finish.map(line=>h('li',null,line))),
    hint('Sockets, socketed items and quality never change the modifiers. Their cost is not counted.'));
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
  if(a.kind==='corrupt')return step(number,title('Corrupt a spare last'),odds(null,'Survival rate'),
    before('Use only a separate uncorrupted item. The original cannot be modified.'),
    currencyLine(entry.materials),hit('Retain every explicit target.'+(a.enchants.length?' Also gain '+a.enchants.join(' and ')+'.':'')),
    stop('Irreversible. Check the result and stop. A miss requires another item.'),hint(entry.basis));
  const target=a.targets[0];
  const side=target&&sideWord(target.side);
  const fixed=entry?.chance?.lo===1;
  const price=a.kind==='reforge'?null:entry?.materials||a.materials;
  const pair=r.magic_pair&&['transmute','augment'].includes(a.kind)?r.magic_pair:null;
  const tag=pair?(a.kind==='transmute'?odds(chance(pair.reach),'Either first hit'):null):
    fixed?odds('Guaranteed'):odds(chance(entry?.chance),a.kind==='well'?'Reveal odds':null);
  const priorSide=target?.minimum&&original.ledger?.steps.find(x=>x.step===index+1)?.given_side;
  const detail=entry?h('details',{class:'basis'},
    h('summary',null,entry.given_side?(priorSide?chance(priorSide)+' → ':'')+chance(entry.given_side)+' if '+side+' · side chance unknown':'Chance details'),
    hint(entry.basis)):null;
  const after=a.after?' · '+a.after:'';
  let first,success,failure,extra;
  switch(a.kind){
    case 'transmute':
      first=a.targets.length>1?'Either target can land first.':null;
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
      failure='Stop on a wrong modifier or a tier outside the target. Save the Essence.';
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
      success='Keep the hit'+after+'.';
      failure='Stop. A missed tier can block the family.';
      break;
    case 'well':
      first='Leave the '+side+' slot open for the bone.';
      extra=h('div',null,
        h('div',{class:'optional-spend'},
          rule('Optional','For one reroll, activate before revealing. Excluded from route cost.'),
          currencyLine(['Omen of Abyssal Echoes'])),
        rule('Reveal','At the Well of Souls, look for '+(target.minimum?'this tier or better.':'the named tier.')));
      success='Choose it'+after+'.';
      failure='Reroll once if Echoes was active. If still absent, stop or see step '+(number+1)+'.';
      break;
    case 'fracture':
      first='Use a spare with at least four confirmed fracturable modifiers.';
      success='Confirm this modifier is locked.';
      failure='Stop if a different line locks.';
      break;
    case 'mark_batch':
      first='Use one unfractured spare. Put every mark on its own disposable affix before reforging.';
      extra=h('div',null,...(a.marks||[]).map(m=>rule(sideWord(m.side),m.count+' × '+m.name+
        (m.floor?' · modifier level '+m.floor+' or higher':' · check the item level cap')+
        (m.alternatives.length?' · other eligible grades include '+m.alternatives.join(', '):''))));
      success='Reforge once. All listed replacements must hit together and every other target must survive.';
      failure='A different fracture blocks another pass. Keep the partial result or restart on a spare.';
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
  const goals=a.targets.filter(m=>a.kind!=='augment'||firstHit==null||m.index!==firstHit).map(m=>{
    const line=aimedTarget(r,m,number,display,change);
    if(!pair)return line;
    const row=r.flex?.rows.find(x=>x.index===m.index);
    const prior=row?.selected!=null?'Originally '+chance(row.before)+' → ':'';
    return h('div',null,line,hint(prior+chance(pair.parts?.[m.side])+' if rolling a '+sideWord(m.side)));
  });
  return step(number,lines(goals),tag,
    entry?.given_side?detail:null,before(first),currencyLine(price),extra,hit(success),miss(failure),
    sourceRisk(a,entry),entry?.given_side?null:detail);
}

const passes=(row,tier)=>row.selected==null?tier===row.original:tier<=row.selected;

function checkRoll(number,rows,roll,record,change,blocked){
  const multiple=rows.length>1;
  const choice=rows.find(row=>row.index===roll?.index);
  const opt=choice?.options.find(t=>t.tier===roll.tier);
  const valid=opt&&passes(choice,opt.tier);
  const box=h('div',{class:'check-roll'+(opt?valid?' passed':' failed':'')});
  const options=row=>settings(row).map(t=>
    h('option',{value:row.index+'-'+t.tier,selected:choice===row&&opt===t},tierChoice(t)));
  const label=number===1?'On my base':'I rolled';
  const input=h('select',{'aria-label':label+' · step '+number+' · '+rows.map(row=>row.name).join(' or '),
    disabled:blocked,onchange:()=>{
      const [index,tier]=input.value.split('-').map(Number);
      record(input.value?{index,tier}:null);
    }},h('option',{value:''},blocked?'Check the earlier roll first':multiple?'Choose the first hit…':number===1?rows[0].name+' · choose a tier…':'Choose a tier…'),
    rows.map(row=>multiple?h('optgroup',{label:row.name},options(row)):options(row)));
  box.append(h('label',null,icon('dice'),label,input));
  if(opt){
    const limit=choice.selected??choice.original;
    const requirement=choice.selected==null?'T'+limit+' only':allowed(limit);
    box.append(valid?rule('Pass','T'+opt.tier+' meets this tier check.','hit'):
      rule('Stop','T'+opt.tier+(opt.tier>limit?' is too low.':' differs from the exact tier.')+' Need '+requirement+'. Do not spend more.','miss'));
    if(!valid){
      const next=opt.tier;
      box.append(flexKey(action('Accept '+allowed(next)+' instead','edit',
        ()=>change({[choice.index]:next},'check-'+number+'-'+choice.index,true),'subtle'),
        'check-'+number+'-'+choice.index));
    }
  }
  return box;
}

export function sourceSteps(r,checks,change,original,progress,update){
  const road=h('div',{class:'road'});
  const rows=(r.flex?.rows||[]).filter(x=>x.options.length).map(row=>({...row,name:r.source_mods[row.index].name}));
  const pair=!!r.magic_pair;
  const announce=h('p',{class:'roll-status',role:'status'});
  function draw(focusKey){
    let firstHit=null,highlight=null,failed=false;
    const parts=[];
    let failedAt=null;
    const checkpoints=[...(r.checkpoints||[])];
    for(let i=0;i<=r.steps.length;i++){
      const stageAction=r.actions?.find(a=>a.step===i);
      const stage=i?sourceAction(r,r.steps[i-1],i-1,firstHit,original,change):sourceStart(r,change);
      const transmute=pair&&stageAction?.kind==='transmute';
      const augment=pair&&stageAction?.kind==='augment';
      const relevant=transmute?rows:augment?rows.filter(row=>row.index!==firstHit):rows.filter(row=>row.step===i);
      const changed=relevant.filter(row=>row.selected!=null);
      if(changed.length&&!pair){
        const was=changed.map(row=>'T'+row.original+' '+row.name).join(' + ');
        const entry=r.ledger?.steps.find(x=>x.step===i);
        const compare=entry&&!entry.given_side&&entry.chance.lo!==1&&chance(changed[0].before)!=='Odds unknown';
        const oldRate=compare?' · '+chance(changed[0].before)+' → '+chance(changed[0].after):'';
        stage.querySelector('.stage-head').after(h('div',{class:'was-tier'},icon('compare'),'Originally '+was+oldRate));
      }
      const random=relevant.filter(row=>row.source!=='essence');
      let complete=!!random.length;
      const groups=(transmute||augment)?[random]:random.map(row=>[row]);
      for(const group of groups){
        if(!group.length)continue;
        const key=i+'-'+(pair?'pair':group[0].index);
        const roll=checks.get(key);
        const row=group.find(x=>x.index===roll?.index);
        const passed=row&&passes(row,roll.tier);
        if(!passed)complete=false;
        if(transmute&&passed)firstHit=row.index;
        const blocked=failed||(augment&&firstHit==null);
        const record=value=>{
          if(i<=progress.step)progress.step=-1;
          for(const k of checks.keys())if(Number(k.split('-')[0])>i)checks.delete(k);
          if(value)checks.set(key,value);else checks.delete(key);
          draw(key);
        };
        const check=checkRoll(i+1,group,blocked?null:roll,record,change,blocked);
        check.dataset.rollKey=key;
        stage.append(check);
        if(!blocked&&row&&!passed)failed=true;
      }
      if(failed&&failedAt==null)failedAt=i;
      if(transmute&&firstHit!=null&&r.after_first){
        const side=r.source_mods[firstHit].side;
        checkpoints.push({...r.after_first[side],step:i,first:side});
      }
      if(augment&&firstHit!=null&&r.after_first)checkpoints.push({step:i,bill:{},finish:{lo:1,hi:1}});
      const pt=checkpoints.find(x=>x.step===i);
      if(pt){
        if(failed&&progress.step>=i)progress.step=-1;
        const active=progress.step===i;
        stage.classList.toggle('locked-step',progress.step>=i);
        const label=active?'Unlock progress':i?'Lock through step '+(i+1):'I have this start';
        const btn=action(label,active?'rotate':'lock',()=>{
          progress.step=active?-1:i;
          draw();
          road.querySelector('[data-lock-step="'+i+'"]')?.focus({preventScroll:true});
        },'subtle lock-step');
        btn.dataset.lockStep=i;
        btn.disabled=failed;
        btn.title='Confirm this step and every earlier requirement are already on your item. This does not physically protect modifiers.';
        stage.append(btn);
      }
      if(complete&&!failed&&progress.step<0){
        stage.classList.add('checked-step');
        // A successful Well reveal bypasses the optional removal and retry.
        highlight=i+(r.actions?.some(a=>a.step===i+1&&a.kind==='retry')?2:1);
      }
      parts.push(stage);
    }
    const current=checkpoints.find(x=>x.step===progress.step);
    if(current){
      const next=checkpoints.find(x=>x.step>progress.step);
      if(next&&!failed)parts[next.step].classList.add('next-step');
    }
    update(failed?{failedAt}:current||null);
    if(!current&&!failed&&parts[highlight]){
      parts[highlight].classList.add('next-step');
      const last=parts.findLast(stage=>stage.classList.contains('checked-step'));
      Array.from(last.querySelectorAll('.check-roll .hit span')).at(-1)?.append(' Next · step '+(highlight+1)+'.');
    }
    if(r.magic_pair&&!current)parts.push(magicPair(r.magic_pair));
    road.replaceChildren(...parts,announce);
    if(focusKey){
      const el=road.querySelector('[data-roll-key="'+focusKey+'"]');
      el.querySelector('select').focus({preventScroll:true});
      el.scrollIntoView({block:'nearest'});
      announce.textContent=failed?'Stop. A tier did not pass.':highlight!=null?
        'Tier check passed. '+(parts[highlight]?.classList.contains('next-step')?'Next step '+(highlight+1)+'.':'Check the remaining item conditions.'):'';
    }
  }
  draw();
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
      brickRisk({head:'Permanent removal',text:'You lose this roll even if the replacement fails. Stop if a keeper is eligible.'})));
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
        brickRisk({head:'Removal risk',text:'Stop if any kept line is on the removal side.'})));
    }else rolls.append(step(i+2,title('All target tiers reached'),null,keep('Check exact values before you stop.')));
    if(move)focusRoll(rolls);
  }
  draw();
  return road;
}
