// A painted evening sky. The Moon follows the date on the postmark.
// The weather and the colour of the light belong to the story.
import { almanac } from '../post/almanac.js'
import { amber, clamp, halo, honey, lerp, line, mod, oval, paper, random, rect, shape, star, TAU, wash } from '../ink.js'

const palettes={
  water:['#040e29','#0c2950','#116682','#4ca7af','#f59163','#ffe188'],
  air:['#100f32','#34316a','#8d527b','#db7270','#fe9c65','#ffe3aa'],
  orbit:['#060822','#211650','#593683','#ab608d','#fc9e86','#ffe8b6'],
  rail:['#020922','#0c1f4a','#24417c','#366ca8','#9aa3bf','#fec581'],
  sun:['#131136','#4d305f','#a15077','#ec7869','#ffaf6c','#ffe9ac'],
  station:['#06162a','#0c2642','#155375','#287a90','#629898','#f8bb8f']
}

export function paintbox(card) {
  const sky=palettes[card.kind]
  return {
    sky, dark:sky[1], high:sky[2], haze:sky[3], glow:sky[4], tusk:sky[5],
    warm:card.kind==='air'||card.kind==='sun', blue:card.kind==='station'||card.kind==='rail'
  }
}

function moon(c, x,y,r, phase) {
  const fraction=phase?.fraction??1
  const waxing=!/waning|last/i.test(phase?.phase??'')
  const rnd=random(613)
  c.save()
  c.translate(x,y)
  c.scale(waxing ? r/100 : -r/100,r/100)
  halo(c,0,0,405,'255,193,107',.1+.22*fraction)
  halo(c,0,0,162,'255,238,183',.1+.37*fraction)
  c.rotate(-.26)
  for(const a of [108,114,139]){
    c.beginPath()
    c.arc(0,0,a,0,TAU)
    c.strokeStyle='#ffd18350'
    c.lineWidth=a===114?1.7:.84
    c.stroke()
  }
  oval(c,wash(c,-100,100,'#18385d','#485374'),0,0,100)
  c.clip()
  for(let i=0;i<180;i++)oval(c,'#14274a44',rnd(-100,100),rnd(-100,100),rnd(1,8))
  c.beginPath()
  c.arc(0,0,100,-Math.PI/2,Math.PI/2)
  for(let i=0;i<=130;i++){
    const a=Math.PI*i/130
    c.lineTo(100*(1-2*fraction)*Math.sin(a),100*Math.cos(a))
  }
  c.fillStyle=wash(c,-94,110,'#fffdeb','#fff2bc','#ffd78e','#ec9165')
  c.fill()
  c.clip()
  for(const [u,v,w] of [[-42,1,26],[-52,33,17],[-19,-19,12],[19,-43,27],[46,-18,18],[63,-6,8],[75,-41,11],[-32,-76,11]]){
    for(let k=0;k<52;k++) {
      const a=rnd(0,TAU), d=rnd(0,w), h=rnd(.13,.65)*w
      oval(c,'#c5703211',u+Math.sin(a)*d,v+Math.cos(a)*d,h,h*.65,a)
    }
  }
  for(let i=0;i<312;i++){
    const u=rnd(-103,101), v=rnd(-100,100), h=rnd(.5,4)*rnd(.2,1.65)
    oval(c,'#fffce45c',u,v-1,h)
    oval(c,'#cd784323',u,v,h,h*.75)
  }
  for(let i=0;i<58;i++) {
    const a=rnd(0,TAU),d=rnd(2,65)
    line(c,'#fffde65c',rnd(.3,1.6),[-29,55,-29+Math.cos(a)*d,55+Math.sin(a)*d])
  }
  c.restore()
}

function deepSky(c,w,r,paint,x,y,radius,lunar) {
  rect(c,wash(c,-10,652,...paint.sky),0,0,w,680)
  halo(c,w*.64,592,w*.54,'255,182,81',.4,.29)
  // A trail of finely engraved stars across the zenith.
  for(let i=0;i<2600;i++){
    const u=r(), p=u*w, q=i<1750 ? 441*(1-u)*(1-u)+r(-135,135)*r() : r(0,530)
    c.globalAlpha=clamp((480-q)*.003)*r(.22,.89)
    if(i%23===0)halo(c,p,q,r(28,170),i%46?'235,129,165':'112,195,253',.064,.56)
    else oval(c,i%5?'#ffe3ad':'#b6eaff',p,q,.43+Math.pow(r(),10)*1.4)
  }
  c.globalAlpha=1
  moon(c,x,y,radius,lunar)
  // High pale wind streaks, lit from underneath.
  for(let i=0;i<90;i++) {
    const u=r(-100,w),v=r(282,608)
    oval(c,'#fff1cd25',u,v,r(12,185),r(.4,1.9),r(-.03,.03))
  }
  for(let i=0;i<19000;i++) {
    rect(c,i%2?'#fff1d520':'#05091a22',r(0,w),r(0,655),r(1,3),.73)
  }
}

