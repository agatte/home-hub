import { clamp, lerp, line, oval, paper, smooth, star } from '../ink.js'
import { hem } from './hem.js'
import { stitchCat, stitchHook } from './seam-cat.js'
import { backdrop, dye, edges, legend, press } from './linen.js'
import { cord, guide, knot, shuttle, silk, span } from './silk.js'

const cream='#fff2b3'
const navy='#11203c'
export const zoom=H=>clamp(1+(H-500)/600,1,1.66)
const height=(alt,H)=>lerp(H-165,77*zoom(H),alt/90)

export function points(H,round) {
  return round.choices.map(({l,r},i)=>{
    const x=107+143*i
    return [{x,y:height(l,H)},{x:x+500,y:height(r,H)}]
  })
}

export function eyelet(points,x,y,r) {
  let best=r*r,result=null
  for(let i=0;i<points.length;i++) {
    for(let j=0;j<2;j++) {
      const p=points[i][j]
      const d=(p.x-x)**2+(p.y-y)**2
      if(d<=best){best=d;result={i,j}}
    }
  }
  return result
}

// Cache the cut paper and the weave. Moving the clock only changes
// the backing when either town crosses a new shade of twilight.
export function fabric(plan,H,scale,tile,styles) {
  const c=paper(1000,H,scale)
  const z=zoom(H)
  for(const j of [0,1]) {
    const place=plan.pair[j]
    backdrop(c,H,styles[j],j,place.site)
    c.save()
    c.translate(j*500,H-170)
    c.beginPath()
    c.rect(0,0,500,170)
    c.clip()
    hem(c,place,j,styles[j].day)
    c.restore()
  }
  press(c,H,tile)
  edges(c,H,z)
  legend(c,plan.pair,H,z)
  return c.canvas
}

export const colours=views=>views.map(v=>dye(v.sun))

function seam(c,H,num) {
  const y=height(num,H)
  const z=zoom(H)
  c.save()
  c.setLineDash([7*z,6*z])
  line(c,'#5722399e',3.6*z,[13,y,986,y])
  line(c,cream,1.9*z,[13,y,986,y])
  c.restore()
}

function tag(c,H,num,up) {
  const z=zoom(H)
  c.save()
  c.translate(500,height(num,H))
  c.scale(z,z)
  oval(c,cream,0,0,31,15)
  oval(c,navy,0,0,29.6,13.6)
  c.textAlign='center'
  c.fillStyle=cream
  c.font='bold 17px Georgia, serif'
  c.fillText(num+'°',-5,5.5)
  c.scale(1,up?-1:1)
  line(c,cream,2.2,[13,-2,17,2,21,-2])
  c.restore()
}

function figure(H) {
  return {y:H-12,z:1.15+(zoom(H)-1)*.46}
}

export function cat(c,H,time,reach,glad) {
  const {y,z}=figure(H)
  c.save()
  c.translate(500,y)
  c.scale(z,z)
  oval(c,'#060b1c88',0,-3,69,6)
  stitchCat(c,time,reach,glad)
  c.restore()
}

export function shimmer(c,H,time) {
  for(let i=0;i<14;i++) {
    const gain=Math.sin(time*1.31+i*5.32)
    if(gain<=0)continue
    const y=60+i*i*151%(H-215)
    star(c,39+i*157%920,y,gain*4.5,cream)
  }
}

export function sew(c,H,round,state,time,elapsed) {
  const {picked,over,drag}=state
  const all=points(H,round)
  const active=drag?.i??(picked>=0?picked:over)
  const ok=round.choices[picked]===round.target
  const z=zoom(H)
  if(round.low!=null)seam(c,H,round.low)
  if(round.high!=null)seam(c,H,round.high)
  const reach=picked>=0&&!ok?smooth(elapsed/.52):0
  const {y,z:scale}=figure(H)
  const local=stitchHook(reach)
  const paw={x:500+local.x*scale,y:y+local.y*scale}
  let anchor
  if(drag)guide(c,all[drag.i][drag.j],drag,z,drag.i)
  else if(active>=0) {
    const [a,b]=all[active]
    const taut=span(a,b,null)
    anchor={x:lerp(taut.x,paw.x,reach),y:lerp(taut.y,paw.y,reach)}
    if(picked<0)c.globalAlpha=.66
    cord(c,a,b,anchor,silk[active],z)
    c.globalAlpha=1
  }
  if(round.low!=null)tag(c,H,round.low,true)
  if(round.high!=null)tag(c,H,round.high,false)
  cat(c,H,time,reach,ok)
  for(let i=0;i<3;i++) {
    const lit=active===i
    const size=z*(lit?1.12+.035*Math.sin(time*4):1)
    for(const p of all[i])knot(c,i,p.x,p.y,size,lit)
  }
  if(anchor && picked>=0) {
    const [a,b]=all[picked]
    shuttle(c,a,b,anchor,z,time,elapsed,ok)
  }
}
