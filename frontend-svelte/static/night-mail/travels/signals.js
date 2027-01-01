'use strict';
// Radio recordings carry their own UTC timestamp. They never supply an orbit or a fictitious city.
const bands={
 fm:{name:'FM label',seconds:15,hz:Array.from({length:100},(_,i)=>88100000+200000*i),whip:'Extend the telescoping antenna near a window. Pick a local FM station. Night Watch tries different channels for you.',rules:'Only a repeated RDS display label and program code can be kept. Music, speech and scrolling radio text are never saved. A label can change.'},
 air:{name:'Aircraft',seconds:30,hz:[1090000000],whip:'Use the short black antenna upright near the window. Each bar counts valid 1090 MHz aircraft broadcasts in one second. A plane can send many.',rules:'No voices, IDs, flight numbers or locations are stored. If nothing decodes, there’s no recording to file.'},
 weather:{name:'Weather',seconds:15,hz:[162400000,162425000,162450000,162475000,162500000,162525000,162550000],whip:'Extend the telescoping antenna to about 46 cm, upright. Try a nearby NOAA channel. Listen for a clear spoken forecast.',rules:'Review privately before keeping. Save only a public weather forecast. Skip alarms, tests, interference and anything unclear. Saved forecasts describe the past.'},
 picture:{name:'Radio picture',seconds:210,hz:[437550000,145800000],whip:'Use the longer black 433 MHz whip for 437.550, or the telescoping antenna near 51 cm for 145.800. Listen during an announced Robot 36 broadcast while the station is above the horizon.',rules:'Up to 3½ minutes to catch one complete frame. Only a decoded image you choose to keep is saved. A frequency alone cannot identify who sent it.'},
 sea:{name:'Ships',seconds:45,hz:[162000000],whip:'Use the telescoping antenna near 46 cm by navigable water. Both AIS channels fit in one band. Each bar counts validated position reports, not distinct ships.',rules:'Saves counts only. This mode requires AIS-catcher. A quiet channel is a perfectly good outcome.'}
}
const frequencyLabel=f=>f===162000000?'161.975 + 162.025 MHz':(f/1000000).toFixed(f>=1e9?0:3)+' MHz'
const fieldMode=m=>['air','sea','fm'].includes(m)
let inbox=null,rxHealth=null,rxBusy=false,rxPoll=null,rxGeneration=0,rxPending=null,lastShown=-1,decodedPng='',rxLocked=false,startingListen=false,stopRequested=false
let currentSignal=null,livePicture=null,mediaTicket=0,receiveTicket=0
function receiverTime(r,t){
 const zone=t?.tz||Intl.DateTimeFormat().resolvedOptions().timeZone
 return fmt(r.start,{month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',second:'2-digit',timeZoneName:'short'},zone)
}
function signalNight(r,t){
 if(!t||t.skip||t.sample||held.has(t.source)||r.site&&r.site!==t.site)return -1
 if(r.start<local(t.a,0,t.tz)||r.start+r.seconds*1000>local(t.z,nights(t)?18:24,t.tz)||r.start>Date.now())return -1
 // The night includes the next morning. A checkout-day capture retains its actual clock.
 for(let i=Math.max(0,nights(t)-1);i>0;i--)if(r.start>=local(dateOf(t.a,i),6,t.tz))return i
 return 0
}
function candidates(r){return stays.filter(s=>signalNight(r,s)>=0)}
function linkedStay(r){
 const id=attachments[r.id],matches=candidates(r)
 if(id)return matches.find(t=>t.id===id)
 return r.site&&matches.length===1?matches[0]:null
}
function signalsFor(t,i){
 if(!t||t.skip||t.sample)return []
 return channels.filter(r=>linkedStay(r)?.id===t.id&&(i==null||signalNight(r,t)===i))
}
function showNotice(){
 const available=channels.filter(r=>!bookMarks.includes(r.id)&&attachments[r.id]!=='skip')
 $('radioMenu').classList.toggle('has',!!available.length)
 const needTown=available.filter(r=>!linkedStay(r)&&candidates(r).length)
 put('radioMenu',available.length?'Receiver · '+available.length:'Receiver')
 $('radioMenu').title=needTown.length?'Confirm which town a recording came from':'Open the receiver and your recordings'
}
function attachTo(r,s){
 attachments[r.id]=s?s.id:'skip'
 if(deck?.record?.id===r.id&&trip?.id!==s?.id)openTrip(trip,false)
 saveNow();renderCaptures();showNotice()
 if(s)followSignal(r,s)
 else if(trip&&stage==='letter')finish(false)
}
function signalEvidence(r){
 if(r.mode==='weather')return 'Public forecast confirmed by ear. Historical audio. The channel alone cannot identify the tower.'
 if(r.mode==='picture')return 'Robot 36 picture decoded. The image may identify the sender. A pass alone cannot.'
 if(r.mode==='fm')return 'Repeated RDS station label and program code. The label can change. No audio kept.'
 return r.mode==='air'?'Checked ADS-B reports. One aircraft may send many.':'Checked AIS position reports. One vessel may send many.'
}
function signalTitle(r){
 if(r.mode==='fm')return 'FM · '+r.ps+' · PI '+r.pi
 return r.mode==='air'?r.count+' aircraft broadcasts':r.mode==='sea'?r.count+' ship position reports':r.mode==='weather'?'A saved weather broadcast':'A decoded radio picture'
}
function followSignal(r,t){
 const i=signalNight(r,t)
 if(i<0){put('importStatus','This time is outside the stay.');return}
 if(!eligible(t,i)){put('importStatus','Saved for '+dayName(dateOf(t.a,i))+'. The sky opens at '+(nights(t)?'6 pm':'9 am')+' local time.');return}
 $('receiver').close()
 t.night=i;t.done=openDay(t,i);openTrip(t)
 board(true,r)
}
function renderCaptures(){
 showNotice()
 if(stage==='letter'&&trip)letterNext()
 const rows=[]
 const fresh=r=>!bookMarks.includes(r.id)&&attachments[r.id]!=='skip'
 const all=channels.filter(fresh).concat(channels.filter(r=>!fresh(r)))
 put('moveTip',all.some(r=>fresh(r)&&!linkedStay(r))?'Choose the stay where you heard each unassigned signal.':'Saved on HomeHub. Each signal keeps its original time.')
 for(const r of all){
  const t=linkedStay(r),options=candidates(r),ref=t||options[0]
  const box=tag('section')
  const buttons=tag('div','','tools')
  box.append(tag('strong',signalTitle(r)))
  box.append(tag('p','Listen started '+receiverTime(r,ref)+' · '+frequencyLabel(r.frequency)+(t?' · '+locations.get(t.site).label:''),'note'))
  box.append(tag('p',signalEvidence(r),'note'))
  if(t){
   const index=signalNight(r,t)
   if(eligible(t,index))buttons.append(btn(bookMarks.includes(r.id)?'Revisit recording':'Follow this signal',()=>followSignal(r,t)))
   else box.append(tag('p','Saved for '+dayName(dateOf(t.a,index))+' · opens at '+(nights(t)?'6 pm':'9 am')+' local time.','note'))
   buttons.append(btn('Unlink',()=>attachTo(r,null),'quiet'))
  }else{
   if(options.length){
    box.append(tag('p','Where did you record this? Pick the work stay only if you were there.','note'))
    for(const s of options)buttons.append(btn(locations.get(s.site).label+' · '+dayName(s.a),()=>attachTo(r,s)))
   }else box.append(tag('p','No matching work stay. The recording keeps its original time.','note'))
  }
  box.append(buttons);rows.push(box)
 }
 if(!rows.length)rows.push(tag('p','No recordings yet. You can play each sky without one.','note'))
 $('captures').replaceChildren(...rows)
}
function setBand(selectTown=false){
 const mode=$('band').value,b=bands[mode],sel=$('frequency')
 const current=+sel.value
 sel.replaceChildren(...b.hz.map(f=>new Option(frequencyLabel(f),String(f))))
 sel.disabled=rxBusy||b.hz.length===1
 $('band').disabled=rxBusy
 $('where').disabled=rxBusy
 if(b.hz.includes(current))sel.value=String(current)
 const town=locations.get(+$('where').value)
 let tip=''
 townHints(mode,town)
 if(town&&mode==='weather'){
  const near=suggestedStation(town)
  if(near){
   const f=near.frequency
   if(selectTown||!b.hz.includes(current))sel.value=String(f)
   tip=' '+near.hint+' Listen to identify it.'
  }
 }
 put('antenna',b.whip+tip);put('captureRules',b.rules)
 put('listen',(mode==='picture'?'Listen for 3½ min':'Listen for '+b.seconds+' sec'))
 const state=rxHealth,ok=state?.available[mode]
 let why=!state?'Checking receiver…':!ok?'Missing '+(mode==='sea'?'AIS-catcher':'rtl-sdr on the Latitude'):state.usb==='absent'?'Plug in the Nooelec to listen':state.driver==='permission'?'USB permission needed':state.driver==='multiple'?'Connect just one receiver':state.driver==='other'?'Check the receiver driver on the Latitude':state.usb==='detected'?'USB detected on Latitude':'USB status unknown · try a short listen'
 put('portName',why)
 const valid=ok&&state.usb!=='absent'&&!['permission','multiple','other'].includes(state.driver)
 $('listen').disabled=!valid||rxBusy||rxLocked
 $('stop').hidden=!rxBusy;$('detect').disabled=rxBusy;watchButtons()
}
async function detect(){
 rxHealth=null;setBand()
 try{rxHealth=await api('health');setBand()}
 catch{put('portName','Couldn’t reach the Latitude. Try Check USB.')}
}
async function openReceiver(){
 quiet();pauseMusic();resetPlan();$('lookupTown').value=''
 const where=$('where'),opt=[new Option('Match to an itinerary later','0')]
 for(const t of stays)if(signalNight({start:Date.now(),seconds:1},t)>=0)opt.push(new Option(locations.get(t.site).label,String(t.site)))
 where.replaceChildren(...opt)
 if(opt.length===2)where.value=opt[1].value
 if(!rxBusy&&lastStatus!=='review')automatic=true
 put('portInfo','Plug the Nooelec into the Latitude. Choose your town below to file the recording with this stay.')
 put('connectGuide','Keep the Latitude awake with HomeHub running. Your phone controls its receiver. Tap Check USB after connecting the antenna and receiver.')
 put('importStatus','');$('receiver').showModal();$('receiver').scrollTop=0;renderCaptures()
 if(!rxBusy&&!rxPending&&!decodedPng)$('band').value='air'
 if(automatic)fetchGuide()
 await detect()
 await checkListening()
}
async function checkListening(){
 if(startingListen||rxBusy||rxLocked||!$('receiver').open&&!stopWatchToken)return
 try{
  const ticket=receiveTicket
  const r=await api('report')
  if(ticket!==receiveTicket||startingListen||rxBusy||rxLocked||!$('receiver').open&&!stopWatchToken)return
  if(stopWatchToken&&!r.watch?.requestId){
   try{
    await api('stop',{requestId:stopWatchToken},{keepalive:true});stopWatchToken=''
    if(r.status==='idle'){await receiveUpdate(r);put('rxStatus','Watch stopped.');return}
   }catch{return}
  }
  if(r.status==='idle'&&lastStatus&&lastStatus!=='idle')await receiveUpdate(r)
  if(r.status!=='idle'&&(r.generation!==rxGeneration||r.status!==lastStatus||(r.status==='review'&&lastShown!==r.generation)))await receiveUpdate(r)
 }catch{put('rxStatus','Couldn’t reach the Latitude.')}
}
let lastStatus=''
setInterval(()=>{if(active&&!$('owner').open)checkListening()},3500)
$('radioMenu').onclick=openReceiver
$('band').onchange=()=>{if(lastStatus==='review'){put('rxStatus','Review the previous recording before starting another listen.')}else rxReset();setBand(true)}
$('where').onchange=()=>{setBand(true);if(automatic)fetchGuide()}
$('detect').onclick=()=>{if(automatic)fetchGuide();return detect()}
$('receiver').onclose=()=>{++guideTicket;clearTimeout(watchTimer);resetPlan();$('lookupTown').value='';stopClip();if(stage==='letter'&&trip){stamp();paintReceipt()}else if(stage==='cover'&&trip)openTrip(trip,false)}
function rxReset(){
 ++receiveTicket;rxPending=null;decodedPng='';stopClip()
 $('playPending').hidden=$('keep').hidden=$('candidate').hidden=$('watch').hidden=true
 put('rxStatus','')
}
$('listen').onclick=async()=>{
 if(rxBusy||rxLocked||watchState&&lastStatus==='review')return
 const replacement={}
 if(lastStatus==='review'){
  if(!confirm('A recording is waiting for review. Start a new listen and let the unsaved one go?'))return
  replacement.replaceGeneration=rxGeneration
 }
 ++receiveTicket
 try{
  rxBusy=true;startingListen=true;stopRequested=false;setBand();put('rxStatus','Starting the receiver…')
  const mode=$('band').value,r=await api('listen',{mode,frequency:+$('frequency').value,seconds:bands[mode].seconds,site:+$('where').value,...replacement})
  rxReset();rxGeneration=r.generation;startingListen=false
  if(stopRequested){await api('stop',{generation:rxGeneration});stopRequested=false}
  await receiveUpdate(r)
 }catch(e){
  startingListen=false;rxBusy=false;setBand();put('rxStatus',e.message)
  if(e.status===409)await checkListening()
 }
}
$('stop').onclick=async()=>{
 if(startingListen){
  stopRequested=true;stopWatchToken=startingWatchToken;put('rxStatus','Stopping…')
  if(startingWatchToken){
   try{await api('stop',{requestId:startingWatchToken},{keepalive:true})}
   catch{put('rxStatus','Stop not confirmed. Reconnecting…')}
  }
  return
 }
 if(watchState?.requestId)stopWatchToken=watchState.requestId
 try{await api('stop',{generation:rxGeneration},{keepalive:true});put('rxStatus','Stopping…')}catch{put('rxStatus','Couldn’t reach the recorder. Keep this tab open to recheck.')}
}
async function pollRx(){
 try{await receiveUpdate(await api('report'))}
 catch{put('rxStatus','Waiting for the receiver…');if(rxBusy)rxPoll=setTimeout(pollRx,1500)}
}
async function receiveUpdate(r){
 clearTimeout(rxPoll)
 if(r.status==='idle'){
  const lost=lastStatus==='review'||rxBusy
  rxReset();lastStatus='idle';rxBusy=false;watchState=null;stopWatchToken='';$('watchSummary').hidden=true;setBand()
  if(lost)put('rxStatus','The receiver restarted. Unconfirmed recordings are no longer available.')
  return
 }
 if(r.generation!==rxGeneration||lastStatus==='review'&&r.status!=='review')rxReset()
 lastStatus=r.status;rxGeneration=r.generation;rxBusy=r.status==='listening'
 watchState=r.watch||null
 if(watchState){automatic=true;$('whip').value=r.watch.whip;$('water').checked=r.watch.water}
 else if(rxBusy||lastStatus==='review')automatic=false
 if(r.mode&&(rxBusy||r.status==='review')&&bands[r.mode]){
  $('band').value=r.mode
  if(Number.isInteger(r.site))$('where').value=String(r.site)
  if(!$('where').value)$('where').value='0'
 }
 $('watch').hidden=!r.bins?.length
 if(r.bins?.length)drawBins($('watch'),r.bins,1,r.mode)
 setBand()
 paintWatch(r)
 if(r.mode&&(rxBusy||r.status==='review'))$('frequency').value=String(r.frequency)
 if(!rxBusy)stopWatchToken=''
 if(r.watch&&!rxBusy){
  if(r.watch.saved.length){
   try{channels=(await api('signals')).signals;renderCaptures()}catch{put('importStatus','Reopen Receiver to refresh the list.')}
  }
  if(r.status==='finished'){put('rxStatus','');return}
 }
 if(rxBusy&&r.watch){
  if(stopWatchToken&&r.watch.requestId===stopWatchToken){
   put('rxStatus','Stopping this watch…')
   try{await api('stop',{generation:r.generation})}catch{put('rxStatus','Stop not confirmed. Retrying…')}
   rxPoll=setTimeout(pollRx,1500);return
  }
  stopWatchToken=''
  put('rxStatus',r.mode?Math.floor(r.elapsed)+' of '+r.seconds+' seconds · '+(fieldMode(r.mode)?r.count+' valid groups or reports':'Audio level, including noise'):'')
  rxPoll=setTimeout(pollRx,1500);return
 }
 if(rxBusy){
  put('rxStatus',Math.floor(r.elapsed)+' of '+r.seconds+' seconds · '+(fieldMode(r.mode)?r.count+' valid messages':'Audio level, including noise'))
  rxPoll=setTimeout(pollRx,450);return
 }
 if(r.status==='error'||r.status==='stopped'||r.status==='empty'){
  put('rxStatus',r.message||'No valid messages this time. No encounter was added.');return
 }
 if(r.status==='saved'){
  channels=(await api('signals')).signals;renderCaptures()
  $('playPending').hidden=$('keep').hidden=true
  put('rxStatus',(r.warning||'Saved to HomeHub.')+' '+signalTitle(r.item)+'.')
  return
 }
 if(r.status!=='review'||lastShown===r.generation)return
 rxLocked=true;setBand()
 const hold=++receiveTicket
 try{
  put('rxStatus',r.mode==='picture'?'Looking for a complete set of picture lines…':'Ready to review.')
  const bytes=await api('review',{generation:r.generation},{binary:true})
  if(hold!==receiveTicket)return
  // Retry interrupted downloads on the next report, but never loop on a bad frame.
  lastShown=r.generation
  if(r.mode==='picture'){
   const {pixels,offset}=await readPicture(bytes)
   if(hold!==receiveTicket)return
   imageRows($('candidate'),pixels,1);$('candidate').hidden=false
   decodedPng=$('candidate').toDataURL('image/png').split(',')[1]
   put('rxStatus','A complete Robot 36 picture began about '+offset+' seconds into this listen. Its sender is unconfirmed.')
   put('keep','Keep this picture');$('keep').hidden=false
  }else{
   rxPending=bytes;$('playPending').hidden=false;put('playPending','Review recording')
   put('rxStatus','Review this short recording at low volume. Keep it only if it’s a public forecast.')
   put('keep','I heard a public forecast · Keep')
  }
 }catch(e){if(hold===receiveTicket)put('rxStatus',e.message)}
 finally{rxLocked=false;setBand()}
}
$('playPending').onclick=async()=>{
 if(clipNode){stopClip();return}
 if(rxPending&&await playClip(rxPending,()=>{put('playPending','Review recording');$('keep').hidden=false}))put('playPending','Stop playback')
}
$('keep').onclick=async()=>{
 if(rxLocked||rxBusy)return
 rxLocked=true;setBand();++receiveTicket;stopClip()
 try{
  const r=await api('keep',{generation:rxGeneration,weather:!!rxPending,picture:decodedPng||null})
  await receiveUpdate(r)
 }catch(e){put('rxStatus',e.message)}
 finally{rxLocked=false;setBand()}
}
$('practice').onclick=async()=>{
 if(rxBusy||rxLocked||!cat)return
 if(lastStatus==='review'||rxPending||decodedPng){put('rxStatus','Review the pending capture first.');return}
 rxReset();rxLocked=true;setBand()
 const hold=++receiveTicket
 try{
  const g=ink.paper(320,240)
  g.fillStyle=wash(g,0,240,'#0f1e38','#446583','#ee9f78');g.fillRect(0,0,320,240)
  oval(g,'#ffdfa6',246,63,39);g.save();g.translate(6,19);g.scale(.56,.56);cat(g,.4,{watch:.6});g.restore()
  textAt(g,companion.toUpperCase().slice(0,9)+'  /  PRACTICE',214,216,'#182338',12,'monospace')
  const wav=radioKit.encode36(g.getImageData(0,0,320,240).data)
  put('rxStatus','Decoding practice tones…')
  const {pixels}=await readPicture(wav.buffer)
  if(hold!==receiveTicket)return
  $('candidate').hidden=false;imageRows($('candidate'),pixels,1)
  put('rxStatus','Practice only. Fig’s drawing traveled through the local encoder and decoder. No reception or saved encounter.')
 }catch{put('rxStatus','Could not complete the picture exercise.')}
 finally{rxLocked=false;setBand()}
}

const unfiled=()=>signalsFor(trip,trip?.night).find(r=>!bookMarks.includes(r.id))
const peakBin=r=>r.bins.indexOf(Math.max(...r.bins))
const bandIndex=(r,u)=>Math.max(0,Math.min(r.bins.length-1,Math.floor(u*r.bins.length)))
async function startSignal(r,write=true){
 if(!trip||!eligible(trip)||linkedStay(r)?.id!==trip.id||signalNight(r,trip)!==trip.night)return
 leaveBoat();quiet();pauseMusic();currentSignal=r;livePicture=null
 const ticket=++mediaTicket
 stage='reply';playhead=0
 $('post').hidden=true;$('signalSheet').hidden=false;$('tune').hidden=false;$('next').disabled=false
 $('hint').hidden=false;$('play').hidden=true
 $('bandPlay').hidden=true
 $('radioVisual').hidden=r.mode!=='picture'
 put('stage','Your receiver · '+locationFirst(trip))
 put('bandTime','Listen started '+receiverTime(r,trip))
 put('bandTitle',bands[r.mode].name+' · '+frequencyLabel(r.frequency))
 put('source','Received locally · '+signalTitle(r))
 put('next',fieldMode(r.mode)?'Mark the busiest second':r.mode==='weather'?'Seal the letter':'Keep the picture')
 put('title',r.mode==='picture'?'Unroll the picture with Fig.':r.mode==='weather'?'A voice from this stop.':'Which second had the most messages?')
 const noun=r.mode==='air'?'aircraft':r.mode==='fm'?'FM station metadata':'ships'
 put('prompt',fieldMode(r.mode)?'Slide to the tallest bar. Each one is a second of data from '+noun+'. A single transmitter can send several messages.':r.mode==='weather'?'Listen to the forecast you kept, or follow the shape of the sound in silence. This recording is from your trip.':'Slide to the end to see every line. This is the decoded image you saved, shown at your own pace.')
 put('bandNote',fieldMode(r.mode)?signalTitle(r)+' in '+r.seconds+' seconds':r.mode==='weather'?'Saved forecast · audio level by second · historical only':'320 × 240 · Robot 36 · sender unverified')
 put('hint',r.mode==='weather'?'Play recording':'Ask Fig')
 $('scrub').setAttribute('aria-label',fieldMode(r.mode)?'Select the busiest second of the recording':r.mode==='picture'?'Reveal picture rows':'Explore the sound envelope')
 if(r.mode==='picture'){
  const out=$('radioPrint');out.getContext('2d').clearRect(0,0,320,240)
  try{
   const bytes=await api('media',{id:r.id},{binary:true})
   const bitmap=await createImageBitmap(new Blob([bytes],{type:'image/png'}))
   if(ticket!==mediaTicket||stage!=='reply'){bitmap.close();return}
   const g=ink.paper(320,240)
   g.drawImage(bitmap,0,0);bitmap.close()
   livePicture=g.getImageData(0,0,320,240).data
  }catch{if(ticket===mediaTicket)put('prompt','Couldn’t open this picture. The original stays saved.')}
 }
 if(ticket===mediaTicket){syncBand();prepare();if(write){saveNow();revealControls()}}
}
function locationFirst(t){return locations.get(t.site).label}
function syncBand(){
 const r=currentSignal,i=bandIndex(r,playhead)
 const peak=r.bins[i]===Math.max(...r.bins)
 $('scrub').value=Math.round(playhead*1000)
 drawBins($('spectrum'),r.bins,playhead,r.mode,true)
 if(r.mode==='picture'&&livePicture)imageRows($('radioPrint'),livePicture,playhead)
 const t=r.mode==='picture'?Math.max(1,Math.round(240*playhead))+' of 240 lines':tm(r.start+i*1000,trip)+' · second '+(i+1)
 put('when',t)
 put('status',fieldMode(r.mode)?r.bins[i]+' messages'+(peak?' · A peak':''):r.mode==='picture'?playhead>=.998?'Complete picture':'Keep turning':r.bins[i]+' / 100 · audio level')
 $('scrub').setAttribute('aria-valuetext',t+' · '+$('status').textContent)
}
async function playWeather(){
 if(clipNode){stopClip();return}
 const r=currentSignal,token=mediaTicket,before=clipSerial
 if(!r||r.mode!=='weather')return
 if(mix.muted||!mix.receiver){put('prompt','Unmute or raise Receiver audio in Audio to hear the saved forecast.');return}
 if(!audioReady())return
 try{
  const bytes=await api('media',{id:r.id},{binary:true})
  // Opening the 3D boat or locking the book stops audio even on this same reply.
  if(before!==clipSerial||token!==mediaTicket||stage!=='reply')return
  const done=()=>{put('bandPlay','Play forecast');put('hint','Play recording')}
  if(await playClip(bytes,done)){
   put('bandPlay','Stop');put('hint','Stop playback')
   const at=ctx.currentTime
   const follow=()=>{if(!clipNode||token!==mediaTicket||stage!=='reply')return;playhead=clamp((ctx.currentTime-at)/r.seconds);syncBand();requestAnimationFrame(follow)}
   if(!reduce)follow()
  }
 }catch{if(before===clipSerial&&token===mediaTicket&&stage==='reply')put('prompt','The recording couldn’t be played. You can still keep the letter.')}
}
$('bandPlay').onclick=playWeather
function hintBand(){
 const r=currentSignal
 if(r.mode==='weather'){playWeather();return}
 playhead=r.mode==='picture'?1:(peakBin(r)+.5)/r.seconds
 syncBand();cue('reply')
}
function fileBand(){
 const r=currentSignal
 if(!r)return
 if(!trip||!eligible(trip)||linkedStay(r)?.id!==trip.id||signalNight(r,trip)!==trip.night){if(trip)openTrip(trip);else landing();return}
 if(fieldMode(r.mode)&&r.bins[bandIndex(r,playhead)]!==Math.max(...r.bins)){
  put('prompt','Look for a higher bar, or ask Fig to put a paw on it.');return
 }
 if(r.mode==='picture'&&(!livePicture||playhead<.998)){
  if(!livePicture){++mediaTicket;currentSignal=null;finish();return}
  put('prompt','There are more rows to reveal. Keep moving to the right.');return
 }
 if(!bookMarks.includes(r.id))bookMarks.push(r.id)
 ++mediaTicket;finish()
}
function altitudeCaption(r){
 if(r.mode!=='air'||!r.altitudes?.some(Boolean))return ''
 const total=r.altitudes.reduce((n,v)=>n+v,0),peak=Math.max(...r.altitudes),k=r.altitudes.indexOf(peak)
 if(r.altitudes.filter(v=>v===peak).length>1)return total+' messages included a height band.'
 return peak+' of '+total+' height reports fell '+(k===5?'at or above 50,000 ft.':'between '+(k*10000).toLocaleString('en-US')+' and '+(k*10000+9999).toLocaleString('en-US')+' ft.')
}
function signalLetter(r){
 if(r.mode==='fm')return '“I wrote the little name the radio kept showing me on the edge of the dial.”'
 if(r.mode==='picture')return '“I thought I’d have to draw you a picture. The radio sent one first.”'
 if(r.mode==='weather')return '“I saved the voice in the window. You can listen to that day again.”'
 if(r.count===1)return '“Just one mark. I held the paper very still so I wouldn’t lose it.”'
 const peak=Math.max(...r.bins)
 return r.mode==='sea'?'“I put one dot down for every message from the water. They made a tide of their own.”':
  peak===1?'“A few small taps in the air. I kept the quiet spaces between them, too.”':'“My paw landed on a whole handful of mail. '+peak+' messages in one second.”'
}
async function showKeepsake(node,r){
 const ticket=mediaTicket
 try{
  const file=await api('media',{id:r.id},{binary:true})
  const bitmap=await createImageBitmap(new Blob([file],{type:'image/png'}))
  if(ticket!==mediaTicket||stage!=='letter'||letterSignal()?.id!==r.id){bitmap.close();return}
  const result=tag('canvas','','framePrint');result.width=320;result.height=240
  result.setAttribute('aria-label','The Robot 36 picture received on this trip')
  result.getContext('2d').drawImage(bitmap,0,0);bitmap.close()
  node.prepend(result)
 }catch{if(ticket===mediaTicket&&stage==='letter'&&letterSignal()?.id===r.id)node.append(tag('div','The picture couldn’t be reopened. Your letter is safe.'))}
}
function letterSignal(){
 const filed=signalsFor(trip,trip.night).filter(r=>bookMarks.includes(r.id))
 const print=printOf(voyageAt(trip,night))
 if(print)return filed.find(r=>r.id===print.record)
 return filed.find(r=>r.id===currentSignal?.id)||filed[0]
}
function paintReceipt(){
 if(!trip)return
 if(stage==='letter')letterNext()
 const files=signalsFor(trip,trip.night),selected=letterSignal()
 const node=$('signalStamp');node.replaceChildren();node.hidden=!files.length
 if(!files.length)return
 if(selected){
  const strip=tag('canvas','','inkStrip');strip.width=900;strip.height=98;strip.style.background='#273849';strip.style.borderRadius='5px'
  drawBins(strip,selected.bins,1,selected.mode)
  const label=tag('div','Received · '+signalTitle(selected)+' · Listen started '+receiverTime(selected,trip))
  node.append(label,strip)
  const link=sharedMinute(selected,trip)
  if(link){
   const box=tag('div','','sharedMinute')
   box.append(tag('strong','✦  A minute in common'),tag('div',link.caption))
   node.append(box)
  }
  const alt=altitudeCaption(selected)
  if(alt)node.append(tag('div',alt,'fromReceiver'))
  if(selected.mode==='picture')showKeepsake(node,selected)
  node.append(tag('div',link?'“While your radio was listening, a little window was passing over ours.”':signalLetter(selected),'signalWords'))
 }
 const available=files.find(r=>!bookMarks.includes(r.id))||selected||files[0]
 if(available)node.append(btn(available===selected?'Revisit recording':'Follow another signal',()=>board(true,available)))
}