// Build the scallop and its broken rim from the same set of arcs.
function cloud(c,r,x,y,w,h,p) {
  const steps=97, ridge=[],lobes=[]
  for(let i=0;i<16;i++){
    const u=r(.04,.97)
    lobes.push([u, Math.sin(u*Math.PI)*r(.4,1.2),r(.044,.21)])
  }
  for(let i=0;i<steps;i++) {
    const t=i/(steps-1)
    let peak=.1*Math.sin(t*Math.PI)
    for(const [mid,v,radius] of lobes) {
      const f=Math.abs(mid-t)/radius
      if(f<1)peak=Math.max(peak,v*Math.sqrt(1-f*f))
    }
    ridge.push(x+w*t,y-(peak+r(-.014,.025))*h*Math.sin(Math.PI*t)**.5)
  }
  shape(c,wash(c,y-h*1.19,y,p.dark,p.high,p.haze),ridge)
  line(c,p.tusk,1.4,ridge)
  for(let i=0;i<65;i++){
    const u=r(.02,.98), v=r(0,1), d=r(.035,.29)*w
    const k=2*Math.floor((steps-1)*u)
    const q=lerp(y+2,ridge[k+1],v*v*.9)
    oval(c,i%4?p.haze+'a9':p.glow+'8b',x+w*u,q,d*.65,r(.38,1.87))
  }
}

function vapour(p,z,seed){
  const c=paper(2100,490,z), r=random(seed)
  for(let i=0;i<32;i++) {
    const w=r(110,583),y=i<9?r(92,324):r(335,487)
    c.globalAlpha=i<9 ? r(.13,.32) : r(.27,.68)
    cloud(c,r,r(0,2100-w),y,w,r(.035,.22)*w,p)
  }
  return c.canvas
}

// The airborne curtains are fantastical. A sky card's eight readings
// give them a distinctive hem, even where aurorae are never seen.
function curtains(c,w,t,record,opacity) {
  const trace=record.trace
  const x0=-w*.25
  c.save()
  c.globalCompositeOperation='lighter'
  for(let j=0;j<2;j++){
    const g=c.createLinearGradient(0,-42,0,338)
    g.addColorStop(0,'#6476df00')
    g.addColorStop(.6,j?'#26648a40':'#2cbaab41')
    g.addColorStop(1,j?'#653da192':'#36ce8192')
    const points=[]
    for (let i=0;i<=156;i++){
      const u=i/156,k=Math.min(6,Math.floor(u*7))
      const wobble=trace ? lerp(trace[k],trace[k+1],u*7-k)-16 : 0
      const x=x0+w*1.6*u
      const y=168+j*52+61*Math.sin(u*9+t*.24)+24*Math.cos(u*21-t*.16+j)+wobble*1.38
      points.push(x,y)
      c.globalAlpha=opacity*(.13+.17*Math.cos(i*.433+t*.67)**2)
      shape(c,g,[x-63,-115,x-2,-115,x+18,y-6,x,y])
    }
    c.globalAlpha=opacity*.27
    line(c,'#79eace',2,points)
  }
  c.restore()
}

export function evening(w,z,record,place,seed) {
  const sky=paper(w,680,z), r=random(seed), p=paintbox(record)
  const x=w*(.848+r(.012,.044)),y=143+r(11,32)
  const rad=Math.min(115,w*.077)
  deepSky(sky,w,r,p,x,y,rad,almanac(record.date,place.lat,place.lon))
  const clouds=vapour(p,z,seed+21)
  const gems=Array.from({length:46},()=>[r(5,w-5),r(12,375),r(2.8,8.1)])
  return (c,t,u,shine=0)=>{
    c.drawImage(sky.canvas,0,0,w,680)
    if(record.kind==='station'||record.kind==='sun'||shine>0) {
      curtains(c,w,t,record,Math.max(shine*.85,record.kind==='station'?.82:record.kind==='sun'?.5:0))
    }
    for(const [i,[a,b,size]] of gems.entries()) {
      c.globalAlpha=.45+.4*Math.sin(t*(.5+i%4*.28)+i)
      if(size>6)halo(c,a,b,21,amber,.36)
      star(c,a,b,size,'#fff8d4')
    }
    c.globalAlpha=1
    for(let j=0;j<2;j++){
      const a=mod(t*.057+j*.43,1)
      if(a>.079)continue
      const s=a/.079,b=w*(.86-j*.47)-w*s*.22,d=40+j*60+s*161
      c.globalAlpha=Math.sin(Math.PI*s)
      const g=c.createLinearGradient(b,d,b+w*.122,d-89)
      g.addColorStop(0,'#fff4bd')
      g.addColorStop(1,'#ffcc7800')
      line(c,g,2,[b,d,b+w*.122,d-89])
      star(c,b,d,7,honey)
      c.globalAlpha=1
    }
    const dx=mod(-u*w*.175-t*3.6,2100)
    c.drawImage(clouds,dx-2100,147,2100,490)
    c.drawImage(clouds,dx,147,2100,490)
  }
}
