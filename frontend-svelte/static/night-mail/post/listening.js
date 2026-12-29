import { openParcel } from '../home/parcel.js'
import { homebound } from '../home/home.js'
import { sortingCar } from '../sort/sorting.js'
import { encode } from './code.js'
import { nightGlobe } from '../globe/room.js'
import { shift } from '../sort/mail.js'
import { retained } from '../home/postbag.js'
import { openSky } from '../same-sky/game.js'
import { harbor, harborSession } from '../harbor/wharf.js'
import { refile } from '../harbor/shift.js'
import { openAlbum } from '../album/album.js'
import { board } from '../flight/pilot.js'
import { keepWatch } from '../watch/keeper.js'
import { openCrossing } from '../ferry/knocks.js'
import { chart } from './atlas.js'
import { illustration } from './illuminations.js'
import { byJourney, calendar, channels, details, lostCards, saveBook, totals } from './directory.js'
import { el, button, control, drawing, isOpen, node, on, say, panels, symbol } from './controls.js'
import { logbook } from './library.js'
import { postOffice } from './postoffice.js'
import { readChart } from './sheets.js'

const stops = Object.keys(channels)
const reduce = matchMedia('(prefers-reduced-motion: reduce)')

// All six places are examples. A tour never changes the book.
const route=[
  ['Seattle WA','water'],['San Francisco CA','air'],['Denver CO','orbit'],
  ['Chicago IL','rail'],['Charleston SC','sun'],['Portland ME','station']
]

