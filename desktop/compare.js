import {h, clear, chip, notice} from './dom.js';

const metrics = [
  ['weapon_pdps', 'Physical DPS'],
  ['weapon_total_dps', 'Total weapon DPS'],
  ['ice_shot_arrow_cold_input_per_attack', 'Arrow cold per hit'],
  ['ice_shot_shard_cold_input_per_attack', 'One shard cold per hit'],
  ['ice_shot_arrow_cold_input_per_second_at_weapon_aps', 'Arrow cold at weapon speed'],
];
const range = x => x.lo === x.hi ? String(x.lo) : [Math.floor(x.lo * 100) / 100, Math.ceil(x.hi * 100) / 100].join(' – ');

export function renderComparison(data) {
  const rows = metrics.map(([key, label]) => {
    const result = data.comparison[key];
    if (!result) return h('tr', null, h('th', {scope:'row'}, label), h('td', {colspan:4}, 'Withheld for unassigned elemental damage'));
    const tone = result.verdict === 'HIGHER' ? 'ice' : result.verdict === 'LOWER' ? 'block' : 'quiet';
    return h('tr', null, h('th', {scope:'row'}, label),
      h('td', null, range(data.current.metrics[key])), h('td', null, range(data.candidate.metrics[key])),
      h('td', null, range(result.delta)), h('td', null, chip(result.verdict.toLowerCase(),tone)));
  });
  return h('section', {class:'card'}, h('h3', null, 'Weapon inputs'),
    h('div', {class:'scroll'}, h('table',{class:'grid'},
      h('thead',null,h('tr',null,['Metric','Current','Candidate','Change','Result'].map(k=>h('th',{scope:'col'},k)))),
      h('tbody',null,rows))),
    h('p',{class:'fine'},'Ranges allow for tooltip rounding. Overlap leaves the result unresolved. Compare one shard separately from the arrow.'),
    h('p',{class:'fine'},'These figures exclude quiver bonuses, crit, accuracy, extra projectiles, skill levels, enemy defences and sustain. They cannot predict your character DPS.'));
}

export function mountCompare(root,ctx) {
  const out=h('div',{class:'output','aria-live':'polite'});
  let revision=0;
  function reset(){ revision++; clear(out); }
  function input(id){return h('textarea',{id,required:true,maxlength:24000,spellcheck:'false',autocomplete:'off',
      placeholder:'Paste the full English bow tooltip here',oninput:reset});}
  const current=input('compare-current'),candidate=input('compare-candidate');
  const go=h('button',{class:'primary',type:'submit'},'Compare bows');
  const sample=h('button',{type:'button',onclick:()=>{
    reset();
    const header='Item Class: Bows\nRarity: Rare\nSynthetic bow\nIronwood Shortbow\n--------\nPhysical Damage: ';
    const footer='\nAttacks per Second: 1.25\n--------\nItem Level: 70';
    current.value=header+'150-250'+footer;
    candidate.value=header+'120-200\nLightning Damage: 20-150'+footer;
  }},'Load synthetic example');
  async function run(e){
    e.preventDefault();
    reset();
    const request=revision;
    go.disabled=true;
    try{
      const result=await ctx.api.compare(current.value,candidate.value);
      if(request===revision)out.append(renderComparison(result));
    } catch(err){if(request===revision)out.append(notice(err.message,'block'));}
    finally{go.disabled=false;}
  }
  const field=(name,input)=>h('div',{class:'field'},h('label',{for:input.id},name),input);
  root.append(h('form',{class:'card',onsubmit:run},
    h('h2',null,'Compare two bows'),
    h('p',{class:'fine'},'Paste both weapon headers through Item Level. Include every damage type and attacks per second. Missing elements count as zero. PoB item text without displayed damage cannot be used here.'),
    h('div',{class:'bow-pair'},field('Current bow',current),field('Candidate bow',candidate)),
    h('div',{class:'actions'},go,sample)),out);
}
