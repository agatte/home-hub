import { amber, clamp, halo, lerp, line, oval, path, rect, shape, smooth, star, TAU, wash } from '../ink.js'
import { aligned, handoff, hook, options, passTime, post, sky, stopAt } from './mail.js'

const ink='#071327', bronze='#8e4227', butter='#fff8c7', gold='#ffc56a', red='#b63326'
const teal='#17757b', sea='#062d3d', coal='#050b20', silver='#acf4ef'
const rim=(c,x,y,r,color,width)=>{
  c.beginPath()
  c.arc(x,y,r,0,TAU)
  c.strokeStyle=color
  c.lineWidth=width
  c.stroke()
}

// A little wax seal follows the letter from the mast to the sorting office.
export function envelope(c,x,y,size=1,angle=0) {
  c.save()
  c.translate(x,y)
  c.rotate(angle)
  c.scale(size,size)
  halo(c,0,0,124,amber,.86)
  path(c,'M-48 -30H48V30H-48Z',wash(c,-31,31,butter,'#eb994e'),ink,5)
  path(c,'M-46 26L0 -5L45 26',null,bronze,1.5)
  path(c,'M-46 -27L0 6L46 -27Z',butter,bronze,2)
  for(let i=-42;i<44;i+=14)for(const y of [-25,26]){
    line(c,y>0?red:teal,2,[i-2,y+2,i+2,y-1])
  }
  oval(c,bronze,0,4,12)
  oval(c,'#d52f1a',0,3,11)
  star(c,0,3,9,butter)
  c.restore()
}

function medallion(c,x,y,z,moon,lit=true) {
  c.save()
  c.translate(x,y)
  c.scale(z,z)
  const color=moon?silver:gold
  if(lit)halo(c,0,0,134,moon?'66,255,245':amber,.75)
  oval(c,ink,0,0,51)
  rim(c,0,0,47,wash(c,-48,48,gold,bronze,gold),5)
  rim(c,0,0,40,color,1.5)
  if(moon) {
    path(c,'M5 -30C-9 -17 -2 14 27 10C12 44 -31 31 -30 -3C-28 -21 -11 -31 5 -30Z',
      wash(c,-30,30,'#fcffff',silver,'#72b6ee'))
    star(c,18,-13,12,'#f6ffff')
  }else{
    for(let i=0;i<10;i++){
      c.rotate(TAU/10)
      shape(c,gold,[0,-35,4,-21,-4,-21])
    }
    oval(c,gold,0,0,17)
    oval(c,butter,0,-2,14.6)
  }
  for(const x of [-45,45])oval(c,butter,x,0,2.6)
  c.restore()
}

function sparks(c,x,y,u,moon) {
  if(u<=0||u>=1)return
  c.save()
  c.globalAlpha*=1-u
  for(let i=0;i<17;i++){
    const t=TAU*i/17
    const r=(62+i%5*24)*Math.sqrt(u)
    const a=x+r*Math.cos(t),b=y+r*Math.sin(t)+47*u*u
    star(c,a,b,(8+i%3*3)*(1-u*.75),i%3?butter:moon?silver:gold)
  }
  c.restore()
}

// A mail crane with a folding arm. The town side sits to the right of the hook.
function crane(c,x,y,up,t) {
  const fold=smooth(up*2.4)
  c.save()
  c.translate(x,y+64*fold)
  c.lineCap='round'
  const h=900-y
  const height=h+58
  const inset=23
  shape(c,coal,[50,27,91,24,112,height,31,height])
  shape(c,sea,[64,26,85,26,95,height,50,height])
  for(let i=42;i<height;i+=49){
    const lean=i*.043
    line(c,bronze,5,[56-lean,i,82+lean,i+39])
    line(c,ink,8,[56-lean,i+39,82+lean,i])
    line(c,'#dda24f',2,[55-lean,i+39,81+lean,i])
    line(c,teal,4,[51-lean,i,88+lean,i])
  }
  line(c,gold,3,[54,21,36,height])
  for(let i=0;i<2;i++){
    const side=i===0?bronze:ink
    line(c,side,5,[0,24+i*5,59,80+i*5])
    line(c,side,4,[16,24+i*5,58,52+i*5])
  }
  rect(c,ink,-11,inset-7,117,13)
  rect(c,gold,-11,inset-5,117,4)
  line(c,ink,4,[70,18,70,-101])
  line(c,butter,1,[68,2,68,-99])
  oval(c,ink,70,-98,8)
  oval(c,gold,70,-99,4)
  const bob=5*Math.sin(t*3)
  shape(c,red,[72,-94,144,-91+bob,126,-78+bob,142,-65+bob,72,-64])
  line(c,gold,2,[74,-94,142,-91+bob])
  star(c,94,-79,12,butter)
  line(c,ink,7,[61,14,61,-28,81,-28,81,14])
  line(c,bronze,4,[63,12,63,-22,78,-22,78,13])
  halo(c,71,-7,55,amber,.79)
  oval(c,butter,71,-7,7,17)
  path(c,'M58 -31Q71 -47 84 -31L88 -25H54Z',ink,gold,1.6)
  oval(c,ink,0,22,12)
  oval(c,gold,0,22,6)
  c.restore()
}

