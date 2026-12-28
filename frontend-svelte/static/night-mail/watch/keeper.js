import { fromCard } from '../ferry/passages.js'
import { control, drawing, el, say, symbol } from '../post/controls.js'
import { channels } from '../post/directory.js'
import { lightRoom } from './window.js'
import { watchTime } from './tide.js'

const log = {
  water:'Moth has a new bell. Fig sits on it all the way out, and rings it all the way home.',
  rail:'Listen with your eyes, Captain. A short tap lights a little window. A long tap lights the whole carriage.',
  air:'We’ve taken to waving with a tea towel. The pilot tipped a wing so low yesterday I saw the name painted underneath.',
  orbit:'To think of somebody up there looking down at my little light. I’ve given the glass an extra polish.',
  station:'I gave the weather man a name before I knew he was a machine. I still say goodnight to Arthur.',
  sun:'I was mending a green sock when the curtains in the sky went up. I’ve lost my place by three whole rows.'
}

// Place hit areas on the same painted objects at every aspect ratio.
function layOut(plan) {
  function place(id,object,up,h) {
    const {x,y,w}=object
    const css=el(id).style
    css.left=(x-w*.5)*100/plan.w+'%'
    css.top=(y-up*w)/9+'%'
    css.width=w*100/plan.w+'%'
    css.height=h*w/9+'%'
  }
  place('chime',plan.dial,.97,.97)
  place('pet-fig',plan.fig,.676,.69)
  place('wax',plan.letter,.21,.42)
}

// Size the backing canvas once, preserving sharp hands on a small screen.
export function paneSize(width,height,density) {
  const w=900*width/height
  const ratio=Math.min(1.65,Math.max(1,density)*height/900,Math.sqrt(1540000/(900*w)),4096/w)
  return {w,ratio,x:Math.max(1,Math.round(w*ratio)),y:Math.max(1,Math.round(900*ratio))}
}

