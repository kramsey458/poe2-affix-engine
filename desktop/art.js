// Original vector illustrations for the local item banner.
let serial=0;
export function illustration(slot){
  const ns='http:/'+'/www.w3.org/2000/svg';
  const el=(parent,tag,attrs={})=>{
    const n=document.createElementNS(ns,tag);
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
    if(parent)parent.append(n);
    return n;
  };
  const root=el(null,'svg',{viewBox:'0 0 400 196',preserveAspectRatio:'xMaxYMid meet','aria-hidden':'true',class:'landscape'});
  const defs=el(root,'defs'),prefix='art'+ ++serial;
  function grad(id,colors,radial=false){
    const g=el(defs,radial?'radialGradient':'linearGradient',{id:prefix+id,...(radial?{}:{x1:0,y1:0,x2:0.25,y2:1})});
    colors.forEach((color,i)=>el(g,'stop',{offset:i/(colors.length-1),'stop-color':color}));
    return 'url'+'(#'+prefix+id+')';
  }
  const gold=grad('au',['#ffebaa','#aa6b31','#ffdc8d','#8a4a1e','#e7ab57']);
  const steel=grad('ag',['#a6d3d7','#233740','#769aab','#172932','#64979e']);
  const sky=grad('sky',['#8cbbbd','#386570','#203941','#16232a','#131b20'],true);
  const path=(p,d,fill='none',stroke='none',w=1)=>el(p,'path',{d,fill,stroke,'stroke-width':w,'stroke-linejoin':'round','stroke-linecap':'round'});
  const group=(p,transform)=>el(p,'g',{transform});
  el(root,'ellipse',{cx:240,cy:98,rx:250,ry:180,fill:sky});
  let seed=321;
  const rand=()=>((seed=seed*16807%2147483647)/2147483647);
  for(let i=0;i<112;i++)el(root,'circle',{cx:rand()*400,cy:rand()*174,r:rand()*.94,fill:'#ffebbc',opacity:rand()*.85});
  const disc=group(root,'translate(246 94)');
  for(const r of [69,75,92,95])el(disc,'circle',{r,fill:'none',stroke:'#ffe19e','stroke-width':.7,opacity:.42});
  for(let a=0;a<360;a+=5){
    const tick=group(disc,'rotate('+a+')');path(tick,a%30?'M0 88v3':'M0 80v18','none','#c4b087',.75);
  }
  for(let i=0;i<3;i++){
    let line='M0 205';
    for(let x=0;x<=410;x+=5)line+='L'+x+' '+(109+i*25+Math.sin(x/28+i)*15+Math.sin(x/11)*7+rand()*8);
    path(root,line+' V204Z',['#25414a','#192e37','#14222b'][i]);
  }
  for(let i=0;i<90;i++){
    const x=rand()*420-10, y=167+rand()*47, size=.25+rand()*1.1;
    const tree=group(root,'translate('+x+' '+y+') scale('+size+')');
    path(tree,'M0 -51L-5 -33L-2 -34L-8 -22L-4 -24L-11 -11L-5 -13L-14 1H14L6 -13L11 -11L4 -24L8 -22L2 -34L5 -33Z','#101c24');
  }
  const item=group(root,'translate(243 92)');
  function jewel(g,x,y,r=1){
    const j=group(g,'translate('+x+' '+y+') scale('+r+')');
    path(j,'M-9 0 0 -13 9 0 0 13Z','#121c25',gold,2);
    path(j,'M-6 0 0 -9 6 0 0 9Z','#00a9c2','#b1fff0',1);
    path(j,'M-6 0 0 -9 0 0Z','#d9ffff');path(j,'M0 0 6 0 0 9Z','#004268');
  }
  if(slot==='Bows'){
    const bow=group(item,'translate(-6 -12) rotate(-24) scale(1.04)');
    path(bow,'M-138 19 0 60 138 19','none','#cbdacb',1);
    for(const s of [-1,1]){
      const arm=group(bow,'scale('+s+' 1)');
      path(arm,'M2 -2C44 -8 45 -26 80 -21Q100 -18 119 7Q133 23 146 17Q137 31 110 16C97 5 94 -10 68 -6Q52 -5 31 8L8 6Z','#111720','#131517',6);
      path(arm,'M2 -2C44 -8 45 -26 80 -21Q100 -18 119 7Q133 23 146 17Q137 31 110 16C97 5 94 -10 68 -6Q52 -5 31 8L8 6Z',gold,'#eaca91',1.4);
      path(arm,'M26 -2Q77 -38 104 -5L124 16Q110 9 99 -2Q80 -22 36 4Z','#1b2729','#4e3424',1);
      path(arm,'M30 -2Q73 -27 93 -11','none','#86efef',1.6);
      path(arm,'M18 2 40 -13 58 -30 56 -19 78 -28 60 -12 46 -7 34 12Z',steel,gold,2);
      path(arm,'M32 2 59 -17 43 -1 39 7Z',gold);
      path(arm,'M94 -17 114 -11 110 -6 137 11 120 7 129 16 113 10Z',steel,gold,1.6);
      path(arm,'M65 -19Q95 -22 112 6M46 -6 58 -20','none','#fff1bd',1.3);
      path(arm,'M17 6Q41 16 57 -4L39 20 12 10Z',gold,'#5e3923');
      jewel(arm,32,0,.72);
      path(arm,'M118 11 141 19 131 23Z',gold);
    }
    path(bow,'M-17 -4H17V7H-17Z','#673d26',gold,2);
    for(let x=-16;x<16;x+=4)path(bow,'M'+x+' -4l3 11','none','#cd955f',1.6);
    jewel(bow,0,0,.84);
  }else{
    const tile=group(item,'scale(1.25)');
    const shapes={
      Rings:'M-18 -24A34 34 0 1 0 18 -24L6 -13A22 22 0 1 1 -6 -13Z',
      Amulets:'M-44 -43 -25 -3 -14 20 0 38 14 20 25 -3 44 -43 19 -6 0 9 -19 -6Z',
      Quivers:'M-36 -23 -28 -32 31 -20 25 -9 1 46 -26 39Z M-22 -26 -18 -55 -12 -46 -12 -24 M0 -23 9 -54 14 -45 7 -22 M16 -19 32 -48 33 -38 20 -15',
      Boots:'M-23 -39 15 -39 5 7 20 25 40 31 39 41 -26 41 -28 24 -21 4Z',
      Gloves:'M-22 43 -23 13 -40 -10 -36 -18 -22 -9 -21 -35 -14 -37 -11 -12 -9 -43 -1 -44 1 -12 5 -41 12 -39 12 -9 20 -32 27 -28 25 6 18 15 20 43Z',
      Helmets:'M-33 29 -34 -7Q-26 -58 0 -42 29 -46 34 -7L32 30 12 42 14 0 30 -7 4 -5 0 30 -5 -5 -30 -7 -14 0 -13 42Z',
      Body:'M-43 -32 -18 -44 Q0 -19 18 -44L43 -32 30 -12 24 36 0 45 -24 36 -30 -12Z',
      Belts:'M-62 -15H62V15H-62Z M-20 -25H20V25H-20Z'
    };
    path(tile,shapes[slot.split('_')[0]]||shapes.Rings,steel,gold,3);
    jewel(tile,0,slot==='Rings'?-25:3,1.5);
  }
  for(const [x,y] of [[309,47],[168,115],[351,83],[193,34]]){
    path(group(root,'translate('+x+' '+y+')'),'M-6 0 -1 -1 0 -8 1 -1 6 0 1 1 0 8 -1 1Z','#ffecb2');
  }
  return root;
}
