import { openPicture } from './book-png.js'
import { inspectBag, pack, tally, trackId } from './satchel.js'
import { bagPanel, figures } from './baggage.js'
import { travelDesk } from './travel-desk.js'
import { printShop } from './print-shop.js'
import { dialPicture, receiveLetter, signalFor } from '../home/airmail.js'
import { homebound } from '../home/home.js'
import { practice } from '../home/postbag.js'
import { readCourse } from '../ferry/dispatch.js'
import { addRecords, byJourney, calendar, channels, details, openBook, saveBook, totals } from './directory.js'
import { decodeLetter, encode, readAddress, readWindows } from './code.js'
import { receive36 } from './radio.js'
import { contactSheet, impression, send, thumbnail } from './press.js'
import { reverse } from './overleaf.js'
import { button, chooseFile, control, drawing, el, isOpen, node, on, save, saveImage, say, tones } from './controls.js'

export function postOffice(index, panel, desk) {
  const { open, hide, dispose }=panel
  const player=tones()
  const notice=text=>say('notice',text)
  const pageSize=6
  let lastPage=0

  // The owner can reload the book without leaving this page. A control
  // from a previous panel or snapshot may never edit its replacement.
  function editGuard(current) {
    const shown=desk.cards
    return ()=>current()&&desk.cards===shown&&!document.documentElement.hasAttribute('data-private-cover')
  }

  function pageOf(code) {
    const i=byJourney(desk.cards).findIndex(item=>encode(item)===code)
    return Math.max(0,Math.floor(i/pageSize))
  }

  function downloadBook() {
    const raw=saveBook(desk.cards)
    save(new Blob([raw],{type:'application/json'}),'Night Mail - Travel book.json')
    confirmCopy(raw,'travel book')
  }

  function confirmCopy(raw,name,valid=()=>true) {
    // A click cannot tell us whether the browser wrote the file.
    const area=isOpen()?'notice':'status'
    const confirm=button('I have my copy',()=>{
      if(!valid()||raw!==saveBook(desk.cards))return
      desk.downloaded(raw)
      say(area,'This copy is up to date.')
    },'link')
    el(area).replaceChildren('Check Downloads for your '+name+' before closing. ',confirm)
  }

  function showPicture(pixels, r, auto, origin) {
    const active=open('In the receiver','saving')
    const display=el('display')
    drawing('received').putImageData(new ImageData(pixels,320,240),0,0)
    el('received').setAttribute('aria-label',r?'Radio picture of a Night Mail postmark':'Decoded Robot36 picture from an unverified source')
    if(origin==='From letter code'){
      say('progress-label','Restoring the picture from the letter code…')
      say('radio-note','The two blue rows carry the address.')
    }
    let timer,closeLetter
    function offer(letter) {
      const [from,to]=letter.plan.pair
      say('progress-label','Radio letter · '+from.label+' → '+to.label)
      say('radio-note',origin==='Practice letter'?'Fig sent seven rows of light. Try tuning his letter.':
        'Tune the letter to read a copy. The sender and readings are unverified.')
      const tune=button('Tune letter',()=>{
        if(!active()||document.hidden||el('homebound',HTMLDialogElement).open)return
        // Never loan an incoming picture the active game bag or its callbacks.
        const copy={...letter,session:{last:null}}
        closeLetter=homebound({
          bag:{letter:copy},index,paused:!desk.moving(),
          exit(failed){
            closeLetter=null
            if(failed&&active())notice('The letter couldn’t open. The postcard is still here.')
          }
        })
      },'main-btn')
      el('radio-note').after(tune)
    }
    const next=()=>{
      if(!active())return
      display.classList.remove('reading')
      say('progress-label', r ? 'Postmark recovered · '+index.get(r.site).label : 'Robot36 picture · source unverified')
      say('radio-note',r ? 'The lit windows carry the place, optional date and reading.' : 'This picture has no readable Night Mail postmark.')
      if(!r) {
        say('reveal','Save picture')
        on('reveal',()=>saveImage(el('received'),'Received picture'))
      }else{
        say('reveal','Open postcard')
        on('reveal',()=>card(r,origin))
        const site=readAddress(pixels,encode(r))
        if(site){
          try { offer(receiveLetter(index,r,site)) }
          catch { say('radio-note','Only the first postcard can be read in this edition.') }
        }
        const course=readCourse(pixels,r)
        if(course) {
          say('radio-note','Six rows of light. The top row carries both boats’ moves.')
          el('radio-note').after(button('Watch crossing',()=>desk.sail([r],()=>card(r,origin),course),'raised'))
        }
        if(auto)timer=setTimeout(()=>{if(active())card(r,origin)},520)
      }
    }
    if(desk.moving()) {
      display.classList.add('reading')
      timer=setTimeout(next,2560)
      on('reveal',()=>{clearTimeout(timer); next()})
    }else next()
    dispose(()=>{clearTimeout(timer);closeLetter?.()})
  }

  function transmit(r, origin='', auto=true) {
    const current=open('In the receiver')
    el('content').append(node('p','Encoding a picture in sound…'))
    // Give the browser a paint opportunity before demodulation.
    const timer=setTimeout(()=>{
      if(!current())return
      try {
        const {pixels,record}=send(r)
        showPicture(pixels,record,auto,origin)
      }catch{
        card(r,origin)
        notice('The radio preview is unavailable. You can still save this card and use its code.')
      }
    },32)
    dispose(()=>clearTimeout(timer))
  }

  /** @param {{record:any,year?:string,fresh?:boolean}|null} [start] */
  function travels(start=null) {
    travelDesk(index,panel,desk,()=>book(),card,start)
  }

  /** @param {(() => void) | null} [returnTo] */
  function card(r, origin='', returnTo=null) {
    const place=index.get(r.site)
    const current=open(place.label,'mailpiece',true)
    const canEdit=editGuard(current)
    const code=encode(r)
    const kept=desk.cards.some(item=>encode(item)===code)
    const info=details(index,r)
    const sheet=el('card', HTMLCanvasElement)
    const ink=drawing('card')
    const front=impression(index,r)
    const back=reverse(index,r)
    let turned=false, playing=false, wav
    function face(){
      const heading=turned ? 'Show front' : r.date?'See night sky':'Read Nell’s note'
      say('turn',heading)
      say('print',turned?'Save back · PNG':'Save front · PNG')
      ink.drawImage(turned?back.canvas:front,0,0)
      say('piece-about',turned ? back.description :
        [origin,channels[r.kind].label+' · '+info.title,info.line,info.note].filter(Boolean).join('  ·  '))
    }
    function flip(){
      turned=!turned
      face()
      if(desk.moving())el('flip').classList.add('turn')
    }
    el('flip').onanimationend=()=>el('flip').classList.remove('turn')
    on('flip',flip)
    on('turn',flip)
    on('album-card',()=>{quiet();desk.album(place.state.ab)})
    on('fly-card',()=>{quiet();desk.fly([r])})
    on('watch-card',()=>{quiet();desk.watch([r])})
    on('sail-card',()=>desk.sail([r],()=>card(r,origin,returnTo)))
    face()
    const printed=el('print-code', HTMLInputElement)
    printed.value=code
    on('print-code',()=>printed.select())
    function signal() {
      if(!wav)wav=send(r).wav
      return wav
    }
    on('print',()=>saveImage(sheet,turned?'Night Mail return':'Night Mail postcard'))
    on('out-wave',()=>{
      try { save(new Blob([signal()],{type:'audio/wav'}),'Night Mail signal.wav') }
      catch { notice('Encoding failed. Use the postmark code instead.') }
    })
    on('signal-view',()=>transmit(r,origin,false))
    function quiet(){
      playing=false
      player.stop()
      if(current())say('preview-wave','Hear 2 seconds')
    }
    on('preview-wave',async()=>{
      if(playing)return quiet()
      playing=true
      say('preview-wave','Stop preview')
      try { await player.hear(signal(),quiet) }
      catch {
        quiet()
        if(current())notice('Sound is unavailable here. You can still save the WAV.')
      }
    })
    const away=()=>{if(document.hidden)quiet()}
    document.addEventListener('visibilitychange',away)
    dispose(()=>{
      document.removeEventListener('visibilitychange',away)
      player.stop()
    })
    if(kept) {
      const page=pageOf(code)
      if(returnTo)el('keep').before(button('Back to travels',returnTo,'raised'))
      else if(desk.map)el('keep').after(button('My travels',()=>travels({record:r})))
      say('keep','View book')
      on('keep',()=>book(page))
      el('unfile').hidden=false
      on('unfile',()=>{
        if(!canEdit())return
        const original=desk.cards
        const stamps=desk.progress?.stars.visits
        const previous=stamps?.get(r.site)
        desk.change(original.filter(item=>encode(item)!==code))
        book(page)
        notice(desk.home?.active()?'Unpinned from this book. Backups stay the same. ':'Unpinned from this tab. Saved files stay the same. ')
        const undo=button('Undo',()=>{
          if(!canUndo())return
          desk.change(original)
          if(previous)stamps.set(r.site,previous)
          book(page)
        },'link')
        const canUndo=editGuard(()=>undo.isConnected)
        el('notice').append(undo)
      })
    }else {
      on('keep',()=>{
        if(!canEdit())return
        let next
        try { next=addRecords(desk.cards,[r]) }catch(err){ notice(err instanceof Error ? err.message : 'Unable to add these cards.');return }
        desk.change(next,r)
        hide()
        desk.kept(place.label,downloadBook,()=>book(pageOf(code)))
      })
    }
  }

  function merge(list,picture=false) {
    const next=addRecords(desk.cards,list)
    const added=next.length-desk.cards.length
    const current=open(picture?'Incoming picture book':'Incoming book')
    const canEdit=editGuard(current)
    const pages=el('content')
    if(picture)pages.append(node('p','These are the cards read from the window lights. Check the stops before adding them.'))
    const places=new Set(list.map(r=>index.get(r.site).label))
    pages.append(node('p',[...places].slice(0,8).join(' · ')+(places.size>8?' and '+(places.size-8)+' more':'')))
    pages.append(node('p',list.length+(list.length===1?' card':' cards')+' · '+added+' new. Matching cards are kept once.'))
    if(added)pages.append(button(desk.home?.active()?'Add to my save':'Add to this tab',()=>{
      if(!canEdit())return
      const empty=!desk.cards.length
      desk.change(next,next[next.length-1],empty && list.length===next.length)
      book()
    },'main-btn'))
    else pages.append(button('View book',()=>book(),'raised'))
  }

  function earlier(bag) {
    if(!bag.visits.length&&!bag.samples.length)return ''
    const sky=trackId(index.db.orbit)
    const count=[...bag.visits,...bag.samples].filter(([,pass])=>pass!==sky).length
    if(!count)return ''
    return count+(count===1?' star is':' stars are')+' from a different sky. Catch a new pass to light each stop here.'
  }

  function saveForTravel(current,bag) {
    const raw=JSON.stringify(bag)
    if(!current()||raw!==JSON.stringify(pack(desk)))return
    try {
      save(new Blob([raw],{type:'application/json'}),'Night Mail - Travel bag.json')
      confirmCopy(saveBook(desk.cards),'travel bag',()=>current()&&raw===JSON.stringify(pack(desk)))
    }catch{notice('The bag couldn’t be saved. Your progress is still here.')}
  }

  function packTools(current) {
    const bag=pack(desk)
    const any=Object.values(tally(bag)).some(Boolean)
    const load=control('load')
    const buttons=[]
    load.className=any?'':'main-btn'
    if(any)buttons.push(button('Save bag',()=>saveForTravel(current,bag),'main-btn'))
    buttons.push(load)
    const detail=!any?'Earn a sticker with your first card, find, sorted letter or star. Come back to save them together.':
      (bag.cards.length?'Includes places, dates and readings. Keep the file private. ':'You can save progress without any postcards. ')+
      earlier(bag)
    el('bag-tools').replaceChildren(bagPanel(bag,'One file for the road',detail,buttons))
  }

  function arrival(review) {
    const current=open('Open travel bag',undefined,true)
    const canEdit=editGuard(current)
    const {list,added,bag,relit,fresh}=review
    const places=[...new Set(list.map(r=>index.get(r.site).label))]
    const who=places.slice(0,6).join(' · ')+(places.length>6?' and '+(places.length-6)+' more':'')
    const pages=el('content')
    const changed=[figures(added,true),relit?relit+(relit===1?' star relit':' stars relit'):''].filter(Boolean).join(' · ')
    const caption=fresh?'New here · '+changed:'You already have everything in this bag.'
    const heading=who?'Inside the bag':'Game progress only'
    const add=button(desk.home?.active()?'Add to my save':'Add to this tab',()=>{
      if(!canEdit())return
      if(!review.accept()){notice('The book or sky changed. Open the file again to compare it.');return}
      desk.checkpoint?.()
      book()
      notice('Travel bag updated · '+changed+'.')
    },'main-btn')
    const actions=[button('Back to book',()=>book())]
    if(fresh)actions.unshift(add)
    const note=[earlier(bag),fresh?'Matching items count once.':''].filter(Boolean).join(' ')
    pages.append(bagPanel(bag,heading,who,[]),node('p',caption,'bag-change'),
      node('p',note,'small'))
    const row=node('div','','row')
    row.append(...actions)
    pages.append(row)
  }

  function importBook(current) {
    chooseFile('.json,application/json,.png,image/png',async file=>{
      const load=control('load')
      if(load.disabled)return
      const picture=file.type==='image/png'||/\.png$/i.test(file.name)
      if(!picture && file.size>48000){notice('This book or bag is too large.'); return}
      load.disabled=true
      try {
        let rows
        if(picture){
          notice('Reading the lights in your picture book…')
          rows=await openPicture(index,file)
        }else{
          const raw=await file.text()
          if(!current())return
          const review=inspectBag(index,desk,raw)
          if(review){arrival(review);return}
          rows=openBook(index,raw)
        }
        if(current())merge(rows,picture)
      }catch(err) {
        if(current())notice(err instanceof Error ? err.message : 'Unable to add these cards.')
      }finally{
        if(current())load.disabled=false
      }
    },current)
  }

  function receive(){
    const current=open('Receive mail','catch')
    el('postmark').onsubmit=e=>{
      e.preventDefault()
      if(!current())return
      const code=el('entry', HTMLInputElement).value
      if(code.replace(/[\s-]/g,'').toUpperCase().startsWith('LH1')) {
        try {
          const {record,site}=decodeLetter(code)
          const copy=receiveLetter(index,record,site)
          showPicture(dialPicture(copy).data,copy.record,false,'From letter code')
        }catch {notice('Check the LH1 code and both addresses. This edition couldn’t read the letter.')}
      }else{
        try { card(index.receive(code),'From code') }
        catch {notice('Check the LP1 code. It may be incomplete or from another edition.')}
      }
    }
    on('wave',()=>chooseFile('.wav,audio/wav',async file=>{
      if(file.size>9*1024*1024){ notice('This signal exceeds 9 MiB.'); return }
      const value=await file.arrayBuffer()
      if(!current())return
      let pixels
      try{ pixels=receive36(value) }
      catch{ notice('No complete Robot36 frame found. Try one clean PCM WAV with up to five seconds of lead-in.'); return }
      let record=null
      try{record=index.verify(readWindows(pixels))}catch{ /* An ordinary SSTV picture is still viewable. */ }
      showPicture(pixels,record,false,'From WAV')
    },current))
    on('load',()=>importBook(current))
    on('practice',()=>transmit(desk.practice,'Practice card',false))
    on('practice-letter',()=>{
      if(!current())return
      const building=open('In the receiver')
      el('content').append(node('p','Tuning in to Gannet Light…'))
      const timer=setTimeout(()=>{
        if(!building())return
        try {
          const example=practice(index,desk.samples)
          const {pixels}=signalFor(example,dialPicture(example))
          showPicture(pixels,example.record,false,'Practice letter')
        }catch{
          receive()
          notice('The practice letter couldn’t open. Try another signal.')
        }
      },32)
      dispose(()=>clearTimeout(timer))
    })
    el('entry').focus()
  }

  function book(page=lastPage) {
    const current=open('Travel book','book-page',true)
    desk.home?.refresh()
    if(desk.progress){
      packTools(current)
      // Keep the save confirmation by the buttons, even on a long page of cards.
      const status=el('notice')
      el('bag-tools').after(status)
      dispose(()=>el('content').after(status))
    }
    const list=byJourney(desk.cards)
    const {states,dc,count,places}=totals(list,index)
    const pages=Math.max(1,Math.ceil(count/pageSize))
    page=Math.max(0,Math.min(page,pages-1))
    lastPage=page
    const howMany=(n,unit)=>n+' '+unit+(n===1?'':'s')
    say('summary',states+' of 50 states'+(dc?' + DC':'')+'  ·  '+howMany(places,'town')+'  ·  '+howMany(count,'card'))
    on('load',()=>importBook(current))
    on('my-travels',()=>travels())
    if(!count)say('my-travels-tip','Try a sample year with 42 stops and letters from Fig.')
    for(const id of ['store','map-print','play-route','sail-route','watch-route','fly-route'])control(id).disabled=!count
    el('book-tools').classList.toggle('empty',!count)
    on('open-shop',()=>printShop(index,panel,desk,()=>book(page),confirmCopy))
    if(!count)say('open-shop','Try a picture book')
    on('store',downloadBook)
    on('map-print',()=>saveImage(contactSheet(index,list),'Night Mail route'))
    on('play-route',()=>{hide(); desk.play(list,false)})
    on('globe-route',()=>{hide();desk.globe()})
    on('album-route',()=>desk.album('',true,()=>{
      if(!current()||!desk.progress)return
      notice('')
      packTools(current)
    }))
    on('fly-route',()=>desk.fly(list))
    on('watch-route',()=>desk.watch(list))
    on('sail-route',()=>desk.sail(list,()=>book(page)))
    const wrap=el('sheets')
    if(!count) {
      wrap.append(node('p','Your first light is waiting. Choose a place on the map, tune a channel and keep the postcard.'))
      wrap.append(button('Choose a place',()=>{hide(); desk.search()},'raised'))
      return
    }
    const visible=list.slice(page*pageSize,(page+1)*pageSize)
    const pictures=[]
    for(const r of visible){
      const b=button('',()=>card(r))
      const pic=node('canvas')
      pic.width=360
      pic.height=221
      pic.setAttribute('aria-hidden','true')
      const place=index.get(r.site)
      b.append(pic,node('b',place.label),node('span',channels[r.kind].title+' · '+(calendar(r.date)||'Undated')))
      wrap.append(b)
      pictures.push({pic,r,place})
    }
    if(pages>1){
      const before=button('Earlier',()=>book(page-1)),after=button('Later',()=>book(page+1))
      before.disabled=page===0
      after.disabled=page===pages-1
      el('pages').append(before,node('span',(page+1)+' / '+pages),after)
    }
    // One thumbnail per frame. A slow album can upgrade the radio
    // pictures later. The set skips duplicates that are still queued.
    const queue=new Set(pictures)
    const prints=new Map()
    function paint(){
      if(!current())return
      const [tile]=queue
      queue.delete(tile)
      const {pic,r,place}=tile
      thumbnail(pic,r,place,r.kind==='station'?prints.get(place.state.ab):undefined)
      if(queue.size)requestAnimationFrame(paint)
    }
    requestAnimationFrame(paint)
    const radio=pictures.filter(item=>item.r.kind==='station')
    if(radio.length)import('../album/registers.js').then(({editions})=>{
      if(!current())return
      for(const print of editions(index,[]).all)prints.set(print.ab,print)
      if(!queue.size)requestAnimationFrame(paint)
      for(const item of radio)queue.add(item)
    }).catch(()=>{ /* The regular signal pictures are already queued. */ })
  }

  function train(position=0,samplesOnly=false){
    const source=samplesOnly?{...desk,cards:[]}:desk
    printShop(index,panel,source,()=>book(),confirmCopy,position,true)
  }

  return { receive, book, card, transmit, train, travels }
}
