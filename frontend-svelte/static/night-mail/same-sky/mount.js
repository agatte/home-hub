import { clamp } from '../ink.js'
import { drawing, el } from '../post/controls.js'
import { colours, eyelet, fabric, points, sew, shimmer, zoom } from './fabric.js'
import { celestial } from './atlas.js'
import { weave } from './linen.js'

export function clothSize(w,h,density) {
  const width=Math.round(Math.min(h*2.14,w))
  const height=Math.round(Math.min(w*1.1,h))
  const H=Math.round(1000*height/width)
  const cols=Math.min(Math.ceil(width*clamp(density,1.5,2.7)),Math.floor(Math.sqrt(1.65e9/H)))
  return {width,height,H,cols,rows:Math.ceil(cols*H/1000)}
}

export function mount({active,signal,listen,fail,choose,advance,state:s}) {
  const box=el('ss-holder')
  const c=drawing('ss-view',{alpha:false})
  const view=c.canvas
  let plate=null, shade='', H=0, tile
  let raf=0, last=0, time=.9, elapsed=Infinity, run=0
  let hand=null

  function stop() {
    cancelAnimationFrame(raf)
    last=raf=0
  }
  function release() {
    if(hand && view.hasPointerCapture?.(hand.id))view.releasePointerCapture(hand.id)
    s.drag=hand=null
    view.style.cursor=''
  }
  function paint() {
    if(!H || !active())return
    const {plan,views,round,clock}=s
    const tones=colours(views)
    const key=tones[0].tone+'/'+tones[1].tone
    if(!plate || shade!==key) {
      plate=fabric(plan,H,view.width/1000,tile,tones)
      shade=key
    }
    c.drawImage(plate,0,0,view.width,view.height)
    c.save()
    c.scale(view.width/1000,view.height/H)
    c.lineJoin=c.lineCap='round'
    if(!s.paused)shimmer(c,H,time)
    if(clock)celestial(c,H,views,plan.threads,s.star,time,elapsed,s.paused)
    else sew(c,H,plan.rounds[round],s,time,elapsed)
    c.restore()
  }
  function frame(t) {
    if(!active() || s.paused)return
    try{
      if(!last || t-last>=(elapsed<3||s.winding||s.drag?38:94)) {
        const dt=last?clamp((t-last)/1000,0,.15):0
        last=t
        time+=dt
        elapsed+=dt
        if(s.winding) {
          run+=dt
          if(run>=.125) {
            run-=.125
            advance()
          }
        }else run=0
        paint()
      }
      raf=requestAnimationFrame(frame)
    }catch{fail()}
  }

  function sync() {
    stop()
    if(!active()) {
      release()
      s.over=-1
      return
    }
    try{
      const w=box.clientWidth,h=box.clientHeight
      if(w<4||h<4)return
      const next=clothSize(w,h,window.devicePixelRatio||1)
      if(next.H!==H || next.cols!==view.width || next.rows!==view.height) {
        H=next.H
        view.width=next.cols
        view.height=next.rows
        tile=weave(view.width/1000)
        plate=null
        release()
      }
      view.style.width=next.width+'px'
      view.style.height=next.height+'px'
      if(s.paused)elapsed=Infinity
      paint()
      if(!s.paused)raf=requestAnimationFrame(frame)
    }catch{fail()}
  }
  function fresh() {
    plate=null
    elapsed=Infinity
    s.over=-1
    release()
    sync()
  }
  function play() {
    // A key or second finger can commit while the first is still held.
    release()
    s.over=-1
    elapsed=s.paused?Infinity:0
    paint()
  }
  const focus=i=>{
    if(s.over!==i) {
      s.over=i
      if(s.paused)paint()
    }
  }
  function cursor(e) {
    const r=view.getBoundingClientRect()
    const x=1000*(e.clientX-r.left)/r.width
    const y=H*(e.clientY-r.top)/r.height
    const locations=points(H,s.plan.rounds[s.round])
    const hit=eyelet(locations,x,y,clamp(24000/r.width,32*zoom(H),68))
    return {x,y,hit}
  }
  const aiming=()=>active() && !s.clock && !s.solved && !!H

  listen(view,'pointerdown',e=>{
    if(!aiming()||hand||e.button!==0||!e.isPrimary)return
    const {x,y,hit}=cursor(e)
    if(!hit)return
    view.setPointerCapture(e.pointerId)
    hand={id:e.pointerId,...hit,x,y,fromX:e.clientX,fromY:e.clientY}
    focus(hit.i)
  })
  listen(view,'pointermove',e=>{
    if(!aiming())return
    const {x,y,hit}=cursor(e)
    if(!hand && e.pointerType==='mouse') {
      view.style.cursor=hit?'pointer':''
      focus(hit?.i??-1)
    }else if(hand && e.pointerId===hand.id) {
      if(!s.drag && Math.hypot(e.clientX-hand.fromX,e.clientY-hand.fromY)<6)return
      view.style.cursor='grabbing'
      s.drag={...hand,x,y}
      if(s.paused)paint()
    }
  })
  listen(view,'pointerup',e=>{
    if(!hand || e.pointerId!==hand.id)return
    const {i,j}=hand,dragged=!!s.drag
    const {hit}=cursor(e)
    release()
    if(!aiming())return
    if(hit && hit.i===i && (!dragged || hit.j!==j))choose(i)
    else {
      focus(-1)
      paint()
    }
  })
  for(const event of ['pointercancel','lostpointercapture'])listen(view,event,e=>{
    if(e.pointerId===hand?.id) {
      release()
      focus(-1)
      paint()
    }
  })
  listen(view,'pointerleave',()=>{if(!hand)focus(-1)})
  listen(view,'contextlost',fail)
  const observer=new ResizeObserver(sync)
  observer.observe(box)
  signal.addEventListener('abort',()=>{
    observer.disconnect()
    stop()
    release()
    plate=tile=null
    view.width=view.height=1
    view.style.width=view.style.height=''
  },{once:true})
  return {sync,play,paint,fresh,focus}
}