// One local clock per open window. No storage, wake lock, network or audio.
// Only an explicit press on the envelope or time reveals the place name.
export function keepWatch(index,samples,change,options) {
  const modal=el('watch',HTMLDialogElement)
  if(modal.open)return
  const note=el('watch-log',HTMLDialogElement)
  const tray=el('watch-tray')
  const wake=control('wake-watch')
  const ctx=drawing('seaview',{alpha:false})
  const canvas=ctx.canvas
  const media=matchMedia('(prefers-reduced-motion: reduce)')
  const {cards,route,play}=options
  const source=route?[route.record]:cards.length?cards:samples
  const title=document.title
  const origin=document.activeElement
  const life=new AbortController()
  const listen=(item,name,fn)=>item.addEventListener(name,fn,{signal:life.signal})
  const press=(id,fn)=>listen(control(id),'click',fn)
  let room, current, lastTime='', pos=route||cards.length?0:options.position??3
  let width=0,height=0,t=9,phase=5,flight=0,touch=0,first=false
  let inFlight=false
  let still=options.paused || media.matches
  let timer=0,last=0,timeout=0,away=false,closed=false
  const observer=new ResizeObserver(()=>{if(modal.open)sync()})

  function message(s,ms=3800){
    window.clearTimeout(timeout)
    say('chimes',s)
    if(s && ms)timeout=window.setTimeout(()=>say('chimes',''),ms)
  }
  function fit(){
    const {clientWidth:x,clientHeight:y}=canvas
    if(!x || !y)return false
    if(width===x && height===y)return true
    width=x
    height=y
    const size=paneSize(x,y,window.devicePixelRatio||1)
    canvas.width=size.x
    canvas.height=size.y
    ctx.setTransform(size.x/size.w,0,0,size.y/900,0,0)
    room=lightRoom(size.w,size.ratio)
    layOut(room.plan)
    room.tune(index,current,cards,play)
    return true
  }
  function caption(time){
    if(lastTime===time.label && inFlight===!!flight)return
    inFlight=!!flight
    lastTime=time.label
    const k=current.record.kind
    control('watch-time').replaceChildren(symbol(k),channels[k].title+' · '+lastTime)
    const visitor=inFlight?'A whale carrying a lighthouse flies past the window.':channels[k].label+' at the window.'
    canvas.setAttribute('aria-label','Fig beside a clock at Gannet Light. '+lastTime+'. '+visitor)
  }
  function select(n,initial=false){
    pos=(n+source.length)%source.length
    current=route || fromCard(index,source[pos])
    room?.tune(index,current,cards,play)
    lastTime=''
    phase=still?9.5:initial?5:0
  }

  function frame(){
    if(!modal.open || note.open || document.hidden || away || closed)return
    try{
      const clock=new Date()
      const now=performance.now()
      const dt=!last || still?0:Math.min(.25,(now-last)/1000)
      last=now
      t+=dt
      phase+=dt
      if(touch>0) {
        touch+=dt/1.65
        if(touch>=1)touch=0
      }
      if(flight>0) {
        flight+=dt
        if(flight>=18)flight=0
      }
      if(phase>=60 && !flight && !still)select(pos+1)
      const time=watchTime(clock)
      caption(time)
      if(fit())room.paint(ctx,time,t,phase,flight,touch,still)
      // Sleeping pictures only check the time when the minute changes.
      const delay=still?60025-time.s*1000:Math.max(16,80-(performance.now()-now))
      timer=window.setTimeout(frame,delay)
    }catch{leave(true)}
  }
  function sync(){
    window.clearTimeout(timer)
    last=0
    frame()
  }
  function motion(){
    const b=control('still-watch')
    b.title=still?'Play animation':'Pause animation'
    b.setAttribute('aria-label',b.title)
    b.replaceChildren(symbol(still?'play':'pause'))
    sync()
  }
  function leave(failed=false){
    if(closed)return
    closed=true
    life.abort()
    observer.disconnect()
    window.clearTimeout(timer)
    message('')
    tray.hidden=false
    wake.hidden=true
    if(note.open)note.close()
    if(modal.open)modal.close()
    document.title=title
    canvas.width=canvas.height=1
    say('log-title','')
    say('log-source','')
    room=current=null
    change(failed)
    if(origin instanceof HTMLElement && origin.isConnected)origin.focus({preventScroll:true})
  }

  function openNote(){
    const kind=current.record.kind
    const multiple=source.length>1
    const guide=play?'In gold and blue, both courses you sailed.':
      cards.length>1 && cards.some(r=>r.site!==cards[0].site)?'Your stops are joined by starlight, just as they appear on your map.':
      'The stars shine in the shape of the five lights you can sail in Two Knocks.'
    const label=route?'Your crossing':cards.length>1?'Travel book':cards.length?'Postcard':'Sample post'
    say('log-source',label+
      (multiple?' · '+(pos+1)+' of '+source.length:''))
    say('log-title',current.route)
    say('log-words',log[kind]+'  — Nell')
    say('log-guide',guide+(multiple?' When the picture is moving, another card comes by every minute.':''))
    note.showModal()
    sync()
  }
  function shutNote(){
    note.close()
    say('log-title','')
    sync()
  }
  function frameOnly(on) {
    first=false
    message('')
    tray.hidden=on
    wake.hidden=!on
    const focus=on?wake:control('watch-time')
    focus.focus({preventScroll:true})
  }
  function step(n){
    first=false
    flight=touch=0
    message('')
    select(pos+n)
    sync()
  }

  try {
    select(pos,true)
    for(const name of ['before-watch','after-watch'])control(name).hidden=source.length<2
    press('leave-watch',()=>leave())
    press('still-watch',()=>{still=!still;motion()})
    press('before-watch',()=>step(-1))
    press('after-watch',()=>step(1))
    press('wax',openNote)
    press('watch-time',openNote)
    press('shut-log',shutNote)
    press('clear-watch',()=>{shutNote();frameOnly(true)})
    press('wake-watch',()=>frameOnly(false))
    press('repeat-watch',()=>{shutNote();step(0)})
    press('pet-fig',()=>{
      touch=still?(touch?0:.45):.001
      message(touch?'Fig leans into your hand.':'Fig opens one eye.',1900)
      sync()
    })
    press('chime',()=>{
      if(flight){
        flight=0
        message('Away with the tide.',1700)
      }else if(!first){
        first=true
        message('Once more, Captain.',0)
      }else{
        first=false
        flight=still?9:.001
        message('The night post!',still?2100:2700)
      }
      sync()
    })
    listen(note,'cancel',e=>{e.preventDefault();e.stopPropagation();shutNote()})
    listen(modal,'cancel',e=>{
      e.preventDefault()
      if(tray.hidden)frameOnly(false)
      else leave()
    })
    listen(modal,'close',()=>{if(!modal.open)leave()})
    listen(document,'visibilitychange',sync)
    listen(media,'change',()=>{still=media.matches;motion()})
    listen(window,'pagehide',()=>{away=true;sync()})
    listen(window,'pageshow',()=>{away=false;sync()})
    document.title='Night Watch · Night Mail'
    modal.showModal()
    change(false)
    observer.observe(canvas)
    message('Knock twice on the clock.',3600)
    motion()
  }catch{leave(true)}
}
