// Trial counts and scenarios are scoped to one reading, one set of minimums
// and one confirmed checkpoint. Nothing is stored across changes.
import {action,h,icon,notice,rarityPill} from './dom.js';
import {chance,quantity} from './decisions.js';
import {corrupts,currencyLine,odds,rarityAfter,rarityNamed,stageFoot,step} from './step-view.js';
import {emblem} from './art.js';

const fine=text=>h('p',{class:'fine'},text);
const row=(label,value)=>h('div',{class:'row'},h('span',null,label),h('strong',null,value));
const list=amounts=>Object.entries(amounts).map(([name,n])=>
  h('div',{class:'cost'},emblem(name),h('span',null,name),h('strong',null,quantity(n))));
const input=(label,attrs={})=>h('input',{type:'number',min:0,step:1,'aria-label':label,placeholder:label,...attrs});

export function utilitySteps(r,progress,update){
  const locks=[];
  function refresh(){
    for(const [index,card,button] of locks){
      const current=index===progress.step;
      card.classList.toggle('locked-step',progress.step>=index);
      button.setAttribute('aria-pressed',String(current));
      button.replaceChildren(icon(current?'rotate':'lock'),current?'Unlock progress':'Lock through step '+(index+1));
    }
    update(r.checkpoints?.find(pt=>pt.step===progress.step)??null);
  }
  // Rarity comes from the start line and the orbs spent. These items have no slot walk.
  let now={rarity:rarityNamed(r.start)};
  const road=h('div',{class:'road'},h('h3',null,r.title),h('p',{class:'road-start start-line'},now.rarity?rarityPill(now.rarity):null,r.start),
    r.steps.map((text,i)=>{
      const e=r.ledger.steps.find(v=>v.step===i);
      if(!e)return h('p',null,text);
      const names=Object.keys(e.materials);
      const was=now;
      if(was.rarity)now={rarity:rarityAfter(was.rarity,names),corrupted:was.corrupted||corrupts(names)};
      const card=step(i+1,h('h3',null,names.join(' + ')),odds(chance(e.chance)),{state:[was,now],
        act:currencyLine(e.materials),
        more:[h('p',{class:'step-hint'},text),h('details',{class:'basis'},
          h('summary',null,'Chance details'),fine(e.basis))]});
      if(r.checkpoints?.some(pt=>pt.step===i)){
        const button=action(null,null,()=>{
          progress.step=progress.step===i?-1:i;
          refresh();
        },'subtle lock-step');
        stageFoot(card,button);
        locks.push([i,card,button]);
      }
      return card;
    }),h('p',null,r.result),r.ledger.notes?.map(fine));
  refresh();
  return road;
}

