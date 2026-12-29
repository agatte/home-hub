import { button, control, el, node, say } from '../post/controls.js'
import { homebound } from '../home/home.js'
import { receiveLetter } from '../home/airmail.js'
import { current, newBag, post, saveForLater, town } from './mail.js'
import { fileCard, manifest, note, rack, receipt, underline } from './cards.js'
import { scenery } from './scenery.js'
import { ticket } from './ticket.js'
import { puzzleBook } from './print.js'

const key=id=>control('sc-'+id)
const write=(id,s)=>say('sc-'+id,s)
const status=s=>write('hint',s)
const message=s=>write('message',s)

export function sortingCar({index,sorting,fromLetter,paused,exit,checkpoint=()=>{}}) {
  const modal=el('sorting-car',HTMLDialogElement), slip=el('sc-slip',HTMLDialogElement)
  if(modal.open)return
  const title=document.title, saved=document.activeElement
  const paper=el('sc-paper'), slots=el('sc-slots'), insert=el('sc-insert')
  const life=new AbortController(), {signal}=life
  const run=()=>sorting.log[sorting.run]
  const finished=()=>sorting.log.every(b=>b.done)
  const active=()=>modal.open&&!signal.aborted&&!slip.open&&!document.hidden&&!away&&!tuning
  let away=false, tuning=false, hints=0, settling=false, timer, focus, view, text, flying
  let page=new AbortController()
  /** @type {undefined | (()=>void)} */
  let child

  function listen(target,type,fn) {
    target.addEventListener(type,e=>{
      if(signal.aborted)return
      try { fn(e) } catch { leave(true) }
    },{signal})
  }

  function leave(failed=false) {
    if(signal.aborted)return
    life.abort()
    page.abort()
    clearTimeout(timer)
    flying?.cancel()
    child?.()
    if(slip.open)slip.close()
    if(modal.open)modal.close()
    paper.replaceChildren()
    slots.replaceChildren()
    insert.replaceChildren()
    document.title=title
    if(saved instanceof HTMLElement&&saved.isConnected)saved.focus({preventScroll:true})
    exit(failed)
  }

  function show(heading,...items) {
    if(!slip.open)focus=document.activeElement
    page.abort()
    const opened=page=new AbortController()
    message('')
    write('heading',heading)
    insert.replaceChildren(...items)
    slip.classList.toggle('lh-proof',items[0]?.matches('.lh-pocket'))
    if(!slip.open)slip.showModal()
    slip.scrollTop=0
    view.cancel()
    key('close').focus({preventScroll:true})
    const live=()=>!opened.signal.aborted&&slip.open&&!signal.aborted&&!away&&!document.hidden
    live.signal=opened.signal
    return live
  }

  function dismiss() {
    page.abort()
    if(slip.open)slip.close()
    insert.replaceChildren()
    message('')
    if(focus instanceof HTMLElement)focus.focus({preventScroll:true})
    view.sync()
  }

  function choose(n,fresh=false) {
    if(fresh){sorting.log[n]=newBag(n);checkpoint()}
    sorting.run=n
    if(slip.open)dismiss()
    spread()
  }

  function bags() {
    const list=manifest(sorting,n=>{if(opened())choose(n)})
    /** @type {HTMLElement[]} */
    const items=[node('p','Take any bag. For a return trip after you reload, keep your ticket.'),
      button('My ticket',()=>{if(opened())pass()}),list]
    const held=run()
    if(held.done)items.push(button('Play “'+held.bundle.title+'” again',()=>{
      if(opened())choose(held.number,true)
    }))
    const opened=show('Mailbags',...items)
  }

  function pass() {
    ticket(sorting.log,show,message,bags,n=>{
      checkpoint()
      const here=run()
      const resume=sorting.log.find(b=>!b.done&&b.filed.length)
      choose(!here.done&&here.filed.length?here.number:resume?.number??here.number)
      status('Added '+n+(n===1?' punch. ':' punches. ')+(run().done?'Choose a town to tune in.':run().pile.length?run().bundle.prompt:'Which town wrote back?'))
    })
  }

  function ledger() {
    const bag=run()
    show(bag.bundle.title,node('p',bag.filed.length+' of 6 delivered · Bag '+(bag.number+1)),fileCard(bag))
  }

  function pocket() {
    try { puzzleBook(index,run().number,show,message,view.stopped()) }
    catch { status('No paper this time. The letters are still here.') }
  }

  function next() {
    if(!run().done)return
    const log=sorting.log
    for(let step=1;step<log.length;step++){
      const n=(sorting.run+step)%log.length
      if(!log[n].done){choose(n);return}
    }
    lastLetter()
  }

  function lastLetter() {
    const word=sorting.log.map(b=>b.bundle.reply.title[0]).join('')
    const sealed=show('One for the sorter',
      node('strong',word.slice(0,4)+' '+word.slice(4),'sc-last'),
      node('p','Dear Captain,'),
      node('p','You set out nine times. I sat on this one so you’d have something in the box when you got back.'),
      node('p','The bean is taller than the house. I’ve moved the front door key up to the fourth leaf.'),
      node('p','— Fig'),button('Keep my ticket',()=>{if(sealed())pass()},'main-btn'))
  }

  // The receiver opens a new copy built from two fictional correspondents.
  // It cannot inherit or replace the letter waiting on the player's desk.
  function broadcast(l) {
    const returned=(failed=false)=>{
      if(signal.aborted||!tuning)return
      tuning=false
      child=undefined
      view.sync()
      if(failed)status('No signal for that pair of towns. Try another slot.')
    }
    tuning=true
    view.cancel()
    try {
      const record=index.example(town(index,l.from).site,l.kind)
      const letter=receiveLetter(index,record,town(index,l.town).site)
      child=homebound({bag:{letter},index,back:'Sorting Car',paused:view.stopped(),exit:returned})
      if(!child)returned(true)
    }catch{returned(true)}
  }

  function clue() {
    const bag=run(), l=current(bag)
    if(!l)return
    const to=bag.pile[0]??bag.bundle.reply.index
    status(hints?'Fig puts a paw on '+bag.bundle.letters[to].town+'.':'Fig · '+l.hint)
    hints++
    view.stroke()
    write('tip','Show town')
  }

  function spread(initial=false) {
    hints=0
    const bag=run(), l=current(bag)
    const count=bag.filed.length
    write('line','0'+(bag.number+1)+'  ·  '+bag.bundle.title)
    write('count',bag.done?'Sorted':count===6?'The reply':(count+1)+' / 6')
    for(const id of ['next','tip','log','print','onward','bags'])key(id).disabled=false
    key('next').hidden=bag.pile.length<2
    key('tip').hidden=bag.done
    write('tip','Ask Fig')
    key('onward').hidden=!bag.done
    write('onward',finished()?'Open Fig’s letter':'Next bag')
    if(l)text=note(index,paper,l)
    else receipt(paper,bag,finished())
    slots.classList.toggle('sc-tuned',bag.done)
    const pick=(id,slot)=>{
      if(!slot.isConnected||!active()||settling||bag!==run())return
      if(bag.done&&!l)broadcast(bag.bundle.letters[id])
      else deliver(bag,l,id,slot)
    }
    slots.replaceChildren(...rack(bag,pick))
    status(bag.done?'Pick any town to tune a letter from Fig.':
      count===6?'Which town got the letter this answers? The ledger has all six.':bag.bundle.prompt)
    view.sync()
    if(!initial&&active())paper.focus({preventScroll:true})
    modal.scrollTop=0
  }

  // Commit once, before the ink lands. A pause, dismissal or hidden
  // page may cut the animation short without replaying a choice.
  function settle() {
    if(!settling||signal.aborted)return
    settling=false
    clearTimeout(timer)
    flying?.cancel()
    flying=undefined
    spread()
  }
  function deliver(bag,l,id,slot) {
    const result=post(bag,l,id)
    if(result==='stale')return
    const name=bag.bundle.letters[id].town
    if(result==='miss'){
      status(name+'? The address doesn’t fit. '+(hints?'Try another town or choose Show town.':'Try another town or ask Fig.'))
      return
    }
    checkpoint()
    settling=true
    status(result==='home'?'Reply traced to '+name+'.':'Delivered to '+name+'.')
    for(const id of ['next','tip','log','print','onward','bags'])key(id).disabled=true
    if(result==='sent')underline(text,bag.number,l)
    if(view.stopped()){settle();return}
    slot.classList.add('sc-catch')
    view.stroke()
    const delay=bag.number===2||bag.number===5?1280:740
    timer=setTimeout(settle,delay)
    if(!paper.animate)return
    const a=paper.getBoundingClientRect(), b=slot.getBoundingClientRect()
    const x=b.left+b.width/2-a.left-a.width/2, y=b.top+16-a.top-a.height/2
    try {
      flying=paper.animate([
        {transform:'rotate(-1deg)',offset:0},
        {transform:'rotate(-1deg)',offset:1-480/delay},
        {transform:'translate('+x+'px,'+y+'px) scale(.14) rotate(2deg)',opacity:.9,offset:.89},
        {transform:'translate('+x+'px,'+(y+8)+'px) scale(.12,.02)',opacity:0}
      ],{duration:delay,fill:'forwards'})
    }catch{/* Keep the printed acknowledgment when motion is unavailable. */}
  }
  function sync() {
    if(away||document.hidden) {
      // A player may switch tabs to copy a number. Keep that form but
      // retire any pending print or ticket download before it can resume.
      const pass=insert.querySelector('.sc-ticket')
      if(slip.open&&(slip.classList.contains('lh-proof')||pass&&(away||pass.getAttribute('aria-busy')==='true')))dismiss()
      settle()
    }
    view.sync()
  }

  try {
    const name=fromLetter?'Letter':'Map'
    key('exit').setAttribute('aria-label','Back to '+(fromLetter?'A Letter Home':'Listening Post'))
    write('back',name)
    modal.showModal()
    document.title='The Sorting Car · Night Mail'
    view=scenery(active,run,paused,signal)
    function press(id,fn) {
      listen(key(id),'click',()=>{if(active()&&!settling)fn()})
    }
    press('bags',bags)
    press('tip',clue)
    press('log',ledger)
    press('print',pocket)
    press('onward',next)
    press('next',()=>{saveForLater(run());spread()})
    listen(key('pause'),'click',()=>{view.toggle();settle()})
    listen(key('exit'),'click',()=>{if(active())leave()})
    listen(key('close'),'click',dismiss)
    listen(slip,'cancel',e=>{e.preventDefault();dismiss()})
    listen(modal,'cancel',e=>{
      if(e.target!==modal)return
      e.preventDefault()
      if(!tuning&&!slip.open)leave()
    })
    listen(modal,'close',()=>{if(!modal.open)leave()})
    listen(window,'pagehide',()=>{away=true;sync()})
    listen(window,'pageshow',()=>{away=false;sync()})
    listen(document,'visibilitychange',sync)
    const reduce=matchMedia('(prefers-reduced-motion: reduce)')
    listen(reduce,'change',()=>{
      if(reduce.matches){view.still();settle()}
    })
    spread(true)
    return ()=>leave()
  }catch{leave(true)}
}