function start(index, skyReader, edition){
  const map=drawing('map',{alpha:false})
  const surface=map.canvas
  const scene=drawing('scene',{alpha:false})
  const states=chart(index)
  const panel=panels(animate)
  const quay=harborSession()
  /** @type {{last:any}} */
  const cloth={last:null}
  /** @type {{letter:any}} */
  const bag={letter:null}
  const sorting=shift()
  const stars={samples:new Map(),visits:new Map(),last:''}
  let port=null
  const dial=el('channels')
  const cabinet=el('receiver')
  const records=route.map(([q,k],i)=>index.tune(index.search(q)[0].site,k,'2026-12-'+(22+i)))
  const practice=records[2]
  const resting=()=>port?quay.paused??paused:paused
  const moves=()=>!resting()
  let place=index.get(practice.site)
  let kind='orbit', date='', beats=''
  let cards=[], trail=[], ordered=[], selected=null, hovered=null
  let lastSaved=saveBook([])
  let paused=reduce.matches
  let tour=null, drawn, now=2.25, lastPaint=0, lastPlot=0, request=0

  function tally(){
    const {states:count,dc}=totals(cards,index)
    say('counter',cards.length)
    const span=el('tally')
    if(tour){
      span.textContent=(tour.sample?'Sample trip':'Your trip')+' · '+(tour.i+1)+' / '+tour.list.length
      return
    }
    const suffix=cards.length===1?' card':' cards'
    span.replaceChildren(node('b',count),' / 50 states'+(dc?' + DC':'')+'  ·  '+cards.length+suffix)
  }

  function bookmark(){
    el('tip-start').hidden=!!bag.letter
    el('tip-tucked').hidden=!bag.letter
  }
  let home
  const checkpoint=()=>home?.changed()
  function change(next,focus,saved=false){
    if(bag.letter&&!retained(bag.letter,next)){
      bag.letter=null
      bookmark()
    }
    if((cloth.last?.book||stars.visits.size||stars.last)&&lostCards(cards,next)){
      const keep=new Set(next.map(r=>r.site))
      for(const id of stars.visits.keys())if(!keep.has(id))stars.visits.delete(id)
      if(stars.last&&!next.some(r=>encode(r)===stars.last))stars.last=''
      if(cloth.last?.book)cloth.last=null
    }
    refile(quay.shift,index,records,cards,next)
    cards=next
    checkpoint()
    port?.update()
    say('status','')
    ordered=byJourney(next)
    trail=ordered.map(r=>index.get(r.site))
    if(saved)lastSaved=saveBook(cards)
    if(focus){
      place=index.get(focus.site)
      date=focus.date
      kind=focus.kind
      beats=focus.tapped?focus.beats:''
    }
    tourControl()
    tally()
    tune()
  }

  function kept(label,saveFile,openBook) {
    port?.leave()
    const status=el('status')
    status.replaceChildren(home?.active()?'Pinned '+label+'. ':'Pinned '+label+' in this tab only. ',
      button('Save book',saveFile),button('View book',openBook))
    status.scrollIntoView({block:'nearest'})
  }

  function feedback(){
    return isOpen()?'notice':port?'wh-status':'loading'
  }
  let ferry
  function watch(cards=[],route=null,play=null,stopped=resting(),position=3) {
    const area=el('ferry',HTMLDialogElement).open?'hush':feedback()
    const failure='The lighthouse window couldn’t open. Try another browser.'
    function covered(failed) {
      animate()
      ferry?.sync()
      if(failed) {
        say(area,failure)
        el(area).hidden=false
      }else if(el(area).textContent===failure){
        say(area,'')
        if(area!=='notice'&&area!=='wh-status')el(area).hidden=true
      }
    }
    try{keepWatch(index,records,covered,{cards,route,play,paused:stopped,position})}
    catch{covered(true)}
  }
  /** @param {(() => void) | null} [returnTo] */
  function sail(list=[],returnTo=null,received=null){
    try {
      // Prepare the water before dismissing a postcard the player hasn't kept.
      if(!ferry)ferry=openCrossing(index,states,edition,{
        changed:animate, watch, sample:practice, cards:()=>ordered, book:()=>post.book(), choose:()=>{port?.leave();tools.choose()}
      })
      end()
      panel.hide()
      ferry.open(list,returnTo,resting(),received)
    }catch {
      const area=feedback()
      say(area,'Two Knocks couldn’t open here. Your book is still available.')
      el(area).hidden=false
      return
    }
    el('loading').hidden=true
  }

  function fly(list=[],samples=records,stopped=resting()) {
    airReturn()
    const area=feedback()
    const failure='The airship couldn’t open. Your book is still here.'
    function covered(failed){
      animate()
      if(failed) {
        say(area,failure)
        el(area).hidden=false
      }else if(el(area).textContent===failure) {
        say(area,'')
        if(area!=='notice'&&area!=='wh-status')el(area).hidden=true
      }
    }
    try{board(index,states,samples,list,stopped,covered)}
    catch{covered(true)}
  }

  const finds = new Set()
  let lastStamp = ''
  function album(preferred = '', fromBook = false, updated = () => {}) {
    const previous=finds.size
    const area=feedback()
    const failure='The stamp album couldn’t open here. Your book is still available.'
    function covered(failed){
      animate()
      if(finds.size!==previous)updated()
      if(failed) {
        say(area,failure)
        el(area).hidden=false
      }else if(el(area).textContent===failure) {
        say(area,'')
        if(area!=='notice'&&area!=='wh-status')el(area).hidden=true
      }
    }
    try {
      openAlbum({
        index, cards, finds, preferred, fromBook, paused:resting(), covered,
        last:lastStamp, remember:ab=>{lastStamp=ab},checkpoint
      })
    } catch { covered(true) }
  }

  const desk={
    sail, watch, fly, album, map:states, globe:(back=undefined)=>{port?.leave();globe(back?'travels':'book',false,back)},
    get cards(){return cards}, get date(){return date},
    practice, play, change, kept, moving:moves, samples:records,
    progress:{finds,sorting,stars}, checkpoint, get home(){return home},
    search:()=>{port?.leave();tools.choose()},
    downloaded(copy){lastSaved=copy},
    locate(p){
      port?.leave()
      place=p
      date=''
      beats=''
      say('status','')
      tune()
    },
    dated(value){date=value;tune()},
    retune:tune
  }
  const tools=logbook(index,panel,desk,skyReader)
  const post=postOffice(index,panel,desk)
  home=edition.homeBook?.(index,desk,()=>{
    if(document.getElementById('travels'))post.travels()
    else post.book()
  })

  // The quay sits above the bare map and below the existing activities.
  // All the original launch paths keep their normal origin and callbacks.
  function airReturn() {
    const back=control('st-exit')
    const overlay=isOpen()
    const label=overlay?'Back':port?'Back to Gannet Harbour':'Back to Listening Post'
    back.title=label
    back.setAttribute('aria-label',label)
    const span=back.querySelector('span')
    if(span)span.textContent=overlay||port?'Back':'Post'
  }
  function sameSky() {
    if(isOpen())return
    end()
    const area=feedback()
    const failure='Same Sky couldn’t open here. Your travel book is still available.'
    if(el(area).textContent===failure) {
      say(area,'')
      if(area==='loading')el(area).hidden=true
    }
    function exit(failed) {
      animate()
      port?.returnFocus()
      if(failed) {
        say(area,failure)
        el(area).hidden=false
      }
    }
    try{
      const samples=[records[0],records[records.length-1]].map(r=>index.get(r.site))
      openSky({index,samples,session:cloth,cards:()=>cards,paused:resting(),exit,
        origin:port?'Gannet Harbour':'Listening Post'})
      animate()
    }catch{exit(true)}
  }

  function islands() {
    const island=el('night-mail',HTMLAnchorElement)
    if(edition.desk) {
      port?.leave()
      island.click()
    }else{
      const link=node('a')
      link.href=island.href
      link.target='_blank'
      link.rel='noopener'
      link.click()
    }
  }

  /** @param {{record:any,year?:string}} [back] */
  function globe(from='map',foldFirst=false,back=undefined) {
    if(port||isOpen())return
    end()
    resetKey()
    function exit(to,card,sample) {
      animate()
      if(to==='failed'){
        say('loading','The Night Globe couldn’t open. The map and your book are still here.')
        el('loading').hidden=false
      }else if(to==='book')post.book()
      else if(to==='travels')post.travels(card?{record:card,fresh:true}:back)
      else if(to==='letter')openLetter()
      else if(to==='post')post.card(card,sample?'Sample card':'')
    }
    try{
      el('loading').hidden=true
      nightGlobe({index,desk,stars,paused,from,exit,foldFirst,
        sources:{stateAt:states.stateAt,locate:edition.locate}})
      animate()
    }catch{exit('failed')}
  }

  function sortMail(fromLetter=false) {
    if(port||isOpen())return
    end()
    resetKey()
    function exit(failed) {
      animate()
      if(failed){
        say('loading','The Sorting Car couldn’t open. The map and your book are still here.')
        el('loading').hidden=false
      }else if(fromLetter)openLetter()
    }
    try {
      el('loading').hidden=true
      sortingCar({index,sorting,fromLetter,paused,exit,checkpoint})
      animate()
    }catch{exit(true)}
  }

  function openLetter() {
    if(port||isOpen())return
    end()
    resetKey()
    function visit(key,card,sample) {
      switch(key){
        case 'card': post.card(card,sample?'Sample card':'');break
        case 'receive': post.receive();break
        case 'book': post.book();break
        case 'port': landing();break
        case 'sail': sail();break
        case 'sort': sortMail(true);break
        case 'globe': globe('letter');break
        case 'rail': post.train();break
        case 'air': fly();break
        case 'watch': watch();break
        case 'album': album();break
        case 'sky': sameSky();break
        case 'isles': islands();break
      }
    }
    function exit(failed){
      bookmark()
      animate()
      if(failed){
        say('loading','The letter couldn’t open. The map and your book are still here.')
        el('loading').hidden=false
      }
    }
    try {
      el('loading').hidden=true
      homebound({bag,index,chart:states,panel,samples:records,cards:()=>cards,paused,visit,exit})
      animate()
    }catch{exit(true)}
  }

  function landing() {
    if(port || isOpen())return
    end()
    resetKey()
    const failure='The harbour couldn’t open. Your book is still here.'
    if(el('loading').textContent===failure){
      say('loading','')
      el('loading').hidden=true
    }
    function exit(failed) {
      port=null
      if(failed){
        say('loading',failure)
        el('loading').hidden=false
      }
      animate()
    }
    function depart(key,load) {
      const card=load.record || records[load.pos]
      const list=load.own?[card]:[]
      const stopped=resting()
      switch(key){
        case 'air': {
          const route=records.slice(load.pos).concat(records.slice(0,load.pos))
          fly(list,route,stopped)
          break
        }
        case 'watch': watch(list,null,null,stopped,load.pos);break
        case 'sky': sameSky();break
        case 'album': album(load.ab);break
        case 'rail': post.train(load.own?cards.indexOf(card):load.pos,!load.own);break
        case 'ferry': sail([card],()=>port?.returnFocus());break
        case 'book': port.leave();post.book();break
        case 'post': post.card(card,load.own?'':'Sample card');break
        case 'isles': islands();break
      }
    }
    try{
      port=harbor({index,session:quay,samples:records,cards:()=>cards,paused,depart,exit})
      port.open()
      animate()
    }catch{if(port)port.leave(true);else exit(true)}
  }

  function plot(){
    const track=tour ? tour.list.slice(0,tour.i+1).map(r=>index.get(r.site)):trail
    const mark=tour ? index.get(tour.list[tour.i].site):place
    map.save()
    map.scale(surface.width/2000,surface.height/1200)
    states.paint(map,track,mark,{hovered,t:now,small:surface.clientWidth<500,progress:tour&&!paused?Math.min(1,tour.elapsed/1.6):1})
    map.restore()
    lastPlot=now
  }
  function tune(){
    say('status','')
    const record=tour?.list[tour.i]
    const band=record?.kind??kind
    const location=record?index.get(record.site):place
    const mark=record?record.date:date
    selected=record??index.tune(place.site,kind,date,beats)
    const source=channels[band]
    say('place-name',location.label)
    el('place').setAttribute('aria-label','Choose a place. Current selection '+location.label)
    say('day',calendar(mark)||'Add trip date')
    say('source',source.label)
    say('issue',tour?(tour.sample?'Example':'Book'):tools.source[band])
    control('make').disabled=!selected
    say('make-label',tour?'View postcard':'Make postcard')
    el('rail-controls').hidden=!!tour||band!=='rail'
    cabinet.classList.toggle('silent',!selected)
    if(selected) {
      const info=details(index,selected)
      say('measure',info.title)
      say('measured',info.line)
      say('explain',info.note)
    }else{
      say('measure','Out of range')
      say('measured',band==='orbit'?'No pass in this track':'No station within 150 km')
      say('explain','Try another channel or open the signal library to add a different set of readings.')
    }
    for(const [i,b] of dial.querySelectorAll('button').entries()) {
      b.setAttribute('aria-pressed',String(stops[i]===band))
      b.disabled=!!tour
    }
    el('needle').style.left=(100*(stops.indexOf(band)+.5)/stops.length)+'%'
    drawn=illustration(selected??{kind:band,site:location.site,elevation:0})
    drawn(scene,now)
    plot()
    if(tour) {
      say('step',(tour.sample?'Sample':'Your route')+' · '+(tour.i+1)+' / '+tour.list.length)
      say('itinerary',location.label+' · '+source.label)
      control('previous').disabled=tour.i===0
      control('next').disabled=tour.i===tour.list.length-1
    }
  }

  function step(i){
    if(!tour)return
    tour.i=Math.min(tour.list.length-1,Math.max(0,i))
    tour.elapsed=0
    tally()
    tune()
  }
  function tourControl(){
    el('sample').replaceChildren(symbol(tour&&!paused?'pause':'play'),
      tour ? (paused?'Resume tour':'Pause tour') : (cards.length?'Replay trip':'See a sample trip'))
  }
  function play(list,sample){
    if(!list.length)return
    port?.leave()
    tour={list,sample,i:0,elapsed:0}
    el('replay').hidden=false
    el('under').hidden=true
    control('place').disabled=control('when').disabled=true
    tourControl()
    say('status','')
    step(0)
    el('end').focus({preventScroll:true})
  }
  function end(){
    if(!tour)return
    tour=null
    el('replay').hidden=true
    el('under').hidden=false
    control('place').disabled=control('when').disabled=false
    tourControl()
    tally()
    tune()
  }

  function frame(ms){
    if(ms-lastPaint>=1000/30-1){
      const dt=lastPaint?Math.min(.1,(ms-lastPaint)/1000):0
      lastPaint=ms
      now+=dt
      if(tour){
        tour.elapsed+=dt
        if(tour.elapsed>4.55) {
          if(tour.i<tour.list.length-1)step(tour.i+1)
          else end()
        }
      }
      drawn(scene,now)
      if(now-lastPlot>(tour?.elapsed < 1.7 ? .083 : .20))plot()
    }
    request=requestAnimationFrame(frame)
  }
  function animate(){
    cancelAnimationFrame(request)
    lastPaint=0
    if(port){port.sync();return}
    if(!edition.away?.() && !document.hidden && !paused && !isOpen())request=requestAnimationFrame(frame)
  }
  function setMotion(off){
    paused=off
    if(edition.away?.())return
    tourControl()
    const desc=paused?'Play animation':'Pause animation'
    el('motion').replaceChildren(symbol(paused?'play':'pause'))
    el('motion').setAttribute('aria-label',desc)
    el('motion').title=desc
    animate()
    plot()
  }
  document.addEventListener('visibilitychange',animate)
  reduce.addEventListener('change',()=>setMotion(reduce.matches))
  on('motion',()=>setMotion(!paused))

  for (const [key,entry] of Object.entries(channels)) {
    const b=button(entry.title,()=>{
      if(tour || key===kind)return
      beats=''
      kind=key
      tune()
    })
    b.title=entry.label
    b.setAttribute('aria-label',entry.title+' · '+entry.label)
    b.prepend(symbol(key))
    dial.append(b)
  }
  dial.addEventListener('keydown',e=>{
    if(tour || !['ArrowLeft','ArrowRight'].includes(e.key))return
    e.preventDefault()
    const step=e.key==='ArrowRight'?1:-1
    const target=dial.querySelectorAll('button')[(stops.indexOf(kind)+step+stops.length)%stops.length]
    target.focus()
    target.click()
  })

  // A pin opens the latest card at that stop. All cards are also available in the book.
  function at(e){
    if(tour)return null
    const box=surface.getBoundingClientRect()
    const x=(e.clientX-box.left)*2000/box.width, y=(e.clientY-box.top)*1200/box.height
    let best=12*2000/box.width, match
    for(let i=0;i<trail.length;i++){
      const d=Math.hypot(x-trail[i].x,y-trail[i].y)
      if(d<=best){best=d; match=i}
    }
    return match==null ? states.stateAt(x,y) : {pin:ordered[match], state:trail[match].state, name:'Open '+trail[match].label}
  }
  function over(state,e){
    const hint=el('hover')
    hint.hidden=!state
    if(state) {
      hint.textContent=state.name
      const box=surface.getBoundingClientRect()
      hint.style.top=Math.max(4,e.clientY-box.top-44)+'px'
      hint.style.left=Math.max(4,Math.min(box.width-hint.offsetWidth-6,e.clientX-box.left+5))+'px'
    }
    if(state?.pin)state=state.state
    if(hovered===state)return
    surface.style.cursor=state?'pointer':''
    hovered=state
    plot()
  }
  surface.onpointermove=e=>{if(e.pointerType==='mouse')over(at(e),e)}
  surface.onpointerleave=()=>over(null)
  surface.onclick=e=>{
    const state=at(e)
    over(null)
    if(state?.pin)post.card(state.pin)
    else if(state)tools.choose(state.ab)
  }
  on('place',()=>tools.choose())
  on('when',tools.day)
  on('make',()=>{
    if(!selected)return
    if(tour){
      const item=selected, sample=tour.sample
      end()
      post.card(item,sample?'Sample card':'')
    }else post.transmit(selected)
  })
  on('sample',()=>{
    if(tour)setMotion(!paused)
    else play(cards.length?ordered:records,!cards.length)
  })
  on('next',()=>step(tour.i+1))
  on('previous',()=>step(tour.i-1))
  on('end',end)
  on('guide',()=>{end();panel.open('Field guide','guide-book')})
  on('almanacs',tools.library)
  on('shelf',()=>{end();post.book()})
  on('receive',()=>{end();post.receive()})

  const key=el('key')
  let down=null
  function startKey(){
    if(down!==null)return
    down=performance.now()
    key.classList.add('held')
  }
  function resetKey(){
    down=null
    key.classList.remove('held')
  }
  function finish(){
    if(down===null)return
    const duration=performance.now()-down
    resetKey()
    if(port||tour||kind!=='rail'||isOpen()||document.hidden)return
    if(beats.length>=8)beats=''
    beats+=duration>=320?'-':'.'
    tune()
  }
  key.onpointerdown=e=>{
    if(e.isPrimary && e.button===0) {
      key.setPointerCapture(e.pointerId)
      startKey()
    }
  }
  key.onpointerup=e=>{if(e.isPrimary)finish()}
  key.onpointercancel=resetKey
  key.onlostpointercapture=resetKey
  key.onkeydown=e=>{
    if(e.key===' '||e.key==='Enter') {
      e.preventDefault()
      if(!e.repeat)startKey()
    }
  }
  key.onkeyup=e=>{
    if(e.key===' '||e.key==='Enter'){e.preventDefault(); finish()}
  }
  key.onblur=resetKey
  on('rhythm-reset',()=>{resetKey();beats='';tune()})
  window.addEventListener('blur',resetKey)
  window.addEventListener('beforeunload',e=>{
    if(home?.closed)return
    if(home?.active()?home.dirty():cards.length&&saveBook(cards)!==lastSaved){
      e.preventDefault()
      e.returnValue=true
    }
  })
  el('desk').hidden=false
  el('under').hidden=false
  tally()
  tune()
  setMotion(paused)
  el('loading').hidden=true
  on('open-globe',()=>globe())
  control('open-globe').disabled=false
  on('open-sorting',()=>sortMail())
  control('open-sorting').disabled=false
  function delivery() {
    end()
    openParcel(panel,moves())
  }
  on('open-parcel',delivery)
  control('open-parcel').disabled=false
  on('open-letter',openLetter)
  on('back-to-letter',openLetter)
  control('open-letter').disabled=false
  on('open-harbor',landing)
  control('open-harbor').disabled=false
  on('open-sky',sameSky)
  control('open-sky').disabled=false
  on('open-album',()=>{end();album()})
  control('open-album').disabled=false
  on('open-starling',()=>{end();fly()})
  control('open-starling').disabled=false
  on('open-watch',()=>watch())
  control('open-watch').disabled=false
  on('open-crossing',()=>sail())
  control('open-crossing').disabled=false
  edition.desk?.({
    sail,
    suspend(){ cancelAnimationFrame(request); resetKey() },
    resume(){ setMotion(paused) }
  })
  if(location.hash==='#special-delivery')delivery()
  else if(location.hash==='#my-travels')post.travels()
  else if(location.hash==='#travel-lantern')globe('map',true)
  else if(location.hash==='#night-globe')globe()
  else if(location.hash==='#sorting-car')sortMail()
  else if(location.hash==='#radio-mail')post.receive()
  else if(location.hash==='#letter-home' || document.getElementById('first-letter'))openLetter()
  else if(location.hash==='#harbor' || document.getElementById('first-harbor'))landing()
  else if(location.hash==='#same-sky' || document.getElementById('first-sky'))sameSky()
  else if(location.hash==='#stamp-album' || document.getElementById('first-album'))album()
  else if(location.hash==='#starling' || document.getElementById('first-starling'))fly()
  else if(location.hash==='#midnight-local' || document.getElementById('first-local'))post.train()
  else if(location.hash==='#night-watch' || document.getElementById('first-watch'))watch()
  else if(location.hash==='#two-knocks' || document.getElementById('first-crossing'))sail()
}

/** @param {((signal: AbortSignal) => Promise<object>) | null} [skyReader] */
export function launch(skyReader = null, edition={}) {
  readChart().then(index => start(index, skyReader, edition)).catch(()=>{
    el('desk').hidden=true
    el('under').hidden=true
    say('loading','The chart couldn’t open. Try a current browser and a fresh copy of the field edition.')
    el('loading').hidden=false
    for(const id of ['receive','shelf','guide','motion'])control(id).disabled=true
    edition.noChart?.()
  })
}
