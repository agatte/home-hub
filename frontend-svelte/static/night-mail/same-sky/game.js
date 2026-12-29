import { download } from '../album/drawer.js'
import { el, symbol } from '../post/controls.js'
import { timestamp } from '../post/directory.js'
import { bearing, hourglass, light, sample, skies } from './clock.js'
import { bobbins, focus, input, key, part, tip, write } from './controls.js'
import { request, sampler } from './loom.js'
import { mount } from './mount.js'
import { tailor } from './picker.js'
import { clothPrint } from './print.js'

export function openSky({index,samples,session,cards,paused,origin,exit}) {
  const modal=el('same-sky',HTMLDialogElement),panel=el('ss-panel',HTMLDialogElement)
  const reduce=matchMedia('(prefers-reduced-motion: reduce)')
  const previous=document.title,caller=document.activeElement
  const cancel=new AbortController(), {signal}=cancel
  const step=input('step')
  const letter=Boolean(session.addressed)
  const restored=session.last
  const plan=restored?.plan||sampler(samples,sample)
  if(!plan)throw new Error('Sky unavailable')
  const s={
    plan,book:false,round:0,picked:-1,star:0,mark:0,clock:false,solved:false,...restored,
    time:plan.time,views:plan.views,drag:null,over:-1,winding:false,paused:paused||reduce.matches
  }
  let stage,options,picker,hours
  let away=false,after=null,job=0,saving=false
  const active=()=>modal.open&&!panel.open&&!signal.aborted&&!away&&!document.hidden
  const round=()=>s.plan.rounds[s.round]
  const settled=()=>s.picked===round().choices.indexOf(round().target)
  const note=text=>write('hint',text)
  const fail=()=>leave(true)

  function listen(target,type,fn) {
    target.addEventListener(type,e=>{
      if(signal.aborted)return
      try{fn(e)}catch{fail()}
    },{signal})
  }
  const press=(id,fn)=>listen(key(id),'click',fn)
  function leave(failed=false) {
    if(signal.aborted)return
    if(!failed)session.last={plan:s.plan,round:s.round,star:s.star,picked:s.picked,
      solved:s.solved,clock:s.clock,mark:s.mark,book:s.book}
    else session.last=null
    cancel.abort()
    if(panel.open)panel.close()
    if(modal.open)modal.close()
    document.title=previous
    picker?.clear()
    part('proof-paper').replaceChildren()
    part('options').replaceChildren()
    step.value='0'
    step.removeAttribute('aria-valuetext')
    for(const k of ['order','hint','time','disclose','save-note','round'])write(k,'')
    part('view').setAttribute('aria-label','Two embroidered towns and their stars')
    focus(caller)
    exit(failed)
  }

  function present(id,title) {
    s.winding=false
    updateMotion()
    after=panel.open?after:document.activeElement
    for(const name of ['guide','setup','find','proof'])part(name).hidden=id!==name
    write('caption',title)
    if(!panel.open)panel.showModal()
    panel.scrollTop=0
    stage.sync()
    focus(key('close'))
  }
  function dismiss() {
    job++
    saving=false
    panel.close()
    part('proof-paper').replaceChildren()
    picker?.clear()
    stage.sync()
    focus(after)
  }

  function proof() {
    present('proof','Your sky print')
    const label=s.plan.pair.map(p=>p.label).join(' and ')+' · '+timestamp(s.time)
    write('disclose','The picture includes '+label+'. Your book and card codes stay separate.')
    write('save-note','')
    key('save').disabled=true
    try{
      const page=clothPrint(s.plan,s.time)
      page.setAttribute('role','img')
      page.setAttribute('aria-label','Two stitched star charts. '+label)
      part('proof-paper').replaceChildren(page)
      key('save').disabled=false
    }catch{write('save-note','Couldn’t draw the print here. You can still use the sky clock.')}
  }
  function save() {
    const img=part('proof-paper').querySelector('canvas')
    if(!img||!panel.open||saving||away||document.hidden)return
    saving=true
    const id=++job
    const current=()=>id===job && !signal.aborted && panel.open && img.isConnected
    const done=msg=>{
      if(!current())return
      saving=false
      key('save').disabled=false
      write('save-note',msg)
    }
    key('save').disabled=true
    write('save-note','Making the PNG…')
    try{download(img,'Same Sky',current,done)}
    catch{done('Couldn’t save that picture. The sky is still here.')}
  }

  function syncPage() {
    if(saving && (away||document.hidden)) {
      job++
      saving=false
      key('save').disabled=false
      write('save-note','The page went away. Choose Save PNG again to keep the picture.')
    }
    stage.sync()
  }

  function updateMotion() {
    const name=s.paused?'Resume animation':'Pause animation'
    if(key('pause').title!==name) {
      key('pause').replaceChildren(symbol(s.paused?'play':'pause'))
      tip(key('pause'),name)
    }
    write('wind',s.winding?'Stop clock':s.mark===0 || s.mark===144?'Play a day':'Play on')
    key('wind').setAttribute('aria-pressed',String(s.winding))
  }
  function setPaused(next) {
    if(next)s.winding=false
    s.paused=next
    updateMotion()
    stage.sync()
  }
  function show() {
    const {clock,solved,time,plan:p}=s
    const r=round()
    const [a,b]=p.pair
    const selected=clock?p.threads[s.star].slot:s.picked
    part('view').setAttribute('aria-label',a.label+' on the left, '+b.label+' on the right. '+
      (clock?'North up, east left.':'Match the same badge on both pages.'))
    write('time',timestamp(time))
    for(const [i,item] of options.entries()) {
      const star=clock?p.threads.find(t=>t.slot===i):r.choices[i]
      item.title.textContent=star.name
      item.sub.textContent=clock? s.views.map(v=>v.above.has(star.n)?Math.round(v.above.get(star.n).alt)+'°':'down').join('  /  ')
        :star.l+'°  /  '+star.r+'°'
      item.b.setAttribute('aria-pressed',String(i===selected))
      item.b.disabled=solved&&!clock
      item.b.setAttribute('aria-label',(i+1)+'. '+star.name+'. '+a.label+' '+
        bearing(s.views[0].above.get(star.n))+', '+b.label+' '+bearing(s.views[1].above.get(star.n)))
    }
    key('next').hidden=clock||!solved
    key('pair').hidden=letter||clock||solved
    key('print').hidden=!clock
    part('winder').hidden=!clock
    if(clock) {
      const star=p.threads[s.star]
      const v=s.views.map(view=>bearing(view.above.get(star.n)))
      write('round',s.views.map(view=>light(view.sun)).join(' / '))
      write('order',star.name)
      const directions=v.join('   /   ')
      part('hint').setAttribute('aria-live',s.winding?'off':'polite')
      note(directions)
      step.value=String(s.mark)
      step.setAttribute('aria-valuetext',timestamp(s.time)+'. '+star.name+'. '+directions)
      updateMotion()
      return
    }
    write('round','Stitch '+(s.round+1)+' of 3')
    write('order',request(r))
    part('hint').setAttribute('aria-live','polite')
    if(solved) {
      note(['The first thread holds.','A second letter makes it across.','“I thought we’d have to face the same way.”'][s.round])
      write('next',s.round===2?(letter?'Stamp my letter':'Open sky clock'):'Next stitch')
    }else if(s.picked>=0) {
      const wrong=r.choices[s.picked]
      const low=r.low!=null&&wrong.lo<=r.low
      const side=(low?wrong.l===wrong.lo:wrong.l===wrong.hi)?'left':'right'
      note('Fig caught it. The '+side+' end is too '+(low?'low.':'high.'))
    }else note('Pull a star to its twin or tap a name.')
  }

  function begin(plan,book) {
    Object.assign(s,{plan,book,time:plan.time,views:plan.views,picked:-1,mark:0,
      solved:false,clock:false,winding:false,round:0,star:0})
    hours=null
    if(panel.open)dismiss()
    show()
    stage.fresh()
    focus(options[0].b)
  }

  function choose(i) {
    if(!active())return
    if(s.clock) {
      s.star=s.plan.threads.findIndex(t=>t.slot===i)
      s.winding=false
      show()
      stage.paint()
    }else if(!s.solved) {
      s.picked=i
      s.solved=settled()
      show()
      stage.play()
      if(s.solved)key('next').focus()
    }
  }

  function next() {
    if(!s.solved||!active()||s.clock)return
    s.picked=-1
    s.solved=false
    if(s.round===2) {
      s.clock=true
      if(letter){leave();return}
      hours=hourglass(s.plan.pair,s.plan.time,s.plan.threads)
    }else s.round++
    show()
    stage.play()
    focus(s.clock?step:options[0].b)
  }

  function turn(i,play=false) {
    if(!s.clock)return
    s.winding=play&&i<144
    s.mark=i
    s.time=hours.tick(i)
    s.views=skies(s.plan.pair,s.time)
    show()
    if(!play)stage.paint()
  }

  function bind() {
    press('back',()=>leave())
    press('next',next)
    press('pause',()=>setPaused(!s.paused))
    press('help',()=>present('guide','The other end of the thread'))
    press('close',dismiss)
    press('understood',dismiss)
    press('print',proof)
    press('save',save)
    press('zero',()=>turn(0))
    press('dark',()=>{
      const i=hours.afterglow[s.star]
      if(i<0) {
        turn(s.mark)
        note('No shared dusk match for this star in the next day.')
      }else{
        turn(i)
        note(part('hint').textContent+' · Sun 6° down or more in both towns')
      }
    })
    press('wind',()=>{
      if(s.mark===144)turn(0)
      s.winding=!s.winding
      setPaused(false)
      show()
    })
    listen(step,'input',()=>turn(step.valueAsNumber))
    listen(modal,'keydown',e=>{
      if(!active()||e.altKey||e.metaKey||e.ctrlKey||e.repeat)return
      if(/^[123]$/.test(e.key))choose(Number(e.key)-1)
    })
    listen(panel,'cancel',e=>{
      e.preventDefault()
      if(!part('find').hidden)picker.setup()
      else dismiss()
    })
    listen(modal,'cancel',e=>{
      e.preventDefault()
      if(e.target===modal&&!panel.open)leave()
    })
    listen(modal,'close',()=>{if(!modal.open)leave()})
    listen(document,'visibilitychange',syncPage)
    listen(window,'pagehide',()=>{away=true;syncPage()})
    listen(window,'pageshow',()=>{away=false;syncPage()})
    listen(reduce,'change',()=>{if(reduce.matches)setPaused(true)})
  }

  try{
    modal.showModal()
    modal.scrollTop=0
    document.title='Same Sky · Night Mail'
    tip(key('back'),'Back to '+origin)
    const link=key('back').querySelector('span')
    if(link)link.textContent=letter?'Letter':origin==='Gannet Harbour'?'Harbour':'Map'
    stage=mount({active,signal,listen,fail,choose,advance:()=>turn(s.mark+1,true),state:s})
    options=bobbins(choose,stage.focus,listen)
    key('time').disabled=letter
    key('places').hidden=letter
    part('mail-guide').hidden=!letter
    for(const id of ['clock-guide','dusk-guide','slider-guide'])part(id).hidden=letter
    if(!letter)picker=tailor({index,state:s,cards,present,press,listen,begin,samples})
    bind()
    if(s.clock) {
      hours=hourglass(s.plan.pair,s.plan.time,s.plan.threads)
      turn(s.mark)
    }else show()
    updateMotion()
    stage.sync()
    if(!signal.aborted)focus(letter?(s.solved?key('next'):options[0].b):key('places'))
  }catch{fail()}
}
