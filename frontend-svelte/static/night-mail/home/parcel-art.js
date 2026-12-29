import { clamp, halo, mod, oval, path, random, smooth, star, wash } from '../ink.js'
import { airship } from '../flight/airship.js'
import { clip, fur, glaze, plate, ruff } from '../watch/brush.js'
import { tabbyHead } from '../watch/tabby.js'
import { windowSeat } from './window-seat.js'
import { carton, lids, ribbon, tag, yarn } from './carton.js'

const ink='#1b1725'
function shoulders(c) {
  const r=random(402)
  const chest = 'M-72 27L68 28Q104 64 101 119L108 111L103 146L112 138L111 190H-109L-106 127L-113 134L-105 99L-110 103Q-101 52-72 27Z'
  path(c,chest,glaze(c,-100,64,113,53,'#777f8e','#34313b','#322931','#6c564c','#c38958'),ink,2)
  clip(c,chest)
  for(const side of [-1,1]){
    c.save()
    c.scale(side,1)
    for(let i=0;i<3;i++){
      c.translate(0,21)
      path(c,'M52 125Q91 117 106 92L123 101Q94 126 52 125','#1d1b269c')
    }
    c.restore()
  }
  fur(c,r,1200,'#faeddc26',-113,45,218,125,1.57,-1)
  fur(c,r,960,'#1718275e',-97,64,194,105,1.7,-.6)
  c.restore()
  ruff(c)
  halo(c,4,65,85,'24,13,17',.65,.58)
}

function paw(c) {
  // Wrist is at the lip of the box. The toes turn down over its edge.
  const r=random(139)
  const front='M-40 0C-38-31-15-37 0-32C22-37 44-15 40 9Q37 30 20 25Q11 36-9 29Q-24 33-29 23Q-44 21-40 0Z'
  path(c,front,glaze(c,12,-30,6,31,'#b5a99a','#877467','#594c4c','#312935'),ink,2.4)
  clip(c,front)
  fur(c,r,351,'#20152542',-43,-38,88,68,1.35,-.74)
  fur(c,r,277,'#f1dab343',-45,-41,90,57,1.58,-.8)
  c.restore()
  path(c,'M-29 23Q-34 3-24-5M-10 28Q-17 6-7-7M20 24Q24 2 12-4',null,'#302335',2.4)
  path(c,'M-26-9Q-20-16-15-12M-1-9Q5-14 11-10M25-6Q31-2 32 7',null,'#dfc092b9',1.6)
}

function longSleeve(c) {
  const r=random(464)
  const leg='M-32 34Q-42-23-28-33Q-16-50 14-41Q41-35 33 43L28 119L-31 118Z'
  path(c,leg,glaze(c,-33,25,36,20,'#85818a','#564c55','#534241','#857467'),ink,2.4)
  clip(c,leg)
  for(let y of [-5,21,47,73]){
    path(c,'M-37 '+y+'q27 15 76-6v12q-27 16-73 5Z','#302836bc')
  }
  fur(c,r,672,'#e0cdaf3c',-34,-41,70,140,1.53,-.75)
  fur(c,r,478,'#14132655',-39,-20,69,140,1.72,-.65)
  c.restore()
}

function trail(c,x,y,u) {
  if(u<=0 || u>=1)return
  for(let j=0;j<18;j++){
    const side=j%2?1:-1, a=j*7.18
    const dx=x+side*(84+Math.sin(a)*55+u*(50+Math.cos(a)*130))
    const dy=y-(160+Math.cos(a)*72)*u+78*u*u
    const size=Math.sin(u*Math.PI)*(5+3*Math.sin(a))
    star(c,dx,dy,size,'#fff8c7')
    halo(c,dx,dy,size*3,'255,177,62',.81)
  }
}

// One renderer for the playable parcel and the print. Coordinates are
// centered on the box. No card, location or book is needed for this scene.
export const width=840, height=700

