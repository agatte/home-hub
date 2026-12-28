// The sky is painted from bottom-aligned plates. Raising the camera for
// the reveal leaves the houses, their windows and their reflections joined.
import { TAU, amber, clamp, fir, halo, honey, lerp, line, oval, paper, random, rect, shape, star, wash } from '../ink.js'
import { grain } from '../sky.js'
import { shores } from './shore.js'
import { visitors } from './visitors.js'

const froth = '#ffecba'
const dark = '#07182f'
const paints = [
  ['#061329','#102655','#63557b','#d87c71','#ffca80','#123958'],
  ['#050f24','#123d60','#246e7e','#aa7d89','#fed581','#12344b'],
  ['#060d26','#202557','#524780','#cf6d75','#ffaf70','#262d50'],
  ['#06152d','#0c3152','#48608a','#d99a8c','#f7d492','#0a344a']
]

function slate(r, a, b, h, spread, points) {
  if (b[0]-a[0] < 3) { points.push(a[0],a[1]); return }
  const p = r(.38,.62)
  const k = [lerp(a[0],b[0],p), lerp(a[1],b[1],p)+r(-h,h)]
  slate(r,a,k,h*spread,spread,points)
  slate(r,k,b,h*spread,spread,points)
}

function land(c,w,r,scale) {
  // Ranks of prairie and a craggy folded coast. The peaks stand back
  // from the center where the stars go up after a successful send.
  const back = [
    [0,-117],[.09,-107],[.18,-130],[.27,-83],[.41,-65],[.51,-83],
    [.59,-108],[.65,-92],[.72,-133],[.75,-123],[.82,-193],[.855,-168],[.92,-221],[1,-156]
  ]
  const near = [[0,-70],[.15,-54],[.25,-78],[.34,-44],[.53,-33],[.64,-60],[.74,-88],[.83,-70],[1,-160]]
  const shrunk=Math.max(.65,scale)
  for(const [i,row] of [back,near].entries()){
    const ridge=[]
    for(let j=0;j<row.length-1;j++) {
      const [x,y]=row[j], [x1,y1]=row[j+1]
      slate(r,[x*w-1,y*shrunk],[x1*w+1,y1*shrunk],(x<.46?6:17)*scale,.69,ridge)
    }
    ridge.push(w+2,row[row.length-1][1]*shrunk)
    const fill=i?wash(c,-150,0,'#383958','#263653','#363750'):
      wash(c,-196,0,'#544864','#775567','#995f69')
    shape(c,fill,[...ridge,w+2,4,-1,4])
    c.save()
    c.clip()
    if(!i)for(let j=0;j<ridge.length;j+=2){
      const x=ridge[j],y=ridge[j+1]
      if(x<w*.61)continue
      const v=r(-21,29), drop=r(8,80)
      shape(c,v<0?'#fbb0883e':'#0c225c27',[x,y-7,x+v,y+drop,x+v*.28,y+drop*.44,x-v*.33,y-9])
      if(y < -143*shrunk && v<1)shape(c,'#ffe2b3a0',[x+3,y-6,x-10,y+14,x-6,y+2,x-12,y])
    }
    c.restore()
    if(!i) {
      line(c,'#ffc9a574',1.25,ridge)
      for(let j=0;j<7;j++){
        const x=r(0,w), y=r(-96,-46)
        halo(c,x,y,225,'255,205,142',.33,.055)
      }
    }
  }
  // Luminous distant town and brushy banks.
  for(let i=0;i<95;i++){
    const x=r(0,w), h=r(6,24)
    rect(c,'#2a3046',x,-h,r(3,9),h)
    if(r()>.41)rect(c,r()>.5?'#ffc281':'#eb9790',x+2,-h+4,1.4,2)
  }
  for(let i=0;i<w*.18;i++){
    const x=r(w*.54,w)
    fir(c,r,x,0,r(24,56)*(x/w)**2,'#152740')
  }
  const bank=[0,4]
  for(let x=0;x<w+3;x+=3){
    const d=Math.abs((x/w-.5)*2)
    bank.push(x,-5-30*(d**2)-r(0,2)-Math.sin(x*.027)*3)
  }
  shape(c,'#16213a',[...bank,w+2,5])
  for(let i=0;i<160;i++){
    const x=r(0,w), y=r(-11,-3)
    if(i%8===0)halo(c,x,y,27,amber,.21)
    rect(c,i%3? '#e7ac86':froth,x,y,r(.45,4),r(.68,1.73))
  }
  line(c,'#ffdc9857',1.7,[0,0,w,0])
}

