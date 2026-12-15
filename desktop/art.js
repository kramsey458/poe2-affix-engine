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
  const sky=grad('sky',['#61e0bb','#197772','#174049','#152532','#101b24'],true);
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
    const bow=group(item,'translate(-6 -8) rotate(-30) scale(0.99)');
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

// Small, locally drawn currency emblems. Shape as well as colour identifies the class.
export function emblem(name){
  const orb=/Orb|Bauble|Whetstone/.test(name);
  const omen=/Omen/.test(name);
  const crystal=/Essence/.test(name);
  const regal=name==='Regal Orb',bone=/^Preserved /.test(name);
  const palette=regal?['#ffedb4','#da9144','#563219']:
    bone?['#fff8d7','#cfbe92','#563f34']:
    /Crystallisation/.test(name)?['#ecd9ff','#8187ff','#363890']:
    /Augmentation|Annulment/.test(name)?['#e5faff','#7eb5e7','#264a8c']:
    /Transmutation/.test(name)?['#f9e5be','#c49868','#664829']:
    omen?['#f1caff','#995fec','#422084']:orb?['#fff5bf','#eda44e','#723617']:
    crystal?['#c5faff','#38bada','#254aab']:['#e6ffed','#6dd7b9','#296954'];
  const ns='http:/'+'/www.w3.org/2000/svg';
  const make=(tag,attrs,parent)=>{
    const el=document.createElementNS(ns,tag);
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
    parent?.append(el);
    return el;
  };
  const root=make('svg',{viewBox:'0 0 48 48','aria-hidden':'true',class:'currency'});
  const id='material'+(++serial);
  const g=make('radialGradient',{id,cx:'.35',cy:'.25',r:'.8'},make('defs',{},root));
  palette.forEach((v,i)=>make('stop',{offset:i/2,'stop-color':v},g));
  const shine='url'+'(#'+id+')';
  const path=(d,fill,stroke='none',sw=1,transform='')=>make('path',{d,fill,stroke,transform,'stroke-width':sw,'stroke-linejoin':'round'},root);
  const circle=(r,fill,stroke='none',sw=1)=>make('circle',{cx:24,cy:24,r,fill,stroke,'stroke-width':sw},root);
  const [light,mid,dark]=palette;
  if(regal){
    circle(19,shine,'#ffdb9a',1.3);
    circle(15,'#312536',dark,1);
    path('M9 15 17 21 24 10 31 21 39 15 34 30H14Z',shine,light,1.4);
    path('M15 33H33L30 36H18Z',light,mid);
    path('M24 17 28 23 24 28 20 23Z','#92e0ff','#fff7e6');
  }else if(bone&&/Jawbone/.test(name)){
    path('M5 6 14 9 13 22Q20 31 32 28L44 25 41 34 26 41 13 37 4 25Z',shine,light,1.4);
    path('M13 23 16 14 20 26 23 20 27 28 32 21 34 27 42 15 41 28 26 32 16 29Z',light,'#ac8e69',1);
    path('M8 13 8 24 16 34 27 37 37 33','none',dark,2);
  }else if(bone){
    path('M5 9Q22 29 43 9L42 19 31 25 29 39 19 39 17 25 6 19Z',shine,light,1.4);
    path('M10 19 19 23 24 33 29 23 38 19 30 30 24 35 18 30Z',dark);
  }else if(orb){
    circle(19,shine,'#ffe6b3');circle(16,'none',dark,1.7);
    for(const angle of [0,120,240]){
      const turn='rotate('+angle+' 24 24)';
      path('M15 13Q23 4 33 13L30 22 24 26 18 22Z',shine,dark,1.2,turn);
      path('M16 14 23 16 21 19 18 18ZM32 14 25 16 27 19 30 18Z',dark,'none',1,turn);
      path('M20 11Q24 8 28 11L24 13Z',light,'none',1,turn);
    }
    circle(3,light,dark);
  }else if(omen){
    circle(17,shine,'#cc9cff');circle(14,'#2c1b47','#8359b9');
    for(const a of [0,90,180,270])path('M24 1 28 13 24 9 20 13Z',light,mid,1,'rotate('+a+' 24 24)');
    path('M6 24Q24 6 42 24 24 42 6 24Z',shine,light);
    circle(8,dark,mid);
    const sign=/Crystallisation/.test(name)?'M24 14 30 24 24 34 18 24Z':
      /Exaltation/.test(name)?'M22 17H26V22H31V26H26V31H22V26H17V22H22Z':
      /Light/.test(name)?'M17 22H31V26H17Z':'M24 15 28 24 24 33 20 24Z';
    path(sign,light);
  }else{
    for(const a of [-43,43,0]){
      const turn='rotate('+a+' 24 35)';
      path('M24 2 33 16 30 35 24 43 18 35 15 16Z',shine,light,.8,turn);
      path('M24 2 24 19 15 16Z',light,'none',1,turn);
      path('M24 19 33 16 30 35 24 43Z',dark,'none',1,turn);
      path('M24 19 18 35 15 16Z',mid,'none',1,turn);
      path('M24 2 24 19 30 35','none',light,.8,turn);
    }
    path('M4 28 16 33 24 40 32 33 44 28 36 40 24 45 12 40Z','#af7b47','#ffe3a0');
    path('M24 30 29 37 24 44 19 37Z',shine,'#ffe4a4');
  }
  return root;
}
