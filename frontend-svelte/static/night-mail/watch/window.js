import { clamp, smooth } from '../ink.js'
import { scenery } from './harbour.js'
import { parade } from './passage.js'
import { nightFlight } from './postboat.js'
import { furnishings } from './room.js'
import { signature, traceLights } from './thread.js'
import { lookout } from './tide.js'
import { watchCat } from './watch-cat.js'
import { watchDial } from './watch-dial.js'

function drawAt(c,object,width,foot,paint){
  const size=object.w/width
  c.save()
  c.translate(object.x-object.w*.5,object.y-foot*size)
  c.scale(size,size)
  paint()
  c.restore()
}

export function lightRoom(w,ratio){
  const plan=lookout(w)
  const sceneryLayer=furnishings(plan,ratio)
  const hands=watchDial(plan.dial.w*ratio/620)
  const fig=watchCat(plan.fig.w*ratio/510)
  let current,view,visitor,lines,light
  function tune(index,route,cards=[],play=null) {
    visitor=parade(route.record)
    lines=signature(index,cards,route,play)
    light=null
    current=route
  }
  // t is animation time. Elapsed seconds inside each vignette are separate
  // from the device clock so a paused performance never freezes the time.
  function paint(c,time,t,phase,flight=0,touch=0,still=false) {
    if(light!==time.tint){
      view=scenery(plan,ratio,current.record,current.seed,time.tint)
      light=time.tint
    }
    const power=smooth(phase/4)*smooth((26-phase)/6)
    view(c,t,power,visitor.far,phase)
    visitor.near(c,plan,t,phase)
    traceLights(c,plan,lines,t,phase)
    if(flight>0)nightFlight(c,plan,current.pattern,t,flight)
    sceneryLayer(c,t,power)
    drawAt(c,plan.dial,620,600,()=>hands(c,time.h,time.m,still?0:time.s,!still))
    const watch=flight?clamp(1-flight/8,-1,1):clamp((phase-6)*.16,-1,1)
    const doze=still||touch||flight?0:smooth((phase-36)/8)*smooth((58-phase)/4)
    drawAt(c,plan.fig,510,345,()=>fig(c,t,{watch,doze,touch}))
  }
  return {plan,tune,paint}
}
