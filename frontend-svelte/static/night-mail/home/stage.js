import { clamp } from '../ink.js'
import { control, drawing, el, node, symbol } from '../post/controls.js'
import { dial, height, room, width } from './den.js'
import { sweep } from './wireless.js'
import { seal } from './marks.js'

export function marks(progress) {
  const stamps=el('lh-stamps')
  const names=['Rail','Air','Sky']
  stamps.replaceChildren()
  for(const [i,name] of names.entries()){
    const li=node('li')
    const picture=node('canvas')
    picture.width=picture.height=160
    picture.setAttribute('aria-hidden','true')
    const ctx=picture.getContext('2d')
    if(ctx){
      ctx.translate(80,80)
      ctx.scale(2.4,2.4)
      seal(ctx,i,i<progress)
    }
    li.append(picture,node('span',name))
    li.setAttribute('aria-label',name+(i<progress?' stamped':' waiting'))
    if(i===progress)li.setAttribute('aria-current','step')
    stamps.append(li)
  }
}

// A paused wireless can still be tuned. Match the needle's seven detents,
// from lower left clockwise through the top to lower right.
export function stationAt(x,y) {
  const dx=x-dial.x, dy=y-dial.y
  if(Math.hypot(dx,dy)<9)return null
  const angle=Math.atan2(dx,-dy)
  return Math.round(3+3*clamp(angle/sweep,-1,1))
}

export function illustration({listen,active,signal,paused,onTune,sayNote}) {
  const c=drawing('lh-picture',{alpha:false})
  const pause=control('lh-pause')
  const knob=control('lh-dial')
  const picture=el('lh-scene')
  const reduce=matchMedia('(prefers-reduced-motion: reduce)')
  let stopped=paused||reduce.matches
  let frame=0,last=0,t=2.65,pet=-5,end=-5
  let scale=1,paint,letter,drag=null
  function paintOnce() {
    if(!paint)return
    const touch=(t-pet)/1.64
    c.setTransform(scale,0,0,scale,0,0)
    paint(c,t,stopped?0:clamp(touch),stopped?1:(t-end)/1.7)
  }
  function tick(now) {
    frame=0
    if(stopped||!active()||!paint)return
    if(!last)last=now
    if(now-last>1000/24) {
      t+=Math.min(.128,(now-last)/1000)
      last=now
      paintOnce()
    }
    frame=requestAnimationFrame(tick)
  }
  function stop() {
    cancelAnimationFrame(frame)
    last=frame=0
    drag=null
  }
  // Quantize backing size, never resize every frame. Moving the window
  // across screens must not restart the sunrise, change the dial or lose focus.
  function fit(){
    const d=(window.devicePixelRatio||1)*Math.max(392,picture.clientWidth)/width
    const density=clamp(Math.ceil(d*5)/5,.7,1.5)
    if(paint&&scale===density)return
    scale=density
    c.canvas.width=Math.round(width*scale)
    c.canvas.height=Math.ceil(height*scale)
    paint=room(letter,scale)
  }
  function sync() {
    stop()
    if(!active()||!letter)return
    fit()
    paintOnce()
    if(!stopped)frame=requestAnimationFrame(tick)
  }
  function motion(value) {
    stopped=value
    pause.replaceChildren(symbol(value?'play':'pause'))
    pause.title=value?'Play illustration':'Pause illustration'
    pause.setAttribute('aria-label',pause.title)
    sync()
  }
  function move(e){
    if(drag!==e.pointerId)return
    const b=picture.getBoundingClientRect()
    const n=stationAt((e.clientX-b.left)*width/b.width,(e.clientY-b.top)*height/b.height)
    if(n!=null)onTune(n)
  }
  listen(knob,'pointerdown',e=>{
    if(!e.isPrimary||e.button!==0||!active())return
    knob.setPointerCapture(e.pointerId)
    drag=e.pointerId
    move(e)
  })
  listen(knob,'pointermove',move)
  for(const k of ['pointerup','lostpointercapture','pointercancel'])listen(knob,k,e=>{
    if(e.pointerId===drag)drag=null
  })
  listen(knob,'click',e=>{if(e.detail===0)el('lh-slider').focus()})
  listen(control('lh-pat'),'click',()=>{
    pet=t
    sayNote('Fig leans in. A quiet purr.')
  })
  listen(pause,'click',()=>motion(!stopped))
  listen(reduce,'change',()=>{if(reduce.matches)motion(true)})
  listen(window,'resize',sync)
  function unload(){
    stop()
    letter=null
    paint=null
    c.canvas.width=c.canvas.height=1
  }
  signal.addEventListener('abort',unload,{once:true})
  function mount(current) {
    letter=current
    c.canvas.setAttribute('aria-label','Fig on a warm radio by a window in '+
      letter.plan.pair[letter.progress<2?0:1].label+(letter.opened?' at dawn.':' at night.'))
    if(letter.opened)end=t
    motion(stopped)
  }
  return { mount,sync,unload,paintOnce,stop,paused:()=>stopped }
}
