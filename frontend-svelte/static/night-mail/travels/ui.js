'use strict';
function sync(){
 if(!playing)put('play',playhead>0&&playhead<1?'Resume':'Replay')
 const n=night,m=marker(n,playhead),ready=onTarget(n,playhead)
 $('scrub').value=Math.round(playhead*1000)
 const dist=Math.round(m.range*.621371)
 const pos=compass(m.azimuth)
 const t=n.matchStar?tm(m.time)+' · '+m.gap.toFixed(1)+'° apart':n.pass?tm(m.time)+' · '+pos+' · '+dist+' mi':pos+' · '+Math.round(m.azimuth)+'°'
 const message=ready?(n.pass?'Close enough · mark here':'In line · mark here'):n.matchStar?(playhead<bull(n)?'Closing in':'Drifting apart'):n.pass?(playhead<bull(n)?'Approaching · higher tone':'Moving away · lower tone'):'Look '+compass(n.focus.az)+' for '+n.focus.name
 if($('when').textContent!==t)put('when',t)
 if($('status').textContent!==message)put('status',message)
 $('scrub').setAttribute('aria-valuetext',t+' · '+message)
 const live=playing||performance.now()<grace
 tone(m,live)
 if(reduce||!active)draw(0)
}
function cycle(now){
 if(active&&night&&scene&&(stage==='sail'||stage==='cover'&&coverPlate)){
  if(now-frame>39){frame=now;boatFrame(now)}
 }else if(active&&night&&scene){
  if(playing){
   playhead=Math.min(1,(now-startTime)/8200)
   if(playhead>=1){
    quiet();saveNow();put('prompt',night.matchStar?'Slide back until the gold light is nearest the circled star. Or ask Fig to show you.':night.pass?'Drag back to the smallest distance. Fig will point out the right spot if you need a hand.':'Move the dial to the circled star. Fig can help you line it up.')
   }
   sync()
  }else if(now<grace)tone(marker(night,playhead),true)
  if(!reduce&&!document.querySelectorAll('dialog[open]').length&&now-frame>40){frame=now;draw(now/1000)}
 }
 requestAnimationFrame(cycle)
}
function run(){
 if(playhead>=1)playhead=0
 playing=true;startTime=performance.now()-playhead*8200
 put('play','Pause');sync()
}

