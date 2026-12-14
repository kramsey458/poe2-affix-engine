const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const html=fs.readFileSync("Affix-index.html","utf8"), src=html.split("<script>")[1].split("</script>")[0];
class Tag {constructor(){this.value="";this.children=[]} replaceChildren(...xs){this.children=xs;if(xs[0]?.label)this.value=xs[0].value}append(x){this.children.push(x)}}
const all={}, document={getElementById:k=>all[k]??=new Tag(),createElement:()=>new Tag()};
document.getElementById("ilvl").value="82";
vm.runInNewContext(src,{document,Option:class{constructor(label,value){this.label=label;this.value=value}}});
assert.equal(all.slot.children.length,24);
assert.equal(all.results.children.length,144);
all.slot.value="Quivers";all.slot.onchange();assert.equal(all.results.children.length,97);
all.query.value="projectile skills";all.query.oninput();assert.equal(all.results.children.length,1);
all.ilvl.value="4";all.ilvl.oninput();assert.equal(all.results.children.length,0);
all.pool.value="desecrated";all.query.value="Ulaman";all.side.value="P";all.side.oninput();assert.equal(all.results.children.length,1);
assert.equal(all.ilvl.disabled,true);
console.log("PASS offline index, 24 tables, groups, levels, sides and pool filters");