function disc(c,x,y,rad,sky,r){
  halo(c,x,y,rad*4.6,'255,221,151',.32)
  halo(c,x,y,rad*1.45,'255,235,192',.28)
  oval(c,'#0c2742cc',x,y,rad)
  c.save()
  c.clip()
  const f=sky?.fraction??.967
  const sign=/waning|last quarter/i.test(sky?.phase||'')?-1:1
  const p=[]
  for(let j=0;j<=100;j++){
    const a=Math.PI*(j/100-.5)
    p.push(x+sign*rad*Math.cos(a),y+rad*Math.sin(a))
  }
  for(let j=100;j>=0;j--){
    const a=Math.PI*(j/100-.5)
    p.push(x+sign*rad*Math.cos(a)*(1-2*f),y+rad*Math.sin(a))
  }
  shape(c,wash(c,y-rad,y+rad,'#fffee0','#ffebbb','#ffc482'),p)
  for(let i=0;i<200;i++) oval(c,i%2?'#eb603410':'#fff5c428',x+r(-rad,rad),y+r(-rad,rad),r(.3,.135*rad),r(.4,.11*rad))
  c.restore()
}

function sky(c, w, r, colors, spec, x, y, scale) {
  rect(c,wash(c,-495,1,colors[0],colors[1],colors[2],colors[3],colors[4]),0,-680,w,684)
  halo(c,w*.22,-93,w*.68,'255,163,106',.27,.19)
  const stars=[]
  for(let i=0;i<w*1.8+415;i++) {
    const a=r(0,w), b=r(-590,-99), rad=Math.pow(r(),3)*1.05+.18
    c.globalAlpha=r(.2,.93)
    if(i%41===0)stars.push([a,b,r(1.9,4.8)])
    else if(rad>.7)oval(c,i%2?'#ffe5a2':'#caedff',a,b,rad)
    else rect(c,'#c9edf4',a,b,rad*1.5,rad*1.5)
  }
  c.globalAlpha=1
  disc(c,x,y,Math.min(47,scale*47+6),spec.sky,r)
  for(let i=0;i<22;i++){
    const x=r(-60,w+60), y=r(-239,-55), rx=r(42,360), h=r(6,29)
    const pts=[x-rx,y]
    for(let j=0;j<=34;j++) {
      const t=j/34
      pts.push(x+rx*(2*t-1),y-h*Math.sin(t*Math.PI)*r(.74,1.09)*(1+Math.sin(t*14)*.23))
    }
    pts.push(x+rx,y,x+rx*.24,y+2)
    c.globalAlpha=r(.15,.54)
    shape(c,wash(c,y-h,y+4,'#66497435','#ffa787','#ffe7b4'),pts)
    line(c,'#ffebb0aa',r(.6,1.7),[x-rx*.46,y+2,x+rx*.31,y+2])
    line(c,'#ff977668',r(.5,2.2),[x-rx*.38,y+9,x+rx*.49,y+9])
  }
  c.globalAlpha=1
  return stars
}

// Soft curtains in the upper air. An actual GOES postmark provides eight
// normalized heights. Other skies use the contours of their two shores.
function curtains(c,w,t,amount,spec) {
  if(amount<.002)return
  const trace=spec.record?.trace
  const seed=(spec.seed%221)*.1
  c.save()
  c.globalCompositeOperation='screen'
  const g=wash(c,-476,-105,'#798eff00','#97ffee56','#27d598a0','#dca9ff05')
  for(let k=0;k<2;k++) {
    const arc=[]
    for(let i=0;i<=90;i++){
      const u=i/90, x=u*w
      let change=0
      if(trace){
        const n=Math.min(6,Math.floor(u*7))
        change=(lerp(trace[n],trace[n+1],u*7-n)-15)*2
      }
      const y= -293+Math.sin(u*4+seed+t*.18)*58 + Math.sin(u*9.4+t*.27+k*.8)*35 + change + k*27
      arc.push(x,y)
      const len=106+39*Math.sin(u*24+k+t*.5)
      c.globalAlpha=amount*(.065+.025*Math.sin(i*2+t))*Math.sin(Math.PI*u)
      shape(c,g,[x,y,x+1.4*w/90,y,x+w*.064,y-len,x+w*.041,y-len])
    }
    c.globalAlpha=amount*.19
    line(c,k?'#f5a9eb':'#63fff0',2.7,arc)
    for(let j=1;j<6;j++){
      c.translate(0,-4)
      c.globalAlpha=amount*(6-j)*.018
      line(c,g,7+j*3,arc)
    }
  }
  c.restore()
}