function revealControls(){
 // On a short screen keep the controls in sight after the panel grows.
 requestAnimationFrame(()=>{
  const el=stage==='letter'?$('post'):$('console')
  const top=el.getBoundingClientRect().top,bottom=el.getBoundingClientRect().bottom
  if(bottom>innerHeight-2||top<0){
   const offset=stage==='letter'?Math.max(0,top-50):Math.min(top-12,bottom-innerHeight+12)
   if(offset>1||top<0)window.scrollBy({top:offset,behavior:reduce?'instant':'smooth'})
  }
 })
}
function start(auto=true){
 leaveBoat();quiet();pauseMusic(.07);currentSignal=null;++mediaTicket
 stage='tune';playhead=0
 $('post').hidden=$('signalSheet').hidden=true;$('tune').hidden=false;$('hint').hidden=false;$('play').hidden=false
 put('hint','Ask Fig');put('next','Mark this moment')
 const pass=night.pass
 put('stage',pass?'ISS path · calculated sky':'Navigation stars · calculated sky')
 put('title',night.matchStar?'Find '+night.near.name+' with Fig.':pass?'When did it come closest?':'Turn toward '+night.focus.name+'.')
 put('prompt',night.matchStar?'Slide to where the gold light comes closest to the circled star. The pitch rises as the angle shrinks.':pass?'Find the smallest distance on the dial. The tone drops as the space station passes.':'Turn the dial toward the circled star. Watch the direction or listen for the highest tone.')
 $('scrub').setAttribute('aria-label',pass?'Move along the space station pass':'Turn through the compass bearings')
 prepare()
 if(auto&&(!reduce||sound))run();else sync()
 if(auto){cue('knock');saveNow();revealControls()}
}
function openTrip(t,write=true){
 if(!eligible(t,0)){landing();return}
 leaveBoat();quiet();pauseMusic();++mediaTicket;currentSignal=null
 if(!eligible(t,t.night))chooseNight(t,true)
 trip=t;t.done=openDay(t,t.night);night=makeNight(t);stage='cover';playhead=0
 const n=night,a=n.pass
 put('kind',travelOrder(t)+'  /  '+n.p.state.name)
 put('name',n.p.name);put('date',dateLabel(t)+'   ·   '+(n.day?'Day trip':nights(t)+' night'+(nights(t)===1?'':'s')))
 $('name').style.fontSize=n.p.name.length>13?'clamp(25px,3.2vw,40px)':''
 put('sceneTag',n.dark?'Illustrated skyline':'Illustrated daylight sky')
 $('more').hidden=nights(t)<2;$('info').hidden=false;put('more','Change night')
 put('source',a?'NASA orbit · Guide tone from data':'Calculated stars · Guide tone from data')
 $('post').hidden=$('tune').hidden=$('signalSheet').hidden=true
 $('hint').hidden=false;put('hint',mix.muted?'Play with sound':'Play silently')
 boatCover()
 $('next').disabled=false
 if(t.done){finish(false);if(write)saveNow();return}
 prepare();if(write){saveNow();if(typeof window!=='undefined'&&window.scrollY>24)window.scrollTo({top:0,behavior:'instant'})}
}
function finish(fresh=true){
 if(!trip||!eligible(trip)){landing();return}
 leaveBoat();quiet();stage='letter';playhead=bull(night)
 $('signalSheet').hidden=true
 if(fresh&&!trip.done)trip.returnDate=previous(trip)?.a??null
 if(fresh&&!trip.signed.includes(night.date))trip.signed.push(night.date)
 trip.done=openDay(trip,trip.night)
 put('sceneTag',night.dark?'Illustrated skyline':'Illustrated daylight sky')
 put('letter',figLetter(trip,night))
 put('postmark',night.p.label+'  /  '+stampTime(night.instant,trip))
 soundButton();stamp();paintReceipt();showPrint();$('drawer').hidden=false
 $('post').hidden=false;$('tune').hidden=true;$('hint').hidden=false
 const crossing=voyageAt(trip,night)
 put('hint',crossing?.step==='sent'?'Sail again':crossing?'Resume crossing':'Board Moth with Fig')
 put('stage',travelOrder(trip)+'  ·  '+nightLabel(trip))
 put('title',night.lore?'✦  '+night.lore.title:night.pass?'A postmark from orbit.':'A star for the journey home.')
 const caption=night.lore?discoveryDescription(night,trip):night.a.phase+' · about '+Math.round(100*night.a.fraction)+'% lit.'
 put('prompt',caption)

 put('source',night.lore?'Calculated at the town center · Estimated time':'Calculated sky · Illustrated letter')
 prepare();showNotice()
 if(fresh){
  revealControls()
  cue('stamp')
  if(canHear())score(!!night.lore)
  saveNow()
 }
}
function discoveryDescription(n,t){
 const m=n.lore
 if(!m)return ''
 const near=e=>e.star+' at '+stampTime(e.when,t)+' ('+e.angle.toFixed(1)+'°)'
 if(m.kind==='zenith')return m.fact+' About '+m.angle.toFixed(1)+'° from directly overhead at '+stampTime(m.when,t)+'.'
 const events=[m,m.companion].filter(Boolean).sort((l,r)=>l.when-r.when)
 return m.fact+' '+events.map(near).join(', then ')+'.'
}
function letterNext(){
 const next=nextTrip(),another=letterFollowUp(trip)
 put('next',unfiled()?'Follow your signal':another?another.label:next?'On to '+locations.get(next.site).name+'  →':'See your journeys')
}
function nextTrip(){
 const index=stays.findIndex(t=>t.id===trip.id)
 // A trip can already have a classic letter without a single boat crossing.
 const onBoat=!!printOf(voyageAt(trip,night))
 const pending=t=>eligible(t,0)&&!(onBoat?sailed(t):hasLetter(t))
 return stays.slice(index+1).find(pending)||stays.slice(0,index).find(pending)
}
function beginPlay(loud){
 if(loud)audioReady(true)
 else{sound=false;adjust();soundButton()}
 board()
}
$('next').onclick=()=>{
 if(stage==='sail'){nextAboard();return}
 if(stage==='empty'){openReceiver();return}
 if(stage==='cover'){beginPlay(!mix.muted);return}
 if(stage==='reply'){fileBand();return}
 if(stage==='letter'){
  const extra=letterFollowUp(trip)
  if(unfiled())board(true,unfiled())
  else if(extra){trip.night=extra.index;openTrip(trip)}
  else if(nextTrip()){
   const dest=nextTrip(),continuing=!!printOf(voyageAt(trip,night))
   chooseNight(dest,!dest.voyages)
   const sailing=continuing&&(hasLetter(dest)||dest.voyages)
   openTrip(dest,!sailing)
   if(sailing)board()
  }
  else openBook()
  return
 }
 quiet()
 if(onTarget(night,playhead)){
  if(unfiled())startSignal(unfiled())
  else finish()
  return
 }
 const aim=bull(night)
 put('prompt',night.pass?(playhead<aim?'Still coming closer. Slide a little to the right.':'It’s already moving away. Slide back to the left.'):'Try pointing '+compass(night.focus.az)+'. Look for the gold circle.')
 sync()
}
$('hint').onclick=()=>{
 if(stage==='sail'){otherAboard();return}
 if(stage==='cover'){beginPlay(mix.muted);return}
 if(stage==='reply'){hintBand();return}
 if(stage==='letter'){if(!mix.muted)audioReady();board();return}
 quiet();playhead=bull(night);grace=performance.now()+340
 put('prompt',night.matchStar?'Fig has lined up the station with '+night.near.name+'. Mark the moment.':night.pass?'Fig found the closest sample. Mark this moment.':'Fig has lined up the star. Mark this moment.')
 cue('reply');sync();saveNow()
}
$('scrub').oninput=e=>{
 quiet();playhead=Number(e.target.value)/1000;grace=performance.now()+150
 if(stage==='reply'){syncBand();if(reduce)draw(0)}
 else sync()
}
$('scrub').onchange=()=>saveNow()
$('play').onclick=()=>{if(playing){quiet();sync();saveNow()}else{if(sound)audioReady();run()}}
$('info').onclick=()=>{
 quiet();pauseMusic()
 const n=night,t=trip,a=n.pass,m=n.lore
 const items=[]
 const note=(title,text)=>{const p=tag('p');p.append(tag('strong',named(title)+'  ·  '),named(text));items.push(p)}
 note('Sailing Moth','The boat, river and puzzles are imagined. The painted moon uses that date’s illuminated fraction. Fig is your guide. The town, local dates and calculated sky come from your book. Use left or right to travel, up or down to choose a berth and B to ring. Tap the controls on a phone.')
 note('Cabin radio','A story reel is fictional. A receiver reel shows a real capture time and frequency. Its type chooses a landing and the time of the strongest level or busiest second sets the berth. The dial only replays a memory. It never retunes Night Watch.')
 note('Boat sounds','The motor, water, tuning hiss and echoes are made for the game. The hiss falls as you tune in. Real recordings play separately. All the clues also have visual versions.')
 if(m){
  note(m.title,discoveryDescription(n,t))
  note('Why it caught Fig’s eye',m.companion?'The station came within 5° of both Regulus and Denebola in one pass after dark. The chart estimates both angles between NASA’s one-minute fixes.':m.kind==='zenith'?'This star was within a degree of directly overhead near a new moon.':'A close approach to a named star met the game’s after-dark rule. The names and folklore come from sky guides. Fig’s letter is imagined.')
 }
 note('This window',locationFirst(t)+' · '+nightLabel(t)+'. '+(n.day?'Day visits use 9 am to 5 pm.':'Nights run from 6 pm to 6 am in the town’s time zone. A 4 am event belongs to the preceding night.')+' The dates come from the travel book. Attendance at an exact minute is unknown.')
 note('Sky coverage',n.full?'The orbit archive covers this window. Only a few named patterns are checked, so a quiet result has a limited meaning.':n.hi>Date.now()?'The night is still unfolding. Open the game again for later events.':'The ISS data for this window are incomplete. Try again after the public orbit archive updates.')
 if(stage==='tune')note('Your guide tone',n.matchStar?'The pitch climbs as the angle between the station and '+n.near.name+' gets smaller. It is generated from the chart.':a?'About '+(a.samples.length-1)+' minutes of motion play in eight seconds. Approach raises the pitch and retreat lowers it. It is a sonification of distance changing over time.':'The pitch rises as the dial turns toward '+n.focus.name+'. The game creates it from the angle on the compass.')
 if(a)note('International Space Station','The closest one-minute position in this pass was about '+Math.round(a.low.range*.621371)+' miles away. Close encounters are estimated between archived samples. A calculated path cannot show whether you could see or hear the station.')
 note('Actual reception','A recording has a frequency and a capture time in Receiver. The sky guide never counts as radio reception. You can play through an ordinary night without receiving anything.')
 note('Public data','US Census towns · USNO navigation stars · NASA SSCWeb. HomeHub checks for new worldwide ISS positions when you play. The request contains no destinations, itinerary files or dates from your book. The NASA service can see the connecting IP address.')
 const links=tag('div','','tools')
 for(const [url,name] of [['https://sscweb.gsfc.nasa.gov/WebServices/REST/','NASA orbit archive'],[m?.reference,'Star guide'],[m?.tailReference,'Constellation guide']]){
  if(!url)continue
  const a=tag('a',name);a.href=url;a.target='_blank';a.rel='noopener noreferrer';links.append(a)
 }
 $('explainer').replaceChildren(...items,links);$('details').showModal()
}
document.querySelectorAll('.close').forEach(el=>el.onclick=()=>el.closest('dialog').close())
addEventListener('resize',prepare)
