// Shared primitives for the recipe, branch picker and strategy walk.
import {h,icon,sideName} from './dom.js';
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

// Preserve activation order. Optional materials have their own spend row.
export function currencyLine(items){
  const list=Array.isArray(items)?items.filter(Boolean).map(name=>[name,1]):Object.entries(items||{});
  if(!list.length)return null;
  return h('div',{class:'spend'},list.map(([name,count],i)=>[
    i?icon('arrow'):null,
    h('div',{class:'payment'},emblem(name),
      h('span',{class:'payment-copy'},
        h('span',{class:'payment-verb'},/^Omen/.test(name)?'Activate':/Essence|Forgemark/.test(name)?'Apply':'Use',
          h('b',null,count==null?'Count unknown':'×'+count)),
        h('strong',null,name)))
  ]));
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
  return h('div',{class:'condition '+kind},icon(kind==='hit'?'check':kind==='miss'?'caution':'info'),
    h('b',null,label),h('span',null,text));
}

export function step(number,targets,rate,...body){
  return h('section',{class:'stage','aria-label':'Step '+number},
    h('div',{class:'stage-head'},h('span',{class:'bullet'},number),
      h('div',{class:'step-title'},targets),rate),
    body);
}
