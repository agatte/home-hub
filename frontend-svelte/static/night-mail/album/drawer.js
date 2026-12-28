import { button, control, el, node, save, say } from '../post/controls.js'
import { plate, sheet } from './press.js'
import { checkPass, counter } from './counter.js'

// Rendering the small sheets and thumbnails in slices leaves time to cancel
// and keeps the expensive high-resolution print exclusive to the open stamp.
/** @param {((blob: Blob) => Promise<void>) | null} [verify] */
export function download(canvas, file, current, done, verify=null) {
  canvas.toBlob(async blob=>{
    if(!current())return
    if(blob) {
      try {
        if(verify)await verify(blob)
        if(!current())return
        save(blob,'Night Mail - '+file+'.png')
        done('PNG ready. Check your downloads.')
        return
      } catch { /* A blocked download must not be reported as a saved copy. */ }
    }
    if(current())done('Couldn’t save that image. Try a different browser.')
  },'image/png')
}

function preview(p, signed, action, label=false) {
  const b=button('',action,'miniature')
  b.setAttribute('aria-label',p.title+(signed?', found':'')+(p.kept?', in your book':''))
  b.title=p.title
  const holder=node('span','','sample-print')
  b.append(holder)
  if(signed)b.classList.add('pawed')
  if(label)b.append(node('span',p.title))
  return { b, paint() { holder.append(plate(p,.27)) } }
}

export function fan(root, list, finds, choose) {
  const buttons=list.map(p=>preview(p,finds.has(p.ab),()=>choose(p)))
  for(const {paint} of buttons)paint()
  root.replaceChildren(...buttons.map(v=>v.b))
}

const notes = {
  all:'All 50 states and Washington, D.C. Keep a postcard in your travel book to add its stamp to your own sheet.',
  book:'One per state or district in your travel book. This sheet shows those states, with no towns, dates or trip codes.',
  found:'Your finds last until you reload or close the page. Save your progress in My pass.'
}

export function drawer({ signal, groups, finds, select, rest, unmarked, changed }) {
  const dialog=el('print-drawer',HTMLDialogElement)
  const saveSheet=control('album-poster')
  const rack=el('print-rack')
  const passTab=control('see-pass'), slip=el('pass-slip')
  let filter='all', request=0, task=0, generation=0
  const passbook=counter({signal,finds,changed(ready){
    generation++
    saveSheet.disabled=!ready
    counts()
    changed()
  },more(){
    if(finds.size===groups.all.length){tab('found');control('see-found').focus();return}
    close()
    unmarked()
  }})
  function cancel() {
    generation++
    passbook.dismiss()
    cancelAnimationFrame(request)
    cancelAnimationFrame(task)
    say('drawer-outcome','')
  }
  function close(){
    cancel()
    rack.replaceChildren()
    dialog.close()
    rest(false)
  }
  function choose(p) {
    close()
    select(p,filter)
  }
  function counts(){
    for(const key in notes){
      const b=control('see-'+key)
      const count=groups[key].length
      b.disabled=count===0
      b.setAttribute('aria-pressed',String(key===filter))
      b.textContent=({ all:'All',book:'From my book',found:'Found' })[key]+' '+count
    }
  }
  function tab(name) {
    cancel()
    filter=name
    const card=name==='pass'
    counts()
    passTab.setAttribute('aria-pressed',String(card))
    slip.hidden=!card
    rack.hidden=card
    rack.replaceChildren()
    dialog.scrollTop=0
    const label=saveSheet.querySelector('span')
    if(label)label.textContent=card?'Save pass':'Save sheet'
    if(card){
      saveSheet.setAttribute('aria-label','Save pass as PNG')
      say('drawer-explain','Save this PNG to keep your finds. Open pass adds its gold stars to this tab. Your travel book stays separate.')
      saveSheet.disabled=!passbook.show()
      return
    }
    saveSheet.disabled=false
    const size=groups[name].length
    saveSheet.setAttribute('aria-label','Save sheet of '+size+(size===1?' stamp':' stamps')+' as PNG')
    say('drawer-explain',notes[name])
    const buttons=groups[name].map(p=>preview(p,finds.has(p.ab),()=>choose(p),true))
    rack.replaceChildren(...buttons.map(v=>v.b))
    let i=0
    function populate(){
      const start=performance.now()
      do {
        try{buttons[i++].paint()} catch { /* Keep the text navigation. */ }
      }while(i<buttons.length && performance.now()-start<10)
      if(i<buttons.length)request=requestAnimationFrame(populate)
    }
    request=requestAnimationFrame(populate)
  }
  function print(){
    const id=++generation
    const current=()=>!signal.aborted && dialog.open && generation===id
    saveSheet.disabled=true
    function complete(message) {
      if(!current())return
      saveSheet.disabled=false
      say('drawer-outcome',message)
    }
    if(filter==='pass'){
      say('drawer-outcome','Checking your pass…')
      try{ download(passbook.canvas(),'Collector pass',current,complete,blob=>checkPass(blob,finds)) }
      catch{complete('This pass couldn’t be saved. Try a different browser.')}
      return
    }
    const list=groups[filter]
    const failed=()=>complete('The sheet couldn’t be made. Try saving an individual stamp.')
    say('drawer-outcome','Printing '+list.length+(list.length===1?' stamp…':' stamps…'))
    try{
      const run=sheet(list)
      function next(){
        if(!current())return
        try {
          if(run.next())download(run.canvas,'Stamp sheet',current,complete)
          else task=requestAnimationFrame(next)
        }catch{failed()}
      }
      task=requestAnimationFrame(next)
    }catch{failed()}
  }
  signal.addEventListener('abort',()=>{
    cancel()
    if(dialog.open)dialog.close()
    rack.replaceChildren()
  },{once:true})
  dialog.addEventListener('cancel',e=>{e.preventDefault();close()},{signal})
  control('drawer-back').addEventListener('click',close,{signal})
  for(const key in notes)control('see-'+key).addEventListener('click',()=>tab(key),{signal})
  passTab.addEventListener('click',()=>tab('pass'),{signal})
  saveSheet.addEventListener('click',print,{signal})
  return name=>{
    rest(true)
    dialog.showModal()
    tab(name)
  }
}
