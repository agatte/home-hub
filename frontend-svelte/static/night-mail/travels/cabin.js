'use strict';
// Draw in a 500-unit plate. The physical scene stays level as the paper turns.
function enamel(x,y,w,h){
 round(c,x-6,y+8,w+12,h+7,20,'#090f1c88')
 round(c,x-3,y-3,w+6,h+6,18,'#321b26')
 round(c,x,y,w,h,16,wash(c,y,y+h,'#ecb070','#965442','#4c2531'))
 round(c,x+4,y+4,w-8,h-8,13,wash(c,y,y+h,'#8a4534','#733433','#36202a'))
 for(let i=0;i<11;i++){
  const z=y+11+i*(h-18)/11
  line(c,'#ffd4a51a',1,[x+13,z,x+w-13,z])
 }
 round(c,x+13,y+13,w-26,h-26,8,'#e6a963')
 round(c,x+15,y+15,w-30,h-30,7,wash(c,y,y+h,'#122231','#253140','#131929'))
 for(const a of [x+19,x+w-19])for(const b of [y+19,y+h-19]){
  oval(c,'#e5a666',a,b,3)
  line(c,'#483342',1.3,[a-2,b+1,a+2,b-1])
 }
}
function paw(x,y,scale,col){
 c.save();c.translate(x,y);c.scale(scale,scale)
 for(const [a,b,r] of [[-14,-5,-.4],[-5,-13,-.2],[6,-13,.2],[15,-4,.4]])oval(c,col,a,b,4,6,r)
 oval(c,col,0,6,12,9);oval(c,col,-8,9,6,5);oval(c,col,8,9,6,5);c.restore()
}
function brassTicket(g,origin){
 const rust='#813d27'
 round(g,-101,-31,202,62,6,wash(g,-31,31,'#ffe8aa','#e2aa6c'))
 for(const x of [-98,98])oval(g,'#321c29',x,0,5)
 for(const x of [-93,91])for(let y=-24;y<25;y+=8)oval(g,rust,x,y,1)
 line(g,rust,1.4,[-86,-24,85,-24]);line(g,rust,1.4,[-86,24,85,24])
 for(const x of [69,79])oval(g,'#4f2b2b',x,-17,3.6)
 round(g,-81,-11,17,23,1,rust);round(g,-84,-13,23,3,1,rust)
 round(g,-65,-4,21,16,2,rust);round(g,-51,-13,5,12,1,rust)
 round(g,-53,-14,9,3,1,rust);round(g,-77,-7,8,7,1,'#ffdf98')
 for(const x of [-78,-65,-50]){oval(g,rust,x,14,5);oval(g,'#f7cc88',x,14,2)}
 textAt(g,origin.slice(0,17).toUpperCase(),22,-3,rust,11,'Georgia')
 textAt(g,'NIGHT MAIL  •  ONE FARE',22,13,rust,8)
}
function cabinWindow(w,h,t,seed){
 const dice=random(seed),sill=h*.77
 c.fillStyle=wash(c,0,h,'#08172e','#264968','#c68471','#5a3540');c.fillRect(0,0,w,h)
 for(let i=0;i<120;i++)oval(c,'#f8deb2a3',dice(0,w),dice(0,sill*.78),dice(.3,1.15))
 const x=w*.24
 halo(c,x,h*.34,127,'255,232,185',.23)
 oval(c,'#fce6b1',x,h*.34,29)
 riverKit.lunarShade(c,x,h*.34,29.4,night.a)
 for(let i=0;i<w;i+=18){
  const y=sill*.87-dice(10,75)-16*Math.sin(i/48)
  c.fillStyle='#1d2f45';c.fillRect(i,y,18,sill-y)
  if(dice()>.4)for(let k=y+6;k<sill-34;k+=9)if(dice()>.4)round(c,i+5,k,5,3,1,'#fac283')
 }
 c.fillStyle=wash(c,sill-58,sill,'#10243c','#384054');c.fillRect(0,sill-58,w,58)
 for(let i=0;i<120;i++){
  const xx=dice(0,w)+3*Math.sin(t+i)
  round(c,xx,dice(sill-57,sill),dice(2,26),dice(1,2),1,'#f3c68644')
 }
 for(const a of [0,.39*w,w]){
  round(c,a-13,0,26,sill,0,'#221827')
  round(c,a-9,0,17,sill,0,'#542e2d')
  round(c,a-5,0,2,sill,0,'#bb7151')
 }
 round(c,0,sill-17,w,20,0,'#35212a');round(c,0,sill-13,w,4,0,'#a16442')
 c.fillStyle=wash(c,sill,h,'#b87449','#79413a','#271b29');c.fillRect(0,sill,w,h-sill)
 for(let i=0;i<95;i++){
  const y=dice(sill,h)
  round(c,dice(-50,w),y,dice(16,187),1.2,0,'#f4b47129')
 }
 for(const end of [0,w])halo(c,end,h*.48,370,'5,8,20',.65)
 if(deck.ticket){
  const wide=w/h>=1.68,pinScale=Math.min(w*(wide?.182:.288)/202,h*.11/62)
  c.save();c.translate(w*(wide?.145:.23),h*(wide?.19:.195));c.rotate(-.12);c.scale(pinScale,pinScale)
  brassTicket(c,deck.ticket)
  oval(c,'#8a3c2e',0,-25,5);oval(c,'#ed965e',-1,-26,2)
  c.restore()
 }
}
function cabinDial(v,r,t,seed){
 enamel(-238,-132,476,264)
 textAt(c,r?'R E C E I V E R   •   M E M O R Y':'M O T H   •   S T O R Y   R E E L',0,-85,'#ffce95',14)
 const x=-195+v.dial*3.9,tuned=dialError(v)<=2
 round(c,-207,-66,414,86,8,'#8e5540')
 round(c,-204,-63,408,80,6,wash(c,-63,17,'#c57647','#ffe3a0','#e49c5f'))
 for(let i=0;i<=100;i+=2){
  const x=-195+i*3.9
  line(c,'#5b392b',1.1,[x,-55,x,i%10?-45:-33])
  if(i%10===0)textAt(c,''+i,x,-16,'#462729',12)
 }
 line(c,'#9d292e',3,[x,-61,x,16])
 ink.shape(c,'#8d2e26',[x-8,14,x,-1,x+8,14])
 halo(c,x,-5,30,'255,249,175',.6)
 const seedWind=random(seed)
 const strength=100-dialError(v)
 for(let i=0;i<28;i++){
  const k=seedWind(3,18)
  const a=i<Math.floor(28*strength/100)
  const y=a?k*.9+2*Math.sin(i+t*3):3
  round(c,-108+i*7.8,66-y,5,y*2,2,!a?'#405466':tuned?'#9fe5c7':'#f5bd75')
 }
 for(const [i,x] of [-157,157].entries()){
  oval(c,'#070f1d',x,70,36);ring(c,x,65,31,'#da9b60',3)
  oval(c,wash(c,32,96,'#56454a','#142033'),x,64,28)
  ring(c,x,64,23,'#996745',1.5)
  const angle=(i?140*v.dial/50-140:-54)*rad
  line(c,'#ffd08f',3,[x+Math.sin(angle)*14,64-Math.cos(angle)*14,x+Math.sin(angle)*26,64-Math.cos(angle)*26])
 }
 if(tuned)halo(c,0,65,107,'110,230,195',.22,.38)
}
function reelCard(r,v,t){
 enamel(-239,-154,478,308)
 textAt(c,r?'RECEIVER  /  '+frequencyLabel(r.frequency):'POST OFFICE   /   STORY REEL',0,-106,'#edc189',16)
 if(!r){
  c.save();c.rotate(-.043)
  round(c,-156,-73,312,172,4,wash(c,-73,99,'#fbe5b5','#deb382'))
  line(c,'#855740',1.6,[-156,-72,0,25,156,-72]);line(c,'#ab7656',1.4,[-156,99,-40,1]);line(c,'#ab7656',1.4,[156,99,40,1])
  paw(0,22,1.4,'#703632')
  for(let i=0;i<6;i++)line(c,'#97553577',1.1,[74,36+i*5,136,33+i*5])
  c.restore();return
 }
 if(r.mode==='picture'&&deck.bitmap){
  c.drawImage(deck.bitmap,-135,-90,270,202.5);return
 }
 const bins=r.bins,max=Math.max(1,...bins),dx=388/bins.length
 const high=peakBin(r)
 for(let i=0;i<bins.length;i++){
  const y=90*bins[i]/max
  round(c,-194+i*dx,-y*.75,Math.max(1,dx*.78),y+2,Math.min(2,dx*.28),i===high?'#ffbf6b':'#88d2c4')
 }
 for(let i=1;i<=2;i++)line(c,'#ffdfaf91',1,[-194+i*388/3,-75,-194+i*388/3,42])
 for(let i=0;i<3;i++)textAt(c,lanes[i].toUpperCase(),-129+i*129,63,'#ebd7b7',15)
 const note=r.mode==='fm'?r.ps+'  ·  PI '+r.pi:r.mode==='picture'?'ROBOT 36   /   AUDIO LEVEL':r.mode==='weather'?'AUDIO LEVEL   /   HISTORICAL':r.mode==='air'?'ADS-B   /   REPORTS PER SECOND':'AIS   /   REPORTS PER SECOND'
 textAt(c,note,0,107,'#ffce95',16)
}
function mechanism(v,goal){
 enamel(-236,-150,472,300)
 const wheel=machineKind(v.port)==='wheel',lamp=v.port===5
 textAt(c,machines[v.port].name.toUpperCase(),0,-100,'#ffcd93',17)
 if(v.port===4){
  for(const [i,val] of [v.press,goal].entries()){
   const x=-173+i*193,y=79-18*val
   round(c,x,-77,153,160,5,'#0c1d31')
   round(c,x+3,y,147,83-y,3,wash(c,y,83,'#5aabac','#123f58'))
   line(c,'#ade7d1',3,[x+3,y,x+149,y])
   for(let j=0;j<=8;j++)line(c,'#ffdaadba',1.5,[x+3,79-18*j,x+15,79-18*j])
   textAt(c,String(val),x+76,17,'#fff0c9',39,'Georgia')
   textAt(c,i?'LAKE':'CHAMBER',x+76,114,'#a5dcd3',16)
  }
  return
 }
 if(wheel){
  const targets=cogs(goal)
  for(const [i,k] of cogs(v.press).entries()){
   const x=(i-1)*118
   round(c,x-45,-73,90,153,9,'#412332')
   round(c,x-41,-70,82,145,6,wash(c,-70,75,'#a35a3f','#fdd08a','#873e31'))
   for(let j=0;j<3;j++){
    const y=49-46*j
    if(k===j){oval(c,'#3d2331',x,y,16);paw(x,y,.62,'#ffdea7')}
    else ring(c,x,y,6,'#754332',2)
    if(targets[i]===j){
     for(const a of [-1,1])ink.shape(c,'#ffdc85',[x+53*a,y-8,x+32*a,y,x+53*a,y+8])
    }
   }
   textAt(c,(i+1)+'',x,109,'#ffcf8a',17)
  }
 }else{
  for(let i=0;i<4;i++){
   const x=(i-1.5)*94,on=!!(v.press&(1<<i)),aim=!!(goal&(1<<i))
   if(lamp){
    oval(c,aim?'#ffdd98':'#182539',x,-54,10);ring(c,x,-54,10,'#ffc27a',1.7)
    round(c,x-28,-24,56,89,18,'#0f1627')
    if(on)halo(c,x,20,66,'254,164,72',.85)
    round(c,x-21,-16,42,73,14,on?'#ffd984':'#364359')
    for(let j=0;j<5;j++)round(c,x-24,-8+j*13,48,2,0,'#70403499')
   }else{
    c.save();c.translate(x,10);c.rotate(on?-.58:0)
    for(let u=-37;u<44;u+=18)round(c,u,-36,7,72,1,'#a46a4c')
    for(const y of [-20,20])round(c,-46,y,92,6,2,'#f7c482')
    c.restore()
   }
   textAt(c,''+(i+1),x,104,'#bfe3d9',18)
  }
 }
}
function starPaper(v,t){
 const r=186,group=deck.stars
 const pos=s=>[-Math.sin(s.az*rad)*r*(1-s.alt/90),-Math.cos(s.az*rad)*r*(1-s.alt/90)]
 oval(c,'#161525',0,0,r+12)
 ring(c,0,0,r+9,'#a86a49',4);ring(c,0,0,r+6,'#ffce84',1.5)
 oval(c,wash(c,-r,r,'#08162e','#113754'),0,0,r)
 for(const x of [.25,.5,.75,1])ring(c,0,0,r*x,'#80b3be52',1)
 for(let a=0;a<24;a++){
  const x=Math.sin(a*Math.PI/12),y=Math.cos(a*Math.PI/12)
  line(c,'#ffc57f',1.4,[x*(r-7),y*(r-7),x*r,y*r])
 }
 for(const p of night.stars){
  const [x,y]=pos(p),selected=group.includes(p)
  if(selected){
   halo(c,x,y,29,'255,167,66',.75)
   star(c,x,y,10,'#ffe298')
  }else oval(c,'#d2e5ef',x,y,p.bright?1.9:1.1)
 }
 c.save();c.rotate(paperGap(v,deck.seed)*Math.PI/12)
 oval(c,'#ffe3a51a',0,0,r-3)
 const points=group.map(pos)
 if(points.length===3){
  ink.shape(c,'#f5ddb223',points.flat())
  c.setLineDash([5,5]);line(c,'#ffe6af99',1.5,[...points.flat(),...points[0]]);c.setLineDash([])
 }
 for(const [x,y] of points){
  ring(c,x,y,15,'#112841',5)
  ring(c,x,y,15,'#a8f5dc',3)
 }
 c.restore()
 if(!paperGap(v,deck.seed))for(const s of group){
  const [x,y]=pos(s)
  const xx=clamp(x,-130,130),yy=clamp(y+32,-145,164)
  round(c,xx-s.name.length*5.25-7,yy-16,s.name.length*10.5+14,21,4,'#102032c9')
  textAt(c,s.name,xx,yy,'#ffecba',17,'Georgia')
 }
}
function restBeside(now){
 const {W,H}=scene,d=view.height/H
 const t=reduce?0:now/1000,scale=Math.min(W*.4/435,H*.58/350)
 c.save();c.setTransform(d,0,0,d,0,0)
 round(c,-4,H*.915,W+8,H*.09,4,wash(c,H*.915,H,'#bb7747','#4b2523','#1c1321'))
 line(c,'#e4a369',2,[0,H*.923,W,H*.923])
 c.translate(W*.544,H*.989-scale*342)
 c.scale(scale,scale)
 const elapsed=reduce?10:(now-deck.restStart)/1000
 cat(c,t,{watch:.25,doze:clamp(elapsed/9)*.92,touch:reduce?0:clamp((performance.now()-tail)/1580)})
 c.restore()
}
function vignette(port,x){
 const dark='#244159',lit='#ffd28b'
 c.save();c.translate(x,-10)
 c.beginPath();c.roundRect(-27,-42,54,76,21);c.clip()
 round(c,-27,-42,54,77,0,wash(c,-42,34,'#193554','#eb965e','#f9c979'))
 star(c,-10,-24,3.6,'#fff2bd')
 if(port===0){
  for(let j=-23;j<21;j+=14)ink.shape(c,dark,[j,0,j+14,-9,j+14,18,j,18])
  round(c,7,-27,6,38,1,dark)
  for(let j=-19;j<18;j+=7)round(c,j,4,3,5,.5,lit)
 }else if(port===1){
  round(c,-27,-6,54,8,2,dark)
  for(let j=-20;j<=20;j+=20)round(c,j-2,1,4,22,1,dark)
  for(let j=-13;j<14;j+=13)round(c,j,-14,11,7,1,'#a63f2b')
 }else if(port===2){
  ink.shape(c,lit,[-12,9,4,-18,4,8]);ink.shape(c,'#f39a61',[7,-14,19,8,7,9])
  ink.shape(c,dark,[-20,11,20,11,13,19,-12,19])
 }else if(port===4){
  round(c,-27,1,23,15,1,dark);round(c,6,9,22,10,1,dark)
  round(c,-6,-7,7,29,1,'#943f2c')
  line(c,lit,2,[-27,-1,-5,-1]);line(c,lit,2,[1,8,27,8])
 }else if(port===5){
  ink.shape(c,dark,[-8,16,-3,-15,4,-15,9,16])
  ink.shape(c,lit,[0,-15,30,-23,30,-12])
  round(c,-5,-17,10,7,1,'#8f3a2a');oval(c,lit,0,-14,2)
 }else{
  oval(c,dark,1,10,18,20);round(c,-18,7,38,13,1,dark)
  line(c,lit,2,[5,1,16,-11]);star(c,17,-16,4,lit)
 }
 round(c,-27,16,54,25,0,'#1d3548')
 for(let j=-14;j<21;j+=11)line(c,lit,1,[j-6,19+j%3,j,19+j%3])
 c.restore()
}
function watermark(v,t){
 const stops=paperTrail(trip),max=5
 const i=stops.findIndex(s=>s.current),start=Math.floor(i/max)*max,group=stops.slice(start,start+max)
 c.save();c.rotate(-.045)
 round(c,-235,-130,475,280,6,'#170e1ca3')
 round(c,-231,-137,462,274,5,wash(c,-137,137,'#ffe6ab','#e5af78'))
 for(const y of [-120,-116,114,118])line(c,'#904734',1.1,[-214,y,214,y])
 textAt(c,'M O T H    /    '+night.date.slice(0,4),23,-80,'#863e33',17)
 ink.shape(c,'#8d3c2a',[-133,-88,-81,-88,-92,-77,-124,-77])
 round(c,-122,-100,20,13,2,'#9c5435');round(c,-123,-103,23,4,2,'#653530')
 for(const x of [-119,-111])round(c,x,-98,5,7,1,'#fff0b7')
 line(c,'#905234',1,[-134,-74,-88,-74])
 const photo=deck.record?.mode==='picture'&&deck.bitmap
 const gap=Math.min(photo?66:104,(photo?246:412)/group.length)
 if(photo){
  round(c,42,-67,168,130,2,'#fff4d8')
  c.drawImage(photo,46,-63,160,120)
 }
 group.forEach((s,j)=>{
  const x=gap*(j-(group.length-1)*.5)-(photo?87:0)
  const lit=s.current||s.stamped
  round(c,x-30,-55,60,83,22,'#985538')
  round(c,x-27,-52,54,77,22,lit?'#173652':'#d19966')
  if(lit){
   halo(c,x,-11,42,'255,178,62',.66)
   vignette(s.current?v.port:s.port,x)
  }
  textAt(c,String(start+j+1).padStart(2,'0'),x,54,'#783727',17)
 })
 textAt(c,night.p.name.slice(0,27),0,95,'#713530',26,'Georgia')
 c.restore()
}
function belowDeck(v,now){
 const {W,H,d}=scene
 c.save();c.setTransform(d,0,0,d,0,0)
 const small=W/H<1.68,t=reduce?0:now/1000
 cabinWindow(W,H,t,deck.seed)
 const chart=v.step==='sky',scale=Math.min(H/(chart?510:440),W/(small?550:940))
 const x=small?W*.5:W*.698,y=H*(small?.548:.53)
 const catScale=small?Math.min(W*.25/420,H*.24/350):Math.min(W*.39/435,H*.68/350)
 if(!small){
  c.save();c.translate(W*.04,H*.926-catScale*342);c.scale(catScale,catScale)
  cat(c,t,{watch:v.step==='dial'?v.dial/65-.35:.45,doze:v.step==='paper'?.4:0});c.restore()
 }
 c.save();c.translate(x,y);c.scale(scale,scale)
 if(v.step==='dial'){
  if(v.flags&2)reelCard(deck.record,v,t)
  else cabinDial(v,deck.record,t,deck.seed)
 }else if(v.step==='works')mechanism(v,deck.goal)
 else if(chart)starPaper(v,t)
 else watermark(v,t)
 c.restore()
 if(small&&!chart){
  c.save();c.translate(-6,H*.997-catScale*342);c.scale(catScale,catScale)
  cat(c,t,{watch:.69});c.restore()
 }
 c.restore()
}
