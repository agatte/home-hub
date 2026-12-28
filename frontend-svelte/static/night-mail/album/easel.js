import { clamp, star, TAU } from '../ink.js'
import { control, drawing } from '../post/controls.js'
import { plate } from './press.js'
import { focus, magnification, purring, spotted, step } from './lens.js'

function circle(c, ink, width, x, y, radius) {
  c.strokeStyle=ink
  c.lineWidth=width
  c.beginPath()
  c.arc(x,y,radius,0,TAU)
  c.stroke()
}

function celebrate(c, item, age) {
  const { x,y }=item
  const k=clamp(age/.38)
  const r=39+21*(1-k)**2
  circle(c,'#16243d',8,x,y,r)
  circle(c,'#ffdf79',4,x,y,r)
  star(c,x+r*.74,y-r*.71,15,'#fff5c6')
  if(age>=1.5)return
  c.globalAlpha=clamp(1.8-age*1.2)
  for(let i=0;i<15;i++) {
    const theta=i*TAU/15
    const radius=42+(68+i%3*45)*(1-(1-clamp(age/1.3))**3)
    star(c,x+radius*Math.cos(theta),y+radius*Math.sin(theta),[6,12,15][i%3],['#fff1aa','#ff8d5d','#ffdb74'][i%3])
  }
}

// One high-resolution paper print doubles as a zoomable scene and a PNG.
// The little live layers, clue ring and burst of gold never get into the file.
export function easel({ signal, update, fail }) {
  const target=control('stamp-face')
  const wide=control('stamp-wide')
  const c=drawing('stamp-paint')
  const canvas=c.canvas
  const density=clamp((target.clientWidth || 650)*(window.devicePixelRatio || 1)/900,1,1.7)
  canvas.width=Math.round(900*density)
  canvas.height=Math.round(780*density)
  c.setTransform(canvas.width/900,0,0,canvas.height/780,0,0)
  let print, page, view, press
  let moving=false, active=false, marked=false, showRing=false
  let timer=0, token=0, last=0, age=2

  function draw() {
    c.clearRect(0,0,900,780)
    c.save()
    try {
      if(view){
        c.drawImage(page,2*(view.x-70),2*(view.y-54),480,416,0,0,900,780)
        c.translate(450,390)
        c.scale(magnification,magnification)
        c.translate(-view.x,-view.y)
      }else{
        c.drawImage(page,0,0,900,780)
        c.translate(50,50)
        c.beginPath()
        c.rect(0,0,800,570)
        c.clip()
      }
      if(moving && print.live){
        c.save()
        try{ print.live(c,timer) } finally{ c.restore() }
      }
      if(!view && showRing)celebrate(c,print,moving?age:2)
    }finally{ c.restore() }
  }
  function animate(now) {
    if(!active || !moving || document.hidden || signal.aborted)return
    if(!last || now-last>=(age<1.5?32:56)){
      const dt=last?clamp((now-last)/1000,0,.11):0
      last=now
      timer+=dt
      age+=dt
      try { draw() } catch { fail();return }
    }
    if(print.live || age<1.5)token=requestAnimationFrame(animate)
  }
  function refresh() {
    cancelAnimationFrame(token)
    last=0
    if(!page || !active || signal.aborted || document.hidden)return
    draw()
    if(moving && (print.live || age<1.5))token=requestAnimationFrame(animate)
  }
  function label() {
    const action=view?'Look for Fig in this detail.':'Look closer.'
    target.setAttribute('aria-label',print.title+'. '+print.name+'. '+print.alt+' '+action)
    target.classList.toggle('closer',!!view)
    wide.hidden=!view
  }
  function zoom(next, message='') {
    view=next
    label()
    refresh()
    update({ detail:!!view, message, found:false })
    if(view)target.scrollIntoView?.({ block:'nearest' })
  }
  function open(p, already) {
    press=null
    view=null
    timer=0
    age=2
    marked=already
    showRing=already
    print=p
    page=plate(print)
    label()
    refresh()
  }
  function show(){
    press=null
    zoom(focus(print.x,print.y),'There he is. Tap Fig or press Enter.')
    target.focus({preventScroll:true})
  }
  function find() {
    const first=!marked
    marked=showRing=true
    view=press=null
    age=first?0:2
    label()
    refresh()
    update({ detail:false, message:'',found:true })
  }
  function whole() {
    if(!view)return false
    press=null
    zoom(null)
    target.focus({ preventScroll:true })
    return true
  }
  function keyboard(key) {
    if(press)return
    if(key==='enter' && view && purring(print,view)){
      find()
      return
    }
    const detail=step(view,key)
    const hot=purring(print,detail)
    zoom(detail,detail.name+(hot?' Soft purring. Press Enter.':' No purring. Try the arrow keys.'))
  }
  function position(e) {
    const rect=canvas.getBoundingClientRect()
    return {
      x:900*(e.clientX-rect.left)/rect.width,
      y:780*(e.clientY-rect.top)/rect.height,
      width:rect.width
    }
  }
  function move(e) {
    if(!press || e.pointerId!==press.id)return
    const pos=position(e)
    const dx=press.x-pos.x,dy=press.y-pos.y
    if(!press.drag){
      if(Math.hypot(dx,dy)*pos.width/900<=5)return
      press.drag=true
      // A cue from Show me or an arrow key describes the previous detail.
      if(press.view)update({detail:true})
    }
    if(press.view){
      view=focus(press.view.x+dx/magnification,press.view.y+dy/magnification)
      if(!moving || !print.live)draw()
    }
  }
  function drop() { press=null }
  target.addEventListener('pointerdown',e=>{
    if(!e.isPrimary || e.button!==0 || press)return
    target.setPointerCapture(e.pointerId)
    press={ ...position(e), id:e.pointerId, view, drag:false }
  },{signal})
  target.addEventListener('pointermove',move,{signal})
  const cancel=e=>{if(press?.id===e.pointerId)drop()}
  target.addEventListener('lostpointercapture',cancel,{signal})
  target.addEventListener('pointercancel',cancel,{signal})
  window.addEventListener('blur',drop,{signal})
  target.addEventListener('pointerup',e=>{
    if(press?.id!==e.pointerId)return
    move(e)
    const drag=press.drag
    drop()
    const { x,y,width }=position(e)
    if(drag || x<0 || x>900 || y<0 || y>780)return
    if(!view)zoom(focus(x-50,y-50))
    else if(spotted(print,view,x,y,width))find()
    else zoom(null,'Try a different detail. Drag inside a close-up to explore.')
  },{signal})
  target.addEventListener('keydown',e=>{
    if(e.key.startsWith('Arrow') && !e.altKey && !e.ctrlKey && !e.metaKey){
      e.preventDefault()
      keyboard(e.key)
    }
    if(e.repeat && (e.key==='Enter' || e.key===' '))e.preventDefault()
  },{signal})
  target.addEventListener('click',e=>{if(e.detail===0)keyboard('enter')},{signal})
  wide.addEventListener('click',whole,{signal})
  document.addEventListener('visibilitychange',()=>{drop();refresh()},{signal})
  signal.addEventListener('abort',()=>{
    cancelAnimationFrame(token)
    press=view=page=print=null
    canvas.width=canvas.height=1
  },{once:true})
  return {
    open, whole, show,
    canvas:()=>page,
    isClose:()=>!!view,
    resume(awake, motion) {
      active=awake
      moving=motion
      drop()
      refresh()
    }
  }
}
