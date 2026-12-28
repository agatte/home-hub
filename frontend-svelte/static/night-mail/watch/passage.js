import { amber, clamp, halo, honey, ink, lamp, lerp, line, mod, oval, path, rect, wash } from '../ink.js'
import { encounter } from '../channel.js'
import { launch, paintBoat } from '../launch.js'
import { express, shortwave } from '../ferry/visitors.js'
import { plane, station, goes } from '../post/carriers.js'

const pearl='#fff8d8'

function viaduct(c,plan,u,t,record) {
  const {w}=plan
  const q=Math.min(1.94,w/611)
  const track=55*q
  const n=Math.max(6,Math.round(w/(83*q)))
  const dx=w/n
  // Bridge, iron rail, cut-stone arches and lit train windows.
  c.save()
  c.translate(0,-track)
  for(let i=0;i<n;i++) {
    c.save()
    c.translate(i*dx,0)
    c.scale(dx/80,track/60)
    path(c,'M0 0 H80 V60 H75 V48 C75 -4 5 -4 5 48 V60 H0Z',wash(c,-3,61,'#19182a','#35364a','#12162b'))
    path(c,'M4 56V48C4 -5 76 -5 76 48 V56',null,'#ffae6a',1)
    line(c,'#b2745f',1.5,[9,24,14,29,22,20,18,15])
    line(c,'#f2bb7d',1.3,[37,7,38,13,42,13,43,7])
    rect(c,ink,-7,52,14,8)
    rect(c,'#995452',-7,52,14,1)
    rect(c,ink,-5,-9,10,10)
    lamp(c,0,-10,1.47)
    c.restore()
  }
  rect(c,'#151a35',0,-2.3,w,8)
  line(c,honey,1.15,[0,-2.6,w,-2.6])
  const length=(55+53*record.beats.length)*q
  const x=lerp(-w*.056,w+length,u)
  c.translate(x,-2.7)
  c.scale(q,q)
  express(c,t,record.beats)
  c.restore()
}

function across(c,plan,t,u,reading){
  const {w,narrow,horizon:h}=plan
  const iss=reading.kind==='orbit',air=reading.kind==='air'
  const width = Math.min(w,1450)
  const x=lerp(-w*.2,w*1.2,u)
  const y=-h*(narrow?.38:.315)-(iss?reading.elevation*.64:13)-Math.sin(Math.PI*u)*22
  const z=iss?Math.min(.325,width/2050):Math.min(.465,width/1470)
  const track=iss?'#ffdfa27a':'#fff2ca63'
  if(air || iss){
    c.save()
    c.translate(x,y)
    // Old lamps on the pier light a thin contrail.
    for(let i=0;i<14;i++) {
      const a=i/14,d=a*width*.28
      c.globalAlpha=(1-a)*.63
      line(c,track,2+a*5,[-d,5+a*9,-d-width*.024,6+a*9])
    }
    c.globalAlpha=1
    c.scale(z,z)
    if(iss){
      c.translate(-544,-243)
      station(c,t,reading.elevation)
      lamp(c,555,211,7)
    }else{
      c.translate(-474,-240)
      plane(c,t*(.68+Math.min(26,reading.speed??0)*.025))
    }
    c.restore()
  }
}

function radio(c,plan,t,r) {
  const z=Math.min(1.22,plan.w/541)
  c.save()
  c.translate(plan.w*(plan.narrow?.458:.398),0)
  c.scale(z,z)
  shortwave(c,t,r.channel)
  const x=160*Math.sin(t*.385)
  for(let j=0;j<6;j++){
    const f=mod(t*.21+j/6,1)
    const z=2.2*Math.sin(f*Math.PI)
    const dx=x*.07-85*f+9*Math.cos(f*7+j),dy=-130-106*f
    halo(c,dx,dy,z*12,amber,.72)
    oval(c,pearl,dx,dy,z)
  }
  c.restore()
}

function observatory(c,plan,t) {
  const z=Math.min(.375,plan.w/1590)
  c.save()
  c.translate(plan.w*(plan.narrow?.52:.427)+48*Math.sin(t*.13),-plan.horizon*.366)
  c.scale(z,z)
  c.translate(-620,-227)
  goes(c,t)
  c.restore()
}

export function parade(record) {
  const launchArt=record.kind==='water'?paintBoat(1.45):null
  // One performance per displayed minute. A visitor moves by its own clock,
  // independent of render speed. The light keeper can call it back at will.
  function far(c,plan,t,phase) {
    const u=clamp(phase/21)
    if(record.kind==='rail')viaduct(c,plan,clamp(phase/27),t,record)
    if(record.kind==='station')radio(c,plan,t,record)
    if(record.kind==='sun')observatory(c,plan,t)
    if(record.kind==='orbit'||record.kind==='air')across(c,plan,t,u,record)
  }
  function near(c,plan,t,phase) {
    const {w,horizon:h}=plan
    if(launchArt){
      const u=clamp(phase/24)
      const z=Math.min(1,w/773)
      const y=h+68
      const speed=.53+Math.min(15,record.speed??3)*.021
      encounter(c,w,t,0,.26+u/2.1,h+84)
      launch(c,launchArt,lerp(-.145*w,1.198*w,u),y,z,t,speed,0,3)
    }
    if(record.kind==='sun'||record.kind==='orbit')encounter(c,w,t,4,.26+clamp(phase/13)/2.1,h)
  }
  return {far,near}
}
