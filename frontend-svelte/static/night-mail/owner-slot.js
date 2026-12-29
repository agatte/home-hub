// A single HomeHub save for the signed-in owner. No background request before
// the player opens it, no positional data outside the normal bag format.
import { pack, inspectBag } from './post/satchel.js'
import { shift } from './sort/mail.js'

const wire=bag=>JSON.stringify(bag)
const denied=new Error('Owner locked')
const conflict=new Error('Another save exists')

export async function homeRequest(payload,signal) {
  const response=await fetch('/api/owner/night-mail',{
    method:payload?'PUT':'GET', credentials:'same-origin', mode:'same-origin',
    cache:'no-store', redirect:'error', referrerPolicy:'same-origin', signal,
    headers:payload?{'Content-Type':'application/json'}:{},
    body:payload?wire(payload):undefined, keepalive:!!payload
  })
  if(response.status===403||response.status===401)throw denied
  if(response.status===409)throw conflict
  if(response.status!==200)throw Error()
  const result=await response.json()
  if(!Number.isSafeInteger(result?.revision)||result.revision<0)throw Error()
  return result
}

// Check the remote record in isolation. When starting with unsaved cards,
// file those last so existing letters keep their place in the home book.
function stageBag(index,desk,bag,addCurrent) {
  const draft={
    cards:[], samples:desk.samples,
    progress:{finds:new Set(),sorting:shift(),stars:{visits:new Map(),samples:new Map()}},
    change(next){this.cards=next}
  }
  function apply(input){
    const preview=inspectBag(index,draft,wire(input))
    if(!preview||(preview.fresh&&!preview.accept()))throw Error()
  }
  if(bag!==null)apply(bag)
  const original=pack(draft)
  if(bag!==null&&original.check!==bag.check)throw Error()
  if(addCurrent)apply(pack(desk))
  return {
    original,
    open(){
      const {finds,stars,sorting}=desk.progress
      const next=draft.progress
      finds.clear()
      for(const ab of next.finds)finds.add(ab)
      sorting.log=next.sorting.log
      for(const key of ['visits','samples'])stars[key]=next.stars[key]
      desk.change(draft.cards)
    }
  }
}

// Serialize acknowledgements. A newer checkpoint can queue behind one PUT.
// On an uncertain response we read first. Never retry over a newer book.
export function ownerSlot({index,desk,render,lock,request=homeRequest}) {
  let stage='off', revision=null, saved='', attempted='', takeLatest=false
  let reading=false, busy=false, check=false, concealed=false, away=false
  let generation=0, controller, pending=false
  const active=()=>revision!==null
  const current=()=>wire(pack(desk))
  // Undo can restore the clean snapshot while a different write is still
  // unconfirmed. Keep the unsaved warning until the reply or a fresh read.
  const dirty=()=>active()&&(!!attempted||current()!==saved)
  function display(){
    // A detached panel may still call refresh while the locked page
    // navigates away. Only lock() owns the screen after retirement.
    if(stage!=='closed')render({stage,concealed,active:active(),dirty:dirty()})
  }
  function retire(){
    if(stage==='closed'||(!active()&&stage!=='opening'))return
    const wasOpen=active()
    generation++
    controller?.abort()
    revision=null
    saved=attempted=''
    check=false
    away=false
    stage=wasOpen?'closed':'denied'
    if(wasOpen)lock()
    else display()
  }

  async function run(){
    if(away||busy||stage==='closed'||(!active()&&!check))return
    if(!check&&(stage==='paused'||stage==='changed'||!dirty())){
      display()
      return
    }
    busy=true
    reading=check
    check=false
    const id=generation
    const action=new AbortController()
    controller=action
    const timer=setTimeout(()=>action.abort(),9000)
    try{
      if(reading){
        const reply=await request(null,action.signal)
        if(id!==generation||action.signal.aborted)throw Error()
        if((reply.revision===0)!==(reply.bag===null))throw Error()
        const incoming=stageBag(index,desk,reply.bag,!active())
        const stored=wire(incoming.original)
        if(!active()||takeLatest){
          if(takeLatest&&dirty())throw conflict
          // Everything up to this point is isolated. From here a failed
          // draw can leave private cards in live memory. Keep the cover
          // and retire the page even on the very first load.
          revision=reply.revision
          try{incoming.open()}catch{retire();return}
          if(stage==='closed')return
        }else{
          // A matching old bag at a newer revision can be an intentional
          // undo from another device. Only resume an exact acknowledged
          // attempt, the unchanged original or a book identical to ours.
          const unchanged=reply.revision===revision&&stored===saved
          const landed=reply.revision===revision+1&&stored===attempted
          if(!unchanged&&!landed&&stored!==current()){
            attempted=''
            concealed=false
            throw conflict
          }
        }
        saved=stored
        revision=reply.revision
        attempted=''
        concealed=false
      }else{
        stage='saving'
        const bag=pack(desk)
        attempted=wire(bag)
        display()
        const reply=await request({revision,bag},action.signal)
        if(stage==='closed')return
        if(action.signal.aborted||reply.revision!==revision+1)throw Error()
        revision=reply.revision
        saved=attempted
        attempted=''
      }
      stage='saved'
    }catch(error){
      if(stage==='closed'||(reading&&id!==generation))return
      if(error===denied&&active()){retire();return}
      if(error===conflict&&!reading)attempted=''
      if(!active())concealed=false
      stage=error===conflict?'changed':error===denied?'denied':'paused'
    }finally{
      if(reading&&id===generation)takeLatest=false
      clearTimeout(timer)
      busy=false
      if(stage!=='closed'){
        if(!active()||!dirty()||stage!=='saved')display()
        if(check||(stage==='saved'&&dirty()))void run()
      }
    }
  }
  function verify(latest=false){
    if(away||stage==='closed')return
    takeLatest=latest&&active()&&stage==='changed'&&!dirty()
    check=true
    if(!active()||takeLatest)stage='opening'
    display()
    void run()
  }
  function visibility(hidden){
    if(stage==='closed'||(!active()&&stage!=='opening'))return
    if(hidden){
      away=true
      generation++
      if(reading)controller?.abort()
      concealed=active()
      display()
    }else if(away){
      away=false
      verify()
    }
  }
  return {
    active,dirty,verify,visibility,retire,
    get closed(){return stage==='closed'},
    refresh:display,
    changed(){
      if(!active()||pending)return
      pending=true
      queueMicrotask(()=>{pending=false;void run()})
    }
  }
}
