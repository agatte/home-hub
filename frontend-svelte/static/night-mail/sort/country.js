import { amber, fir, halo, honey, lamp, line, mod, oval, paper, path, random, rect, shape, star, wash } from '../ink.js'
import { moon } from '../sky.js'

// The carriage is always 1200 units wide. Build four plates once per
// window size. Their different speeds carry the train across the print.
export const width=1200
const light='#ffeec0', knight='#080f25'
const inks=[
  ['#090f29','#303b66','#a1566e','#feb676','#754771','#37355b','#182444'],
  ['#09132b','#204876','#4f8394','#ffd591','#386084','#244269','#14293b'],
  ['#2a1133','#674265','#eb8270','#ffda7e','#ad5863','#644061','#34293f'],
  ['#0a122a','#242f59','#514773','#969ec7','#484572','#342f5c','#142338'],
  ['#230f31','#531d52','#98507a','#ff8f79','#704268','#402e5e','#181f3f'],
  ['#05051a','#0d2046','#174770','#468c9e','#214768','#1d3055','#0d2239'],
  ['#0e1031','#1f2c6a','#414d90','#b788ac','#3e4383','#303969','#112040'],
  ['#0c1741','#453779','#a96b97','#ffb37e','#764574','#452d5d','#21233e'],
  ['#143a59','#597fa6','#eb917d','#ffc961','#a2546c','#6b3b59','#39263e']
]

function heavens(c,n,h,r) {
  const colors=inks[n]
  rect(c,wash(c,0,h*.78,...colors.slice(0,4)),0,0,width,h)
  halo(c,648,h*.68,502,n===5?'63,228,201':amber,.37,.49)
  for(let i=0;i<480;i++){
    const x=r(0,width), y=r(4,.56*h), radius=r(.22,1.36)
    if(i%28===0){
      star(c,x,y,r(2.2,5),light)
      halo(c,x,y,13,amber,.3)
    }else oval(c,i%3?'#ffeccdbf':'#dae9f1ae',x,y,radius)
  }
  if(n===5){
    for(let i=0;i<480;i++) {
      const x=180+i*2.2, y=(.26+.092*Math.sin(i/30)+.02*Math.sin(i/7))*h
      const v=c.createLinearGradient(x-41,y-h*.31,x,y)
      v.addColorStop(0,'#5d50eb00')
      v.addColorStop(.8,'#29d5bd33')
      v.addColorStop(1,'#55f3c590')
      c.globalAlpha=.55+.38*Math.sin(i*.7)
      shape(c,v,[x,y,x+5,y,x-43,y-h*.36,x-52,y-h*.36])
    }
    c.globalAlpha=1
  }
  const x=660+9*(n%3), y=h*(n===8?.39:n===2?.34:.242)
  const rd=Math.min(66,h*.134)
  if(n===8||n===2){
    halo(c,x,y,rd*4,'255,185,86',.83)
    oval(c,'#fff3bc',x,y,rd)
  }else{
    halo(c,x,y,rd*4,amber,.24)
    c.drawImage(moon(),x-rd*3.26,y-rd*3.26,rd*6.52,rd*6.52)
  }
  for(let i=0;i<83;i++) {
    const x=r(0,width), y=r(h*.31,h*.62), long=r(14,106)
    oval(c,i%4?'#ffd3ae24':'#93456925',x,y,long,r(.38,2.1))
    if(i%6===0)oval(c,'#ffc79e42',x-long*.4,y+3,long*.44,.83)
  }
}

function ridge(c,r,y,size,col,snow=false) {
  const chain=[0,y]
  for(let i=1;i<32;i++)chain.push(i*width/32,y-size*r(.23,1.2))
  chain.push(width,y)
  shape(c,col,[...chain,width,y+size,0,y+size])
  for(let i=2;i<chain.length-2;i+=2){
    const x=chain[i],top=chain[i+1],a=chain[i-1],b=chain[i+3]
    if(top>=a||top>=b)continue
    const e=Math.min((a-top)*.7,(b-top)*.71)
    const u=x-e*37.5/(a-top),v=x+e*37.5/(b-top)
    shape(c,snow?'#f8d4bb88':'#ffac791c',[x,top,u,top+e,x,top+e*.55,x+4,top+e*.85,x+8,top+e*.57,v,top+e])
    shape(c,'#22133f22',[x,top,x+8,top+size*.67,x+28,top+size])
  }
}

