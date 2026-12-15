import csv, json, pathlib
from pathlib import Path
rows=list(csv.DictReader(open('data/mods.csv',encoding='utf-8-sig')))
rows.extend(csv.DictReader(open('data/expanded-mods.csv',encoding='utf-8-sig')))
data=[[x[k] for k in ['class','pool','side','level','effect','name','group','tags']] for x in rows]
page=r"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Ice Shot · SSF affix index</title>
<style>body{background:#0c1820;color:#eff8fb;font:16px/1.5 system-ui;margin:3vw auto;padding:0 3%;max-width:1240px}h1{font:2.3rem Georgia;margin:8px 0}a,strong,#count{color:#8de7dd}small,td:last-child,p{color:#bdcdd4}small{letter-spacing:.09em}label{display:grid;font-size:14px;gap:5px}section{display:flex;gap:14px;flex-wrap:wrap}input,select{font:inherit;color:white;background:#182e3d;border:1px solid #527686;border-radius:5px;padding:9px}table{border-collapse:collapse;width:100%;text-align:left}td,th{padding:10px 9px;border-bottom:1px solid #294351;vertical-align:top}th{color:#ffcf88;background:#172935;position:sticky;top:0}tr:hover{background:#193442}#count{margin:18px 0}#grid{overflow:auto;max-height:64vh}td:nth-child(2){font-variant-numeric:tabular-nums}td:last-child{overflow-wrap:anywhere;max-width:26em;font-size:14px}</style>
<small>CONQUERORS OF WRAECLAST &nbsp; / &nbsp; 1.0.0b &nbsp; / &nbsp; 14 DEC 2026</small>
<h1>Ice Shot <span style="color:#91ccc4">·</span> SSF affix index</h1>
<p>Choose a base class and pool. Search by wording, family, name or tag. <strong>Level filters apply only to normal rolls.</strong> Other rows show database levels, which need not be item requirements. No spawn odds are implied.</p>
<section><label>Base class<select id="slot"></select></label><label>Pool<select id="pool"></select></label><label>Side<select id="side"><option value="">Both</option><option value="P">Prefix</option><option value="S">Suffix</option></select></label><label>Item level<input type="number" id="ilvl" min="1" max="100" value="82"></label><label style="flex:1">Search<input type="search" id="query" placeholder="e.g. projectile or ColdDamage"></label></section>
<div id="count" role="status"></div><div id="grid"><table><thead><tr><th>Side</th><th>Level</th><th>Effect</th><th>Name or source</th><th>Group and tags</th></tr></thead><tbody id="results"></tbody></table></div>
<p>Ordinary rares generally have three prefixes and three suffixes. Special items and pools have their own rules. A shared family can exclude another roll. A missing family in a special pool does not prove an item is eligible. <a id="source">Check live PoE2DB data</a></p>
<script>const data=INDEX, el=id=>document.getElementById(id), val=id=>el(id).value;
function opts(id,items){el(id).replaceChildren(...Array.from(new Set(items), x=>new Option(x,x)))}
function pools(){opts('pool',data.filter(r=>r[0]===val('slot')).map(r=>r[1]));el('pool').value='normal';draw()}
function draw(){const slot=val('slot'),pool=val('pool'),side=val('side'),query=val('query').toLowerCase().trim().split(/\s+/);el('ilvl').disabled=pool!=='normal';
 const found=data.filter(r=>r[0]===slot && r[1]===pool && (!side||r[2]===side) && (pool!=='normal'||+r[3]<=+(val('ilvl')||100)) && query.every(q=>r.slice(4).join(' ').toLowerCase().includes(q))).sort((a,b)=>a[2].localeCompare(b[2])||a[6].localeCompare(b[6])||b[3]-a[3]);
 el('count').textContent=found.length+' matching rows  /  '+data.length.toLocaleString()+' indexed';
 el('results').replaceChildren(...found.map(r=>{let tr=document.createElement('tr'); for(let x of [r[2],r[3],r[4],r[5],[r[6],r[7]].filter(Boolean).join(' · ')]){let td=document.createElement('td');td.textContent=x;tr.append(td)}return tr}));
 el('source').href='https://poe2db.tw/us/'+slot+'#ModifiersCalc';el('grid').scrollTop=0}
opts('slot',data.map(r=>r[0]));el('slot').onchange=pools;for(let k of ['side','ilvl','pool','query'])el(k).oninput=draw;pools();</script></html>"""
Path('Affix-index.html').write_text(page.replace('INDEX',json.dumps(data,ensure_ascii=False).replace('</','<\\/')),encoding='utf8')

print('Indexed',len(rows),'rows')
