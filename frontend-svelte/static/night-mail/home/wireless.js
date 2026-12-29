// A little brass and cedar set. The veneer, speaker silk and scales are
// fixed. Only the needle, the right-hand dial index and the pilot light move.
import { clamp, halo, line, oval, paper, path, random, rect, shape, star, TAU, wash } from '../ink.js'

const dark='#170f20', oil='#441822', gilt='#ffda86', cream='#fff3c2'
const brass=['#783627','#df8b40','#ffeca7','#9b4826','#e8a95a','#673025','#b85d2b']
const {cos,sin}=Math
function tint(c,x,y,w,h,stops) {
  const g=c.createLinearGradient(x,y,x+w,y+h)
  stops.forEach((v,i)=>g.addColorStop(i/(stops.length-1),v))
  return g
}

function box(c,x,y,w,h,r,paint) {
  c.beginPath()
  c.roundRect(x,y,w,h,r)
  c.fillStyle=paint
  c.fill()
}

function cabinet(c,r) {
  const trim=tint(c,2,0,556,0,brass)
  for(const x of [39,446]) {
    box(c,x,247,75,24,5,dark)
    box(c,x+2,254,71,11,3,tint(c,x,0,75,0,['#421723','#ac532e','#803021','#431421','#281421']))
    rect(c,trim,x+2,264,71,2)
  }
  box(c,1,8,558,249,33,dark)
  box(c,3,9,554,243,32,wash(c,9,249,'#ffcc84','#9b4230','#451727','#341223'))
  box(c,5,11,550,237,31,tint(c,0,18,560,3,['#361526','#843326','#c56835','#9a3828','#65232a','#581820','#311629']))
  c.save()
  c.clip()
  // Long curls under the shellac, with finer broken rays across them.
  for(let i=0;i<1270;i++) {
    const y=r(8,250),x=r(-164,560),w=r(12,300)
    const h=4+11*cos(y*.041)
    c.beginPath()
    c.moveTo(x,y)
    c.bezierCurveTo(x+w*.3,y+h,x+w*.57,y-h*.62,x+w,y)
    c.lineWidth=r(.27,1.37)
    c.strokeStyle=i%3?'#220d182f':'#ffad5140'
    c.stroke()
  }
  for(let i=0;i<3300;i++)rect(c,i%3?'#240b1960':'#ffb26055',r(0,560),r(10,252),r(.3,4.6),r(.27,.88))
  rect(c,wash(c,11,67,'#ffb76d73','#f0854517','#ad321700'),0,11,560,65)
  rect(c,wash(c,191,254,'#270b1100','#210d1e8a'),0,191,560,68)
  for(const d of [-1,1]) {
    c.save()
    if(d<0){c.translate(560,0);c.scale(-1,1)}
    rect(c,tint(c,5,0,42,0,['#160d21ba','#ff9b414d','#ffdfa639','#35112644','#47132100']),5,9,42,243)
    for(let j=0;j<3;j++) {
      const x=16+j*5
      box(c,x,47,3,167,1.5,'#330f19b0')
      box(c,x+.5,48,1.1,164,.5,j===1?gilt:'#ed924f')
    }
    c.restore()
  }
  c.restore()
  for(const y of [18,23,237,242]) {
    line(c,oil,2.8,[32,y+1,528,y+1])
    line(c,trim,1.45,[32,y,528,y])
  }
  box(c,10,246,540,13,6,dark)
  box(c,12,245,536,10,4,wash(c,245,256,'#e28d49','#7c2926','#321729'))
  box(c,18,255,524,5,2,dark)
  rect(c,trim,18,254,524,1.5)
}

