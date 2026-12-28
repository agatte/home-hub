import { amber, clamp, halo, honey, line, mod, oval, paper, path, random, rect, shape, smooth, star, wash } from '../ink.js'
import { grain, moon } from '../sky.js'
import { hem } from '../same-sky/hem.js'
import { watchCat } from '../watch/watch-cat.js'
import { envelope } from './marks.js'
import { band } from './postbag.js'
import { wireless } from './wireless.js'

export const width=840, height=744
export const dial={x:549,y:486,r:84}
const brass='#edb55e', red='#aa361f', ink='#140e20', milk='#fff0c2'

function night(c,place,progress,dawn) {
  const dice=random(place.site)
  const palette=dawn?['#133650','#4e8193','#ffae70','#ffdf92']:
    progress===2?['#030927','#132852','#643f6e','#e37966']:
    ['#07152c','#253757','#935477','#ffae6e']
  rect(c,wash(c,0,407,...palette),0,0,width,507)
  halo(c,232,327,504,amber,dawn?.63:.31)
  for(let i=0;i<290;i++){
    const x=dice(10,830), y=dice(0,260)
    oval(c,i%2?'#fff7daab':'#dddfffaa',x,y,dice(.3,1.41))
    if(i%30===1)star(c,x,y,3.5,milk)
  }
  const x=174+52*progress,y=[138,89,57,126][progress]
  if(dawn){
    halo(c,165,224,265,amber,.61)
    oval(c,'#fffbca',165,224,66)
  }else{
    halo(c,x,y,263,amber,.4)
    c.drawImage(moon(),x-207,y-207,414,414)
  }
  // Indigo curtains and the gaps in the clouds are kept well behind Fig.
  for(let i=0;i<55;i++){
    const a=dice(20,740),b=dice(142,282)
    oval(c,i%4?'#ffd69c1d':'#edd1ce2b',a,b,dice(14,138),dice(.6,3.4))
  }
  c.save()
  c.translate(-8,194)
  c.scale(1.718,1.718)
  hem(c,place,false,dawn)
  c.restore()
  for(const j of [0,1]){
    c.save()
    if(j){c.translate(width,0);c.scale(-1,1)}
    const wood=wash(c,0,451,'#110e24','#251528','#62302a','#210e19')
    rect(c,wood,0,0,32,495)
    rect(c,brass,31,0,1,446)
    rect(c,ink,66,0,15,442)
    rect(c,'#7b3931',69,0,5,442)
    rect(c,'#ffaa679c',78,0,1,442)
    rect(c,ink,222,0,7,446)
    rect(c,'#ffbe8664',228,0,1,441)
    if(j)shape(c,'#bdddff0e',[81,0,167,0,436,449,352,449])
    path(c,'M-1 264 C31 102 69 49 314-1H-1',wood,honey,1.2)
    path(c,'M2 174Q30 42 224-3',null,'#b2573c',6)
    path(c,'M1 194Q30 54 237-3',null,'#542334',7)
    path(c,'M0 199Q30 51 243-3',null,'#d58f50',1)
    star(c,40,35,16,brass)
    star(c,32,56,4,brass)
    star(c,61,29,4,brass)
    c.restore()
  }
  rect(c,ink,0,426,width,28)
  rect(c,brass,0,431,width,2)
  rect(c,'#562531',0,436,width,11)
  rect(c,'#8e3d31',0,450,width,5)
  const top=wash(c,449,height,'#451e29','#854331','#9c4b29','#522131')
  rect(c,top,0,453,width,300)
  halo(c,544,641,576,amber,.77,.4)
  for(let i=0;i<1060;i++){
    const x=dice(-170,840),y=dice(454,745)
    oval(c,i%3?'#ffbb6f2a':'#36162344',x,y,dice(6,165),dice(.17,1.1))
  }
  for(let n of [523,643,721]){
    rect(c,'#381320ab',0,n,width,2)
    rect(c,'#ffbe6d77',0,n+2,width,1.3)
  }
  path(c,'M387 528Q207 574 171 522C120 429 53 584 -23 494',null,ink,6)
  for(let i=0;i<9;i++)oval(c,'#230c1b21',417,626,382-i*11,65-i*4)
  oval(c,'#170d21b0',419,632,280,30)
}

