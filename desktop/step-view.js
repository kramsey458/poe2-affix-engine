// Shared primitives for the recipe, branch picker and strategy walk.
import {h,icon,sideName,rarityPill} from './dom.js';
import {emblem} from './art.js';

export function statText(text){
  return text.split(/([+-]?\([\d.]+[—–-][\d.]+\)%?)/g).map((x,i)=>i%2?h('span',{class:'range'},x):x);
}

export function targetLine(mod,{minimum=false,floor,source=false}={}){
  const side=({prefix:'P',suffix:'S'})[mod.side]||mod.side;
  const name=mod.name||mod.tier;
  const rank=mod.rank||(typeof mod.tier==='number'?mod.tier:null);
  const tags=source?mod.tags||[]:[];
  return h('span',{class:'target-line group-'+side},
    h('span',{class:'target-effect'},statText(mod.effect)),
    h('span',{class:'target-meta'},
      side?h('b',null,icon('gem'),sideName(side)):null,
      rank?h('b',{class:'tier-tag'},'T'+rank+(minimum&&rank>1?' or better':'')):null,
      name?h('span',null,name):null,
      tags.map(tag=>h('span',{class:'source-tag'},tag)),
      floor?h('strong',{class:'roll-text'},'Minimum roll '+floor.join(' to ')):null));
}

// ----- Item state: what the item is before and after one click -----
// A state is {rarity, P, S, mods, corrupted}. P and S are the prefix and suffix counts. They stay
// null when the side of a line is not known, and `mods` can then carry the total.
const count=(n,word)=>n+' '+word+(n===1?'':word==='prefix'||word==='suffix'?'es':'s');
function slotWords(s){
  if(s?.P!=null&&s.S!=null)return count(s.P,'prefix')+' and '+count(s.S,'suffix');
  return s?.mods!=null?count(s.mods,'modifier'):'';
}
function slotCount(s){
  if(s?.P!=null&&s.S!=null)return h('span',{class:'slot-count'},
    h('b',{class:'slot-p'},s.P+'P'),h('i',null,'/'),h('b',{class:'slot-s'},s.S+'S'));
  return s?.mods!=null?h('span',{class:'slot-count'},count(s.mods,'mod')):null;
}
const rarityWord=s=>s.rarity[0].toUpperCase()+s.rarity.slice(1)+(s.corrupted?', corrupted':'');
// A corrupted item keeps its rarity. Show the change as the game words it: Rare to Corrupted.
const face=(s,from)=>!s.corrupted?[rarityPill(s.rarity)]:
  from&&!from.corrupted&&from.rarity===s.rarity?[rarityPill('corrupted')]:[rarityPill(s.rarity),rarityPill('corrupted')];

export function itemState(before,after){
  if(!before?.rarity)return null;
  after=after?.rarity?after:before;
  const turned=before.rarity!==after.rarity||!!before.corrupted!==!!after.corrupted;
  const was=slotCount(before),now=slotCount(after);
  const moved=was&&now&&slotWords(before)!==slotWords(after);
  const shown=now||was;
  return h('div',{class:'item-state'},
    h('span',{class:'rarity-shift',role:'img',
      'aria-label':turned?rarityWord(before)+' item becomes '+rarityWord(after):rarityWord(after)+' item'},
      turned?[face(before),icon('arrow'),face(after,before)]:face(after)),
    shown?h('span',{class:'slots',role:'img',title:'Prefixes and suffixes on the item',
      'aria-label':moved?slotWords(before)+', then '+slotWords(after):slotWords(now?after:before)},
      moved?[was,icon('arrow'),now]:shown):null);
}

// The rarity a start line names, when it names one.
export const rarityNamed=text=>/^(?:Your |Spare |Uncorrupted |Uncrafted, unfractured )?(normal|magic|rare)\b/i.exec(text||'')?.[1].toLowerCase()||null;

// What an orb does to rarity, by its printed name. Published rules, used for display only.
export function rarityAfter(rarity,names){
  let now=rarity;
  for(const name of names||[]){
    if(/Orb of Transmutation$/.test(name)&&now==='normal')now='magic';
    else if(/Regal Orb$/.test(name)&&now==='magic')now='rare';
    else if(/Orb of Alchemy$/.test(name)&&now==='normal')now='rare';
    else if(/Essence of /.test(name)&&now==='magic')now='rare';
  }
  return now;
}
export const corrupts=names=>(names||[]).some(name=>/^Vaal Orb$|^Omen of Putrefaction$/.test(name));

// Preserve activation order. Optional materials have their own spend row.
const verb=name=>/^Omen/.test(name)?'Activate':/Essence|Forgemark/.test(name)?'Apply':'Use';
export function currencyLine(items){
  const list=Array.isArray(items)?items.filter(Boolean).map(name=>[name,1]):Object.entries(items||{});
  if(!list.length)return null;
  return h('div',{class:'spend'+(list.length>1?' spend-chain':'')},list.map(([name,n])=>
    h('div',{class:'payment'},emblem(name),
      h('span',{class:'payment-verb'},verb(name)),
      h('strong',null,name),
      h('b',{class:'payment-count'+(n===1?' single':'')},n==null?'Count unknown':'×'+n))));
}
// The item to find or keep, shown where a currency would be.
export function itemLine(word,label,note){
  return h('div',{class:'spend'},h('div',{class:'payment'},
    h('span',{class:'currency base-glyph'},icon('box')),
    h('span',{class:'payment-verb'},word),
    h('strong',null,label,note?h('small',null,note):null)));
}

export function odds(value,meaning){
  const unknown=!value||value==='Odds unknown';
  const fixed=value==='Guaranteed'||value==='Fixed tier';
  return h('div',{class:'step-odds '+(unknown?'uncertain':fixed?'certain':'estimated')},
    h('b',null,icon(unknown?'help':fixed?'check':'dice'),unknown?'Unknown':value),
    h('span',null,meaning||(unknown?'Hit chance':fixed?'If legal · exact roll varies':value.startsWith('≤')?'Upper bound':'Model estimate')));
}

export function rule(label,text,kind='check'){
  if(!text)return null;
  return h('div',{class:'condition '+kind},icon(kind==='hit'?'check':kind==='miss'||kind==='risk'?'caution':'info'),
    h('b',null,label),h('span',null,text));
}

// One step card. Four zones in reading order, each left out when empty:
// lead (what this step is about), act (the click and its precondition),
// result (hit, miss, risk), more (details) and foot (the controls).
const zone=(name,kids)=>{
  const list=[kids].flat(Infinity).filter(Boolean);
  return list.length?h('div',{class:name},list):null;
};
export function step(number,title,rate,{state,lead,act,result,more,foot}={}){
  const [before,after]=state||[];
  const now=after?.rarity?after:before;
  return h('section',{class:'stage','aria-label':'Step '+number,'data-rarity':now?.rarity?(now.corrupted?'corrupted':now.rarity):null},
    h('div',{class:'stage-head'},h('span',{class:'bullet'},number),
      h('div',{class:'step-main'},itemState(before,after),h('div',{class:'step-title'},title)),rate),
    zone('stage-lead',lead),zone('stage-act',act),zone('stage-result',result),zone('stage-more',more),zone('stage-foot',foot));
}
// Controls added after a step is drawn join its footer.
export function stageFoot(stage,...kids){
  let foot=stage.querySelector('.stage-foot');
  if(!foot){
    foot=h('div',{class:'stage-foot'});
    stage.append(foot);
  }
  foot.append(...kids.filter(Boolean));
  return foot;
}
