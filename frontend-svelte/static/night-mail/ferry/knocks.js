import { soundtrack } from '../sound.js'
import { control, el, node, on, save, saveImage, say, symbol } from '../post/controls.js'
import { crossing, sights } from './crossing.js'
import { almanacRoutes, chapters, finds, fromCard, localDate, readProgress, remember } from './passages.js'
import { helm, positions } from './helm.js'
import { keepsake, photo } from './landscape.js'
import { theatre } from './theatre.js'
import { action, diagram, fieldGuide, label, opening, reply, row, slip, subtle, text } from './paper.js'
import { sendCourse } from './dispatch.js'

const names = {cover:'frontispiece',steer:'crossing',sight:'arrival',rooms:'together'}
const bit = name => 1<<sights.indexOf(name)
const focus = name => el(name).focus({preventScroll:true})
const signed = (i,word) => 'Letter '+(i+1)+' of 3 · '+word

export function openCrossing(index,chart,edition,desk) {
  const modal=el('ferry',HTMLDialogElement)
  const media=matchMedia('(prefers-reduced-motion: reduce)')
  const routes=almanacRoutes(index)
  const available=()=>sights.filter(x=>progress.sights & bit(x))
  let progress=readProgress(null), saved=false
  let screen='', spec, game, day, dayOffset=0, chapter=0, goal=''
  let hidden=false, list=[], stop=0, origin, returnTo, title
  let replay=null, watchTime=0, tapped=0
  const quick=(s)=>{say('hush',s);el('hush').hidden=!s}

  const music=soundtrack(el('knocks-score',HTMLAudioElement),()=>{
    soundLabel()
    quick('The music couldn’t start. You can keep playing.')
  })
  const stage=theatre(el('bay',HTMLCanvasElement),music,
    (box,width,rooms)=>controls.place(box,width,rooms),answer,tick)
  const controls=helm(move,send)
  const book=slip([el('deck'),el('harbour')],stage.hold)
  function soundLabel(){
    const b=control('record')
    b.setAttribute('aria-pressed',String(music.enabled))
    b.title=music.enabled?'Turn sound off':'Turn sound on'
    say('speaker-label',music.enabled?'Sound on':'Sound off')
  }
  function motionLabel(){
    const b=control('moving')
    b.title=hidden?'Play animation':'Pause animation'
    b.setAttribute('aria-label',b.title)
    b.replaceChildren(symbol(hidden?'play':'pause'))
    control('watch-again').disabled=hidden && !replay
    control('watch-again').title=hidden?'Turn on animation to replay':'Replay this moment'
  }
  function setMotion(value) {
    hidden=value
    stage.freeze(hidden)
    motionLabel()
  }
  on('record',()=>{quick('');music.setEnabled(!music.enabled);soundLabel()})
  on('moving',()=>setMotion(!hidden))
  media.addEventListener('change',()=>{if(modal.open)setMotion(media.matches)})
  document.addEventListener('visibilitychange',stage.sync)
  window.addEventListener('pagehide',()=>{if(modal.open)music.setAwake(false)})
  window.addEventListener('pageshow',()=>{if(modal.open)stage.sync()})

  function saveStars(completed,flags){
    progress=remember(progress,{chapters:completed,sights:flags})
    const next=edition.keepFinds?.(progress)
    saved=Boolean(next)
    if(saved)progress=remember(progress,next)
  }
  function display(key){
    quick('')
    screen=key
    for(const [kind,id] of Object.entries(names))el(id).hidden=kind!==key
    el('quays').hidden=key!=='steer' || Boolean(replay)
    el('tap-wall').hidden=key!=='rooms' || tapped>1
    const backLabel=key==='cover'?(returnTo?'Back':'Listening Post'):'Two Knocks'
    say('return-label',backLabel)
    control('harbour-back').setAttribute('aria-label',backLabel)
    modal.dataset.stage=key
    if(key!=='steer')controls.clear()
    book.hide()
    stage.show(key,spec,game?.state())
  }

  function cover(){
    day=localDate(new Date())
    dayOffset=0
    goal=''
    replay=game=null
    list=[]
    chapter=progress.chapters
    spec=routes.story(Math.min(chapter,2))
    const pair=routes.daily(day)
    say('daily-label',pair.route)
    say('sailings-label',desk.cards().length?'Sail your book':'Sail a postcard')
    say('start-label',chapter===0?'Open the letter':
      chapter===3?'Visit the sisters':'Continue · Letter '+(chapter+1))
    display('cover')
    focus('letter-start')
  }
  function dismiss(){book.hide(true)}
  function leave(after=returnTo){
    stage.stop()
    book.hide()
    music.setEnabled(false)
    soundLabel()
    screen=''
    controls.clear()
    spec=returnTo=game=replay=null
    list=[]
    document.title=title
    modal.close()
    desk.changed()
    if(after)after()
    else if(origin instanceof HTMLElement && origin !== document.body && origin.isConnected && origin.getClientRects().length)origin.focus({preventScroll:true})
    else focus('open-crossing')
    origin=null
  }
  function back(){
    if(book.open){book.back();return}
    if(screen==='cover')leave()
    else if(screen==='steer' && game.state().step && !replay) {
      book.show('Back to the harbour?',dismiss,
        text('This crossing will start again at its first light. Your wake book stays with you.'),
        row(action('Keep sailing',dismiss),subtle('Leave crossing',cover)))
    }else cover()
  }
  on('harbour-back',back)
  modal.oncancel=e=>{e.preventDefault();back()}
  modal.onkeydown=e=>{
    if(book.open || screen!=='steer' || replay)return
    controls.keys(e)
  }

  function letter(route,trip=[],n=0,course=null) {
    const story=route.kind==='story', twins=route.kind==='twins'
    const begin=()=>beginCrossing(route,trip,n,course)
    const promise=course?'Follow their crossing':story?'Take the letter':twins?'Sail between them':'Fold & sail'
    const line=story?signed(route.chapter,route.route):twins?'Same name · Different shores':course?'A course received by radio':'A postcard crossing'
    book.show(route.title,dismiss,label(line),opening(chart.paint,route,n,trip.length),
      row(action(promise,begin),twins ? subtle('Another pair',another) : subtle('Back',dismiss)))
    music.cue('paper')
  }
  function another(){letter(routes.daily(day,++dayOffset))}
  on('twins',()=>letter(routes.daily(day,dayOffset=0)))
  on('letter-start',()=>chapter===3?ending():letter(routes.story(chapter)))
  on('my-voyage',()=>{
    const cards=desk.cards()
    if(cards.length) {
      letter(fromCard(index,cards[0]),cards)
      return
    }
    book.show('A boat from a postcard',dismiss,
      text('Choose a place, make a postcard and press “Sail this card.” Any signal will do. Or borrow the space station over Denver.'),
      row(action('Choose a place',()=>leave(desk.choose)),subtle('Use Denver',()=>letter(fromCard(index,desk.sample),[desk.sample]))),
      subtle('Open a saved book',()=>leave(desk.book)))
  })

  function mark(){
    const next=game.state()
    const cap=spec.kind==='story'?spec.title:spec.route
    if(replay) {
      const aim=replay[next.step]
      for(const i of [0,1])game.move(i,aim[i])
      const words='Light '+(next.step+1)+' of 5 · '+positions(aim)
      say('steering',words)
      say('depth',words)
      say('cast','Next light')
      control('cast').setAttribute('aria-disabled','false')
      control('undo-light').disabled=!next.step
      say('call-sign','Signal replay · '+cap)
    }else {
      let warning=''
      if(goal && !next.blocked) {
        const hint=game.hint(goal)
        if(hint.at<next.step)warning='Another path. Undo or ask Fig for '+finds[goal].name+'.'
        else if(next.aligned && hint.boats.some((n,i)=>n!==next.boats[i])) {
          warning='This way misses the '+finds[goal].name+'. Ask Fig or sail on.'
        }
      }
      controls.adjust(next,warning)
      say('call-sign',goal?'Looking for the '+finds[goal].name:cap)
    }
  }
  function beginCrossing(route,trip,n,course=null,wanted=''){
    list=trip
    stop=n
    spec=route
    game=crossing(route.pattern)
    goal=wanted
    replay=course
    watchTime=0
    control('ask-fig').hidden=Boolean(replay)
    mark()
    display('steer')
    focus('cast')
    music.cue('paper')
  }
  function move(i,n,keyboard=false){
    if(screen!=='steer'||replay||book.open)return
    if(game.state().boats[i]===n)return
    if(!game.move(i,n)){
      say('steering','Only one light from your last position.')
      return
    }
    mark()
    stage.update(game.state())
    music.cue('paper')
    if(keyboard)focus('cast')
  }
  function send(){
    if(screen!=='steer' || book.open)return
    if(!game.send()){
      mark()
      if(game.state().blocked)hint()
      return
    }
    watchTime=0
    if(game.state().finished){
      music.cue('dock')
      reveal()
    }else {
      music.cue('star')
      mark()
      stage.update(game.state(),true)
      if(!replay)focus('cast')
    }
  }
  function tick(dt) {
    if(!replay || screen!=='steer' || book.open)return
    watchTime+=dt
    if(watchTime>=1.45)send()
  }
  on('cast',send)
  on('undo-light',()=>{
    if(!game.back())return
    watchTime=0
    mark()
    stage.update(game.state())
    focus('cast')
  })
  function hint(name=goal,prev=dismiss,last=false){
    const start=last?crossing(spec.pattern):game
    const play=start.state(), chosen=start.hint(name)
    if(!chosen)return
    const sight=name?finds[name]:null
    const rewind=chosen.at<play.step
    function help(){
      goal=name
      game.help(name)
      mark()
      book.hide()
      stage.update(game.state())
      focus('cast')
    }
    const guide=text('Tap a light beside either boat or drag it up and down. Move at most one place from the last send. Use W/S for Fig and ↑/↓ for paper. Enter sends the letter.')
    const align=rewind?'Rewind to '+(chosen.at+1)+' & align':'Align for me'
    /** @type {HTMLElement[]} */
    const parts=[label('Light '+(chosen.at+1)+' · '+positions(chosen.boats)),diagram(play,chosen)]
    if(sight)parts.push(text(sight.how))
    if(!last)parts.push(row(action(align,help),subtle('I’ll steer',()=>{
      goal=name
      mark()
      dismiss()
    })))
    else parts.push(row(action('Sail for this one',()=>beginCrossing(spec,list,stop,null,name)),subtle('Back',prev)))
    if(!last)parts.push(guide,subtle('Choose a wake',journal))
    book.show(sight?sight.name:'Fig’s chart',prev,...parts)
  }
  on('ask-fig',()=>hint())

  function journal(){
    const active=game && !replay && (screen==='steer'||screen==='sight')
    const seen=available()
    const tiles=node('div','','specimens')
    const strip=node('div','','chapters')
    for(const type of sights) {
      const allowed=!active || game.state().available.includes(type)
      const follow=()=>{
        if(active)hint(type,journal,screen==='sight')
        else beginCrossing(routes.story(0),[],0,null,type)
      }
      tiles.append(fieldGuide(type,seen.includes(type),allowed,follow))
    }
    for(const [i,part] of chapters.entries()){
      if(i>progress.chapters)break
      const b=subtle((i+1)+' · '+part.title,()=>letter(routes.story(i)))
      strip.append(b)
    }
    if(progress.chapters===3)strip.append(subtle('Visit the sisters',ending))
    const info=label(saved?'Only chapters and the four finds are saved here.':
      !edition.keepFinds || progress.chapters || progress.sights ? 'Progress lasts until you leave this tab.':
      'Your travel book stays separate. You can collect all four finds on the first letter.')
    const choose=active?'Choose a wake for this crossing.':'Choose a wake to try on the first crossing.'
    /** @type {HTMLElement[]} */
    const items=[label(seen.length+' of 4 found · '+choose),tiles]
    if(goal && screen==='steer')items.push(subtle('Sail without a target',()=>{goal='';mark();dismiss()}))
    if(screen!=='steer')items.push(strip)
    items.push(info,action('Back',dismiss))
    book.show('The wake book',dismiss,...items)
  }
  on('field-notes',journal)

  function reveal(){
    const state=game.state()
    if(!replay)saveStars(0,bit(state.sight))
    say('observed',spec.route)
    say('sighting',finds[state.sight].name)
    say('answer',replay?'Sail it yourself':'Read reply')
    display('sight')
    motionLabel()
    focus('answer')
  }
  on('watch-again',()=>{
    if(replay)beginCrossing(spec,list,stop,replay)
    else stage.replay()
  })
  on('answer',()=>{
    if(replay) {beginCrossing(spec,list,stop);return}
    const tale=spec.kind==='story'
    const last=stop+1>=list.length
    if(tale)saveStars(spec.chapter+1,0)
    const caption=tale ? (spec.chapter===2?'Knock on the wall':'Next letter')
      :spec.kind==='twins'?'Another pair':last?'Listening Post':'Next postcard'
    const next=()=>{
      if(tale) {
        if(spec.chapter===2)ending()
        else letter(routes.story(spec.chapter+1))
      }else if(spec.kind==='twins')another()
      else if(last)leave()
      else letter(fromCard(index,list[stop+1]),list,stop+1)
    }
    const from=tale?spec.route:spec.title
    book.show('A reply from the far shore',dismiss,label(from),reply(spec),
      row(action(caption,next),subtle('Try a different wake',journal)),subtle('Harbour',cover))
    music.cue('paper')
  })
  on('print-view',()=>{
    const play=game.state()
    const card=spec.kind==='card'
    const canvas=photo(spec,play,960,540)
    canvas.className='souvenir'
    canvas.setAttribute('aria-label',finds[play.sight].name+' under the two routes you sailed')
    function sendSound(){
      try {
        const wave=sendCourse(canvas,spec.record,play.course)
        save(new Blob([wave],{type:'audio/wav'}),'Two Knocks - Crossing.wav')
        desc.textContent='Look in Downloads. At the Listening Post, choose Receive and open the WAV to watch the crossing.'
      }catch{desc.textContent='This sound didn’t come through clearly. Try a picture instead.'}
    }
    const picture=(w,h)=>saveImage(photo(spec,play,w,h),'Two Knocks - '+finds[play.sight].name)
    const desc=text('The picture has no printed place or date. The stars trace your exact route.')
    /** @type {HTMLElement[]} */
    const items=[canvas,desc,row(action('Wide · PNG',()=>picture(1920,1080)),action('Phone · PNG',()=>picture(1080,1920)))]
    if(card)items.push(text('A radio WAV carries the picture, both boats’ moves and the unencrypted postcard, including the place and any date. Open it with Receive.'),
      subtle('Save crossing as radio WAV',sendSound))
    if(spec.record)items.push(subtle('Keep watch with this crossing',()=>desk.watch([],spec,play,hidden)))
    items.push(subtle('Back to the water',dismiss))
    book.show('Keep the moment',dismiss,...items)
  })

  function ending(){
    game=replay=null
    list=[]
    tapped=0
    display('rooms')
    say('awake','Two knocks meant “Are you awake?”')
    say('knock','Knock once')
    control('knock').setAttribute('aria-disabled','false')
    focus('knock')
  }
  function answer(count){
    const words=['','One knock back.','A second…','Three. “Well, you are now.”']
    say('awake',words[count])
    if(count===3){
      say('knock','Open the book')
      control('knock').setAttribute('aria-disabled','false')
    }
  }
  function knock(){
    if(control('knock').getAttribute('aria-disabled')==='true')return
    if(tapped<2) {
      tapped++
      music.cue('knock')
      say('awake',tapped===1?'Once more, Captain.':'June keeps her finger on the page.')
      say('knock',tapped===1?'Knock again':'Listening…')
      if(tapped===2)control('knock').setAttribute('aria-disabled','true')
      el('tap-wall').hidden=tapped===2
      stage.knock(tapped)
    }else if(tapped===2) {
      tapped++
      stage.knock(tapped)
      music.cue('paper')
      say('awake','“Chapter eight,” said June.  “Seven,” said Bea.')
      say('knock','Turn back a page')
    }else if(tapped===3){
      tapped++
      say('awake','“You were asleep.”  “I was resting my eyes.”')
      say('knock','Good night')
    }else {
      book.show('Both letters delivered',dismiss,label('Home, KS   ↔   Home, WA'),
        text('For the record, Captain, it was chapter seven. I kept my paw on it.'),
        node('p','Fig, aboard Moth','signature'),
        row(action('Back to the harbour',cover),subtle('Stay a little longer',dismiss)),
        subtle('Take the night watch',()=>desk.watch([],null,null,hidden)),
        subtle('Keep this page',()=>{
          const view=el('bay',HTMLCanvasElement)
          saveImage(keepsake(view.width/view.height<750/900),'Two Knocks - Good night')
        }))
    }
  }
  on('knock',knock)
  on('tap-wall',()=>{if(tapped<2){knock();focus('knock')}})

  function open(trip,backTo,paused,received=null) {
    if(modal.open)return
    origin=document.activeElement
    returnTo=backTo
    title=document.title
    document.title='Two Knocks · Night Mail'
    const previous=edition.loadFinds?.()
    progress=remember(progress,previous)
    saved=Boolean(previous && previous.chapters===progress.chapters && previous.sights===progress.sights)
    hidden=paused || media.matches
    try {
      modal.showModal()
      desk.changed()
      music.setEnabled(false)
      soundLabel()
      motionLabel()
      stage.start(hidden)
      cover()
      if(trip.length)letter(fromCard(index,trip[0]),trip,0,received)
    }catch(err) {
      leave()
      throw err
    }
  }
  return {open,sync:stage.sync}
}
