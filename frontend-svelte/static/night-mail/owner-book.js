// Loaded only by the hosted entry. Static pages are shared, so possession
// of the page, URL, or a travel bag never opens a private session.
import { ownerSlot } from './owner-slot.js'
import { pack, tally } from './post/satchel.js'
import { button, node } from './post/controls.js'

export function homeBook(index,desk,restored) {
  if(window.top!==window||!['https:','http:'].includes(location.protocol))return
  const veil=node('dialog')
  veil.id='owner-veil'
  veil.setAttribute('aria-label','Private travel book')
  veil.oncancel=e=>e.preventDefault()
  document.body.append(veil)
  let opening=false, channel, heartbeat

  function shield(show,message='',retry=false) {
    document.documentElement.toggleAttribute('data-private-cover',show)
    if(!show){
      if(veil.open)veil.close()
      return
    }
    veil.replaceChildren(node('p',message))
    if(retry)veil.append(button('Check again',()=>slot.verify(),'main-btn'))
    if(!veil.open)veil.showModal()
  }
  function lock(){
    clearInterval(heartbeat)
    channel?.close()
    shield(true,'Private book closed.')
    // Discard the page, including any detached print surfaces or pending
    // file selectors. The fresh document never reopens owner data by URL.
    window.location.replace(location.pathname)
  }

  function render({stage,active,dirty,concealed}) {
    const error=stage==='paused'
    const changed=stage==='changed'
    const busy=stage==='opening'
    if(busy)opening=true
    const covered=busy||concealed
    shield(covered,error?'Reconnect to HomeHub to unlock this book.':'Opening your private save…',error)
    if(covered)return
    if(opening){
      opening=false
      if(active&&!error&&!changed){
        // Rebuild the visible book only after the entire save validated.
        try{restored()}catch{slot.retire()}
        return
      }
    }
    const area=document.querySelector('[data-owner-book]')
    const holder=document.getElementById('owner-summary')
    const empty=active&&!Object.values(tally(pack(desk))).some(Boolean)
    if(holder){
      holder.hidden=!active
      holder.textContent=changed?'Newer save · Open travel book':error?'Save paused · Open travel book':
        dirty||stage==='saving'?'Saving…':empty?'Autosave on':'Saved on HomeHub'
    }
    if(!(area instanceof HTMLElement))return
    const pending=stage==='saving'||dirty
    const local=!active&&Object.values(tally(pack(desk))).some(Boolean)
    let message=local?'Add this bag to your private HomeHub save. New cards and progress save automatically.':
      'Save places, dates, cards and progress on HomeHub. Open on any signed-in owner device.'
    if(active)message=pending?'Saving to HomeHub…':empty?'Autosave on. Your book is empty. The sample stays separate.':
      'Saved on HomeHub · Open this save on your other devices.'
    if(error)message=active?'Save unconfirmed. Keep this tab open or choose Save bag.':'Couldn’t open your save. This tab is unchanged.'
    if(stage==='denied')message='Unlock owner controls in HomeHub, then return here.'
    if(changed)message=dirty?'Another device saved first. Choose Travel book → Save bag, reload, then open the newer book and import your backup.':
      'Another device has a newer book.'
    if(changed&&dirty&&empty)message='Another device saved first. Reopen the latest book in a new tab and repeat your removals.'
    const body=node('span',message)
    body.setAttribute('role','status')
    area.hidden=false
    area.replaceChildren(body)
    if(!active||error||changed&&!dirty){
      const title=error?'Retry':changed?'Open latest':local?'Combine & autosave':'Open & autosave'
      area.append(button(title,()=>slot.verify(changed),'main-btn'))
    }else if(!pending){
      area.append(button('Close private book',()=>slot.retire(),'link'))
    }
  }
  const slot=ownerSlot({index,desk,render,lock})
  // Keep these constants in sync with src/lib/quietAtlas/ownerLockEvents.js.
  window.addEventListener('homehub-owner-locked',slot.retire)
  try{
    channel=new BroadcastChannel('homehub-owner-session')
    channel.onmessage=e=>{if(e.data==='locked')slot.retire()}
  }catch{ /* Hidden tabs and periodic reads also recheck the owner. */ }
  document.addEventListener('visibilitychange',()=>slot.visibility(document.hidden))
  window.addEventListener('pagehide',()=>slot.visibility(true))
  window.addEventListener('pageshow',()=>slot.visibility(document.hidden))
  heartbeat=setInterval(()=>{
    if(!document.hidden&&slot.active())slot.verify()
  },60000)
  return slot
}
