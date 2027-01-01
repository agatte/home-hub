'use strict';
function textAt(g,str,x,y,color,size,font='Consolas, monospace',align='center'){
 g.textAlign=align;g.fillStyle=color;g.font=size+'px '+font;g.fillText(str,x,y)
}
function round(g,x,y,w,h,r,color){g.beginPath();g.roundRect(x,y,w,h,r);g.fillStyle=color;g.fill()}
function ring(g,x,y,r,color,w=1){g.strokeStyle=color;g.lineWidth=w;g.beginPath();g.arc(x,y,r,0,2*Math.PI);g.stroke()}
function chartXY(az,el){
 const {ax,ay,r}=scene
 return [ax-Math.sin(az*rad)*r*(1-el/90),ay-Math.cos(az*rad)*r*(1-el/90)]
}
function prepare(){
 if(stage==='sail'||stage==='cover'&&coverPlate){boatResize();return}
 const W=view.clientWidth,H=view.clientHeight,d=Math.min(2,devicePixelRatio||1)
 if(!W||!H||!night)return
 view.width=bg.width=Math.round(W*d);view.height=bg.height=Math.round(H*d)
 b.setTransform(d,0,0,d,0,0);c.setTransform(d,0,0,d,0,0)
 const sm=W<650,ax=sm?W*.728:W*.719,ay=sm?H*.505:H*.4
 const r=sm?Math.min(W*.233,H*.228):Math.min(H*.337,W*.209)
 const deck=H*.895
 scene={W,H,d,ax,ay,r,sm,deck}
 const rand=random(night.p.site)
 let colors=night.dark?['#061329','#112e4e','#235175','#aa6975','#ffbf7f']:['#132540','#254f70','#619cb5','#eba878','#fed195']
 b.fillStyle=wash(b,0,deck,...colors);b.fillRect(0,0,W,H)
 halo(b,W*.57,H*.63,W*.44,'242,139,86',.36,.29)
 halo(b,ax,ay,r*2.4,'55,154,177',.45)
 // An engraved sky chart suspended in the window.
 for(let i=0;i<W*1.6;i++){
  const x=rand(0,W),y=rand(0,deck)
  if(Math.hypot(x-ax,y-ay)<r+2)continue
  b.globalAlpha=rand(.13,.65);oval(b,'#ffe2bc',x,y,rand(.22,.92))
 }
 b.globalAlpha=1
 for(let i=0;i<43;i++){
   const x=rand(0,W),y=rand(deck*.63,deck*.92)
   b.globalAlpha=rand(.07,.25)
   const w=rand(45,220)
   line(b,'#fbcaa3',rand(.4,1.3),[x,y,x+w,y-rand(0,3)])
 }
 b.globalAlpha=1
 // Three ranks of rooftops, mast lights and warm windows.
 for(let j=0;j<3;j++){
  const color=['#62546a','#343951','#14263a'][j]
  for(let x=-5;x<W;){
   const w=rand(15,46)+j*6,y=deck-H*rand(.04,.22)+j*H*.035
   b.fillStyle=color;b.fillRect(x,y,w+1,H-y)
   if(rand()<.6){b.fillRect(x+w*.18,y-4,w*.57,5);b.fillRect(x+w*.2,y-7,3,8)}
   if(rand()<.5)path(b,'M'+x+' '+y+'l'+w/2+' -10l'+w/2+' 10Z',color)
   line(b,'#ffb07070',1,[x,y,x+w,y])
   for(let xx=x+5;xx<x+w-4;xx+=7) for(let yy=y+6;yy<deck;yy+=8){
    const z=rand()
    if(z<.47)continue
    b.fillStyle=z>.8?'#ffcf83':z>.6?'#db8855':'#95bdc5'
    b.fillRect(xx,yy,rand(1,3),rand(1,4))
    if(z>.9)halo(b,xx,yy,8,'245,148,67',.7)
   }
   x+=w
  }
 }
 const mx=W*.437,my=deck-.255*H
 for(let j=0;j<2;j++){
  const x=j?W*.96:mx,y=j?my+H*.09:my
  line(b,'#192238',1,[x-10,deck,x,y,x+10,deck])
  for(let i=1;i<9;i++){const l=i*1.2;line(b,'#253048',.9,[x-l,y+i*9,x+l,y+(i+1)*9,x-l,y+(i+2)*9])}
  halo(b,x,y,10,'255,77,37',.98);oval(b,'#ff8356',x,y,1.8)
 }
 for(let i=0;i<3;i++){
  const dy=i*5
  path(b,'M0 '+(deck-65+dy)+' Q'+(W*.48)+' '+(deck+30+dy)+' '+W+' '+(deck-45+dy),null,'#0c1c2add',1.2)
 }
 b.fillStyle=wash(b,deck-30,deck,'#19122200','#151525c2');b.fillRect(0,deck-35,W,50)
 const glass=b.createLinearGradient(0,0,W,0)
 for(const [k,v] of [[0,'#061226ce'],[.36,'#0f152200'],[.9,'#020f1e09'],[1,'#061426c8']])glass.addColorStop(k,v)
 b.fillStyle=glass;b.fillRect(0,0,W,H)
 if(!sm){
  for(const x of [W*.369,W*.96]){
    b.fillStyle='#081422';b.fillRect(x,0,9,H);b.fillStyle='#544955';b.fillRect(x+8,0,2,H)
    b.fillStyle='#9ad5ed16';b.fillRect(x-8,0,8,H)
  }
 }
 b.fillStyle=wash(b,deck-10,H,'#674039','#422837','#172233','#0d1426');b.fillRect(0,deck-10,W,H-deck+10)
 line(b,'#ef9856',2,[0,deck-10,W,deck-10])
 for(let i=0;i<85;i++){const x=rand(0,W),y=rand(deck-7,H);line(b,i%3?'#0b132659':'#df986927',.8,[x,y,x+rand(5,190),y-2])}
 halo(b,W*.42,deck,W*.32,'235,128,64',.36,.15)
 if(mode==='map'&&stage==='cover')drawMap(b)
 else{
  oval(b,'#0a1c31e6',ax,ay,r+6);ring(b,ax,ay,r+6,'#f3ce88aa',.8);ring(b,ax,ay,r,'#b8dbdc66')
  for(let i=0;i<72;i++){
   const angle=i*5*rad
   line(b,i%9?'#bfecf07a':'#ffdfab',i%9?.65:1.3,[ax+r*Math.sin(angle),ay+r*Math.cos(angle),ax+(r-(i%9?3:7))*Math.sin(angle),ay+(r-(i%9?3:7))*Math.cos(angle)])
  }
  for(const el of [30,60])ring(b,ax,ay,r*(1-el/90),'#8dcae333',.8)
  for(let i=0;i<4;i++){
    const [x,y]=chartXY(i*90,0)
    line(b,'#a3dbe42e',.7,[ax,ay,x,y])
    textAt(b,'NESW'[i],ax+(x-ax)*.89,ay+(y-ay)*.89+4,'#e3bb83',sm?9:11)
  }
  for(const s of night.stars){
   const [x,y]=chartXY(s.az,s.alt)
   const k=s.bright?3.6:1.3
   if(s.bright){halo(b,x,y,12,'107,217,241',.65);star(b,x,y,k,'#b9eaff')}
   oval(b,'#fffadd',x,y,s.bright?1.5:.84)
  }
  const p=night.pass
  if(p){
    if(night.matchStar){
     const [sx,sy]=chartXY(night.near.az,night.near.alt)
     ring(b,sx,sy,9,'#83ffea',1.7);star(b,sx,sy,5,'#cafff5')
     const dir=sx>ax?-1:1
     const h=night.lore.companion
     const partner=h&&night.stars.find(s=>s.name===h.star)
     if(partner){
      const [tx,ty]=chartXY(partner.az,partner.alt)
      b.save()
      b.setLineDash([2,4]);line(b,'#98ead980',1,[tx,ty,sx,sy]);b.restore()
      ring(b,tx,ty,6,'#add2f4',1.2);star(b,tx,ty,4,'#d0f2fa')
      const sd=tx>ax?-1:1
      textAt(b,partner.name,tx+sd*9,ty+(ty<sy?-10:17),'#c7e6fd',sm?10:13,'Georgia',sd<0?'right':'left')
     }
     textAt(b,night.near.name,sx+dir*11,sy+(partner&&sy>chartXY(partner.az,partner.alt)[1]?17:-12),'#a1ffed',sm?10:13,'Georgia',dir<0?'right':'left')
    }
    b.beginPath()
    for(let i=0;i<=100;i++){
      const m=marker(night,i/100),pt=chartXY(m.azimuth,m.elevation)
      if(i)b.lineTo(...pt);else b.moveTo(...pt)
    }
    b.strokeStyle='#ffd794';b.lineWidth=1.55;b.setLineDash([3,4]);b.stroke();b.setLineDash([])
  }else{
    const [x,y]=chartXY(night.focus.az,night.focus.alt)
    ring(b,x,y,7,'#ffd895',1)
    if(night.lore)textAt(b,night.focus.name,x,y-13,'#a1ffed',sm?10:13,'Georgia')
  }
  if(!sm){round(b,ax-68,ay+r+10,136,21,8,'#091625de');textAt(b,stage==='reply'?'F I E L D   /   R A D I O':night.pass?'I S S    /    O R B I T':'S T A R    C H A R T',ax,ay+r+24,'#fff3cb',10)}
 }
 if(!sm)radio(b,W*.37,deck,Math.min(.88,W/1170,H/490));else radio(b,W*.49,deck,Math.min(W*.0016,H*.0012))
 if(mode==='letter'&&stage==='cover'){
  b.save();b.translate(W*.67,H*.4);b.rotate(-.065)
  const sc=Math.min(W/1000,H/490);b.scale(sc,sc)
  round(b,-183,-100,366,200,5,'#f7e3bd')
  line(b,'#ab754f',2,[-181,-98,0,20,182,-98])
  oval(b,'#ae4932',0,15,25);star(b,0,15,17,'#ffe0a3')
  textAt(b,'From '+companion+', for the road home',0,70,'#683e32',21,'Georgia')
  b.restore()
 }
 // Static paper grain.
 for(let i=0;i<W*H*.089;i++){b.fillStyle=rand()>.47?'#f8dfbc13':'#1510241c';b.fillRect(rand(0,W),rand(0,H),.85,1)}
 draw(0)
}
function drawMap(g){
 const {ax,ay,W,H,sm}=scene
 const s=Math.min(W*(sm?.53:.49)/2000,H*.69/1200)
 g.save();g.translate(ax-1000*s,ay-575*s);g.scale(s,s)
 for(const state of states){const path=new Path2D(state.path);g.fillStyle=state===night.p.state?'#d59b61':'#143950';g.fill(path,'evenodd');g.strokeStyle='#719da8';g.lineWidth=2;g.stroke(path)}
 for(const t of trip.sample?[sample]:stays){
  const {x,y}=locations.get(t.site);halo(g,x,y,90,'255,192,94',1);oval(g,'#fff4cc',x,y,13);ring(g,x,y,29,'#fff2bb',3)
 }
 g.restore()
}
function radio(g,x,y,s){
 g.save();g.translate(x,y);g.scale(s,s)
 round(g,0,-111,185,122,11,'#1e1319');round(g,2,-110,181,117,10,'#ab6844')
 round(g,6,-105,173,108,9,'#563138');round(g,11,-100,163,96,8,'#262638')
 round(g,20,-90,144,33,5,'#b26d43');round(g,22,-88,140,29,4,'#ffd78c')
 for(let i=0;i<28;i++)line(g,'#5f3d38',1,[26+i*4.85,-84,26+i*4.85,-(i%5?79:75)])
 line(g,'#b04532',2,[93,-89,93,-59])
 textAt(g,'N I G H T   M A I L',89,-64,'#664134',9)
 for(let i=0;i<6;i++)line(g,'#090e19',2.7,[22,-46+i*6,99,-46+i*6])
 for(const dx of [122,153]){oval(g,'#10121b',dx,-31,14);ring(g,dx,-31,12,'#ebaf6b',1.4);line(g,'#ffe6bc',2,[dx,-31,dx+4,-39])}
 halo(g,88,-78,115,'255,166,58',.38,.48);g.restore()
}
function draw(t){
 if(!scene)return
 const {W,H,sm,deck,ax,ay,r}=scene
 c.drawImage(bg,0,0,W,H)
 const u=stage==='cover'?.25:stage==='letter'?bull(night):playhead
 const m=marker(night,u)
 if(stage==='reply'&&currentSignal){
  const s=currentSignal,heights=s.bins,k=bandIndex(s,u),max=Math.max(...heights,1),d=Math.min(86,heights.length)
  oval(c,'#091b2afa',ax,ay,r+3);ring(c,ax,ay,r+3,'#b7efdf',1.2);ring(c,ax,ay,r*.86,'#68acc366')
  for(let j=0;j<d;j++){
   const ix=Math.floor(j*heights.length/d),angle=j/d*2*Math.PI-Math.PI/2
   const from=r*.45,to=from+r*.36*heights[ix]/max
   const selected=Math.floor(k*d/heights.length)===j
   line(c,selected?'#ffd286':j/d<=u?'#8ee2d3':'#4f7783',selected?5:2,[ax+Math.cos(angle)*from,ay+Math.sin(angle)*from,ax+Math.cos(angle)*to,ay+Math.sin(angle)*to])
   if(selected){halo(c,ax+Math.cos(angle)*to,ay+Math.sin(angle)*to,r*.27,'250,151,66',.5);star(c,ax+Math.cos(angle)*to,ay+Math.sin(angle)*to,7,'#ffdfa2')}
  }
  textAt(c,fieldMode(s.mode)?heights[k]+'':s.mode==='picture'?Math.round(u*100)+'%':heights[k]+'',ax,ay+r*.045,'#ffdfad',r*.26,'Georgia')
  textAt(c,fieldMode(s.mode)?'MESSAGES':s.mode==='picture'?'PICTURE':'LEVEL',ax,ay+r*.235,'#b4ded9',Math.max(8,r*.087))
 }else if(!((mode==='map'||mode==='letter')&&stage==='cover')){
  const [x,y]=chartXY(m.azimuth,m.elevation)
  line(c,'#a6dcd957',.85,[ax,ay,x,y])
  if(!night.pass)line(c,'#fec078',1.6,[ax,ay,...chartXY(m.azimuth,0)])
  halo(c,x,y,23,'255,174,63',1);star(c,x,y,9,'#fff1b6');oval(c,'#fff9df',x,y,3)
  ring(c,x,y,10+1.3*Math.sin(t*2),'#ffdd99c9')
  if(stage==='letter'&&night.near){
   const [ex,ey]=chartXY(night.near.az,night.near.alt)
   halo(c,ex,ey,19,'114,255,215',.75);ring(c,ex,ey,8,'#a2ffe4',1.5);star(c,ex,ey,4,'#bdfff1')
  }
  if(stage==='tune'&&onTarget(night,u))ring(c,x,y,16,'#a1ffe3',2)
 }
 c.save()
 const scale=sm?Math.min(W*.467/435,H*.44/350):Math.min(H*.509/350,W*.34/435)
 c.translate(W*(sm?.005:.027),deck+12-342*scale);c.scale(scale,scale)
 cat(c,t,{watch:stage==='cover'?.56:1-2*u,doze:stage==='letter'?.31:0,touch:reduce?0:clamp((performance.now()-tail)/1580)})
 c.restore()
}
function stamp(){
 const g=$('seal').getContext('2d');g.clearRect(0,0,300,280);g.save();g.translate(150,140);g.rotate(.17)
 const rust='#a34932'
 for(const r of [116,110,85])ring(g,0,0,r,rust,3)
 textAt(g,night.p.state.ab+'  ·  '+night.date.slice(0,4),0,-47,rust,19)
 for(let i=0;i<72;i++){
  const m=marker(night,i/71),a=m.azimuth*rad,d=70*(1-m.elevation/90)
  oval(g,rust,-Math.sin(a)*d,-Math.cos(a)*d,2)
 }
 if(night.lore){
  for(const name of [night.lore.star,night.lore.companion?.star]){
   const s=night.stars.find(x=>x.name===name)
   if(s){const d=70*(1-s.alt/90);star(g,-Math.sin(s.az*rad)*d,-Math.cos(s.az*rad)*d,10,rust)}
  }
 }
 const heard=letterSignal()
 if(heard){
  const vals=heard.bins,peak=Math.max(1,...vals)
  for(let i=0;i<vals.length;i++){
   const z=i/vals.length*2*Math.PI,r0=117,r1=r0+Math.min(19,19*vals[i]/peak)
   line(g,rust,2,[Math.sin(z)*r0,-Math.cos(z)*r0,Math.sin(z)*r1,-Math.cos(z)*r1])
  }
 }
 textAt(g,heard?frequencyLabel(heard.frequency).replace(' MHz',''):companion.slice(0,9).toUpperCase()+' / MAIL',0,63,rust,heard?.mode==='sea'?12:17);g.restore()
}