function cottage(c,r,x,y,s) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  const brick=['#693238','#843e33','#24315a','#365260'][Math.floor(r(0,4))]
  rect(c,knight,20,-85,7,29)
  rect(c,'#dd9858',19,-86,9,2)
  rect(c,brick,-32,-48,64,65)
  rect(c,'#251d39',-8,-49,40,66)
  shape(c,brick,[-32,-48,-20,-71,-8,-48])
  shape(c,'#151b33',[-20,-71,22,-71,38,-47,-5,-47])
  line(c,'#ffc47a',1.25,[-36,-46,-20,-72,23,-72])
  oval(c,honey,-20,-49,2)
  for(let i=-25;i<=25;i+=14){
    for(let j=-36;j<=-2;j+=18){
      if(r()<.2)continue
      rect(c,knight,i-1,j-2,8,12)
      rect(c,r()>.6?'#f9a249':light,i,j,6,9)
      line(c,'#b8624e',.8,[i,j+4,i+6,j+4])
    }
  }
  halo(c,0,-26,49,amber,.24)
  c.restore()
}

function town(c,n,h,r){
  const y=.831*h, col=inks[n][6]
  if(n===2||n===4){
    const neon=n===4?'#ff8786':'#f4bd8e'
    for(let i=0;i<42;i++){
      const x=i*30, top=y-r(32,127)
      rect(c,i%4?col:'#492449',x,top,32,y-top+50)
      rect(c,neon,x,top,30,1)
      if(i%4===0) {
        shape(c,col,[x,top,x+16,top-27,x+32,top])
        line(c,col,2,[x+16,top,x+16,top-36])
        lamp(c,x+16,top-36,1.33)
      }
      for(let j=top+5;j<y;j+=8)for(let k=4;k<=26;k+=7)
        if(r()<.62)rect(c,r()>.33?neon:light,x+k,j,3.4,4)
    }
  }else{
    for(let i=0;i<46;i++)fir(c,r,i*27,y+3,r(40,137),col,'#f0986530')
    for(let i=0;i<20;i++){
      const x=i*64
      if(r()<.18)continue
      const base=y+r(-7,18)
      cottage(c,r,x,base,r(.46,1.04))
    }
  }
  rect(c,wash(c,y,y+62,col,knight),0,y,width,h-y+16)
  for(let i=0;i<60;i++) {
    const x=i*20
    if(r()<.64)lamp(c,x,y-r(-4,8),r(.8,1.73))
  }
}

function telegraph(c,x,h,r) {
  const foot=h-17
  for(let i=0;i<19;i++){
    const at=width/19*i
    fir(c,r,at,foot+28,r(48,147),knight,'#3a4261')
  }
  // The wire and pole repeat together on the two facing tiles.
  const a=h*.315
  rect(c,knight,x-5,a-19,10,h)
  rect(c,'#ae634d',x-6,a-19,1.8,h)
  for(let i=0;i<2;i++){
    const y=a+18*i
    rect(c,knight,x-33,y,66,5)
    for(const d of [-26,26]) {
      rect(c,knight,x+d-2,y-6,4,8)
      oval(c,'#507284',x+d,y-6,3.5,2.3)
    }
    for(const s of [-1,0]){
      const start=x-26+width*s
      path(c,'M'+start+' '+(y-5)+'q600 '+(167+i*16)+' 1200 0',null,'#130f29',1.5)
    }
  }
}

export function landscape(n,h,density) {
  const r=random(2900+n)
  const sky=paper(width,h,density)
  heavens(sky,n,h,r)
  const mountains=paper(width,h,density)
  const base=.68*h
  ridge(mountains,r,base,.22*h,inks[n][4],n===1||n===3||n===6)
  ridge(mountains,r,base+.11*h,.2*h,inks[n][5])
  rect(mountains,inks[n][5],0,base+.105*h,width,h)
  const lights=paper(width,h,density)
  town(lights,n,h,r)
  const dark=paper(width,h,density)
  telegraph(dark,412,h,r)
  function travel(c,plate,d) {
    const x=-mod(d,width)
    c.drawImage(plate.canvas,x,0,width+.36,h)
    if(x)c.drawImage(plate.canvas,x+width,0,width+.36,h)
  }
  return (c,distance)=>{
    c.drawImage(sky.canvas,0,0,width,h)
    travel(c,mountains,distance*.047)
    travel(c,lights,distance*.28)
    travel(c,dark,distance)
  }
}