export function parcelArt(density=1) {
  const d=clamp(density,.5,2)
  const dusk=plate(d,-420,0,840,700,windowSeat)
  const ship=airship(d*.68,false)
  const coat=plate(1.54*d,-117,24,234,166,shoulders)
  const head=tabbyHead(1.61*d)
  const toes=plate(d,-46,-39,92,79,paw)
  const leg=plate(d,-48,-57,96,181,longSleeve)
  const box=plate(d,-247,445,494,228,carton)
  const yarnBall=plate(d,-75,-75,150,150,yarn)
  const labels=[false,true].map(back=>plate(d,-164,-80,338,171,c=>tag(c,back)))
  return (c,{time=0,open=0,lean=0,gaze=0,pet=0,roll=0}={})=>{
    const lift=smooth((open-.42)/.5), swing=smooth((open-.74)/.26)
    const bob=Math.sin(time*2.04)
    const tap=Math.sin(Math.PI*pet)
    const up=lift*(1-lift)*.16+lift
    const angle=.023+lean*.18+tap*.078
    const play=Math.sin(roll*Math.PI)
    const x=lean*16+gaze*7, y=658-438*up+12*lean+19*play+18*tap+bob*2.3
    c.save()
    c.translate(width/2,0)
    c.lineCap=c.lineJoin='round'
    dusk(c)
    if (lift<1) {
      c.save()
      c.translate(72+710*smooth((open-.16)/.74),178-150*lift+6*Math.sin(time))
      c.scale(.76,.76)
      ship(c,time,{wind:.61,lamp:.92})
      c.restore()
    }
    const shimmer=.54+Math.sin(time*2)*.3
    for(const side of [-1,1]) {
      halo(c,side*289,79,41,'255,199,93',shimmer)
      star(c,side*289,79,7+shimmer*4,'#ffedab')
    }
    lids(c,open)
    if(lift>0){
      c.save()
      c.beginPath()
      c.rect(-420,0,840,455)
      c.clip()
      c.save()
      c.translate(x*.5,y+4)
      c.scale(1.57,1.66)
      coat(c)
      c.restore()
      c.translate(x,y)
      c.rotate(angle+.012*Math.sin(time*1.47)+gaze*.031)
      c.scale(1.54,1.59)
      const blink=smooth((Math.abs(mod(time,5.9)-4.8)-.025)/.145)
      const close=smooth(pet/.28)*smooth((1-pet)/.45)
      const flick=smooth(1-Math.abs(mod(time,6.3)-3.1)/.31)
      head(c,{open:blink*(1-close),gaze:gaze*(1-close),flick:tap+flick*.74,sway:bob+tap})
      c.restore()
    }
    box(c)
    ribbon(c,open)
    c.save()
    c.translate(34*lean,555+lean*9)
    c.rotate(-.075+lean*.132)
    c.scale(1,Math.max(.005,Math.abs(Math.cos(Math.PI*lean))))
    labels[lean>.5?1:0](c)
    c.restore()
    const ball=314*(1-2*roll)
    if(swing)for(const side of [-1,1]) {
      // When the ball comes close, reach for it with the nearer paw.
      const bat=smooth(1-Math.abs(ball-side*194)/123)
      const stretch=side<0?Math.max(lean,bat):bat
      c.save()
      c.translate(side*(132+stretch*34),462-49*(1-swing)-7*tap)
      c.scale(swing,swing)
      c.rotate(side*.066+stretch*(.04+.027*bob)-side*.31*bat)
      oval(c,'#33142860',4,13+53*stretch,44,32+50*stretch)
      if(stretch>0){
        c.save()
        c.scale(1,stretch)
        leg(c)
        c.restore()
      }
      c.translate(0,116*stretch)
      toes(c)
      c.restore()
    }
    c.save()
    c.translate(ball,594+39*play)
    oval(c,'#231125a3',7,53,78,15)
    const dir=Math.cos(roll*Math.PI)
    const thread='M0 39q'+(-dir*35)+' 38 '+(-dir*94)+' 16t'+(-dir*78)+' 9'
    path(c,thread,null,ink,6)
    path(c,thread,null,'#ed6941',3)
    c.rotate(-628*roll/59)
    yarnBall(c)
    c.restore()
    trail(c,0,409,clamp((open-.14)/.86))
    trail(c,x,206,pet)
    c.restore()
  }
}
