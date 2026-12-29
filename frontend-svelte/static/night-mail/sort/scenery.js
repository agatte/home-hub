import { clamp } from '../ink.js'
import { el, control, symbol } from '../post/controls.js'
import { width } from './country.js'
import { carriage } from './window.js'

// One clock owns the moving scenery. Animation never decides a delivery.
export function scenery(active,run,paused,signal) {
  const canvas=el('sc-picture',HTMLCanvasElement)
  const frameBox=el('sc-view'), pause=control('sc-pause'), pat=control('sc-pat')
  const c=canvas.getContext('2d',{alpha:false})
  let draw, plate='', frame=0, last=0, time=3, touch=-3, fallback=!c
  function cancel() {
    cancelAnimationFrame(frame)
    frame=last=0
  }
  function clock() {
    const words=paused?'Play scenery':'Pause scenery'
    pause.setAttribute('aria-label',words)
    pause.title=words
    pause.replaceChildren(symbol(paused?'play':'pause'))
    pat.disabled=paused
  }
  function paint() {
    const ratio=frameBox.clientHeight/frameBox.clientWidth
    if(!c||!Number.isFinite(ratio)||ratio<=0)return
    const h=clamp(Math.round(width*ratio),283,810)
    const density=clamp(Math.ceil(frameBox.clientWidth*devicePixelRatio/300)/4,.5,1.5)
    const spec=run().number+'-'+h+'-'+density
    if(spec!==plate) {
      draw=null
      canvas.width=width*density
      canvas.height=Math.ceil(h*density)
      c.scale(density,density)
      draw=carriage(run().number,h,density)
      plate=spec
    }
    draw(c,time,(time-touch)/1.55,run().done)
  }
  function tick(now=0) {
    frame=0
    if(fallback||signal.aborted||!active())return
    if(!paused)frame=requestAnimationFrame(tick)
    if(now&&last&&now-last<40)return
    if(!paused&&now&&last)time+=clamp((now-last)/1000,0,.1)
    last=now
    try{paint()}
    catch{
      // A drawing failure must leave all the letters playable.
      fallback=true
      draw=null
      cancel()
      canvas.hidden=pause.hidden=pat.hidden=true
    }
  }
  function sync() {
    cancel()
    if(!signal.aborted) {
      el('sorting-car').classList.toggle('sc-still',paused)
      clock()
      tick()
    }
  }
  function stroke() {
    if(active()&&!paused&&!signal.aborted)touch=time
  }
  function still() {
    paused=true
    sync()
  }
  function toggle() {
    if(!active()||signal.aborted)return
    paused=!paused
    sync()
  }
  canvas.hidden=pause.hidden=pat.hidden=!c
  const resize=new ResizeObserver(sync)
  resize.observe(frameBox)
  pat.addEventListener('click',stroke,{signal})
  signal.addEventListener('abort',()=>{
    cancel()
    resize.disconnect()
    draw=null
    canvas.width=canvas.height=1
  },{once:true})
  return {sync,cancel,stroke,toggle,still,stopped:()=>paused||fallback}
}
