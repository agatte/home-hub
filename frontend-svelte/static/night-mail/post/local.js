import { byJourney, calendar, channels, details } from './directory.js'
import { button, control, drawing, el, on, save, say } from './controls.js'
import { constellation, railway } from './railway.js'
import { nextHandle, route, switchbox } from './switchbox.js'
import { names, signalBoard, spacing } from './signal-board.js'

const letters = {
  water:'The lighthouse keeper sends a second beam for the little windows at the back. I sit there most nights.',
  rail:'The engineer tapped your rhythm on the glass with his wedding ring. The spoons answered.',
  sun:'I took the crooked line you sent and hung it up to dry. Look how it catches the light.',
  orbit:'We raced the station to the bridge. I told the engineer we came in a very good second.',
  air:'A pilot tipped one wing at our carriage. I tipped one ear. That seemed enough.',
  station:'There’s a voice on the hill that knows when the wind will change. I have whiskers for that.'
}

// An unlimited number of puzzles, one copy of the player's book and no
// new save state. Finishing the line draws the whole book in the sky.
export function midnightLocal(index,panel,desk,cards,start,back,letter=false) {
  const stops=byJourney(cards)
  const points=constellation(index,stops)
  const reduce=matchMedia('(prefers-reduced-motion: reduce)')
  const density=Math.min(2,window.devicePixelRatio||1)
  const render=railway(Math.min(1,.633*density))
  const active=panel.open('The Midnight Local','midnight-local',true)
  const room=el('on-the-line'), levers=el('levers')
  const board=el('board')
  const signal=drawing('wires'), scene=drawing('panorama')
  const depart=control('depart'), ask=control('switch-hint'), seat=control('take-seat')
  const panorama=el('panorama'), souvenir=control('capture-line')
  let stop=stops.indexOf(start), round=0, solved=0, moves=0
  let box=switchbox(start,0), mask=box.start, hint=-1, trace=-1
  let ride=false, auto=false, over=false, paused=!desk.moving()||reduce.matches
  let time=0, travel=0, frame=0, then=0
  const duration=11
  let sentAt=-2
  const current=()=>stops[stop]
  const last=()=>stop===stops.length-1
  const place=()=>index.get(current().site).label

  function paint() {
    const progress=over ? 1 : ride ? travel/duration : 0
    const reveal=over ? 1 : last() && ride ? Math.max(0,(progress-.78)/.22) : 0
    try {
      render(scene,current(),time,progress,ride||(!over && !depart.disabled),points,reveal)
      if(panorama.hidden){
        panorama.hidden=souvenir.disabled=false
        say('notice','')
      }
    }catch{
      // A new landscape needs fresh drawing space. Never show the new
      // place over the previous stop or let that picture be saved.
      paused=true
      cancelAnimationFrame(frame)
      frame=0
      panorama.hidden=souvenir.disabled=true
      say('rail-motion','Resume')
      say('notice','The view couldn’t be drawn. Choose Resume to try again or return to '+(letter?'the letter.':'Picture book.'))
    }
  }

  // The atlas stops its own loop while a modal is open. Keep only one
  // request alive, freeze elapsed time in hidden tabs and paint less at rest.
  function frameAt(now) {
    frame=0
    if(!active()||paused||document.hidden)return
    if(!then)then=now
    const movingMail=!ride && !over && time-sentAt<.86
    if(now-then >= (ride||movingMail?32:82)){
      const dt=Math.min(.15,(now-then)/1000)
      then=now
      time+=dt
      if(ride) {
        travel+=dt
        if(travel>=duration){ advance();return }
      }
      if(movingMail)arrange()
      paint()
    }
    if(!paused)frame=requestAnimationFrame(frameAt)
  }

  function wake() {
    cancelAnimationFrame(frame)
    frame=0
    then=0
    if(!active()||document.hidden)return
    say('rail-motion',paused?'Resume':'Pause')
    if(paused){
      sentAt=-2
      arrange()
    }
    paint()
    if(!paused)frame=requestAnimationFrame(frameAt)
  }

  function arrange(){
    if(!active()||ride||over)return
    const w=board.clientWidth, h=board.clientHeight
    if(!w||!h)return
    const {border,gap,y,pitch}=spacing(w,h,box.lines)
    if(signal.canvas.width!==Math.round(w*density)||signal.canvas.height!==Math.round(h*density)){
      signal.canvas.width=Math.round(w*density)
      signal.canvas.height=Math.round(h*density)
      signal.setTransform(density,0,0,density,0,0)
      signal.lineCap=signal.lineJoin='round'
    }
    for(const [i,b] of levers.querySelectorAll('button').entries()){
      const letter=i<4
      b.style.left=(letter?0:border+(i-4)*gap)+'px'
      b.style.width=(letter?border:gap)+'px'
      if(letter) {
        b.style.top=(y(i)-pitch*.5)+'px'
        b.style.height=pitch+'px'
      }
    }
    signalBoard(signal,w,h,box,mask,hint,trace,(time-sentAt)/.86)
  }

  function update(repaint=true){
    const order=route(box.lines,mask)
    const n=order.filter((v,i)=>v===box.goal[i]).length
    depart.disabled=n<4
    ask.disabled=n===4
    say('right-count',n+' / 4')
    if(hint>=0)say('route-advice','Fig puts a paw on switch '+(hint+1)+'.')
    else if(n===4){
      const best=nextHandle(box,box.start).remaining
      say('route-advice','All clear in '+moves+' moves.'+(moves===best?' Shortest route!':''))
    }else if(trace>=0) {
      const from=order.indexOf(trace)+1, to=box.goal.indexOf(trace)+1
      say('route-advice','The '+names[trace]+(from===to?' is home in row '+to+'.':' ends in row '+from+' and needs row '+to+'.'))
    }else say('route-advice','Match the four symbols. Tap a number to swap two paths.')
    const status=order.map((v,i)=>(i+1)+'. '+names[v]+(v===box.goal[i]?' matched':' needs '+names[box.goal[i]])).join('. ')
    say('where-mail',el('route-advice').textContent+' '+n+' of 4 matched. From the top, '+status+'.')
    for(const [i,b] of levers.querySelectorAll('button').entries()) {
      b.setAttribute('aria-pressed',String(i<4?trace===i:!!(mask & (1<<(i-4)))))
    }
    arrange()
    if(repaint)paint()
  }

  function install(){
    levers.replaceChildren()
    names.forEach((name,i)=>{
      const b=button('',()=>{
        trace=trace===i?-1:i
        if(!paused)sentAt=time
        hint=-1
        update()
      })
      b.setAttribute('aria-label','Trace the '+name+' from row '+(i+1)+' to row '+(box.goal.indexOf(i)+1))
      levers.append(b)
    })
    box.lines.forEach((row,i)=>{
      const b=button('',()=>{
        mask^=1<<i
        moves++
        if(!paused)sentAt=time
        hint=-1
        update()
      },'lever')
      b.setAttribute('aria-label','Switch '+(i+1)+', cross rows '+(row+1)+' and '+(row+2))
      levers.append(b)
    })
  }

  function show(focus=true) {
    if(paused&&ride&&!travel)travel=duration/2
    sentAt=-2
    say('notice','')
    const card=current(), atStation=!ride&&!over, sample=!desk.cards.length
    const meta=details(index,card)
    const count=stops.length
    const date=card.date?' · '+calendar(card.date):''
    say('next-town',over?'End of the line':place())
    say('station-date',over ? (solved?solved*4+' letters routed':'With Fig at the switches') :
      (sample?'Sample ':'Stop ')+(stop+1)+' / '+count+date)
    room.classList.toggle('riding',!atStation)
    scene.canvas.setAttribute('aria-label',over?'Your route drawn in stars over the train':
      'The night train '+(ride?'carries mail for ':'waits for a signal at ')+place())
    el('signal-box').hidden=!atStation
    el('stub').hidden=atStation
    ask.hidden=!atStation
    seat.hidden=over||(ride&&!auto)
    say('take-seat',auto?'Work switches':'Window seat')
    seat.title=auto?'Take over at this stop':'Ride the rest of the route with Fig at the switches'
    seat.setAttribute('aria-pressed',String(auto))
    souvenir.hidden=!over
    if(letter)say('print-return','Letter')
    say('depart',over?(letter?'Stamp my letter':'Go again'):ride?(last()?'See the stars':'Next stop'):'Send train')
    if(atStation){
      install()
      update(false)
    }else{
      depart.disabled=false
      if(over){
        say('line-stamp',count+(count===1?' stop':' stops')+' in the night sky')
        say('line-reading','No names or dates are printed. The shape of your route may reveal stops.')
        say('from-fig',count===1?'A single light is plenty to find you by.  — Fig':
          'I put your stops up there in order. Now I can follow you home.  — Fig')
      }else{
        say('line-stamp',channels[card.kind].label+' · '+meta.title)
        say('line-reading',(card.time!=null?'Reading · ':'')+meta.line)
        say('from-fig',letters[card.kind]+'  — Fig')
      }
    }
    if(focus){
      const target=atStation?levers.querySelector('.lever'):depart
      if(target instanceof HTMLElement)target.focus({preventScroll:true})
      el('window').scrollTop=0
    }
    wake()
  }

  function newBoard() {
    box=switchbox(current(),round)
    mask=box.start
    hint=trace=-1
    moves=0
  }

  function advance(){
    travel=0
    if(last()) {
      over=true
      ride=auto=false
    }else{
      stop++
      newBoard()
      ride=auto
    }
    show()
  }

  depart.onclick=()=>{
    if(over){
      if(letter){back(0,true);return}
      stop=solved=0
      over=false
      newBoard()
    }else if(ride){
      advance()
      return
    }else{
      if(nextHandle(box,mask).remaining)return
      solved++
      round++
      ride=true
    }
    show()
  }
  ask.onclick=()=>{
    hint=nextHandle(box,mask).lever
    trace=-1
    update()
  }
  seat.onclick=()=>{
    if(over||(ride&&!auto))return
    auto=!auto
    ride=auto
    travel=0
    show()
  }
  on('print-return',()=>back(cards.indexOf(current())))
  on('rail-motion',()=>{paused=!paused;wake()})
  souvenir.onclick=()=>{
    scene.canvas.toBlob(image=>{
      if(!active()||!over)return
      if(!image){say('notice','The scene could not be saved.');return}
      try {
        save(image,'Night Mail - Midnight Local.png')
        say('notice','Check Downloads for your night sky.')
      }catch{
        say('notice','The scene couldn’t be saved in this browser.')
      }
    },'image/png')
  }
  function preference(){
    if(reduce.matches){paused=true;wake()}
  }
  const resize=new ResizeObserver(arrange)
  panel.dispose(()=>{
    cancelAnimationFrame(frame)
    document.removeEventListener('visibilitychange',wake)
    reduce.removeEventListener('change',preference)
    resize.disconnect()
    scene.canvas.width=signal.canvas.width=1
  })
  document.addEventListener('visibilitychange',wake)
  reduce.addEventListener('change',preference)
  resize.observe(board)
  show(false)
}
