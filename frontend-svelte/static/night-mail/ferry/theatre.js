import { clamp, lerp, smooth } from '../ink.js'
import { landscape, seam, storybook } from './landscape.js'

// A slow reply after the second press. No double-click window. In still
// mode the same three knocks arrive as text, without spending time here.
export const answer=[.74, 1.31, 1.88]
const trail = x => Math.exp(-Math.max(0,x)*5)

export function roomPose(taps,elapsed) {
  const read=taps>=3
  const knock = taps===1 || taps===2 ? -trail(elapsed) : 0
  const count=taps>=2 ? (read ? answer.length : answer.filter(mark=>elapsed>=mark).length) : 0
  const echo=count && !read ? trail(elapsed-answer[count-1]) : 0
  const left=taps ? 1 : .42
  const right=read ? 1 : .19+.23*count
  return { count,left,right,knock:echo+knock,read:read?smooth(elapsed/1.22):0,
    cat:read?smooth((elapsed-.48)/1.95):0 }
}

export function revealMoment(elapsed) {
  if(elapsed<3.65)return Math.max(.001,elapsed*.64/3.65)
  if(elapsed<5)return .64+.037*(elapsed-3.65)
  return Math.min(1,.69+.31*(elapsed-5)/2.58)
}

function drift(from,to,dt) {
  const next=lerp(from,to,1-Math.exp(-dt*14))
  return Math.abs(next-to)<.002 ? to : next
}

export function theatre(canvas,sound,anchor,reply,tick) {
  const ctx=canvas.getContext('2d',{alpha:false})
  if(!ctx)throw new Error('Canvas unavailable')
  let screen='', spec, game, painter, geometry, taps=0, echoes=0
  let time=2.6, elapsed=0, fromSend=1, lanes=[1,1]
  let still=true, hidden=true, last=0, request=0, visible=false
  let slow=0, quality=1

  function set(){
    if(!visible || !canvas.clientHeight || !canvas.clientWidth)return
    const px=canvas.clientWidth, py=canvas.clientHeight
    const w=900*px/py
    const ratio=Math.min(
      1.9, Math.max(w<700?1.1:.55,py/900*(window.devicePixelRatio||1)*quality),
      Math.sqrt(1950000/(900*w)), 2640/w
    )
    const short=py<500 && px>=py
    const rooms=screen==='rooms'
    const key={w,ratio,short,rooms,spec}
    if(geometry && Object.keys(key).every(k=>geometry[k]===key[k]))return
    geometry=key
    canvas.width=Math.ceil(w*ratio)
    canvas.height=Math.ceil(900*ratio)
    ctx.setTransform(ratio,0,0,ratio,0,0)
    ctx.lineCap=ctx.lineJoin='round'
    if(rooms){
      painter=storybook(w,ratio,short)
      anchor(seam(w,short),w,true)
    }else{
      painter=landscape(w,ratio,spec,short)
      anchor(painter.box,w,false)
    }
  }

  function paint(dt=0){
    if(!visible || !painter)return
    time+=dt
    elapsed+=dt
    fromSend+=dt
    if(screen==='rooms') {
      if(still)elapsed=10
      const pose=roomPose(taps,elapsed)
      painter(ctx,time,pose)
      if(pose.count>echoes && taps===2) {
        echoes=pose.count
        sound.cue('reply')
        reply(echoes)
      }
      return
    }
    const aim=game?.boats || [1,1]
    const lean=aim.map((n,i)=>(n-lanes[i])*.93)
    const speed=clamp(Math.max(Math.abs(lean[0]),Math.abs(lean[1]),.62-1.4*fromSend))
    lanes=aim.map((n,i)=>still?n:drift(lanes[i],n,dt))
    painter.paint(ctx,time,{
      play:game, lanes, lean, cover:screen==='cover', drift:still?0:speed,
      pulse:!still && fromSend<.41 ? fromSend/.41 : 0,
      reveal:screen==='sight' ? (still?.64:revealMoment(elapsed)) : 0
    })
  }

  function run(ms) {
    request=requestAnimationFrame(run)
    const d=ms-last
    if(!last || d>=(screen==='cover'?48:32)){
      if(last && d>69 && ++slow>=13 && quality===1){
        quality=.74
        set()
      }else if(d<=53)slow=Math.max(0,slow-1)
      const delta=last?Math.min(.12,d/1000):0
      paint(delta)
      last=ms
      tick(delta)
    }
  }

  function sync(){
    cancelAnimationFrame(request)
    last=0
    const awake=visible && !document.hidden && !document.getElementById('watch')?.hasAttribute('open')
    sound.setAwake(awake)
    if(!awake)return
    set()
    paint()
    if(!hidden && !still)request=requestAnimationFrame(run)
  }

  const observer=new ResizeObserver(()=>{ if(visible){set();paint()} })
  return {
    start(reduced) {
      visible=true
      still=reduced
      observer.observe(canvas)
    },
    sync,
    freeze(stop){still=stop;sync()},
    show(next,route,state){
      const moved=next!==screen || spec!==route || next==='rooms'
      spec=route
      screen=next
      game=state
      if(moved){
        lanes=game?.boats || [1,1]
        elapsed=0
        fromSend=1
        taps=echoes=0
      }
      hidden=false
      sound.setCruising(screen==='steer')
      sync()
    },
    update(state,sent=false){
      game=state
      if(sent)fromSend=0
      paint()
    },
    hold(paused){hidden=paused;sync()},
    knock(count){taps=count;elapsed=0;paint()},
    replay(){elapsed=0;paint()},
    stop(){
      visible=false
      observer.disconnect()
      sync()
      geometry=spec=game=painter=null
      screen=''
      canvas.width=canvas.height=1
    }
  }
}
