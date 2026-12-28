import { clamp, halo, line, oval, smooth } from '../ink.js'
import { editions } from '../album/registers.js'
import { launch } from './cargo.js'
import { docking, keepsakeTime, mail, moonCut, procession } from './events.js'
import { vessel } from './packet.js'
import { scenery } from './plates.js'
import { stops } from './shipment.js'

export function engravings(index) {
  const prints=editions(index,[]).all
  return new Map(prints.map((print,i)=>[print.ab,{ print, path:index.states[i].path }]))
}

// Every state draws from the public atlas. The drawing surface never
// receives a record or the book. A still uses the same layers as a replay.
// The five heights are the lights a player will steer by in Two Knocks.
// Draw them between the piers, never on the souvenir.
function course(c,L,t,signal) {
  const z=L.railScale
  const y=L.railY
  for(const [i,level] of Array.from(signal).entries()){
    const x=L.w*.5+(i-2)*150*z
    const Y=y+((4-Number(level))*7+50)*z
    const pulse=1+Math.cos(2.3*t-i*1.2)
    line(c,'#172433',z*2,[x,y+32*z,x,Y])
    line(c,'#e7ad5c',z*2,[x-4*z,Y-7*z,x+4*z,Y-7*z])
    halo(c,x,Y,27*z,'255,177,47',.5+.18*pulse)
    oval(c,'#451a19',x,Y,7.4*z)
    oval(c,'#e58b31',x,Y,5.8*z)
    oval(c,'#ffefa2',x,Y,z*(3.3+pulse*.83))
  }
}

export function panorama(width,height,phase,charts,ab) {
  const plates=scenery(width,height,phase,charts.get(ab).print)
  const {L}=plates
  const hull=vessel(phase,clamp(width/L.w,.68,1.7)*L.boatScale)
  let code=ab, region=moonCut(charts.get(code).path)
  function restamp(next) {
    if(next===code)return
    plates.restamp(charts.get(next).print)
    region=moonCut(charts.get(next).path)
    code=next
  }
  function draw(c,t,{bags,seals,sent},{
    chosen=-1,transition=null,elapsed=Infinity,hover='',still=false,signal=''
  }={}) {
    const final=sent && seals.length===stops.length
    const age=sent?(still?keepsakeTime:elapsed):0
    const reveal=smooth((age-2.13)/.68)
    const parade=final && !still?clamp((age-2.6)/9):0
    c.save()
    c.scale(width/L.w,height/L.h)
    c.lineJoin=c.lineCap='round'
    plates.back(c,t,parade,ctx=>{
      if(reveal) {
        ctx.save()
        // Keep the silhouette legible until the whale eclipses it.
        if(final && L.tall<.75)ctx.globalAlpha=1-smooth((age-5.45)/.72)*smooth((10-age)/.72)
        region?.(ctx,L,phase,reveal)
        ctx.restore()
      }
      if(final)procession(ctx,L,t,age,seals,still)
    })
    if(signal)course(c,L,t,signal)
    const arrived=seals.length-Number(sent && age<2.27)
    docking(c,L,t,seals.slice(0,arrived).map(s=>s.key),hover)
    launch(c,L,t,hull,bags,chosen,still?null:transition,clamp(age/1.04))
    if(sent)mail(c,L,t,bags,seals.at(-1).key,age)
    plates.finish(c)
    c.restore()
  }
  return {L, draw, restamp}
}
