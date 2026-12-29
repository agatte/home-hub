import { clamp, paper } from '../ink.js'
import { button, control, drawing, el, say } from '../post/controls.js'
import { world } from './country.js'
import { instruments, signal } from './deck.js'
import { jib } from './dispatch.js'
import { flightPlan, lessons, logBook, reply, returnTicket } from './letters.js'
import { advance, aligned, depart, flight, guide, lit, options, rig, send, sky, step, steer, stopAt, wind } from './mail.js'
import { aspect, panorama, scenery } from './panorama.js'
import { handleAt } from './wind.js'

export function flightSize(width,height,dpr=1) {
  const w=aspect(width*900/height)
  const h=Math.min(height,900*width/w)
  const scale=Math.min(1.45,h*Math.max(1,dpr)/900,Math.sqrt(1920000/(900*w)))
  return {w,scale,x:Math.max(1,Math.round(w*scale)),y:Math.max(1,Math.round(900*scale)),
    width:h*w/900,height:h}
}

function turn(r,still) {
  if(still&&aligned(r))advance(r)
}
const choosing=(r,still)=>r.stage==='approach'&&!r.auto&&(still||r.elapsed<=stopAt)

// A Letter Home carries a single original signal between two addressed
// towns. Standalone flights still deliver to each card's own location.
export function board(index,chart,samples,cards,paused,change,pair=null){
  const modal=el('starling',HTMLDialogElement)
  if(modal.open)return
  const media=matchMedia('(prefers-reduced-motion: reduce)')
  const sheet=el('st-log',HTMLDialogElement)
  const page=el('st-page'),frame=el('st-frame'),theatre=el('st-theatre')
  const insert=el('st-insert')
  const ctx=drawing('st-air',{alpha:false})
  const air=ctx.canvas
  const life=new AbortController()
  const listen=(item,type,fn)=>item.addEventListener(type,event=>{
    if(closed)return
    try{fn(event)}catch{leave(true)}
  },{signal:life.signal})
  const press=(id,fn)=>listen(control('st-'+id),'click',fn)
  const title=document.title, origin=document.activeElement
  const list=cards.length?cards:samples
  const places=pair?[pair[1]]:list.map(card=>index.get(card.site))
  const book={index,from:pair?.[0],cards:list,places,sample:!cards.length,i:0,delivered:new Map()}
  const from=()=>book.from??places[Math.max(0,book.i-1)]
  const view=world(index,chart.stateAt)
  const props=scenery(1.18)
  let r,cells,panel='',scene,drag=null
  let w=0,ratio=0,t=0,previous=0,request=0
  let still=paused||media.matches,solo=false,away=false,closed=false
  const observer=new ResizeObserver(()=>{if(modal.open)sync()})

  function leave(failed=false,stamped=false) {
    if(closed)return
    closed=true
    life.abort()
    observer.disconnect()
    cancelAnimationFrame(request)
    if(sheet.open)sheet.close()
    if(modal.open)modal.close()
    insert.replaceChildren()
    say('st-headline','')
    say('st-message','')
    say('st-station','')
    say('st-note','')
    say('st-channel','')
    say('st-reading','')
    for(const item of el('st-bag').children)item.removeAttribute('class')
    scene=null
    ctx.clearRect(0,0,w,900)
    air.width=air.height=2
    air.setAttribute('aria-label','The Starling')
    page.classList.remove('st-solo')
    el('st-wake').hidden=true
    document.title=title
    if(origin instanceof HTMLElement&&origin.isConnected)origin.focus({preventScroll:true})
    if(pair)change(failed,stamped)
    else change(failed)
  }

  function update(){
    if(r.stage==='arrival')book.delivered.set(book.i,r)
    panel=instruments(r,book,still,panel)
  }

  function choose(i,auto=false,start=false) {
    drag=null
    const card=list[i]
    book.i=i
    signal(index,card,!!pair)
    r=flight(card,book.sample&&i===0)
    if(start)depart(r,auto&&!still)
    cells=view.leg(from(),places[i])
    scene=null
    previous=0
    t=0
    update()
  }

  function paint(dt=0){
    if(scene)scene(ctx,t,r,still,dt)
  }

  function tick(ms){
    request=0
    if(closed||away||still||sheet.open||document.hidden||!modal.open)return
    if(!previous||ms-previous>=1000/32){
      const dt=previous?clamp((ms-previous)/1000,0,.1):0
      previous=ms
      t+=dt
      const stage=r.stage,selected=r.selected,passing=r.elapsed>stopAt
      const waiting=r.waiting
      const before=r.auto&&stage==='wind'?lit(r).join():''
      step(r,dt)
      if(r.auto&&r.stage==='arrival'&&r.elapsed>=10){
        if(book.i+1<list.length){
          choose(book.i+1,true,true)
          sync()
          return
        }
        r.auto=false
        update()
      }else if(stage!==r.stage||selected!==r.selected||waiting!==r.waiting||
        (stage==='approach'&&passing!==(r.elapsed>stopAt))||
        (before&&before!==lit(r).join()))update()
      paint(dt)
    }
    request=requestAnimationFrame(safeTick)
  }
  function safeTick(ms){
    try{tick(ms)}catch{leave(true)}
  }
  function sync(){
    cancelAnimationFrame(request)
    previous=0
    drag=null
    if(!modal.open||closed||away||sheet.open||document.hidden||!theatre.clientWidth||!theatre.clientHeight)return
    try{
      const s=flightSize(theatre.clientWidth,theatre.clientHeight,window.devicePixelRatio)
      const gap=theatre.clientHeight-s.height
      theatre.classList.toggle('st-tall',gap>=126)
      theatre.style.setProperty('--space',(gap*.5)+'px')
      frame.style.width=s.width+'px'
      frame.style.height=s.height+'px'
      if(!scene||w!==s.w||s.scale!==ratio) {
        w=s.w
        ratio=s.scale
        air.width=s.x
        air.height=s.y
        ctx.setTransform(s.x/w,0,0,s.y/900,0,0)
        scene=panorama(w,clamp(ratio,.78,1.22),from(),places[book.i],
          cells,list[book.i],r.letter.seed,props)
      }
      paint()
      if(!still)request=requestAnimationFrame(safeTick)
    }catch{leave(true)}
  }

  // The PNG has no hidden postmark. Use a constant pose so even a save
  // during the hatch animation shows the visitor and the open window.
  function print() {
    const art=paper(1680,900,1.35)
    const draw=panorama(1680,1.28,from(),places[book.i],cells,
      list[book.i],r.letter.seed,props)
    draw(art,t,r,true)
    return art.canvas
  }

  function openLog(kind) {
    if(sheet.open||closed||solo)return
    cancelAnimationFrame(request)
    drag=null
    sheet.showModal()
    openLogPage(kind)
  }
  function openLogPage(kind) {
    say('st-message','')
    insert.replaceChildren()
    const full=book.delivered.size===list.length
    const heading=kind==='help'?'Flying lessons':kind==='reply'?'By return post':
      kind==='ticket'?'A seat for two':full?'Flight log':'Flight plan'
    say('st-headline',heading)
    control('st-close').focus({preventScroll:true})
    if(kind==='help'){
      if(!still&&!r.auto&&r.stage!=='arrival'){
        insert.append(button('Let Fig fly',()=>{
          if(r.stage==='cover')depart(r,true)
          else {r.auto=true;rig(r,false)}
          update()
          shutLog()
        },'st-brass'))
      }
      lessons(insert)
    }else if(kind==='reply')reply(insert,book,r,print,()=>go(book.i))
    else if(kind==='ticket'&&full)returnTicket(insert,book,()=>openLogPage('plan'))
    else {
      if(full)insert.append(button('Your ticket',()=>openLogPage('ticket'),'st-brass'))
      if(book.i===list.length-1&&book.delivered.size<list.length&&r.stage==='arrival'){
        const next=list.findIndex((_,i)=>!book.delivered.has(i))
        insert.append(button('Fly the next missing stop',()=>go(next),'st-brass'))
      }
      flightPlan(insert,chart,book,go)
      if(book.delivered.size)logBook(insert,book)
    }
    sheet.scrollTop=0
  }
  function shutLog(){
    sheet.close()
    insert.replaceChildren()
    say('st-headline','')
    say('st-message','')
    sync()
  }
  function go(i) {
    choose(i,r.auto,true)
    if(sheet.open)shutLog()
    else sync()
  }

  function clearSky(on) {
    solo=on
    page.classList.toggle('st-solo',on)
    el('st-wake').hidden=!on
    const target=on?'wake':r.auto?'alone':'view'
    control('st-'+target).focus({preventScroll:true})
    sync()
  }
  function turns(on){
    still=on
    if(still){
      r.auto=false
      if(r.stage==='exchange'||r.stage==='send')advance(r)
    }
    update()
    sync()
  }
  function begin(auto){
    if(r.stage!=='cover')return
    depart(r,auto&&!still)
    update()
    sync()
  }
  function changed(){
    update()
    if(still)sync()
  }

  function select(h) {
    if(!choosing(r,still))return
    steer(r,h)
    turn(r,still)
    changed()
  }
  function changeLine() {
    if(!choosing(r,still))return
    if(!r.manual){
      rig(r,true)
      r.winch=0
    }else if(!r.winch)r.winch=1
    else rig(r,false)
    turn(r,still)
    changed()
  }
  function move(i,n) {
    if(r.stage!=='wind'||r.auto)return
    wind(r,i,n)
    update()
    if(still)paint()
  }

  function point(e) {
    const b=air.getBoundingClientRect()
    return {x:(e.clientX-b.left)*w/b.width,y:(e.clientY-b.top)*900/b.height}
  }
  function down(e) {
    if(!e.isPrimary||e.button!==0||r.auto||solo||sheet.open||!scene)return
    const {x,y}=point(e)
    if(r.stage==='approach'){
      const best=options(r).find(o=>o&&Math.abs(x-jib(w,r,still))<105&&Math.abs(sky(o.h)-y)<=63)
      if(best)select(best.h)
    }else if(r.stage==='wind'){
      const i=handleAt(r,w,x,y)
      if(i<0)return
      air.setPointerCapture(e.pointerId)
      drag={id:e.pointerId,i,offset:r.gust[i]-y}
      move(i,r.gust[i])
    }
  }
  function pull(e) {
    if(e.pointerId===drag?.id)move(drag.i,point(e).y+drag.offset)
  }
  function release(e) {
    if(e.pointerId===drag?.id)drag=null
  }
  function keys(e) {
    if(e.altKey||e.ctrlKey||e.metaKey||solo||sheet.open||r.auto)return
    if(choosing(r,still)){
      if(e.key==='l'||e.key==='L'){
        e.preventDefault()
        if(!e.repeat)changeLine()
      }else if(['1','2','3'].includes(e.key)){
        e.preventDefault()
        if(!e.repeat)select(Number(e.key)-1)
      }
    }else if(r.stage==='wind'&&e.key.startsWith('Arrow')){
      e.preventDefault()
      if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
        r.handle=Number(e.key==='ArrowRight')
        changed()
      }else move(r.handle,r.gust[r.handle]+(e.shiftKey?5:32)*(e.key==='ArrowUp'?-1:1))
    }
  }

  try {
    choose(0)
    press('exit',()=>leave())
    press('plan',()=>openLog('plan'))
    press('help',()=>openLog('help'))
    press('motion',()=>turns(!still))
    press('close',shutLog)
    press('begin',()=>begin(false))
    press('ride',()=>begin(true))
    press('helm',()=>{r.auto=false;changed()})
    press('alone',()=>clearSky(true))
    press('wake',()=>clearSky(false))
    for(let i=0;i<3;i++)press('h'+i,()=>select(i))
    press('line',changeLine)
    for(const [i,id] of ['left','right'].entries()){
      press(id+'-up',()=>move(i,r.gust[i]-36))
      press(id+'-down',()=>move(i,r.gust[i]+36))
    }
    press('guide',()=>{guide(r);changed();control('st-send').focus({preventScroll:true})})
    press('send',()=>{drag=null;send(r,still);changed()})
    press('reply',()=>openLog('reply'))
    press('view',()=>clearSky(true))
    press('next',()=>{
      if(pair&&r.stage==='arrival')leave(false,true)
      else if(book.delivered.size===list.length)openLog('ticket')
      else if(book.i+1<list.length)go(book.i+1)
      else openLog('plan')
    })
    listen(air,'contextlost',()=>leave(true))
    listen(air,'pointerdown',down)
    listen(air,'pointermove',pull)
    listen(air,'pointerup',e=>{pull(e);release(e)})
    listen(air,'pointercancel',release)
    listen(air,'lostpointercapture',release)
    listen(modal,'keydown',keys)
    listen(sheet,'cancel',e=>{e.preventDefault();e.stopPropagation();shutLog()})
    listen(modal,'cancel',e=>{e.preventDefault();if(solo)clearSky(false);else leave()})
    listen(modal,'close',()=>{if(!modal.open)leave()})
    listen(document,'visibilitychange',sync)
    listen(media,'change',()=>turns(media.matches))
    listen(window,'pagehide',()=>{away=true;sync()})
    listen(window,'pageshow',()=>{away=false;sync()})
    document.title='The Starling · Night Mail'
    modal.showModal()
    change(false)
    control('st-begin').focus({preventScroll:true})
    observer.observe(theatre)
    sync()
  }catch{leave(true)}
}
