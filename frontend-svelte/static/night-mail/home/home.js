import { control, el, node, say } from '../post/controls.js'
import { band, openLetter, practice, story, ticket, tune } from './postbag.js'
import { illustration, marks } from './stage.js'
import { chooseAddress, proof, timetable } from './desk.js'
import { journey } from './journey.js'

const write=(k,s)=>say('lh-'+k,s)
const part=k=>el('lh-'+k)
const key=k=>control('lh-'+k)
const sayNote=s=>write('note',s)
const brass=['Take the midnight train','Board the Starling','Stitch the sky','Open my letter']

export function homebound(options) {
  const {bag,index,chart,panel,samples,cards,paused,visit,exit}=options
  const modal=el('homebound',HTMLDialogElement), slip=el('lh-slip',HTMLDialogElement)
  if(modal.open)return
  const received=bag.letter?.source==='received'
  function reading(value) {
    const caption=value?'Back to '+(options.back||'receiver'):'Back to Listening Post'
    key('exit').setAttribute('aria-label',caption)
    key('exit').title=caption
    write('back',value?(options.back||'Receiver'):'Map')
    for(const id of ['trips','towns','card','seal'])key(id).hidden=value
  }
  const saved=document.activeElement, title=document.title
  const life=new AbortController(),{signal}=life
  const slider=el('lh-slider',HTMLInputElement)
  let sailing=false, away=false, stage, focus
  let insert=new AbortController()
  const active=()=>modal.open&&!signal.aborted&&!slip.open&&!document.hidden&&!away&&!sailing
  const message=s=>write('message',s)
  const fail=()=>leave(true)
  function listen(what,type,fn) {
    what.addEventListener(type,e=>{
      if(signal.aborted)return
      try{fn(e)}catch{fail()}
    },{signal})
  }
  const press=(name,fn)=>listen(key(name),'click',fn)
  function leave(failed=false) {
    if(signal.aborted)return
    life.abort()
    insert.abort()
    if(slip.open)slip.close()
    if(modal.open)modal.close()
    part('insert').replaceChildren()
    part('copy').replaceChildren()
    part('stamps').replaceChildren()
    for(const id of ['tag','heading','route','note','goal','frequency','direction','message'])write(id,'')
    slider.value='0'
    slider.removeAttribute('aria-valuetext')
    el('lh-picture').setAttribute('aria-label','Fig by the window')
    if(received)reading(false)
    document.title=title
    if(saved instanceof HTMLElement&&saved.isConnected)saved.focus({preventScroll:true})
    exit(failed)
  }
  function show(heading,...items) {
    if(!slip.open)focus=document.activeElement
    insert.abort()
    const page=insert=new AbortController()
    message('')
    part('insert').replaceChildren(...items)
    write('heading',heading)
    slip.classList.toggle('lh-proof',items[0] instanceof HTMLCanvasElement||items[0]?.matches('.lh-pocket,.lh-signal'))
    if(!slip.open)slip.showModal()
    slip.scrollTop=0
    stage.stop()
    key('close').focus({preventScroll:true})
    const current=()=>!page.signal.aborted&&slip.open&&!signal.aborted&&!away&&!document.hidden
    current.signal=page.signal
    return current
  }
  function dismiss() {
    insert.abort()
    if(slip.open)slip.close()
    part('insert').replaceChildren()
    message('')
    if(focus instanceof HTMLElement)focus.focus({preventScroll:true})
    stage.sync()
  }
  function syncPage() {
    if(received&&(away||document.hidden)){leave();return}
    // Discard any visible print or booklet and cancel its pending export.
    // Other slips (especially an unfinished address) may stay in this tab.
    if((away||document.hidden)&&slip.open&&slip.classList.contains('lh-proof'))dismiss()
    else stage.sync()
  }
  function out(id) {
    if(sailing||signal.aborted)return
    const letter=bag.letter
    leave()
    visit(id,letter.record,letter.source==='sample')
  }
  function address() {
    chooseAddress(index,cards(),bag.letter,show,message,next=>{
      if(signal.aborted||!slip.open)return
      dismiss()
      if(next) {
        bag.letter=next
        spread()
      }
    })
  }
  function onTune(n) {
    const letter=bag.letter
    tune(letter,n)
    const {step,station}=letter
    const here=step===station.channel
    slider.value=String(step)
    const readout=band(step)+' MHz'
    slider.setAttribute('aria-valuetext',readout)
    write('frequency',readout)
    write('direction',here?'Signal found':step<station.channel?'Turn higher':'Turn lower')
    key('lower').disabled=step===0
    key('higher').disabled=step===6
    key('next').disabled=!here
    stage.paintOnce()
  }
  function spread() {
    const letter=bag.letter
    const {progress,plan,source,station,opened}=letter
    const tuning=progress===3&&!opened
    stage.unload()
    const from=source==='sample'?'Example':source==='book'?'My book':'My route'
    write('tag','Night Mail · '+(received?'Received':opened?'Delivered':from))
    write('route',plan.pair.map(p=>p.label).join('  →  '))
    const [first,second,third,who]=story(letter)
    const copy=part('copy')
    copy.replaceChildren(node('p',first),node('p',second))
    if(third)copy.append(node('p',third))
    if(who)copy.append(node('p','— '+who,'lh-signed'))
    marks(progress)
    write('next',opened?'Preview my print':brass[progress])
    write('towns',opened?'Another letter':'Change towns')
    write('private',tuning?'Simulated dial · NOAA station directory':
      received?'Reading a copy. Your own letter and book are unchanged.':
      opened?'To keep this letter, choose Preview my print.':'This letter stays in this tab.')
    sayNote('')
    const seal=key('seal')
    seal.title=tuning?'Tune to the frequency on the envelope':'View postcard in the envelope'
    seal.setAttribute('aria-label',seal.title)
    part('tuning').hidden=key('dial').hidden=!tuning
    part('stamps').hidden=tuning
    key('next').disabled=false
    if(tuning){
      write('goal',station.id+'  ·  '+band(station.channel)+' MHz')
      onTune(letter.step)
    }
    modal.scrollTop=0
    stage.mount(letter)
    const next=tuning?slider:key('next')
    next.focus({preventScroll:true})
  }
  function travel() {
    if(!active())return
    const letter=bag.letter
    if(letter.opened){
      try{proof(letter,show,message,index,stage.paused())}catch{sayNote('The print couldn’t be prepared. Your letter is here.')}
      return
    }
    if(letter.progress===3) {
      if(openLetter(letter))spread()
      return
    }
    const stamp=ticket(bag)
    sailing=true
    stage.unload()
    function returned(earned,failed=false) {
      if(!sailing||signal.aborted)return
      sailing=false
      try{
        const marked=stamp(earned,failed)
        spread()
        if(failed)sayNote('That stop couldn’t open. Your letter is still here.')
        else if(marked)sayNote(['','Rail stamp added.','Air stamp added.','Sky stamp added.'][letter.progress])
      }catch{fail()}
    }
    try{journey(index,chart,panel,letter,stage.paused(),returned)}
    catch{returned(false,true)}
  }

  try {
    bag.letter??=practice(index,samples)
    if(received)reading(true)
    modal.showModal()
    document.title='A Letter Home · Night Mail'
    stage=illustration({listen,active,signal,paused,onTune,sayNote})
    press('exit',()=>leave())
    press('close',dismiss)
    if(!received){
      press('towns',address)
      press('trips',()=>timetable(show,out))
      press('card',()=>out('card'))
      press('seal',()=>{
        if(part('tuning').hidden)out('card')
        else onTune(bag.letter.station.channel)
      })
    }
    press('next',travel)
    press('find',()=>onTune(bag.letter.station.channel))
    press('lower',()=>onTune(bag.letter.step-1))
    press('higher',()=>onTune(bag.letter.step+1))
    listen(slider,'input',()=>onTune(slider.valueAsNumber))
    listen(slip,'cancel',e=>{e.preventDefault();dismiss()})
    listen(modal,'cancel',e=>{
      if(e.target!==modal)return
      e.preventDefault()
      if(!slip.open&&!sailing)leave()
    })
    listen(modal,'close',()=>{if(!modal.open)leave()})
    listen(document,'visibilitychange',syncPage)
    listen(window,'pagehide',()=>{away=true;syncPage()})
    listen(window,'pageshow',()=>{away=false;syncPage()})
    spread()
    return ()=>leave()
  }catch{fail()}
}
