import { TAU, clamp, halo, line, oval, smooth, star, wash } from '../ink.js'
import { cat, zoom } from './fabric.js'
import { cord, hoop, knot, letter, silk, span } from './silk.js'
import { light } from './clock.js'

const cream='#fff0bc', brass='#e89f55'
export function scope(H,j) {
  const roof=64*zoom(H)
  const base=H-133
  const r=Math.min(207,(base-roof)*.485)
  return {x:250+500*j,y:(base+roof)*.5,r}
}

// Look up at an imaginary bowl, north above you and east on the left.
// Radial distance measures angle from the zenith, in equal degrees.
export function project({x,y,r},star) {
  const a=star.az*TAU/360
  const d=(1-star.alt/90)*r*.82
  return {x:x-Math.sin(a)*d,y:y-Math.cos(a)*d}
}

function instrument(c,lens,view,H) {
  const {x,y,r}=lens
  c.save()
  c.translate(x,y)
  c.scale(r/180,r/180)
  oval(c,'#22122c73',2,4,182)
  oval(c,wash(c,-180,180,cream,'#ba6c3c',cream,'#c9793e'),0,0,180)
  oval(c,'#0c2036',0,0,174)
  hoop(c,0,0,171,brass,1.6)
  oval(c,wash(c,-170,153,'#0f1b3c','#193d56','#255667'),0,0,147.6)
  const ray=(a,r)=>[Math.sin(a)*r,-Math.cos(a)*r]
  for(let i=0;i<120;i++) {
    const angle=TAU*i/120
    const big=i%10===0
    if(big)line(c,'#e4ecca39',1,[...ray(angle,0),...ray(angle,147.6)])
    if(i%30>1 && i%30<29)line(c,big?cream:'#e6a76d',big?2:1.35,
      [...ray(angle,big?152:161),...ray(angle,168)])
  }
  for(const r of [49.2,98.4,147.6])hoop(c,0,0,r,'#e9edce5c',1.3)
  c.fillStyle=cream
  c.textAlign='center'
  c.font='bold 20px Georgia, serif'
  c.fillText('N',0,-152)
  c.fillText('S',0,166)
  c.fillText('E',-159,7)
  c.fillText('W',159,7)
  c.restore()
  for(const p of view.above.values()) {
    const xy=project(lens,p)
    if(p.bright)star(c,xy.x,xy.y,r*.037,'#ffe4a3')
    else oval(c,'#ffeccb',xy.x,xy.y,r*.013)
  }
  if(H-y-r>202) {
    const base=y+r+31
    c.font='bold 23px Georgia, serif'
    const label=light(view.sun).toUpperCase()
    const w=c.measureText(label).width+37
    c.fillStyle='#162339'
    c.fillRect(x-w/2,base-17,w,34)
    c.fillStyle=cream
    c.textAlign='center'
    c.fillText(label,x,base+8)
  }
}

export function celestial(c,H,views,threads,selected,time,opened,still=false) {
  const lenses=views.map((v,j)=>scope(H,j))
  const scale=smooth(opened/.8)
  for(const [j,lens] of lenses.entries()) {
    if(scale<.01)continue
    const {x,y}=lens
    c.save()
    c.translate(x,y)
    c.scale(scale,scale)
    c.translate(-x,-y)
    instrument(c,lens,views[j],H)
    c.restore()
  }
  cat(c,H,time,0,false)
  if(scale<1)return
  const pairs=threads.map(p=>views.map((v,j)=>{
    const spot=v.above.get(p.n)
    return spot?project(lenses[j],spot):null
  }))
  c.save()
  c.globalAlpha=smooth((opened-.8)/.3)
  if(selected>=0) {
    const [a,b]=pairs[selected]
    if(a && b) {
      cord(c,a,b,span(a,b,null),silk[threads[selected].slot],zoom(H))
      if(!still) {
        const k=clamp((opened-1.05)/1.6)
        const z=smooth(k/.18)*smooth((1-k)/.15)
        const p=smooth(k)
        if(z>0)letter(c,a.x+(b.x-a.x)*p,a.y+(b.y-a.y)*p+104*p*(1-p),z,Math.cos(time*17))
      }
    }
  }
  const slots=threads.map((_,i)=>i).filter(i=>i!==selected)
  if(selected>=0)slots.push(selected)
  for(const i of slots)for(const loc of pairs[i]) {
    if(!loc)continue
    const {x,y}=loc,lit=i===selected
    if(lit)halo(c,x,y,36,'255,186,61',.6)
    knot(c,threads[i].slot,x,y,(lit?.77:.55)*lenses[0].r/173,lit)
  }
  c.restore()
}