function pulley(c,x,y,bottom,size,moon,t) {
  const lean=Math.sin(2.8*t)*2.8
  const a=x+lean
  line(c,ink,6,[x,y,a,bottom])
  line(c,moon?silver:gold,2,[x-1,y,a-1,bottom])
  oval(c,ink,x,y,12*size)
  oval(c,gold,x,y,6*size)
  c.save()
  c.translate(a,bottom-7)
  c.scale(size,size)
  rect(c,ink,-9,-25,18,20)
  rect(c,gold,-9,-21,18,6)
  path(c,'M-4 -8C-26 28 28 28 12 -4L8 2C9 13 -11 16 -1 -4Z',gold,ink,3)
  c.restore()
}

// At the decision point there is always room for a finger between the ship and the seals.
export function jib(w,r,still=false) {
  const u=still ? .61 : clamp(r.elapsed/stopAt)
  const start=w-Math.max(w*.094,131)
  if(r.stage==='exchange')return w*(.223-.47*smooth(r.elapsed/handoff))
  const pass=still ? 0 : clamp((r.elapsed-stopAt)/(passTime-stopAt))
  return lerp(lerp(start,w*.536,u),w*.223,pass*pass*(2-pass))
}

export const dinghyScale=w=>clamp((w*.404)/800,.43,.68)

export function onCover(w,t) {
  return {x:(w<1278?.58:.643)*w,y:318+14*Math.sin(t*.85),
    turn:-.025+.027*Math.cos(t*.62),k:Math.min(1.04,w*.49/800)}
}

export function dispatch(c,w,t,r,pose,drawShip,still,dock,close) {
  const moving=r.stage==='approach'
  const leaving=moving&&!r.mail.length&&!still
  const departure=leaving?smooth(r.elapsed/.92):1
  const cover=onCover(w,t)
  const target=moving ? post(r) : r.letter.posts[r.mail.length-1]
  const mast=sky(pose.height)
  const px=w*.223
  const k=dinghyScale(w), z=clamp(w/1340,.88,1.04)
  const middle=mast+137, size=1.2*z
  const y=hook(target),x=jib(w,r,still)
  const accepted=aligned(r)&&moving
  const progress=moving ? 0 : r.elapsed/handoff
  const reel=moving&&!still?1-smooth((r.elapsed-(leaving?.62:0))/.48):smooth((progress-.1)/.77)
  const lift=middle+192*k
  const hookY=lerp(mast+310+128*pose.winch,lift+24,reel)
  const meeting=still ? 0 : smooth((r.elapsed-stopAt)/(passTime-stopAt))
  const bob=still?0:Math.sin(t*2)*(moving ? 4*(1-meeting) : 0)
  const slingX=px+Math.sin(t*2.8)*2.8
  crane(c,x,y,progress,t)
  if(moving){
    const start=px+29, end=Math.max(start,x-54*z)
    for(const o of options(r)){
      if(!o)continue
      const h=sky(o.h)
      const active=accepted&&o.h===r.height
      const tint=o.slack?silver:gold
      c.save()
      c.globalAlpha*=(active ? .99 : accepted ? .32 : .87)*(1-meeting)
      if(end>start){
        c.setLineDash([4,14])
        line(c,ink,5,[start,h,end,h])
        line(c,active?butter:tint,2.7,[start,h,end,h])
        c.setLineDash([])
        if(active){
          for(let j=0;j<5;j++)star(c,lerp(start,end,((t*.2+j*.2)%1)),h,6,butter)
        }
      }
      medallion(c,x,h,z*(active?1.04:.92),o.slack)
      c.restore()
    }
    if(accepted&&end>start){
      c.save()
      c.setLineDash([7,12])
      line(c,ink,5,[start,y,end,y])
      line(c,butter,2,[start,y,end,y])
      c.restore()
    }
  }
  c.save()
  const nx=lerp(cover.x,lerp(px,dock.x,close),departure)
  const ny=lerp(cover.y,lerp(middle+bob,dock.y,close),departure)
  const z0=lerp(cover.k,lerp(k,dock.k,close),departure)
  c.translate(nx,ny)
  c.rotate(cover.turn*(1-departure))
  c.scale(z0,z0)
  drawShip(c,t,{wind:r.waiting?.2:lerp(1,.32,close)})
  c.restore()
  c.save()
  c.globalAlpha*=smooth((departure-.73)/.27)*(1-smooth(close*2))
  const a=middle-167*k
  line(c,ink,4,[px,a+bob,px,mast])
  medallion(c,px,mast,z*.52,pose.winch>.5,accepted||!moving)
  pulley(c,px,lift+bob,hookY,size,pose.winch>.5,t)
  c.restore()
  if(!moving)sparks(c,px,mast,progress*1.44,r.winch)
  const e=1-smooth((progress-.8)/.2)
  if(e>0) {
    const amt=moving?(.7+meeting*.2):.9*e
    const bagX=moving?x:slingX
    const bagY=moving?y:hookY
    c.save()
    c.globalAlpha*=e
    envelope(c,bagX,bagY,amt,(moving?.032:.107)*Math.sin(t*3.3))
    if(!moving)sparks(c,px,y,progress*1.54,r.winch)
    c.restore()
  }
}