function speaker(c,r) {
  const edge=tint(c,52,38,248,179,brass)
  box(c,40,34,263,196,42,oil)
  box(c,40,32,263,196,42,edge)
  box(c,42,34,259,192,40,dark)
  box(c,46,38,251,184,36,wash(c,38,222,'#301725','#ac6038','#713625','#4c2024'))
  c.save()
  c.clip()
  oval(c,'#210e20a0',171,130,100)
  for(const d of [-1,1])for(let i=-195;i<440;i+=4) {
    line(c,d<0?'#efb35c5f':'#140c1a9d',1.35,[i,32,i+135*d,230])
    line(c,d<0?'#40171e':'#ffbc6945',.74,[i+1.45,32,i+1.45+135*d,230])
  }
  for(let i=0;i<2500;i++)rect(c,i%2?'#ffe89c40':'#130c1d6a',r(44,302),r(40,220),r(.5,2.2),1.1)
  for(let j=-5;j<=5;j++) {
    const x=171+j*25,v=j*5
    const rib=new Path2D()
    rib.moveTo(x,31)
    rib.bezierCurveTo(x-v,114,x-v,146,x,230)
    c.strokeStyle='#1a0d1bee';c.lineWidth=15;c.stroke(rib)
    c.strokeStyle=wash(c,32,225,'#6e2924','#b55c32','#6a291e','#401420');c.lineWidth=11;c.stroke(rib)
    c.save()
    c.translate(-3.7,0)
    c.strokeStyle='#ffad61aa';c.lineWidth=1.4;c.stroke(rib)
    c.translate(2.1,0)
    c.strokeStyle='#5319237a';c.lineWidth=.85;c.stroke(rib)
    c.restore()
  }
  c.restore()
  // Swept wings and a letter under a four-pointed seal.
  for(const d of [1,-1]) {
    c.save()
    c.translate(171,131);c.scale(d,1)
    path(c,'M26 -15Q65 -7 116 -35L99 -10L107 -13L89 6L94 5Q69 26 27 18Z',oil,dark,4)
    for(let j=0;j<3;j++) {
      const y=-13+j*11,k=114-j*10
      shape(c,wash(c,y-22,y+10,cream,'#ec9e49','#ffdc8c'),[32,y,63,y-1,k,y-19+j*5,k-9,y-9+j*5,63,y+5,30,y+7])
    }
    c.restore()
  }
  box(c,133,104,76,55,7,dark)
  box(c,136,107,70,49,4,edge)
  path(c,'M139 111L171 136L203 111V151H139Z','#f4b366',oil,2.3)
  path(c,'M139 151L166 130L171 134L178 130L203 151M139 111H203L171 136Z',wash(c,110,152,cream,'#f5b65d',gilt),oil,2.1)
  line(c,cream,1.1,[143,113,171,134,199,113])
  oval(c,oil,171,135,11.8)
  oval(c,cream,171,135,10.8)
  oval(c,'#153449',171,135,9.8)
  star(c,171,135,8,cream)
}

export const sweep=2.35
const aim=tuned=>(clamp(tuned)*2-1)*sweep
function dial(c) {
  c.save()
  c.translate(409,117)
  const rim=tint(c,-59,-58,120,130,brass),nickel=tint(c,42,-72,-67,131,['#88898e','#fff0c2','#747583','#ffce90','#985c42'])
  oval(c,'#260c1791',1,5,85)
  oval(c,dark,0,0,84)
  oval(c,rim,0,0,82.3)
  oval(c,oil,0,0,79.6)
  for(let i=0;i<120;i++) {
    line(c,nickel,1.35,[0,-76,0,-79.2])
    c.rotate(TAU/120)
  }
  oval(c,rim,0,0,76)
  oval(c,dark,0,0,72)
  const glow=c.createRadialGradient(0,5,6,0,2,74)
  for(const [i,v] of [cream,'#ffe190','#ffc35a','#f49032','#94311f'].entries())glow.addColorStop(i/4,v)
  oval(c,glow,0,0,69)
  for(const [i,radius] of [21,24,34,57,66].entries()) {
    c.beginPath()
    c.arc(0,0,radius,-Math.PI/2-sweep, -Math.PI/2+sweep)
    c.lineWidth=i%2?.76:1.36
    c.strokeStyle=i===2?'#b13122':oil
    c.stroke()
  }
  // The seven positions on the scale and the pointer share the same arc.
  for(let i=0;i<=60;i++) {
    const a=aim(i/60)
    c.save()
    c.rotate(a)
    line(c,oil,i%10?1:2.3,[0,-66,0,i%10?i%5?-62:-59:-57])
    if(i%2===0)line(c,'#9d3923',1.15,[0,-33,0,i%10?-30:-25])
    if(i%10===0)oval(c,oil,0,-21,1.6)
    c.restore()
  }
  c.fillStyle=oil
  c.textAlign='center'
  c.textBaseline='middle'
  c.font='bold 11px Georgia, serif'
  for(let i=0;i<=6;i++) {
    const a=aim(i/6)
    c.fillText(String(400+i*25),45.5*sin(a),-45.5*cos(a),16.8)
  }
  c.font='bold 9.5px Georgia, serif'
  c.fillText('162 MHz',0,47,42)
  path(c,'M-21 31H-8L0 26L8 31H21L9 34L0 39L-9 34Z',oil)
  star(c,0,32,5.6,gilt,1)
  for(let i=0;i<7;i++)oval(c,oil,i*4-12,56,1.08)
  path(c,'M-65 3A66 66 0 0 1 36 -55Q-29 -49 -65 3Z','#fff9c738')
  c.restore()
}

