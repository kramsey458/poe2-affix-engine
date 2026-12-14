// Compare two bow tooltips. Weapon inputs only, shown as bounded ranges.
import {h, clear, chip, notice} from './dom.js';

const metrics = [
  ['weapon_pdps', 'Physical DPS'],
  ['weapon_total_dps', 'Total weapon DPS'],
  ['ice_shot_arrow_cold_input_per_attack', 'Ice Shot arrow, cold per hit'],
  ['ice_shot_shard_cold_input_per_attack', 'Ice Shot shard, cold per hit (one shard)'],
  ['ice_shot_arrow_cold_input_per_second_at_weapon_aps', 'Ice Shot arrow, cold per second'],
];
const VERDICT = {HIGHER: ['Higher', 'ice'], LOWER: ['Lower', 'block'], EQUAL: ['Same', 'quiet'], UNRESOLVED: ['Too close to call', 'warn']};
const range = x => x.lo === x.hi ? String(x.lo) : [Math.floor(x.lo * 100) / 100, Math.ceil(x.hi * 100) / 100].join(' – ');
const more = (label, ...kids) => h('details', {class:'more'}, h('summary', null, label), kids);

export function renderComparison(data) {
  const rows = metrics.map(([key, label]) => {
    const result = data.comparison[key];
    if (!result) return h('tr', null, h('th', {scope:'row'}, label), h('td', {colspan:4}, 'Withheld for unassigned elemental damage'));
    const [word, tone] = VERDICT[result.verdict] || [String(result.verdict).toLowerCase(), 'quiet'];
    return h('tr', null, h('th', {scope:'row'}, label),
      h('td', {class:'num'}, range(data.current.metrics[key])), h('td', {class:'num'}, range(data.candidate.metrics[key])),
      h('td', {class:'num'}, range(result.delta)), h('td', null, chip(word, tone)));
  });
  return h('section', {class:'card'},
    h('div', {class:'card-head'}, h('h3', null, 'How the new bow compares')),
    h('div', {class:'scroll'}, h('table',{class:'grid'},
      h('thead',null,h('tr',null,['Stat','Current bow','New bow','Change','New bow is'].map(k=>h('th',{scope:'col'},k)))),
      h('tbody',null,rows))),
    notice('Weapon numbers only. This cannot predict your character DPS.','warn'),
    more('How to read these numbers',
      h('p',{class:'fine'},'Each figure is a range, because tooltips round. When the two ranges overlap, the result is too close to call.'),
      h('p',{class:'fine'},'Compare one shard separately from the arrow.'),
      h('p',{class:'fine'},'Not included: quiver bonuses, crit, accuracy, extra projectiles, skill levels, enemy defences and sustain.')));
}

export function mountCompare(root,ctx) {
  const start=()=>h('p',{class:'empty'},'Paste both bows, then press Compare bows.');
  const out=h('div',{class:'output','aria-live':'polite'},start());
  let revision=0;
  function reset(){ revision++; clear(out); }
  function input(id){return h('textarea',{id,required:true,maxlength:24000,spellcheck:'false',autocomplete:'off',
      placeholder:'Hover the bow in game, press Ctrl+C, then paste here',oninput:reset});}
  const current=input('compare-current'),candidate=input('compare-candidate');
  const go=h('button',{class:'primary',type:'submit'},'Compare bows');
  const sample=h('button',{type:'button',onclick:()=>{
    reset();
    const header='Item Class: Bows\nRarity: Rare\nSynthetic bow\nIronwood Shortbow\n--------\nPhysical Damage: ';
    const footer='\nAttacks per Second: 1.25\n--------\nItem Level: 70';
    current.value=header+'150-250'+footer;
    candidate.value=header+'120-200\nLightning Damage: 20-150'+footer;
    out.append(h('p',{class:'empty'},'Example loaded. These are made-up bows. Press Compare bows.'));
  }},'Try an example');
  const wipe=h('button',{type:'button',class:'ghost',onclick:()=>{
    reset();
    current.value='';
    candidate.value='';
    out.append(start());
    current.focus();
  }},'Clear');
  async function run(e){
    e.preventDefault();
    reset();
    const request=revision;
    go.disabled=true;
    out.append(h('p',{class:'empty'},'Comparing…'));
    try{
      const result=await ctx.api.compare(current.value,candidate.value);
      if(request===revision)clear(out).append(renderComparison(result));
    } catch(err){if(request===revision)clear(out).append(notice(err.message,'block'));}
    finally{go.disabled=false;}
  }
  const field=(name,input)=>h('div',{class:'field'},h('label',{for:input.id},name),input);
  root.append(h('form',{class:'card',onsubmit:run},
    h('div',{class:'bow-pair'},field('Your current bow',current),field('The new bow',candidate)),
    h('div',{class:'actions'},go,sample,wipe),
    h('p',{class:'fine'},'Paste the whole English tooltip for each bow. A damage type that is missing counts as zero.'),
    more('What to paste',
      h('p',{class:'fine'},'Copy from the item name down to Item Level. Include every damage line and Attacks per Second.'),
      h('p',{class:'fine'},'Path of Building item text without displayed damage cannot be used here.'))),out);
}
