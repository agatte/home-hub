'use strict';
// Only the owner starts a watch. The host makes all timing and retention decisions.
let startingWatchToken='',stopWatchToken=''
let automatic=true,guide=null,guideTicket=0,watchState=null,watchTimer=null
function watchZone(){
 const site=+$('where').value
 return stays.find(t=>t.site===site&&signalNight({start:Date.now(),seconds:1},t)>=0)?.tz||
  locations.get(site)?.zone||Intl.DateTimeFormat().resolvedOptions().timeZone
}
function watchTime(ms){
 return fmt(ms,{weekday:'short',hour:'numeric',minute:'2-digit',timeZoneName:'short'},watchZone())
}
function watchButtons(){
 const reviewing=lastStatus==='review',busy=rxBusy||rxLocked
 const live=rxBusy&&watchState,locked=busy||reviewing
 $('autoTab').disabled=$('manualTab').disabled=locked
 $('autoTab').setAttribute('aria-pressed',String(automatic))
 $('manualTab').setAttribute('aria-pressed',String(!automatic))
 $('automatic').hidden=!automatic||!!live||reviewing||startingListen
 $('byHand').hidden=automatic
 $('whereLabel').hidden=!!live||reviewing
 $('where').disabled=locked
 $('listen').hidden=automatic||rxBusy
 $('startWatch').hidden=!automatic||rxBusy||reviewing
 $('skipReview').hidden=!reviewing
 $('skipReview').disabled=busy
 $('detect').hidden=locked
 $('practice').disabled=locked
 const health=rxHealth,available=health?.available||{}
 const valid=health&&health.usb!=='absent'&&!['permission','multiple','other'].includes(health.driver)
 const enough=available.air||available.fm||($('whip').value==='scope'&&available.weather)
 $('startWatch').disabled=busy||!valid||!enough
 if(automatic&&health&&valid&&!enough)put('portName','Check the radio tools on the Latitude')
 if(automatic&&valid&&enough)put('portName',health.usb==='detected'?'USB detected on Latitude':'USB status unknown')
 if(automatic&&health&&health.usb==='absent')put('portName','Plug in the Nooelec, then check USB')
 if(!live&&!reviewing)describePlan()
}
function describePlan(){
 const whip=$('whip').value,scope=whip==='scope',available=rxHealth?.available||{}
 $('waterChoice').hidden=!scope||!available.sea
 if($('waterChoice').hidden)$('water').checked=false
 const site=+$('where').value,now=Date.now()
 const windowEnd=now+Number($('duration').value)*MIN
 const plan=guide?.site===site?guide:null
 const future=plan?.passes.filter(p=>p.start>=now)||[]
 const announced=future.filter(p=>p.announced)
 const pass=announced[0],fits=pass&&pass.end+12000<=windowEnd
 const whipFor=pass?.frequency===437550000?'long':'scope'
 const priority=!!fits&&!!available.picture
 const channel=plan?.weather[0]
 const weather=scope&&available.weather!==false
 const town=locations.get(site)
 put('bestTime',priority?'Reserved during this watch':town?'Best now · '+town.name:'Best now')
 put('bestBand',priority?'A picture pass at '+watchTime(pass.peak):
  weather?'A local forecast':whip==='short'?'Aircraft overhead':'Listen across town')
 const hints=[]
 if(priority){
  hints.push('ARISS Robot 36 announcement · '+frequencyLabel(pass.frequency)+' · estimated peak '+pass.elevation+'°.')
  if(whip!==whipFor)hints.push('For a better chance, fit the '+(whipFor==='long'?'long black whip':'telescoping rod near 51 cm')+' and change the selection below.')
 }else if(weather)hints.push('Set the rod upright by a window, about 46 cm long.'+(channel?' Try '+frequencyLabel(channel)+' first.':''))
 else hints.push(whip==='long'?'The long black whip favors 437 MHz pictures. Try the telescoping rod for weather.':'Stand the short black whip upright near a window. One aircraft may send many reports.')
 put('watchIdea',hints.join(' '))
 let next=''
 if(pass&&!priority){
  next='Picture opportunity · start before '+watchTime(pass.start-60000)+' · '+frequencyLabel(pass.frequency)+'. '+
   (available.picture===false?'Picture tool unavailable.':pass.end+12000<=now+480*MIN?'Choose a longer watch to include it.':'Start a watch closer to that time.')
 }else if(!site)next='Choose your work town for local pass times. Without one, match recordings later.'
 else if(!plan?.forecast.through||plan.forecast.through<now)next=plan?.updating?'Checking the worldwide forecast…':'No current pass forecast. Open Night Mail while the laptop is online to update it.'
 else if(!pass)next=future.length?'Next high ISS pass · '+watchTime(future[0].peak)+'. No confirmed picture slot.':'No high pass in the available forecast.'
 else if(announced.length>1)next='Another chance · '+watchTime(announced[1].peak)
 put('nextPicture',next)
 const jobs=[]
 if(weather)jobs.push('weather')
 if($('water').checked)jobs.push('ship reports')
 if(available.air!==false)jobs.push('aircraft')
 if(available.fm)jobs.push('FM labels')
 if(priority)jobs.push('pictures')
 put('watchPlan','Until about '+watchTime(windowEnd)+' · '+jobs.join(', ')+'. One channel at a time. Leave the lid open. Review before Return Home.')
 const forecast=plan?.forecast
 put('outlookInfo',forecast?.updated?'NASA orbit saved '+watchTime(forecast.updated)+' · through '+watchTime(forecast.through)+'. Only announced picture events reserve the tuner.':'Open Night Mail online before travel to save the worldwide orbit forecast. Your town stays local.')
}
async function fetchGuide(attempt=0){
 clearTimeout(watchTimer)
 const ticket=++guideTicket,site=+$('where').value
 if(guide?.site!==site)guide=null
 describePlan()
 try{
  const result=await api('outlook',{site})
  if(ticket!==guideTicket||!$('receiver').open||site!==+$('where').value)return
  guide=result
  describePlan()
  if(result.updating&&attempt<15)watchTimer=setTimeout(()=>fetchGuide(attempt+1),3000)
 }catch{
  if(ticket===guideTicket)put('nextPicture','No pass update. The receiver can still listen locally.')
 }
}
function chooseTuner(auto){
 automatic=auto
 if(!rxBusy&&lastStatus!=='review'){
  watchState=null;$('watchSummary').hidden=true;rxReset()
 }
 setBand(true)
 if(auto)fetchGuide()
}
setInterval(()=>{
 if(active&&$('receiver').open&&!$('owner').open&&automatic&&!rxBusy&&lastStatus!=='review'){
  if(!guide||Date.now()-guide.now>60000)fetchGuide()
  else describePlan()
 }
},10000)
$('autoTab').onclick=()=>chooseTuner(true)
$('manualTab').onclick=()=>chooseTuner(false)
$('whip').onchange=$('water').onchange=$('duration').onchange=watchButtons
$('startWatch').onclick=async()=>{
 if(rxBusy||rxLocked||lastStatus==='review'||$('startWatch').disabled)return
 ++receiveTicket
 const body={site:+$('where').value,minutes:+$('duration').value,whip:$('whip').value,water:$('water').checked}
 startingWatchToken=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,'0')).join('')
 body.requestId=startingWatchToken;stopWatchToken=''
 try{
  rxReset();startingListen=true;rxBusy=true;stopRequested=false;watchState=null
  $('watchSummary').hidden=true;setBand();put('rxStatus','Starting Night Watch…')
  const result=await api('watch',body)
  rxGeneration=result.generation;startingListen=false
  startingWatchToken='';stopRequested=false
  await receiveUpdate(result)
 }catch(error){
  startingWatchToken='';startingListen=false;rxBusy=false;setBand()
  put('rxStatus',stopWatchToken?'Checking that the watch stopped…':error.status===409?'Another listen or recording is waiting.':error.message)
  await checkListening()
 }
}
$('skipReview').onclick=async()=>{
 if(rxLocked||rxBusy||lastStatus!=='review')return
 rxLocked=true;++receiveTicket;stopClip();setBand()
 try{await receiveUpdate(await api('skip',{generation:rxGeneration}))}
 catch(error){put('rxStatus',error.message)}
 finally{rxLocked=false;setBand()}
}
function paintWatch(r){
 const w=r.watch,box=$('watchSummary')
 box.hidden=!w
 if(!w)return
 const live=r.status==='listening'
 const title=live?'On watch until '+watchTime(w.until):
  w.outcome==='error'?'Watch interrupted':w.outcome==='stopped'?'Watch stopped':'Watch complete'
 const label=locations.get(r.site)?.label||'Match later'
 const lines=[tag('div',label,'kicker'),tag('strong',title)]
 if(live){
  const planned=guide?.site===r.site&&guide.passes.some(p=>p.announced&&p.start>=w.since&&p.end+12000<=w.until)
  if(planned&&!w.nextPass&&r.mode!=='picture'&&!w.attempts.picture)lines.push(tag('p','No picture slot reserved. Other channels are still active.','warn'))
  lines.push(tag('p',r.mode?bands[r.mode].name+' · '+frequencyLabel(r.frequency):'Preparing the radio…'))
  if(w.nextPass)lines.push(tag('p','Picture listen planned for '+watchTime(w.nextPass)+'.','note'))
  lines.push(tag('p','Your phone can sleep. Keep the laptop open.','note'))
 }else if(w.message)lines.push(tag('p',w.message,'warn'))
 if(w.unavailable?.length)lines.push(tag('p','Couldn’t tune '+w.unavailable.map(m=>bands[m].name).join(', ')+'. Other channels continued.','warn'))
 const attempts=Object.entries(w.attempts).map(([mode,n])=>bands[mode].name+' × '+n)
 if(attempts.length)lines.push(tag('p',attempts.join(' · '),'note'))
 if(!live){
  lines.push(tag('p',w.saved.length+' saved · '+w.reviews+' to review'+
   (w.reviews?' before Return Home.':!w.saved.length?' · No usable signal kept.':''),'note'))
  if(w.reviews)lines.push(tag('p',frequencyLabel(r.frequency)+' · '+receiverTime(r,stays.find(t=>t.site===r.site)),'note'))
 }
 box.replaceChildren(...lines)
}
