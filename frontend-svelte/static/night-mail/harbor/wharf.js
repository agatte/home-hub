import { download } from '../album/drawer.js'
import { el, isOpen, symbol } from '../post/controls.js'
import { soundtrack } from '../sound.js'
import { souvenir } from './broadside.js'
import { buildIndex, fillSlip, key, labelShift, part, write } from './deck.js'
import { phases } from './harbor.js'
import { engravings } from './panorama.js'
import { projection } from './projection.js'
import { hint, phaseAt, stops } from './shipment.js'
import { advance, cargoFrom, choose, moveBag, newShift, send } from './shift.js'

// Only the shift, palette and preferred motion outlive the open window.
// The opted-in audio player is reused and silenced on exit.
export function harborSession() {
  return {shift:newShift(),phase:phaseAt(new Date().getHours()),paused:null,radio:null,error:null}
}

const title='Gannet Harbour · Night Mail'

export function harbor({index,session,samples,cards,paused,depart,exit}) {
  const modal=el('harbor',HTMLDialogElement)
  const table=el('wh-table',HTMLDialogElement)
  const origin=document.activeElement, prior=document.title
  const {shift}=session, charts=engravings(index)
  const cancel=new AbortController()
  const {signal}=cancel
  const reduce=matchMedia('(prefers-reduced-motion: reduce)')
  session.paused=reduce.matches || (session.paused ?? paused)
  let stage, load, away=false, clear=false, printing=0
  let caller=null
  const record=()=>load.record || samples[load.pos]
  const active=()=>!signal.aborted && modal.open && !table.open && !isOpen() && !away && !document.hidden
  const status=text=>write('status',text)
  const focus=b=>b?.focus({preventScroll:true})

  function listen(target,type,fn) {
    target.addEventListener(type,e=>{
      if(signal.aborted)return
      try{fn(e)}catch{leave(true)}
    },{signal})
  }
  const press=(id,fn)=>listen(key(id),'click',fn)
  const announce=(button,tip)=>{
    button.title=tip
    button.setAttribute('aria-label',tip)
  }
  function sound() {
    const on=session.radio?.enabled || false
    key('sound').setAttribute('aria-pressed',String(on))
    key('sound').title=on?'Turn sound off':'Play the Two Knocks score and sounds of the harbour'
  }
  function toggleSound() {
    if(!session.radio) {
      // Separate media element so a trip to Two Knocks has its own player.
      const song=el('knocks-score',HTMLAudioElement).cloneNode(false)
      session.radio=soundtrack(song,()=>session.error?.())
    }
    session.radio.setEnabled(!session.radio.enabled)
    sound()
  }
  const cue=kind=>session.radio?.cue(kind)

  function labels(){
    const pause=session.paused
    key('motion').replaceChildren(symbol(pause?'play':'pause'))
    announce(key('motion'),pause?'Play animation':'Pause animation')
    key('replay').disabled=pause
    key('replay').title=pause?'Turn on animation to replay':'Replay delivery'
    const name=session.phase
    const word=name[0].toUpperCase()+name.slice(1)
    const tag=key('phase').querySelector('span')
    if(tag)tag.textContent=word
    const face=key('phase').querySelector('svg')
    face?.replaceWith(symbol(name==='dawn'?'sun':'wh-'+name))
    announce(key('phase'),word+' · change time of day')
    sound()
  }

  function cancelPrint(){
    printing++
    if(key('print').disabled){
      key('print').disabled=false
      status('Print cancelled.')
    }
  }
  function sync(){
    if(signal.aborted)return
    const awake=active()
    if(!awake)cancelPrint()
    session.radio?.setAwake(awake)
    stage?.sync()
  }
  function update() {
    cancelPrint()
    load=cargoFrom(index,samples,cards(),shift)
    labels()
    labelShift(shift,load)
    stage.show(load)
  }
  function leave(failed=false){
    if(signal.aborted)return
    cancel.abort()
    session.error=null
    session.radio?.setEnabled(false)
    if(table.open)table.close()
    if(modal.open)modal.close()
    modal.classList.remove('wh-full')
    for(const id of ['sites','route','mail','bags','place','reading','detail','five','status'])write(id,'')
    part('five').removeAttribute('aria-label')
    write('about','')
    key('slip').title=''
    const label=key('slip').querySelector('span')
    if(label)label.textContent=''
    if(document.title===title)document.title=prior
    exit(failed)
    if(!isOpen())focus(origin instanceof HTMLElement && origin!==document.body && origin.isConnected ? origin : el('open-harbor'))
  }

  function move(i) {
    if(clear || !active())return
    const before=shift.bags
    if(!moveBag(shift,i))return
    cue('stamp')
    status('')
    labelShift(shift,load)
    stage.slide(i,before)
  }
  function sail(){
    cue('dock')
    stage.reset(true)
    focus(key(shift.seals.length===stops.length?'print':'next'))
  }
  function changeLoad() {
    if(!advance(shift))return
    cancelPrint()
    status('')
    update()
    stage.reset()
    focus(part('bags').firstElementChild)
  }
  function print() {
    if(!active() || key('print').disabled)return
    const job=++printing
    const current=()=>active() && job===printing
    const done=msg=>{key('print').disabled=false;status(msg)}
    status('Printing the Lantern Run…')
    key('print').disabled=true
    try{
      const sheet=souvenir(session.phase,charts,shift)
      download(sheet,'The Lantern Run',current,done)
    }catch{done('Couldn’t make a print. Your run is still here.')}
  }

  function returnFocus(){
    const to=caller
    caller=null
    if(active())focus(to?.isConnected?to:key('index'))
  }
  function dismiss() {
    if(!table.open)return
    table.close()
    sync()
  }
  function visit(k) {
    const from=table.open?key('index'):document.activeElement
    dismiss()
    caller=from
    stage.focus('')
    status('')
    depart(k,load)
  }
  function showPane(id) {
    for(const name of ['rules','destinations','source'])part(name).hidden=name!==id
    write('label',{rules:'One More Passenger',destinations:'Destinations',source:'The letter on board'}[id])
    if(id==='source')fillSlip(index,load,record(),shift.sent,cards().length)
    stage.focus('')
    table.showModal()
    table.scrollTop=0
    focus(key('close'))
    sync()
  }
  function vista(value) {
    dismiss()
    clear=value
    modal.classList.toggle('wh-full',clear)
    key('reveal').hidden=!clear
    focus(key(clear?'reveal':'index'))
    sync()
  }

  function bind() {
    press('exit',()=>leave())
    press('phase',()=>{
      session.phase=phases[(phases.indexOf(session.phase)+1)%phases.length]
      update()
    })
    press('sound',toggleSound)
    press('motion',()=>{session.paused=!session.paused;labels();sync()})
    press('index',()=>showPane('destinations'))
    press('help',()=>showPane('rules'))
    press('slip',()=>showPane('source'))
    press('close',dismiss)
    press('understood',dismiss)
    press('vista',()=>vista(true))
    press('reveal',()=>vista(false))
    press('choose',()=>{
      choose(shift,cards(),!load.own)
      update()
      dismiss()
    })
    press('skip',()=>{
      if(!load.own || shift.sent)return
      shift.offset=(shift.offset+1)%load.count
      update()
      fillSlip(index,load,record(),shift.sent,true)
    })
    press('travel',()=>visit('book'))
    press('crossing',()=>visit('ferry'))
    press('sky',()=>visit('sky'))
    press('to-sky',()=>visit('sky'))
    press('isles',()=>visit('isles'))
    press('hint',()=>{
      const i=hint(shift.bags)
      if(i<0 || shift.sent)return
      labelShift(shift,load,i)
      stage.mark(i)
      focus(part('bags').children[i])
    })
    press('ring',()=>{
      if(!send(shift,load.ab))return
      labelShift(shift,load)
      sail()
    })
    press('replay',sail)
    press('visit',()=>visit(shift.seals.at(-1).key))
    press('next',changeLoad)
    press('print',print)
    listen(part('bags'),'click',event=>{
      const b=event.target.closest('button[data-bag]')
      if(b)move(Number(b.dataset.bag))
    })
    for(const parent of ['sites','route','mail']){
      listen(part(parent),'click',event=>{
        const k=event.target.closest('button[data-port]')?.dataset.port
        if(stops.includes(k))visit(k)
      })
    }
    for(const k of stops){
      const b=key('to-'+k)
      listen(b,'focus',()=>stage.focus(k))
      listen(b,'blur',()=>stage.focus(''))
      listen(b,'pointerenter',e=>{if(e.pointerType==='mouse')stage.focus(k)})
      listen(b,'pointerleave',()=>stage.focus(''))
    }
    listen(reduce,'change',()=>{session.paused=reduce.matches;labels();sync()})
    listen(table,'cancel',event=>{event.preventDefault();dismiss()})
    listen(modal,'cancel',event=>{
      event.preventDefault()
      if(table.open)dismiss()
      else if(clear)vista(false)
      else leave()
    })
    listen(modal,'close',()=>{if(!modal.open)leave()})
    listen(window,'pagehide',()=>{away=true;sync()})
    listen(window,'pageshow',()=>{away=false;sync()})
  }
  function open(){
    try{
      modal.showModal()
      document.title=title
      modal.scrollTop=0
      key('reveal').hidden=true
      key('print').disabled=false
      session.error=()=>{sound();status('Audio unavailable. You can still play.')}
      buildIndex()
      stage=projection({
        session,shift,charts,active,signal,move,cue,fail:()=>leave(true)
      })
      bind()
      update()
      if(!signal.aborted)focus(key('index'))
    }catch{leave(true)}
  }
  return {open,sync,leave,update,returnFocus,fail:status}
}