// A china mug, the little postmaster's lamp and a long night at the window.
function mug(c) {
  c.save()
  c.translate(742,611)
  oval(c,'#240e2388',-9,14,97,19)
  oval(c,'#190e1d',-2,8,74,16)
  oval(c,'#ae6b4b',-2,5,73,15)
  oval(c,'#ffd887',-2,3,71,12)
  oval(c,'#642126',-2,1,67,11)
  path(c,'M35-65C103-90 74-25 29-22',null,ink,17)
  path(c,'M35-65C103-90 74-25 29-22',null,'#bb4d35',12)
  path(c,'M35-68C103-93 74-28 29-25',null,'#ffc486',2.2)
  const glaze=c.createLinearGradient(-52,0,52,0)
  for(const [i,s] of [red,'#f3a35b','#cf3922','#ab221d','#701e28','#452032'].entries())glaze.addColorStop(i/5,s)
  path(c,'M-49-78Q-48-20-35-3Q0 13 35-3Q46-9 48-78Z',glaze,ink,2.7)
  oval(c,cream(c),0,-78,49,11)
  oval(c,'#834535',0,-78,44,8)
  oval(c,'#39212a',0,-76,41,6)
  path(c,'M-46-65Q0-50 45-65M-39-16Q0-5 39-16',null,milk,3)
  star(c,-7,-35,18,milk,.93)
  star(c,14,-39,5,milk)
  star(c,-23,-30,4,milk)
  c.restore()
}

function cream(c) { return wash(c,-87,-64,'#ffe3a2','#ffe9c1','#b5533f') }

function steam(c,t) {
  for(let i=0;i<3;i++){
    const pts=[]
    for(let k=0;k<=22;k++){
      const u=k/22,phase=u*6.5-1.54*t+i*2
      pts.push(736+(i-1)*16+(6+10*u)*Math.sin(phase),534-94*u)
    }
    line(c,wash(c,532,441,'#ffe6ae47','#fff1cc55','#ffeece00'),2.3+i*.45,pts)
  }
}

export function room(letter,density=1) {
  const {progress,opened,plan}=letter
  const base=paper(width,height,density)
  const place=plan.pair[progress<2?0:1]
  night(base,place,progress,opened)
  mug(base)
  const receiver=wireless(density),fig=watchCat(density)
  const front=paper(width,height,density)
  envelope(front,146,655,1.13,-.132)
  if(progress===3&&!opened) {
    front.save()
    front.translate(146,655)
    front.rotate(-.132)
    front.fillStyle='#712721'
    front.font='bold 21px Georgia, serif'
    front.textAlign='center'
    front.fillText(band(letter.station.channel)+' MHz',0,-29,152)
    front.restore()
  }
  rect(front,front.createPattern(grain(),'repeat'),0,0,width,height)
  // Long, cool corners keep the room distinct from the paper at the right.
  const b=front.createRadialGradient(398,326,280,398,326,567)
  b.addColorStop(0,'#0f092200')
  b.addColorStop(1,'#050823ad')
  rect(front,b,0,0,width,height)
  return (c,t,touch=0,shift=1)=>{
    const channel=progress===3?letter.step:2+progress
    const on=progress===3 && channel===letter.station.channel
    const glow=on ? .99 : .3+.11*Math.sin(t*3)
    c.save()
    c.lineJoin=c.lineCap='round'
    c.drawImage(base.canvas,0,0,width,height)
    steam(c,t)
    halo(c,405,352,365,'255,157,61',.24+.24*glow,.46)
    if(progress===2||on)for(const [x,y,d] of [[321,118,8],[409,61,10],[679,88,7]]) {
      halo(c,x,y,d*4,'255,217,132',.6)
      star(c,x,y,d*(1+.23*Math.sin(t*4+x)),milk)
    }
    c.save()
    c.translate(140,369)
    receiver(c,t,glow,channel/6)
    c.restore()
    const u=opened?smooth(shift):0
    const look=Math.sin(t*.67)-.17
    c.save()
    c.translate(171-24*u,42+41*u)
    c.scale(1-.12*u,1-.12*u)
    fig(c,t,{watch:look,doze:opened?.1:progress===0?.15+.76*smooth((Math.cos(t*.55)-.33)*2):.05,touch})
    c.restore()
    if(opened){
      halo(c,606,363,110,'255,206,94',.91*u,.63)
      star(c,608,358,u*(13+Math.sin(3*t)*3),milk)
    }
    c.drawImage(front.canvas,0,0,width,height)
    for(let i=0;i<27;i++) {
      const x=mod(443*i+7*t+12*Math.sin(t+i),844),y=712-mod(i*179+13*t,707)
      oval(c,'#fff2c288',x,y,.4+i%3*.33)
    }
    c.restore()
  }
}