function knob(c,x,y,mode) {
  c.save()
  c.translate(x,y)
  const ring=tint(c,-15,-24,34,45,brass)
  oval(c,'#150d1a91',1.6,4,27.5)
  oval(c,dark,0,0,26)
  oval(c,ring,0,0,24)
  oval(c,oil,0,0,22)
  for(let i=0;i<36;i++) {
    line(c,dark,2.6,[0,-16,0,-21.8])
    line(c,i%2?'#f8b45c':'#b46139',1.25,[-1,-17,-1,-21])
    c.rotate(TAU/36)
  }
  oval(c,ring,0,0,17)
  oval(c,dark,0,0,15)
  oval(c,wash(c,-15,14,'#9d4a38','#4c1b21','#2d1621'),0,0,13.8)
  path(c,'M-10 -7Q-6 -15 8 -9Q-1 -10 -10 -4Z','#f1c3a0a9')
  if(mode)line(c,cream,2,[-4,-6,-8,-12])
  c.rotate(-sweep)
  for(let i=0;i<19;i++) {
    line(c,i%3?'#ffbd78':cream,i%3?1:1.6,[0,-28,0,i%3?-29:-31])
    c.rotate(sweep/9)
  }
  c.restore()
}

function pilot(c) {
  const edge=tint(c,397,211,36,33,brass)
  for(const d of [-1,1])for(let i=0;i<3;i++) {
    const y=217+i*4
    line(c,oil,3,[409+d*10,y,409+d*(35-i*5),y])
    line(c,gilt,1.4,[409+d*10,y-1,409+d*(35-i*5),y-1])
  }
  oval(c,dark,409,221,13.5)
  oval(c,edge,409,221,12)
  oval(c,dark,409,221,9.6)
  oval(c,wash(c,212,229,'#ffb961','#bc3e1d','#641321'),409,221,8)
  oval(c,cream,406,217,2.4,1.3,-.41)
}

export function wireless(density=1) {
  const d=clamp(density,.5,2)
  const base=paper(560,278,d),r=random(12031937)
  cabinet(base,r)
  speaker(base,r)
  dial(base)
  knob(base,342,215,true)
  knob(base,476,215,false)
  pilot(base)
  return (c,time,signal=0,tuned=.5)=>{
    const a=aim(tuned),power=clamp(signal)*(.95+.05*sin(time*4))
    c.save()
    c.drawImage(base.canvas,0,0,560*d,278*d,0,0,560,278)
    if(power>0) {
      halo(c,409,221,52,'255,137,25',power*.92,.65)
      halo(c,409,117,68,'255,233,114',power*.43)
      halo(c,171,135,38,'255,165,50',power*.26)
      c.save()
      c.globalAlpha*=power
      oval(c,'#fff9b8',409,221,7.7)
      star(c,409,221,11.4,'#fffad0',1.8)
      star(c,171,135,9,cream)
      c.restore()
    }
    c.translate(476,215)
    c.rotate(a)
    line(c,cream,2.2,[0,-6,0,-13])
    c.rotate(-a)
    c.translate(-67,-98)
    c.rotate(a)
    // Paired inner and outer pointers leave a clear channel for the figures.
    shape(c,'#68151b61',[1,19,2,-34,5,19])
    shape(c,oil,[-2.4,17,-1.9,-25,-4,-25,0,-36,4,-25,1.9,-25,2.4,17])
    shape(c,'#cb2817',[-1.7,16,-1.2,-26,-3,-26,0,-34,3,-26,1.1,-26,1.7,16])
    shape(c,dark,[-5,-67,5,-67,0,-55])
    shape(c,'#da2d11',[-3.4,-66,3.4,-66,0,-57])
    line(c,cream,1,[-2.5,-65.5,2.5,-65.5])
    oval(c,oil,0,0,9)
    oval(c,gilt,0,0,7.4)
    oval(c,dark,0,0,5.6)
    oval(c,cream,-1,-2,1.7)
    c.restore()
  }
}
