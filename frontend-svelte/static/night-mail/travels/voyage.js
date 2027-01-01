'use strict';
let deck=null,paintRiver,coverPlate
const dialError=v=>Math.abs(v.dial-passageDial(v,deck.seed))
const aboard=()=>stage==='sail'&&deck&&trip&&night
const bearings=['far buoy','middle buoy','near buoy']
function leaveBoat(){
 ++mediaTicket
 if(deck?.bitmap)deck.bitmap.close()
 deck=null;coverPlate=null
 $('helm').hidden=$('drawer').hidden=true
 $('glass').classList.remove('crossing','resting')
 $('hint').hidden=false
 view.setAttribute('aria-label',named('Fig at a window with the calculated sky chart'))
}
function boatCover(){
 const old=voyageAt(trip,night),waiting=old?signalsFor(trip,trip.night).find(r=>r.id===old.record):unfiled(),port=old?.port??(waiting?signalRoute(waiting).port:archivePort(trip,night))
 const seed=passageSeed(trip,night)
 coverPlate={x:old?.x??500,seed,lane:old?.lane??1,month:+night.date.slice(5,7),cargo:paperTrail(trip).filter(a=>a.stamped).length}
 soundButton();put('sceneTag','Moth · Illustrated river')
 put('stage',(night.lore?'✦  ':'')+nightLabel(trip)+'  /  '+(old?'In progress':waiting?'Receiver mail':'Story crossing'))
 put('title',old?'Moth is where you left her.':waiting?signalTitle(waiting):quays[port].card)
 const note=firstCrossing(trip,night)?'A blank envelope, one small paw print. Fig is waiting by the cabin radio.':'Fig has the mail aboard. Tune the cabin radio, take the helm and find a landing by its sound.'
 put('prompt',old?'Your heading, finds and clues are in the boat log.':waiting?'From your own receiver, '+receiverTime(waiting,trip)+'. Bring it aboard to shape the crossing.':note+(night.lore?' A marked sky is waiting above the river.':''))
 put('source',waiting?'Your receiver · '+frequencyLabel(waiting.frequency):'Story radio · '+(night.lore?night.lore.title:'Calculated sky'))
 put('next',old?'Resume crossing':'Board Moth')
 put('hint',mix.muted?'Play with sound':'Play silently')
 view.setAttribute('aria-label',named('Moth, a red postal boat, with Fig on board at '+night.p.name))
}
function board(write=true,r=undefined){
 if(!trip||!eligible(trip)||!night)return
 const old=voyageAt(trip,night),pending=old&&old.step!=='sent'
 const reels=signalsFor(trip,trip.night)
 const existing=reels.find(a=>a.id===old?.record)
 if(r===undefined)r=pending?existing:unfiled()||existing||reels[0]||null
 if(r&&!reels.some(a=>a.id===r.id))return
 if(pending&&r&&old.record!==r.id&&old.step!=='dial'&&!confirm('Start a new route from this recording? This replaces the unfinished crossing for this night. Your collected finds and letters stay in the book.'))return
 const resume=pending&&(!r||old.record===r.id)
 const v=resume?old:newCrossing(trip,night,r,old)
 // Keep a temporarily unavailable reel's identity during reconnect or relinking.
 // Never silently substitute another recording from the same night.
 quiet();pauseMusic();leaveBoat()
 stage='sail';currentSignal=r||null;soundButton()
 if(!trip.voyages)trip.voyages={}
 trip.voyages[night.date]=v
 const seed=passageSeed(trip,night),goal=machineGoal(v.port,seed)
 deck={v,seed,goal,ticket:ticketOf(night),record:r,lights:lightPrint(r),stars:skyPattern(night),quay:null,x:v.x,depth:v.lane/2,target:null,
  last:0,saved:performance.now(),velocity:0,pulse:-9999,lamps:v.flags&4&&Math.abs(v.x-quays[v.port].x)<19&&bellGap(v,v.lane)>0?1:0,rest:false,dirty:true,
  month:+night.date.slice(5,7),cargo:paperTrail(trip).filter(a=>a.stamped).length}
 if(v.step==='works'&&!nudgeMachine(v.port,v.press,goal))v.press=startMachine(v.port,seed)
 $('post').hidden=$('signalSheet').hidden=$('tune').hidden=true
 $('glass').classList.add('crossing');$('helm').hidden=false
 $('routeStops').replaceChildren(...quays.map((q,i)=>{
  const el=btn('',()=>steer(i))
  el.setAttribute('aria-label',q.label)
  el.append(tag('span',q.label,'longStop'),tag('span',['Mill','Rail','Shed','Post','Locks','Light','Dome'][i],'shortStop'))
  return el
 }))
 const choices=Array.from($('lanes').children)
 choices.forEach((el,i)=>el.onclick=()=>lane(i))
 sailPanel()
 if(write){saveNow();riverCue('paper');showDeck()}
 if(['dial','paper'].includes(v.step)&&(v.flags&2)&&r?.mode==='picture')pictureAboard()
}
function showDeck(){
 const box=$('glass').getBoundingClientRect()
 if(box.top<0||box.top>100)window.scrollBy({top:box.top-6,behavior:reduce?'instant':'smooth'})
}
function boatResize(){
 if(!night||!view.clientWidth||!view.clientHeight)return
 const W=view.clientWidth,H=view.clientHeight,d=Math.min(2,devicePixelRatio||1)
 scene={W,H,d}
 if(deck&&deck.v.step!=='river'){
  view.width=Math.round(W*d);view.height=Math.round(H*d)
 }
 boatFrame(performance.now(),true)
}
function boatFrame(now,force=false){
 const s=deck||coverPlate
 if(!s||!scene)return
 const paused=!active||!!document.querySelectorAll('dialog[open]').length
 if(paused){if(deck){deck.last=0;releaseTiller()}if(!force)return}
 const v=deck?.v
 if(v){
  const dt=deck.last?clamp((now-deck.last)/1000,0,.15):0
  deck.last=paused?0:now
  if(!paused&&v.step==='river')sailTick(dt,now)
  if(!paused&&!clipNode&&(v.step==='river'||v.step==='dial'&&!(v.flags&2))){
   riverSound(Math.abs(deck.velocity)/75,v.step==='dial'?clamp(dialError(v)/32):null,deck.rest,deck.seed)
  }
  if(reduce&&!force&&!deck.dirty)return
  deck.dirty=false
  if(v.step!=='river'){belowDeck(v,now);return}
 }else if(reduce&&!force)return
 if(!paintRiver)paintRiver=riverKit.river(view)
 const elapsed=(now-s.pulse)/1000
 const lamps=s.lamps||0
 const gap=v?bellGap(v,v.lane):0
 const point=lamps&&elapsed>gap?1:0
 paintRiver({width:scene.W,height:scene.H,dpr:scene.d,time:reduce?0:now/1000,
  x:s.x,depth:v?s.depth:s.lane/2,velocity:s.velocity||0,seed:s.seed,month:s.month,
  stops:quays,cargo:Math.min(4,s.cargo),arrived:!!s.rest&&!!s.quay,
  signal:s.lights,landing:quays[v?.port]?.x,resting:s.rest,moonData:night.a,light:!!(v?.flags&8),pulse:reduce||elapsed>gap+.93?99:lamps&&elapsed>gap?elapsed-gap:elapsed,lamps:reduce?lamps:point})
 if(s.rest)restBeside(now)
}
function stageBoat(step){
 quiet();++mediaTicket;deck.v.step=step;deck.dirty=true;deck.rest=false
 $('glass').classList.remove('resting')
 sailPanel();saveNow();showDeck()
 if(step==='paper'&&deck.record?.mode==='picture')pictureAboard()
}
function panelText(title,prompt,next,other=''){
 put('title',title);put('prompt',prompt)
 $('next').disabled=false;put('next',next)
 $('hint').hidden=!other;put('hint',other)
 view.setAttribute('aria-label',named(title+'. '+prompt))
}
function sailPanel(){
 if(!aboard())return
 const {v,record:r}=deck
 const dial=v.step==='dial',route=v.step==='river',works=v.step==='works',chart=v.step==='sky',paper=v.step==='paper'
 const tuned=dial&&!!(v.flags&2)
 put('stage',nightLabel(trip)+'   /   '+({dial:'In the cabin',river:'At the helm',works:'Ashore',sky:'The night chart',paper:'A letter for you'})[v.step])
 put('sceneTag',dial?r?'Your receiver · Replay':'Story radio · Fiction':route?'Illustrated river':works?quays[v.port].label:chart?'Calculated sky':'Moth · Post')
 put('source',r?frequencyLabel(r.frequency)+' · '+receiverTime(r,trip):v.record?'Selected reel unavailable · Story clues only':'Story crossing · No receiver recording')
 put('tip','')
 $('help').hidden=paper||route&&!!(v.flags&16)
 $('mail').hidden=!route||!(v.flags&16)
 $('echo').hidden=true
 $('light').hidden=$('routeStrip').hidden=$('steer').hidden=$('rest').hidden=$('bell').hidden=!route
 $('workbench').hidden=!chart&&(!dial||tuned)
 $('levers').hidden=!works
 $('cast').hidden=!route&&!works
 $('tape').hidden=!dial||!signalsFor(trip,trip.night).length
 put('tape','Choose reel')
 if(dial){
  if(!tuned){
   panelText(r?'A reel from '+night.p.name:firstCrossing(trip,night)?'The envelope is blank.':'Something under the static.',r?'Turn the memory dial until the hiss clears. You’re replaying a signal you kept on this trip.':'Turn the dial until the static fades and the meter fills. This is a story clue from the boat’s radio.','Open the reel')
   setWheel(100,v.dial,'Cabin radio tuning')
  }else if(r){
   const route=signalRoute(r)
   const details='Its '+route.what+' was at '+route.position+'. That puts the mail in the '+['first','middle','last'][route.berth]+' third. '+quays[v.port].clue
   panelText(signalTitle(r),details,'Take the helm',r.mode==='weather'?'Play forecast':'Inspect recording')
   put('tip',signalEvidence(r)+' '+lightMeaning(r))
  }else{
   panelText('A note from the night clerk',messageFor(v),'Take the helm',v.port===0?'Hear the whistle':'Read it again')
  }
 }else if(route){
  describeWater()
 }else if(works){
  const m=machines[v.port]
  $('levers').replaceChildren(...m.buttons.map((name,i)=>btn(name,()=>workLever(i))))
  panelText(m.name,m.rule,m.finish,'Reset')
  machineReadout()
 }else if(chart){
  panelText('Hold it to the sky.',machines[v.port].win+' Turn the paper until the three holes frame the gold stars.','Look through')
  setWheel(23,v.turn,'Rotate the paper over the star chart')
  put('source',clockLabel(night,trip)+' · '+(night.day?'Daylight star positions':'Calculated star positions'))
 }else{
  const row=paperTrail(trip),index=row.findIndex(s=>s.current)
  const note=row.length>1?'Window '+(index+1)+' of '+row.length+' in this trip. '+(index<row.length-1?'The next pane belongs to '+row[index+1].label+'.':'This is the last pane of the trip.'):'A single window with the shape of this night pressed into it.'
  panelText(night.lore?'✦ '+night.lore.title:'The watermark appears.',note+' '+(night.lore?night.lore.fact:'Through the paper you saw '+deck.stars.map(s=>s.name).join(', ')+'.'),'Open the letter','Stay on the river')
 }
 boatResize()
}
function messageFor(v){
 if(v.port===0)return '“West of the sorting office, a train calls twice. One place sends back the very same whistle. Follow the echo, then ring your bell.”'
 if(v.port===1)return '“On the back of the envelope, draw my two arches. The train sounds different under each one.”'
 return '“'+quays[v.port].clue+' Approach from the '+(v.port<3?'post office to the east':'post office to the west')+'. Ring once when you get there.”'
}
function setWheel(max,val,label){
 const el=$('wheel')
 el.max=String(max);el.value=String(val);el.setAttribute('aria-label',label)
 wheelReadout()
}
function wheelReadout(){
 const v=deck.v
 const score=Math.round(100*clamp(1-Math.max(0,dialError(v)-2)/48))
 const angle=paperGap(v,deck.seed)
 const offset=Math.min(angle,24-angle)
 const alignment=offset===0?'Three stars aligned':offset<=2?'A sliver of light':offset<=5?'Getting closer':'Turn the paper'
 const reading=v.step==='dial'?(dialError(v)<=2?'Reel clear · 100%':v.dial+' · Clarity '+score+'%'):v.turn*15+'° · '+alignment
 $('wheel').setAttribute('aria-valuetext',reading);put('reading',reading)
}
function turnWheel(amount){
 const el=$('wheel')
 if(!aboard()||$('workbench').hidden)return
 const v=deck.v
 const key=v.step==='dial'?'dial':'turn'
 const raw=amount===0?Number(el.value):v[key]+amount
 v[key]=v.step==='dial'?clamp(raw,0,100):(raw+24)%24
 el.value=String(v[key])
 if(amount)riverCue('click')
 wheelReadout();deck.dirty=true
 put('tip','')
 if(amount)saveNow()
}
function lane(i){
 if(!aboard()||deck.v.step!=='river')return
 if(deck.v.lane===i)return
 deck.v.lane=i;deck.dirty=true;deck.lamps=0;deck.pulse=-9999
 deck.v.flags&=~4
 put('tip','')
 if(reduce)deck.depth=i/2
 if(!deck.target)describeWater()
 else showLane()
 riverCue('click');saveNow()
}
function showLane(){
 const {v}=deck
 Array.from($('lanes').children).forEach((b,i)=>b.setAttribute('aria-pressed',String(i===v.lane)))
 for(const [i,node] of Array.from($('routeStops').children).entries()){
  node.classList.toggle('visited',!!(v.visits&(1<<i)))
  node.classList.toggle('current',deck.quay===quays[i])
 }
 $('west').disabled=deck.x<=quays[0].x
 $('east').disabled=deck.x>=quays.at(-1).x
 $('glass').classList.toggle('resting',deck.rest)
 $('rest').hidden=deck.rest
 $('mail').hidden=!(v.flags&16)||!deck.target&&!deck.rest&&(!deck.quay||!!(v.visits&(1<<quays.indexOf(deck.quay))))
 $('light').setAttribute('aria-pressed',String(!!(v.flags&8)))
 $('echo').hidden=!(v.flags&4)||!!deck.target||deck.rest||!deck.quay||!!(v.flags&16)
 $('bell').disabled=!deck.quay||!!deck.target||!!(v.flags&16)
 put('rest','Rest with Fig')
 locateBoat()
}
function locateBoat(){
 $('here').style.left=(100*(.5+(deck.x-56)/148)/7)+'%'
}
function turnBoat(direction){
 if(!aboard())return
 const list=direction<0?quays.slice().reverse():quays
 const dest=list.find(q=>(q.x-deck.x)*direction>1)
 if(dest)steer(quays.indexOf(dest))
}
function steer(i){
 if(!aboard()||deck.v.step!=='river'||!quays[i])return
 const q=quays[i]
 if(q===deck.quay&&!deck.target){arrive();return}
 deck.target=q;deck.quay=null;deck.rest=false;deck.pulse=-9999
 deck.v.flags&=~4;deck.lamps=0;deck.dirty=true
 put('tip','')
 if(reduce){deck.x=q.x;arrive();return}
 panelText('Under way to '+q.label,'Tap a landing to change course. Hold either side of the river to steer by hand.','Cut the motor')
 showLane()
}
function holdTiller(direction){
 if(!aboard()||deck.v.step!=='river'||reduce||!active||document.querySelectorAll('dialog[open]').length)return
 const s=deck,edge=direction<0?quays[0].x:quays.at(-1).x
 if(s.x===edge&&!s.target)return
 s.target={x:edge,manual:direction}
 s.quay=null;s.rest=false;s.pulse=-9999;s.lamps=0;s.dirty=true
 s.v.flags&=~4
 put('tip','')
 panelText(direction<0?'Steering west':'Steering east','Let go to coast. You can tap a place on the chart to come alongside.','Cut the motor')
 showLane()
}
function releaseTiller(){
 const s=deck
 if(!s?.target?.manual)return
 // Travel a short distance under the remaining momentum, then settle.
 const x=clamp(s.x+s.velocity*Math.abs(s.velocity)/(2*132),quays[0].x,quays.at(-1).x)
 s.target={x,coasting:true}
}
function sailTick(dt,now){
 const s=deck
 s.depth+=clamp(s.v.lane/2-s.depth,-dt*1.4,dt*1.4)
 if(!s.target)return
 const remaining=s.target.x-s.x
 const wanted=Math.sign(remaining)*Math.min(75,Math.sqrt(2*132*Math.abs(remaining)))
 s.velocity+=clamp(wanted-s.velocity,-dt*165,dt*165)
 const travel=s.velocity*dt
 if(Math.abs(remaining)<1||Math.sign(travel)===Math.sign(remaining)&&Math.abs(travel)>=Math.abs(remaining)){
  s.x=s.target.x;arrive();return
 }
 s.x=clamp(s.x+travel,quays[0].x,quays.at(-1).x)
 s.v.x=Math.round(s.x)
 locateBoat()
 if(now-s.saved>3000){s.saved=now;saveNow()}
}
function arrive(rest=false){
 const s=deck
 s.target=null;s.velocity=0;s.v.x=Math.round(s.x);s.dirty=true;s.rest=rest
 if(rest){s.restStart=performance.now();s.v.flags|=1;riverCue('purr')}
 describeWater(true)
 saveNow()
}
function describeWater(landing=false){
 const s=deck,v=s.v,near=nearestQuay(s.x)
 s.quay=Math.abs(near.x-s.x)<19?near:null
 const q=s.quay,k=quays.indexOf(q)
 let prompt
 if(s.rest){
  panelText('The engine falls quiet.','Fig rests his chin across your wrist. For as long as you sit here, the current can wait.','Back to the helm')
  put('tip','This moment goes in the letter.')
 }else if(v.flags&16){
  const found=q&&!(v.visits&(1<<k))
  panelText(q?.label||'On the way home',found?q.clue||'A fresh envelope lies on the post office steps.':'The letter is safely aboard. You can stay out for as long as you like.',found?'Look around':'Back to the letter')
 }else if(!q){
  panelText('Between landings','The river carries the sound of the banks. Tap a place on the chart or hold either side of the river to steer by hand.','Read the clue')
 }else{
  const first=v.port===0
  const visited=!!(v.visits&(1<<k))
  if(k===3){
   prompt=first?'Start west. Tap a stop or hold the left side of the river to steer. Where does the train sound the same twice?':'Your clue points '+compassBank(v)+'. Pick a landing on the chart or use West and East.'
  }else if(first&&k===1)prompt='Two trains, one high and one low. A corner of paper flutters under the nearer track.'
  else if(first&&k===0)prompt='One whistle. Then the same note comes back softer, like its reflection in the water.'
  else prompt=quays[k].clue+' There might be something tucked away here.'
  if(first&&[0,1].includes(k)&&landing){
   if(k===1)riverCue('crossing',2,.72)
   else hearMail()
  }
  if(deck.record&&v.port===k)prompt=lightMeaning(deck.record)+' Try the bell.'
  if(visited)prompt=q.detail
  if(v.flags&4)prompt=echoNote()
  const action=v.flags&4?'Moor here':visited?'Read the clue':'Look around'
  panelText(q.label,prompt,action,v.flags&4?'Replay mail call':first&&[0,1].includes(k)?'Replay whistle':'')
 }
 if(q&&!s.rest&&v.flags&8&&!(v.visits&(1<<k))&&!(v.flags&4))put('tip','In the searchlight · '+q.find)
 showLane()
}
function echoNote(){
 const {v,quay:q}=deck
 if(!q)return ''
 const call=bellGap(v,v.berth),answer=q===quays[v.port]?bellGap(v,v.lane):0
 echoTrace($('callStrip'),call,'#ffc687')
 echoTrace($('bellStrip'),answer,'#9be9e2')
 const description=d=>d?'a quieter echo '+d.toFixed(2)+' seconds later':'no echo'
 $('echo').setAttribute('aria-label','Story timing. Mail call, '+description(call)+'. Bell, '+description(answer)+'.')
 return 'Compare the gaps between sounds. Try another buoy and ring again, or moor when you’re ready.'
}
function bellGap(v,lane){
 // The near dock opens onto the river on the very first run.
 return v.port===0&&v.berth===1&&lane===2?0:[.27,.72,1.14][lane]
}
function echoTrace(el,gap,col){
 const g=el.getContext('2d')
 g.clearRect(0,0,760,42)
 for(let i=0;i<13;i++)line(g,'#46647566',2,[24+i*52,1,24+i*52,41])
 line(g,'#709398',1,[0,21,760,21])
 // Two schematic pulses at the same times as the story foley, never RF data.
 for(const at of (gap?[0,gap]:[0]))for(let i=0;i<25;i++){
  const h=(at?13:20)*Math.exp(-i/12)*(.76+.24*Math.cos(i*1.88))
  round(g,24+520*at+i*4,21-h,3,2*h,1,col)
 }
}
function hearMail(){
 const v=deck.v
 riverCue(v.port===0?'train':'bell',v.port===0?2:1,bellGap(v,v.berth))
}
function ringBell(){
 if(!aboard()||!deck.quay||deck.target||deck.v.step!=='river'||deck.v.flags&16)return
 const {v,quay}=deck
 const gap=quay===quays[v.port]?bellGap(v,v.lane):0
 deck.lamps=gap?1:0;deck.pulse=performance.now();deck.dirty=true;deck.rest=false
 v.flags|=4
 riverCue('bell',gap?1:0,gap)
 describeWater()
 put('tip',gap?'Story timing · '+bearings[v.lane]:'Just one note over open water.')
 saveNow()
}
function dock(){
 const s=deck,v=s.v,q=s.quay,k=quays.indexOf(q)
 if(s.target){arrive();return}
 if(s.rest){s.rest=false;put('tip','');describeWater();return}
 if(v.flags&16&&(!q||v.visits&(1<<k))){returnToPaper();return}
 if(!q){showLog('clue');return}
 if(!(v.flags&4)||k!==v.port){
  if(v.visits&(1<<k)&&!(v.flags&4)){showLog('clue');return}
  v.visits|=1<<k;v.flags&=~4
  if(k===1)deck.ticket=ticketOf(night)
  s.lamps=0;s.dirty=true
  describeWater();riverCue('paper')
  put('tip','Kept in the boat log · '+q.find+'. '+(v.flags&16?'The letter is safely aboard.':k===v.port?'Ring your bell to call for the mail.':'The note points '+(quays[v.port].x>q.x?'east.':'west.')))
  saveNow();return
 }
 if(v.lane!==v.berth){
  put('tip','The hook slips off. Try the bell at a different buoy.')
  riverCue('click');return
 }
 stageBoat('works')
 riverCue('lock')
}
function machineReadout(){
 const {v,goal}=deck,k=machineKind(v.port)
 const parts=n=>k==='switch'?[1,2,4,8].map(bit=>n&bit?v.port===1?'bent':'on':v.port===1?'level':'off').join(' · '):k==='water'?String(n):cogs(n).map(x=>['low','center','high'][x]).join(' · ')
 const status='Now '+parts(v.press)+'   /   Aim for '+parts(goal)
 put('tip',status);view.setAttribute('aria-label',machines[v.port].name+'. '+status)
}
function workLever(i){
 if(!aboard()||deck.v.step!=='works')return
 const v=deck.v
 const prev=v.press
 v.press=wind(v.port,prev,i);deck.dirty=true
 if(prev===v.press){put('tip','The gate won’t go past the edge. Try the other valve.');return}
 riverCue(v.port===4?'lock':'click');machineReadout();saveNow()
}
function takeHint(){
 if(!aboard())return
 const {v,goal,seed}=deck
 let advice
 if(v.step==='dial'){
  const target=passageDial(v,seed)
  advice=v.flags&2?'Take the helm when you’re ready. Your clue stays in the log.':'Fig puts one paw by '+target+' on the tuning scale.'
 }else if(v.step==='river'){
  advice=deck.quay!==quays[v.port]?'Fig looks toward '+quays[v.port].label+'. Pick it on the river chart.':v.flags&4?'Fig leans over the '+bearings[v.berth]+'. Set your berth and moor.':'Fig taps the bell with his paw.'
 }else if(v.step==='works'){
  const step=nudgeMachine(v.port,v.press,goal)
  advice=step?.length?'He puts one paw on “'+machines[v.port].buttons[step[0]]+'”.':step?'Everything lines up. Try the brass handle.':'Reset this mechanism to try again.'
 }else{
  const n=paperGap(v,seed)
  advice=n?'Fig turns the paper '+(n<13?'left':'right')+' by '+Math.min(n,24-n)+' clicks.':'Fig is looking right through the paper.'
 }
 put('tip',advice)
}
async function pictureAboard(){
 const s=deck,r=s?.record,ticket=mediaTicket
 if(!r||r.mode!=='picture'||s.bitmap)return
 try{
  const bytes=await api('media',{id:r.id},{binary:true})
  const bitmap=await createImageBitmap(new Blob([bytes],{type:'image/png'}))
  if(ticket!==mediaTicket||s!==deck){bitmap.close();return}
  s.bitmap=bitmap;s.dirty=true
 }catch{
  if(ticket===mediaTicket&&deck===s)put('tip','The picture couldn’t load. Its signal levels are still here. Reopen the reel to try again.')
 }
}
async function listenAboard(){
 const s=deck,r=s?.record,ticket=mediaTicket
 if(!r||r.mode!=='weather')return
 if(clipNode||s.loading){++mediaTicket;stopClip();s.loading=false;put('hint','Play forecast');return}
 if(mix.muted||!mix.receiver||!audioReady()){put('tip','Turn on audio and raise Receiver audio to hear the forecast you kept.');return}
 s.loading=true;put('hint','Cancel playback')
 const before=clipSerial
 const same=()=>deck===s&&ticket===mediaTicket&&active&&!mix.muted&&!document.querySelectorAll('dialog[open]').length
 const done=()=>{if(deck===s&&ticket===mediaTicket&&s.v.step==='dial')put('hint','Play forecast')}
 try{
  const bytes=await api('media',{id:r.id},{binary:true})
  if(clipSerial!==before||!same()){done();return}
  if(await playClip(bytes,done)){
   if(same())put('hint','Stop forecast')
  }else done()
 }catch{if(same())put('tip','Couldn’t play this recording. The original is still saved.');done()}
 finally{if(ticket===mediaTicket)s.loading=false}
}
function nextAboard(){
 if(!aboard()||!eligible(trip))return
 const {v,goal,record:r}=deck
 if(v.step==='dial'){
  if(v.flags&2){stageBoat('river');return}
  if(dialError(v)>2){
   put('tip',v.dial<passageDial(v,deck.seed)?'The reel is still faint. Turn a little to the right.':'A little too far. Ease left until it clears.')
   return
  }
  stopRiverSound();v.flags|=2;sailPanel();saveNow()
  if(!r)hearMail()
  else if(r.mode==='picture')pictureAboard()
  else if(r.mode==='weather'&&sound&&!mix.muted&&mix.receiver)listenAboard()
 }else if(v.step==='river')dock()
 else if(v.step==='works'){
  if(v.press!==goal){
   put('tip','The handle catches. Try moving another '+(v.port===4?'valve.':'pair.'))
   return
  }
  stageBoat('sky');riverCue('paper')
 }else if(v.step==='sky'){
  const delta=paperGap(v,deck.seed)
  if(delta){put('tip','A little light is still caught under the paper. Turn it '+(delta<13?'left.':'right.'));return}
  stageBoat('paper');riverCue('paper')
 }else{
  if(r&&signalsFor(trip,trip.night).some(a=>a.id===r.id)&&!bookMarks.includes(r.id))bookMarks.push(r.id)
  v.step='sent';finish()
 }
}
function otherAboard(){
 if(!aboard())return
 const {v,record:r}=deck
 if(v.step==='works'){
  v.press=startMachine(v.port,deck.seed);deck.dirty=true;riverCue('click');machineReadout();saveNow()
 }else if(v.step==='paper'){
  v.flags=(v.flags|16)&~4;deck.lamps=0;deck.pulse=-9999
  stageBoat('river')
 }else if(v.step==='river'&&v.flags&4)hearMail()
 else if(v.step==='river'){
  if(deck.quay===quays[1])riverCue('crossing',2,.72)
  else hearMail()
 }
 else if(r?.mode==='weather')listenAboard()
 else if(r){if(r.mode==='picture')pictureAboard();showLog('record')}
 else if(v.port===0)hearMail()
 else showLog('clue')
}
function returnToPaper(){
 if(!aboard()||!(deck.v.flags&16))return
 deck.v.flags&=~16;deck.target=null;deck.velocity=0
 stageBoat('paper')
}
function switchLight(){
 if(!aboard()||deck.v.step!=='river')return
 deck.v.flags^=8;deck.dirty=true
 put('tip','');riverCue('click')
 if(!deck.target)describeWater()
 else showLane()
 saveNow()
}
function showLog(kind){
 if(!trip||!night)return
 quiet()
 const v=deck?.v||voyageAt(trip,night)
 const r=deck?.record
 const out=$('logBody')
 out.replaceChildren()
 put('cabinetTitle',kind==='reels'?'The reel shelf':kind==='clue'?'In the envelope':kind==='record'?'From your receiver':'Moth’s log')
 const text=msg=>out.append(tag('p',msg))
 if(kind==='reels'){
  text('Choose the material for this crossing. Tuning here replays a memory. Your receiver keeps listening on its own.')
  const choose=a=>{
   $('cabinet').close()
   if(a?.id===r?.id)return
   if(!a){
    const next=newCrossing(trip,night,null,v)
    trip.voyages[night.date]=next
   }
   board(true,a)
  }
  const select=btn('Story reel · No recording',()=>choose(null),'reel')
  out.append(select)
  for(const item of signalsFor(trip,trip.night)){
   out.append(btn(signalTitle(item)+' · '+receiverTime(item,trip),()=>choose(item),'reel'))
  }
 }else if(kind==='clue'||kind==='record'){
  if(!v)return
  if(r){
   text(signalTitle(r)+' · '+frequencyLabel(r.frequency))
   text(receiverTime(r,trip)+' · '+signalEvidence(r))
   const route=signalRoute(r)
   const canvas=tag('canvas')
   canvas.width=900;canvas.height=146
   canvas.setAttribute('aria-label','Recorded levels or message counts by second')
   drawBins(canvas,r.bins,1,r.mode)
   out.append(canvas)
   text(lightMeaning(r)+' The lights are a drawing, not a route or a transmitter location.')
   text('The first '+route.what+' is in '+route.position+'. The first third of the strip corresponds to the far buoy, the middle third to the middle buoy and the last third to the near buoy. This is a game rule, not a location estimate.')
   if(altitudeCaption(r))text(altitudeCaption(r))
   const link=sharedMinute(r,trip)
   if(link)text('✦ '+link.caption)
  }
  text(r?'The clerk’s note · '+quays[v.port].clue:'Story reel · '+messageFor(v))
  text('Ring at each buoy. Match the time between the call and its echo by ear or compare the traces. The mail call and Moth’s bell are story sounds.')
 }else{
  text('The post boat follows the towns in your itinerary. Sail a crossing to light its window. The river and its buildings are imagined.')
  for(const item of paperTrail(trip)){
   const row=tag('div','','logLine'+(item.current?' current':''))
   row.append(tag('span',item.stamped?'✦':'·','cut'+(item.stamped?' lit':'')),tag('span',item.label+(item.current?' · Here':'')))
   out.append(row)
  }
  const finds=new Map()
  for(const stay of stays.filter(s=>!s.skip))for(const [day,leg] of Object.entries(stay.voyages||{})){
   if(day<stay.a||(stay.z===stay.a?day!==stay.a:day>=stay.z))continue
   for(const q of souvenirs(leg))if(!finds.has(q))finds.set(q,locations.get(stay.site).name+' · '+dayName(day))
  }
  text('In the chart drawer')
  if(finds.has(quays[1])){
   const ticket=tag('canvas')
   ticket.width=640;ticket.height=205
   ticket.setAttribute('aria-label','A punched train ticket from '+finds.get(quays[1]))
   const g=ticket.getContext('2d')
   g.translate(320,102);g.scale(2.8,2.8)
   brassTicket(g,finds.get(quays[1]).split(' · ')[0])
   out.append(ticket)
  }
  if(!finds.size)text('Look around other landings as you go. There’s room for anything you bring back.')
  for(const [q,from] of finds)out.append(tag('p',q.find+' · '+from,'stampLine'))
  if(v&&v.step!=='sent'&&trip.done)out.append(btn('Reread the letter',()=>{$('cabinet').close();finish(false);saveNow()}))
 }
 $('cabinet').showModal()
}
function showPrint(){
 const v=printOf(voyageAt(trip,night))
 const label=$('boatStory')
 label.hidden=!v
 if(!label.hidden){
  const items=souvenirs(v).map(q=>q.find)
  label.replaceChildren(tag('span','Moth  ·  '+quays[v.port].label+'  ·  '+lanes[v.berth]+' berth'+(items.length?'  /  '+items.join(', '):'')))
 }
}
$('wheel').oninput=()=>turnWheel(0)
$('wheel').onchange=()=>saveNow()
$('turnLeft').onclick=()=>turnWheel(-1)
$('turnRight').onclick=()=>turnWheel(1)
$('west').onclick=()=>turnBoat(-1)
$('east').onclick=()=>turnBoat(1)
$('bell').onclick=ringBell
$('light').onclick=switchLight
$('mail').onclick=returnToPaper
$('help').onclick=takeHint
$('cast').onclick=()=>showLog('clue')
$('rest').onclick=()=>arrive(!deck.rest)
$('tape').onclick=()=>showLog('reels')
$('logBook').onclick=$('drawer').onclick=()=>showLog('log')
// A tap chooses the next landing. Holding the water takes over the rudder.
let tillerPointer=null,suppressTap=0
view.addEventListener('pointerdown',e=>{
 if(!aboard()||deck.v.step!=='river'||reduce||!e.isPrimary||e.button!==0)return
 const box=view.getBoundingClientRect()
 tillerPointer={id:e.pointerId,direction:e.clientX<box.left+box.width/2?-1:1,held:false}
 view.setPointerCapture(e.pointerId)
 const pointer=tillerPointer,prior=deck
 setTimeout(()=>{
  if(tillerPointer!==pointer||deck!==prior)return
  pointer.held=true;holdTiller(pointer.direction)
 },210)
})
function endTiller(e){
 if(e.pointerId!==tillerPointer?.id)return
 if(tillerPointer.held){suppressTap=performance.now()+400;releaseTiller()}
 tillerPointer=null
}
for(const type of ['pointerup','pointercancel','lostpointercapture'])view.addEventListener(type,endTiller)
addEventListener('blur',()=>{tillerPointer=null;releaseTiller()})
view.addEventListener('click',e=>{
 if(!aboard()||performance.now()<suppressTap)return
 const rect=view.getBoundingClientRect()
 const side=(e.clientX-rect.left)/rect.width
 const v=deck.v
 if(v.step==='river'&&deck.rest){tail=performance.now();riverCue('purr');deck.dirty=true}
 else if(v.step==='river')turnBoat(side<.5?-1:1)
 else if(v.step==='dial'&&!(v.flags&2)||v.step==='sky')turnWheel(side<.5?-1:1)
})
addEventListener('keydown',e=>{
 if(!aboard()||document.querySelectorAll('dialog[open]').length||e.altKey||e.ctrlKey||e.metaKey||e.target?.matches?.('input,textarea,select'))return
 const v=deck.v
 const action=v.step==='river'?{ArrowLeft:()=>turnBoat(-1),ArrowRight:()=>turnBoat(1),ArrowUp:()=>lane(Math.max(0,v.lane-1)),ArrowDown:()=>lane(Math.min(2,v.lane+1)),b:ringBell}:
  !$('workbench').hidden?{ArrowLeft:()=>turnWheel(-1),ArrowRight:()=>turnWheel(1)}:{}
 if(Object.hasOwn(action,e.key)){
  e.preventDefault()
  if(!e.repeat||v.step!=='river')action[e.key]()
  else if(!reduce&&['ArrowLeft','ArrowRight'].includes(e.key)&&!deck.target?.manual)holdTiller(e.key==='ArrowLeft'?-1:1)
 }
})
addEventListener('keyup',e=>{
 if(['ArrowLeft','ArrowRight'].includes(e.key))releaseTiller()
})