export function retryPanel(r,index,after,price,first){
  const led=r.trial_ledger||r.ledger;
  if(!led?.finish||r.gaps?.length||!led.steps.length||led.steps.some(e=>!e.chance||!e.materials))return null;
  const billed={};
  for(const e of led.steps)for(const [k,v] of Object.entries(e.materials))billed[k]=(billed[k]||0)+v;
  if(Object.keys({...billed,...r.materials}).some(k=>billed[k]!==r.materials[k]))return fine('Retry budget unavailable. Some preparation costs are unresolved.');
  const entries=led.steps.filter(e=>e.step>after).map(e=>first?{...e,chance:r.after_first[first].finish}:e);
  const editable=entries.filter(e=>e.chance.lo!==1);
  const opening=after===-1?r.opening:null;
  if(!editable.length&&!opening)return null;
  const basis=opening?h('select',{'aria-label':'Starting point'},
      h('option',{value:''},'I have the magic start'),
      h('option',{value:'pool'},'Roll from normal · '+chance(opening.chance)),
      opening.scenario?h('option',{value:'scenario'},'From normal · what if · '+chance(opening.scenario.chance)):null):null;
  const kind=e=>r.actions?.find(a=>a.step===e.step)?.kind;
  const well=entries.some(e=>kind(e)==='well');
  const rounds=input('Maximum bone uses',{value:'1',min:1,max:100});
  const echoes=h('input',{type:'checkbox'});
  const answer=h('div',{class:'flow retry-result','aria-live':'polite'});
  const fields=[];
  const budgetCurrencies=[...new Set(entries.flatMap(e=>Object.keys(e.materials||{})))];
  const budgetInputs=budgetCurrencies.map(m=>[m,input(m+' limit',{placeholder:'No limit'})]);
  let version=0;
  const invalidate=()=>{version++;answer.replaceChildren();};
  const name=e=>'Step '+(e.step+1)+' · '+Object.keys(e.materials).join(' + ');
  const form=h('div',{class:'flow',oninput:invalidate},
    basis?h('label',null,'Starting point',basis):null,
    opening?.scenario?fine('Optional opening scenario assumes '+opening.scenario.assumption+'.'):null,
    fine('Starting here, stop at the first failed step. Use the pool estimate, enter real trials, or try a hypothetical percentage.'),
    r.trial_ledger&&after<1?fine('Count either qualifying Transmutation as a hit. Count Augmentations only after a qualifying first hit, with the same mix of first sides.'):null,
    well?h('div',{class:'flow'},
      h('label',null,'Maximum bone uses on this item',rounds),
      h('label',{class:'echo-option'},echoes,'Include Abyssal Echoes each round'),
      fine('Count one bone as one attempt, including its reroll if enabled. Between misses, budget one Omen of Light and one Annulment. Only retry if the same slot safely reopens.')):null,
    editable.map(e=>{
      const label=name(e);
      const mode=h('select',{'aria-label':label+' input'},
        h('option',{value:'pool'},'Model · '+chance(e.chance)),
        e.scenario?h('option',{value:'alternative'},'Scenario · '+chance({lo:e.scenario.p,hi:e.scenario.p})):null,
        h('option',{value:'trials'},'Observed hits / attempts'),
        h('option',{value:'whatif'},'What if · chance in %'));
      const hits=input('Hits'),tries=input('Attempts',{min:1}),percent=input('Hit chance %',{step:'any',max:100});
      const values=h('div',{class:'retry-values'});
      mode.addEventListener('change',()=>{
        invalidate();
        values.replaceChildren(...(mode.value==='pool'?[]:mode.value==='alternative'?[fine(e.scenario.assumption+' · unverified')]:mode.value==='trials'?[h('label',null,'Hits',hits),h('label',null,'Attempts',tries)]:[h('label',null,'Chance (%)',percent)]));
      });
      fields.push([e.step,mode,hits,tries,percent]);
      return h('div',{class:'retry-field'},h('label',null,label,mode),values);
    }),
    budgetInputs.length?h('details',{class:'more'},h('summary',null,'Optional currency budget'),
      h('div',{class:'flow'},fine('Enter your available stock to estimate finish odds before running out (requires point rates).'),
        budgetInputs.map(([m,el])=>h('label',null,m,el)))):null,
    fine('Use consecutive attempts with the same item state, tier target and method. Include every miss. Inputs clear when you change the route, tier or checkpoint.'));
  const go=action('Calculate retry costs','dice',async()=>{
    const seq=++version;
    const observations={};
    for(const [key,mode,hits,tries,percent] of fields){
      if(mode.value==='alternative')observations[key]={model:'alternative'};
      if(mode.value==='trials')observations[key]={hits:hits.valueAsNumber,tries:tries.valueAsNumber};
      if(mode.value==='whatif')observations[key]={percent:percent.valueAsNumber};
    }
    const budgetObj={};
    for(const [m,el] of budgetInputs){
      if(el.value!==''&&Number.isInteger(el.valueAsNumber)&&el.valueAsNumber>=0)budgetObj[m]=el.valueAsNumber;
    }
    answer.replaceChildren(fine('Calculating…'));
    try{
      const data=await price({route:index,after,first,observations,...(basis?.value?{normal:basis.value}:{}),
        ...(Object.keys(budgetObj).length?{budget:budgetObj}:{}),rounds:rounds.valueAsNumber,echoes:echoes.checked,
        ...(r.flex?{adjust:{reading:r.flex.reading,minimums:r.flex.minimums}}:{})});
      if(seq!==version)return;
      const sample=data.steps.some(e=>e.source==='observed');
      const budget=data.normal||data;
      const hypothetical=basis?.value==='scenario'||data.steps.some(e=>e.source==='scenario');
      const label=hypothetical?'What-if estimate':sample?'Trial-based estimate':'Pool model';
      const mc=!data.normal?data.monte_carlo:null;
      const mcSims=mc?.budget?.simulations??mc?.simulations;
      const mcWins=mc?.budget?(mc.budget.wins??(mcSims>0?Math.round(mc.budget.success_prob_within_budget*mcSims):null)):null;
      const budgetRate=(count,sims,prob,allowFull)=>{
        if(!(sims>0)||count==null)return Math.round(prob*1000)/10+'%';
        const tally=count.toLocaleString('en')+' of '+sims.toLocaleString('en');
        if(count===0&&sims>3){
          const bound=Number((300/sims).toPrecision(2));
          return tally+' (< '+bound+'%)';
        }
        if(count===sims&&sims>3&&!allowFull){
          const floor=Math.round((100-Number((300/sims).toPrecision(2)))*1000)/1000;
          return tally+' (> '+floor+'%)';
        }
        return tally+' ('+(Math.round(prob*1000)/10)+'%)';
      };
      answer.replaceChildren(h('h3',null,label),
        row(data.normal?'Finish from one normal base':'Finish on this item',chance(budget.finish)),
        row(data.normal?'Mean normal bases per finish':'Mean matching starts',quantity(budget.starts)),
        data.normal?h('div',{class:'retry-field'},row('First roll hits',chance(budget.first)),
          row('Reach magic start',chance(budget.chance)),row('Finish given that start',chance(data.finish)),
          fine('Only a qualifying first roll can spend an Augmentation. Remaining steps below are conditional on having the magic start.')):null,
        budget.finish.lo===0?notice('No upper cost is known. A ≥ value is a lower bound only.','warn'):fine('Assumes each fresh start and each reset reproduces the same conditions.'),
        ...data.steps.map((s,i)=>h('div',{class:'retry-field'},
          h('b',null,name(entries[i])),row('Reach step',chance(s.reach)),
          s.source==='pool'?null:row('Original model',chance(s.reference)),
          s.disjoint?notice('Outside the model range. Check that these attempts use the same conditions.','warn'):
            s.source==='observed'&&s.rate.hi>s.reference.hi?notice('The trial range extends above the model. The cheaper end of this estimate relies on that higher rate.','warn'):null,
          row(s.well?'Hit per round':'Hit this step',chance(s.rate)),
          ...(s.well?[row('Hit within limit',chance(s.success))]:[]))),
        h('h4',null,'Mean spend on this item'),...list(budget.spend),
        h('h4',null,'Mean per finish with replacement starts'),...list(budget.repeat),
        ...(mc?.spend_quantiles?[h('h4',null,'Simulated spend quantiles per finish (p50 / p90 / p95)'),
          ...Object.entries(mc.spend_quantiles).map(([m,q])=>row(m,q.p50+' / '+q.p90+' / '+q.p95))]:[]),
        ...(mc?.budget?[h('h4',null,'Within your currency budget'),
          row('Success probability',budgetRate(mcWins,mcSims,mc.budget.success_prob_within_budget,true)),
          row('Abandonment risk',budgetRate(mcSims>0&&mcWins!=null?mcSims-mcWins:null,mcSims,mc.budget.abandon_prob,false)),
          ...Object.entries(mc.budget.expected_spend_before_abandon).map(([m,v])=>row('Expected '+m+' spent',String(Math.round(v*100)/100)))]:[]),
        ...(mc?.spend_quantiles||mc?.budget?[fine('Seeded Monte Carlo ('+mc.simulations.toLocaleString('en')+' rollouts, seed '+mc.seed+'). Branch-dependent spend on point rates.')]:[]),
        ...(data.normal&&Object.keys(budgetObj).length?[fine('Finite-budget Monte Carlo simulation applies only when starting from the magic start, not from normal bases.')]:[]),
        fine('Earlier costs and finding replacements are excluded. This assumes full charges at each reached step.'),
        ...(sample?[fine('Trial rates replace the pool estimate for those steps. They can be wider. Shown at 95% per step using Wilson intervals. Combined ranges show sensitivity, without a joint confidence guarantee.')]:[]),
        fine('These estimates do not verify game rates or change the route above.'));
    }catch(error){if(seq===version)answer.replaceChildren(notice(error.message,'warn'));}
  },'primary full');
  return h('details',{class:'shell retry-panel'},h('summary',null,icon('dice'),well?'Budget Well retries':'Estimate retry costs'),form,go,answer);
}
