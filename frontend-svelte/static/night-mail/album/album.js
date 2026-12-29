import { control, drawing, el, say, symbol } from '../post/controls.js'
import { advance } from './lens.js'
import { courier, paw } from './press.js'
import { easel } from './easel.js'
import { download, drawer, fan } from './drawer.js'

function icon(name, scale, paint) {
  const c=drawing(name)
  c.clearRect(0,0,c.canvas.width,c.canvas.height)
  c.save()
  c.scale(scale,scale)
  paint(c)
  c.restore()
}

function bind(options, session, catalog, close) {
  const {index,cards,finds,preferred,fromBook,last,remember}=options
  const {all,book,latest}=catalog.editions(index,cards)
  const groups={all,book,get found(){return all.filter(p=>finds.has(p.ab))}}
  const {signal}=session
  const dialog=el('album',HTMLDialogElement)
  const motion=control('album-motion'), snapshot=control('stamp-save')
  const examples=el('album-samples'), back=control('prior-stamp'), forward=control('later-stamp')
  const hint=control('album-hint'), point=control('album-direct'), next=control('album-next')
  const face=control('stamp-face')
  const label=el('album-message')
  const gallery=control('browse-stamps')
  let group=fromBook && book.length?'book':'all'
  let paused=!!options.paused, chosen, clue=false, hidden=false, ticket=0
  const desk=easel({ signal, update, fail:()=>close(true) })
  let updated=false
  function rest(inDrawer) {
    hidden=inDrawer
    if(!hidden && updated){
      updated=false
      select(chosen,group,false)
    }
    desk.resume(!hidden,!paused)
  }
  const browse=drawer({ signal, groups, finds, select, rest, unmarked, changed:()=>{updated=true;options.checkpoint?.()} })

  function update({detail=false,message='',found=false}={}) {
    if(found && !finds.has(chosen.ab)){
      finds.add(chosen.ab)
      options.checkpoint?.()
      tally()
    }
    const signed=finds.has(chosen.ab)
    const note=signed && !detail
    if(message)clue=false
    const moveFocus=note && (document.activeElement===hint || document.activeElement===point)
    const completed=finds.size===all.length
    const head=note?(completed?'All 51 found!':'A note from Fig'):clue?'A clue from Fig':detail?'A closer look':'Where’s Fig?'
    const search=detail?'Drag to explore. Tap Fig when you spot him.':'Tap the stamp to look closer. Then tap the little gray tabby.'
    say('album-question',head)
    label.textContent=note?'“'+chosen.note+'”':message || (clue?chosen.hint:search)
    el('stationery').classList.toggle('found-fig',note)
    hint.hidden=point.hidden=note
    hint.setAttribute('aria-pressed',String(clue))
    say('hint-name',clue?'How to play':'Clue')
    next.hidden=!note
    if(note){
      const remains=groups[group].some(p=>!finds.has(p.ab))
      next.textContent=remains?'Next hiding place':!completed?'Explore the rest':'Read Fig’s letter'
      if(moveFocus)next.focus({preventScroll:true})
    }
  }

  function tally(){
    const list=groups[group], count=list.filter(p=>finds.has(p.ab)).length
    const progress=count+' of '+list.length+' found'
    say('album-found',progress)
    control('collector-pass').setAttribute('aria-label',progress+'. Open collector’s pass to keep your finds.')
    const where=list.indexOf(chosen)
    const nearby=[1,3,2,7].map(j=>list[(where+j)%list.length])
    const sampleSet=[...new Set(nearby)].filter(p=>p!==chosen)
    for(const p of all){
      if(sampleSet.length>=Math.min(3,list.length-1))break
      if(list.includes(p) && p!==chosen && !sampleSet.includes(p))sampleSet.push(p)
    }
    examples.hidden=sampleSet.length===0
    fan(examples,sampleSet.slice(0,3),finds,p=>select(p,group))
  }

  function select(p, which='all', focus=true) {
    if(!p || signal.aborted)return
    ticket++
    clue=false
    chosen=p
    group=which
    const list=groups[group]
    try {
      desk.open(p,finds.has(p.ab))
      back.disabled=forward.disabled=list.length<2
      const number='No. '+String(p.number).padStart(2,'0')
      say('stamp-no',number+'   /   '+p.title+(p.kept?'  ·  In your book':''))
      say('stamp-name',p.name)
      say('album-outcome','')
      snapshot.disabled=false
      update()
      tally()
      remember(p.ab)
      if(focus){
        face.focus({preventScroll:true})
        dialog.scrollTop=0
      }
    }catch{close(true)}
  }

  function shift(delta){
    select(advance(groups[group],chosen.ab,delta),group,false)
  }
  function unmarked() {
    if(finds.size===all.length){browse('pass');return}
    const same=advance(groups[group],chosen.ab,1,finds)
    if(same)select(same,group)
    else select(advance(all,chosen.ab,1,finds))
  }

  function style(){
    motion.replaceChildren(symbol(paused?'play':'pause'))
    const help=paused?'Play stamp animations':'Pause stamp animations'
    motion.title=help
    motion.setAttribute('aria-label',help)
    desk.resume(!hidden,!paused)
  }
  function print(){
    const current=++ticket
    const okay=()=>!signal.aborted && ticket===current
    const done=message=>{
      if(okay()){
        say('album-outcome',message)
        snapshot.disabled=false
      }
    }
    snapshot.disabled=true
    say('album-outcome','Making a PNG…')
    try {download(desk.canvas(),'Stamp '+chosen.ab,okay,done)}
    catch {done('Couldn’t save this stamp. Try another browser.')}
  }

  icon('album-seal',1.9,courier)
  icon('paw-symbol',1,c=>{c.translate(83,83);c.rotate(.34);paw(c,0,0,2.52,'#9b382a')})
  dialog.addEventListener('cancel',e=>{
    e.preventDefault()
    if(!desk.whole())close()
  },{signal})
  hint.addEventListener('click',()=>{
    clue=!clue
    update({ detail:desk.isClose() })
  },{signal})
  point.addEventListener('click',desk.show,{signal})
  next.addEventListener('click',unmarked,{signal})
  gallery.addEventListener('click',()=>browse(group),{signal})
  control('collector-pass').addEventListener('click',()=>browse('pass'),{signal})
  back.addEventListener('click',()=>shift(-1),{signal})
  forward.addEventListener('click',()=>shift(1),{signal})
  const reduce=window.matchMedia?.('(prefers-reduced-motion: reduce)')
  // Artwork can finish loading after the player has requested less motion.
  if(reduce?.matches)paused=true
  reduce?.addEventListener('change',()=>{
    if(!signal.aborted && reduce.matches){ paused=true; style() }
  },{signal})
  motion.addEventListener('click',()=>{paused=!paused; style()},{signal})
  snapshot.addEventListener('click',print,{signal})
  signal.addEventListener('abort',()=>examples.replaceChildren(),{once:true})
  el('binder-body').hidden=false
  el('album-load').hidden=true
  motion.disabled=false
  style()
  const first=preferred || (fromBook?latest:null) || last || latest || 'IN'
  const list=groups[group]
  select(list.find(p=>p.ab===first) ?? list[0],group,false)
}

export function openAlbum(options) {
  const dialog=el('album',HTMLDialogElement)
  if(dialog.open)return
  const session=new AbortController()
  const {signal}=session
  function close(failed=false){
    if(signal.aborted)return
    session.abort()
    if(dialog.open)dialog.close()
    options.covered(failed)
  }
  try{
    el('album-load').hidden=false
    el('binder-body').hidden=true
    control('album-motion').disabled=control('stamp-save').disabled=true
    say('album-outcome','')
    control('album-back').addEventListener('click',()=>close(),{signal})
    dialog.addEventListener('close',()=>{if(!dialog.open)close()},{signal})
    dialog.showModal()
    dialog.scrollTop=0
    options.covered(false)
    // On HomeHub the artwork is fetched only on request. The travel build
    // inlines these same modules, so no lazy load needs the network there.
    import('./registers.js').then(catalog=>{
      if(!signal.aborted && dialog.open)bind(options,session,catalog,close)
    }).catch(()=>close(true))
  }catch{close(true)}
}