function lake(w,r,colors) {
  const stage=paper(w,640)
  rect(stage,wash(stage,0,604,colors[2],colors[5],dark,'#050f20'),0,0,w,640)
  for(let i=0;i<w*1.9;i++){
    const x=r(0,w),f=r(),y=f*f*640
    stage.globalAlpha=r(.03,.35)*(1-.55*f)
    rect(stage,i%3?'#91b3bb':'#fc988a',x,y,r(.9,25+f*65),r(.4,2.2))
  }
  return stage.canvas
}

function ripple(c, source, w, ratio, t, shift) {
  c.save()
  c.scale(1,-1)
  let y=0
  while(y<525){
    const u=y/525
    const h=1.15+4.7*u+Math.sin(y*6)*.24
    const dx=(Math.sin(18*y+t*1.63)+Math.sin(y*.34+t*1.47+shift))*(1.04+19*u)
    const s=Math.min(y+1.45*(h+.85)+Math.sin(7*y+t*1.26)*2,526)
    c.globalAlpha=.7*(1-u)**2.5
    c.drawImage(source,0,(640-s)*ratio,source.width,Math.max(1,(h+.95)*ratio),dx,-y-h,w,h+.5)
    y+=h
  }
  c.restore()
}

function glimmer(c,x,y,size,t,intensity,tint) {
  if(intensity<.01)return
  const length=95*size
  halo(c,x,y+length*.33,length,tint,.38*intensity,.91)
  c.save()
  for(let i=0;i<46;i++){
    const u=i/46
    const dx= Math.sin(i*68.34+t*.96)*u*23*size
    const a=.5+.5*Math.sin(i*.8+t*2)
    c.globalAlpha=(1-u)**1.25*(.3+.63*a)*intensity
    const width=3+a*10*(.4+size)
    rect(c,i%3? honey : froth,x+dx-width*.5,y+u*length,width,.66+1.8*u)
  }
  c.restore()
}

export function inlet(w, ratio, spec) {
  const r=random(spec.seed + 137)
  const scale=Math.min(1.24, w/945)
  const style=spec.kind==='story'?spec.chapter:spec.seed%4
  const colors=paints[style] || paints[0]
  const moonX = w * (w < 650 ? .908 : w < 1240 ? .86 : .768)
  const moonY = -Math.min(274,181 + 86*scale)
  const skyPlate=paper(w,646,ratio)
  const ridge=paper(w,646,ratio)
  const view=paper(w,646,ratio)
  const water=lake(w,r,colors)
  for(const ctx of [skyPlate,ridge,view])ctx.translate(0,640)
  const stars=sky(skyPlate,w,r,colors,spec,moonX,moonY,Math.max(.55,scale))
  land(ridge,w,r,scale)
  const village=shores(w,scale,spec.seed)
  const foreground=spec.kind==='card'?paper(w,646,ratio):null
  if(foreground)foreground.translate(0,640)
  village.draw(foreground??ridge)
  const texture=grain()

  return function draw(c,horizon,t,flares=0) {
    view.drawImage(skyPlate.canvas,0,-640,w,646)
    curtains(view,w,t,.32+flares*.65+(spec.record?.kind === 'sun' ? .4 : 0),spec)
    for(const [x,y,s] of stars) {
      const v=.52+.37*Math.sin(x+y+t*1.83)
      star(view,x,y,s*v,froth)
    }
    view.drawImage(ridge.canvas,0,-640,w,646)
    if(foreground) {
      visitors(view,w,t,spec)
      view.drawImage(foreground.canvas,0,-640,w,646)
    }
    village.animate(view,t,1+flares,1+flares)
    c.save()
    c.translate(0,horizon)
    c.drawImage(water,0,0,w,640)
    c.drawImage(view.canvas,0,-640,w,646)
    ripple(c,view.canvas,w,ratio,t,style*.5)
    for(const [x,u] of village.lights)glimmer(c,x,0,u*scale*1.65,t+x,u*1.05,amber)
    const moonlight = spec.sky?.fraction ?? .92
    glimmer(c,moonX,148,1.94,t,.44*moonlight,'255,202,170')
    for(let i=0;i<200;i++){
      const x=(Math.sin(i*414.47)*.5+.5)*w
      const y=14+230*(i/200)
      const g=.5+.5*Math.cos(t*.86+14.28*i)
      c.globalAlpha=g*g*(1-i/265)*.32
      rect(c,i%3?'#90dacd':'#d7b275',x+g*9,y,11+g*33,1+g)
    }
    c.globalAlpha=1
    c.restore()
    rect(c,c.createPattern(texture,'repeat'),0,0,w,900)
    rect(c,wash(c,0,199,'#03122f9f','#06153000'),0,0,w,200)
    rect(c,wash(c,679,900,'#05122d00','#061125e6'),0,676,w,224)
  }
}
