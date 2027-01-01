'use strict';

function runSafe(f,id='error'){try{put(id,'');f()}catch(e){put(id,e.message)}}
function btn(s,fn,cls=''){const el=document.createElement('button');el.textContent=s;el.onclick=fn;if(cls)el.className=cls;return el}
function tag(name,msg='',cls=''){const el=document.createElement(name);el.textContent=msg;if(cls)el.className=cls;return el}
const hasLetter=t=>t.signed?.some(d=>d>=t.a&&(nights(t)?d<t.z:d===t.a))
const openDay=(t,i)=>t.signed.includes(dateOf(t.a,i))
function eligible(t,i=t.night){return isAvailable(t,i)&&!held.has(t.source)}
// The book is sorted by local trip dates. Prefer the earliest playable stay without a letter.
function firstStop(){
 const available=stays.filter(t=>eligible(t,0))
 return available.find(t=>!hasLetter(t))||available[0]
}
function switchTo(t){
 $('book').close()
 if(!eligible(t,0))return
 chooseNight(t,!hasLetter(t)&&!t.voyages)
 openTrip(t)
}
function renderBook(){
 wheelhouse.sync()
 const all=stays.filter(t=>!t.skip)
 const groups=journeys()
 const rows=[]
 const nightsTotal=all.reduce((n,s)=>n+nights(s),0)
 put('totals',groups.length+' trips · '+all.length+' stays · '+nightsTotal+' nights')
 const received=syncedAt?new Date(syncedAt).toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'}):null
 put('syncStatus',received?'Itineraries synced '+received+'. Add new PDFs to your PC’s Itineraries folder.':'Waiting for the first sync from your PC’s Itineraries folder. You can still add a stay by hand.')
 put('warnings',scanWarnings.join('\n'))
 const intro=all.find(t=>eligible(t,0))
 const firstIllustrated=intro&&hasLetter(intro)&&!printOf(intro.voyages?.[intro.a])
 if(firstIllustrated){
  const start=btn('Sail the first crossing · illustrated · '+locations.get(intro.site).name,()=>{
   $('book').close()
   intro.night=0;openTrip(intro,false)
   if(!mix.muted)audioReady()
   board()
  },'quiet')
  rows.push(start)
 }
 put('privacy','Only destination hotels are imported. Planned stays open on their first evening. Times follow the town. Gold stars mark a rare chart match.')
 function row(t){
  const p=locations.get(t.site),x=tag('div','','booking')
  const avail=eligible(t,0)
  const times=avail?summaries(t):[],special=times.filter(n=>n.lore)
  const needsCheck=amendments.has(t.id)||held.has(t.source)
  const status=t.skip?'Skipped':needsCheck?'Review booking':!avail?'Upcoming':openDay(t,t.night)?'Read letter':hasLetter(t)?'Letter kept':''
  const main=btn('',()=>switchTo(t),'cityrow')
  main.disabled=!avail;main.append(tag('div',p.label+(status?'  ·  '+status:'')))
  if(trip?.id===t.id)main.classList.add('current')
  if(hasLetter(t))main.classList.add('finished')
  main.append(tag('span',dateLabel(t)+(t.manual?'  ·  Edited':'')))
  const signals=signalsFor(t)
  const highlight=(!t.skip&&signals.length?signals.length+' recording'+(signals.length===1?'':'s'):'')
  if(special.length||highlight){
   const notes=special.slice(0,2).map(m=>'✦ '+m.lore.title)
   if(special.length>2)notes.push('+'+(special.length-2)+' more')
   if(highlight)notes.push(highlight)
   main.append(tag('i',notes.join('  ·  '),'spark'))
  }
  if(t.voyages&&avail){
   const leg=voyageAt(t,{date:dateOf(t.a,t.night)})
   if(leg)main.append(tag('i',leg.step==='sent'?'Sailed · '+quays[leg.port].label:'Moth is waiting','spark'))
  }
  const edit=btn(t.skip?'Review':'Edit dates',()=>editStay(t),'edit')
  edit.setAttribute('aria-label',(t.skip?'Review ':'Edit dates for ')+p.label+', '+dateLabel(t))
  x.append(main,edit)
  if(avail&&!(t===intro&&firstIllustrated&&t.night===0)){
   const leg=t.voyages?.[dateOf(t.a,t.night)]
   if(leg||openDay(t,t.night)){
    const sail=btn(leg&&leg.step!=='sent'?'Resume crossing':leg?'Sail again':'Sail illustrated crossing',()=>{
     switchTo(t)
     if(trip===t&&eligible(t)){if(!mix.muted)audioReady();board()}
    },'plan')
    x.append(sail)
   }
  }
  if(!t.skip&&!needsCheck&&Date.now()<local(t.z,nights(t)?18:24,t.tz)){
   const look=btn('Listening plan',()=>tripOutlook(t),'plan')
   look.setAttribute('aria-label','Listening plan for '+p.label+', '+dateLabel(t))
   x.append(look)
  }
  return x
 }
 for(const [i,g] of groups.entries()){
  const dayCount=g.reduce((a,s)=>a+nights(s),0)
  const h='Trip '+(i+1)+(g.some(s=>s.flight)?' · Flight booked':'')+' · '+(dayCount?dayCount+' night'+(dayCount>1?'s':''):'Day visit')
  const section=tag('section')
  section.append(tag('p',h,'kicker'))
  for(const s of g)section.append(row(s))
  rows.push(section)
 }
 const skipped=stays.filter(s=>s.skip)
 if(skipped.length)rows.push(tag('p','Skipped stays','kicker'),...skipped.map(row))
 $('itins').replaceChildren(...rows)
 $('showMap').hidden=!all.length
 $('save').disabled=!stays.length
 routeMap()
}
function openBook(){
 quiet();pauseMusic();stopClip();put('error','')
 renderBook()
 if(!$('book').open)$('book').showModal()
 $('book').scrollTop=$('itins').scrollTop=0
 refresh()
}
$('trips').onclick=openBook
$('rescan').onclick=()=>refresh(true)
$('book').onclose=()=>{for(const k of ['city','arrive','leave','load'])$(k).value='';$('manual').open=false;put('error','');$('zone').value=''}
$('add').onclick=()=>runSafe(()=>{
 const t=stayByName($('city').value,$('arrive').value,$('leave').value,$('zone').value)
 if(stays.some(s=>s.id===t.id||key(t)===key(s)))throw Error('That stay is already here. Use Edit dates to change it.')
 validateStays([...stays,t]);chooseNight(t,true)
 stays.push(t);stays.sort(byTime)
 if(playable(t))switchTo(t)
 else{renderBook();put('error','Added as upcoming. Your first evening will open on '+dayName(t.a)+'.');saveNow()}
})
function editStay(t){
 const p=locations.get(t.site),revision=amendments.get(t.id)
 const booking=revision||t
 put('editTitle',p.label)
 put('oldBooking',(t.flight?'This itinerary includes a booked flight. ':'')+'Booked '+dateLabel({a:t.bookedA,z:t.bookedZ})+'.')
 $('revised').hidden=!revision;put('revised',revision?'A newer itinerary lists '+dateLabel({a:booking.bookedA,z:booking.bookedZ})+'. You can keep your own dates.':'')
 $('editA').value=t.a;$('editZ').value=t.z;$('exclude').checked=t.skip
 setZones(t.tz);$('editZone').value=t.tz;put('editTrouble','')
 put('useBooking',revision?'Use new booking':'Use booked dates')
 const describe=()=>{
  const a=$('editA').value,z=$('editZ').value
  const outside=t.signed.filter(d=>d<a||(z===a?d!==a:d>=z))
  put('editNote',$('exclude').checked?'This stay will be set aside. You can bring it back here.':(outside.length?'A finished night will be outside these dates. Restore the dates to see it again. ':'')+'The game will recheck these nights. Your edits take priority when the folder is read again.')
 }
 describe()
 $('editA').oninput=$('editZ').oninput=$('exclude').onchange=describe
 $('useBooking').onclick=()=>{$('editA').value=booking.bookedA;$('editZ').value=booking.bookedZ;describe()}
 $('confirmEdit').onclick=()=>runSafe(()=>{
  const next=edited(t,$('editA').value,$('editZ').value,$('editZone').value,$('exclude').checked,revision)
  if(held.has(t.source)&&!next.skip)throw Error('This itinerary has conflicting information. Keep it set aside until the folder has a single confirmed version.')
  stays=stays.map(s=>s.id===t.id?next:s).sort(byTime)
  if(revision){amendments.delete(t.id);if(!amendments.size)scanWarnings=scanWarnings.filter(m=>!m.startsWith('A booking changed'))}
  $('edit').close()
  if(trip?.id===t.id||trip?.sample||!trip){
   const dest=eligible(next,0)?next:firstStop()
   if(dest)openTrip(dest,false);else landing()
  }
  renderBook();saveNow();put('error','Updated '+p.label+'.')
 },'editTrouble')
 $('edit').showModal()
}
function setZones(extra){
 const now=$('zone').value
 const choices={...zoneNames}
 for(const tz of [...db.zones[0],extra].filter(Boolean))if(!choices[tz])choices[tz]=tz.replace('America/','').replaceAll('_',' ')
 $('zone').replaceChildren(new Option('Use the town’s time',''))
 $('editZone').replaceChildren()
 for(const [tz,label] of Object.entries(choices)){
  try{new Intl.DateTimeFormat('en-US',{timeZone:tz}).format(0)}catch{continue}
  for(const sel of ['zone','editZone'])$(sel).add(new Option(label,tz))
 }
 $('zone').value=now
}
function backup(){
 const out=docState()
 // Receiver IDs only have meaning on the computer with those recordings.
 out.marks=[];out.links={}
 out.stays.forEach(forgetLocalReels)
 download(JSON.stringify(out,null,2),'application/json','Night Mail - private backup.json')
}
$('spare').onclick=$('save').onclick=backup
$('fresh').onclick=()=>{
 if(dirty&&!confirm('Open the saved version? Unsent edits in this window will be discarded. Back up first if you want to keep them.'))return
 dirty=false;location.reload()
}
$('retry').onclick=()=>{if(!blockSave){saveProblem='';saveNow()}else showSave('Newer progress available',true)}

function resumeAt(cursor,fallback){
 // Earlier versions automatically saved the newest cover before any play.
 // Browsing alone must not move the starting point of an untouched book.
 if(cursor?.phase==='cover'&&!bookMarks.length&&!stays.some(t=>t.signed.length||Object.keys(t.voyages||{}).length)){
  const start=firstStop()
  if(start&&start.id!==cursor.id){cursor=null;fallback=start}
 }
 const first=stays.find(s=>s.id===cursor?.id&&eligible(s,0))||fallback
 if(!first){landing();return}
 chooseNight(first,cursor?.id!==first.id&&!hasLetter(first))
 openTrip(first,false)
 if(cursor?.id!==first.id)return
 if(cursor.phase==='sail'&&voyageAt(first,night)){
  board(false)
 }else if(cursor.phase==='tune'){
  start(false);playhead=clamp(cursor.u);sync()
 }else if(cursor.phase==='reply'){
  const radio=unfiled()||signalsFor(first,first.night)[0]
  if(radio)startSignal(radio,false).then(()=>{if(stage==='reply'&&currentSignal?.id===radio.id){playhead=clamp(cursor.u);syncBand()}})
 }
}
$('load').onchange=async e=>{
 const f=e.target.files[0];if(!f)return
 e.target.value=''
 try{
  if(f.size>1100000)throw Error('Choose a backup under 1 MB.')
  const data=JSON.parse(await f.text()),check=backupConflict(data)
  put('restoreInfo',check.count+' stays in the backup. Both options keep finished dates from both books. '+(check.conflicts.length?'Dates or settings differ for '+check.conflicts.slice(0,5).join(', ')+(check.conflicts.length>5?' and others.':'.'):''))
  put('restoreError','')
  const combine=useBackup=>runSafe(()=>{
   const merged=restoreBackup(data,useBackup)
   const current=stays.find(s=>s.id===trip?.id&&eligible(s,0))||firstStop()
   $('restore').close();resumeAt(merged.cursor,current);renderBook();saveNow()
   put('error',merged.rows+' stays or letters updated. '+(useBackup?'Restored backed-up dates.':'Kept the current dates.'))
  },'restoreError')
  $('mergeOnly').onclick=()=>combine(false)
  $('useBackup').onclick=()=>combine(true)
  $('useBackup').hidden=data.edition==='window-1'&&!check.conflicts.length
  $('restore').showModal()
 }catch(e){put('error',e instanceof SyntaxError?'Choose an exported Night Mail JSON file.':e.message)}
}
function showNights(){
 quiet();pauseMusic()
 const choices=[]
 for(let i=0;i<Math.max(nights(trip),1);i++){
  const avail=eligible(trip,i),n=avail?makeNight({...trip,night:i}):null
  const signals=avail?signalsFor(trip,i):[]
  const label=tag('span',dayName(dateOf(trip.a,i))+(openDay(trip,i)?'  ✓':''))
  const message=!n?'Upcoming':(n.lore?'✦ '+n.lore.title:named(whySky(n)))+(signals.length?' · Recorded':'')
  const pick=btn('',()=>{
   $('nights').close()
   if(!avail||trip.night===i)return
   trip.night=i;trip.done=openDay(trip,i)
   openTrip(trip)
  },i===trip.night?'chosen':'')
  pick.disabled=!avail
  pick.append(label,tag('i',message,n?.lore?'spark':'muted'));choices.push(pick)
 }
 $('choices').replaceChildren(...choices);$('nights').showModal()
}
$('more').onclick=showNights
function landing(){
 leaveBoat();quiet();trip=null;stage='empty';night=null
 view.getContext('2d').clearRect(0,0,view.width,view.height)
 put('kind','Night Mail  /  The field edition')
 const future=stays.find(t=>!t.skip&&!playable(t))
 put('name',future?locations.get(future.site).name:'A place for '+companion)
 put('date',future?dateLabel(future):'Your work trips and the night sky')
 put('stage',future?'Upcoming stay':'Travel book')
 put('title',future?'Your first evening is still ahead.':'Start with a work stay.')
 put('prompt',future?'The sky opens on '+dayName(future.a)+' at '+(nights(future)?'6 pm':'9 am')+' local time.':'Drop a PDF into your PC’s Itineraries folder or add a stay in Trips. You can record now and match the town later.')
 $('more').hidden=$('post').hidden=$('tune').hidden=$('hint').hidden=$('signalSheet').hidden=$('info').hidden=true
 put('source','Private in HomeHub');put('next','Open receiver');$('next').disabled=false
 // Keep Fig at the window without passing off a sample chart as a real observation.
 view.width=1100;view.height=405
 c.setTransform(1,0,0,1,0,0);c.fillStyle=wash(c,0,405,'#0b1b35','#1b4266','#916173','#e6b27a');c.fillRect(0,0,1100,405)
 c.fillStyle='#20273d';c.fillRect(0,359,1100,46)
 c.save();c.translate(551,29);cat(c,.3,{watch:-.3});c.restore();radio(c,953,365,.85)
}
function applyBook(d){
  companion=d.companion||'Fig'
  document.title='Night Mail · Travels with '+companion
  put('rxHeading','Fig’s receiver');put('rest','Rest with Fig');put('help','Ask Fig')
  skyStatus=d.skyStatus
  syncedAt=d.syncedAt
  memories=d.notes||{}
  growArchive(d.sky)
  if(d.doc){
   if(d.doc.edition!=='window-2')throw Error('Newer saved edition. This copy has left it untouched.')
   stays=validateStays(d.doc.stays);lastResume=d.doc.resume;held=new Set(d.doc.holds||[])
   bookMarks=d.doc.marks;attachments=d.doc.links||{};mix=safeMix(d.doc.mix)
  }
  adjust();initMix()
  acceptScan(d)
  if(d.recovered)scanWarnings.unshift('The last write was damaged. Recovered the preceding saved book.')
  for(const t of stays)if(eligible(t,0)){chooseNight(t);t.done=openDay(t,t.night)}
  resumeAt(lastResume,firstStop())
  oldAvailable=availabilityKey();loaded=true;version=d.rev;showNotice()
  wheelhouse.enable(!d.fieldMode)
  if(!d.doc||d.recovered||lastResume?.id!==trip?.id||JSON.stringify(docState().holds)!==JSON.stringify(d.doc.holds)||JSON.stringify(docState().stays)!==JSON.stringify(validateStays(d.doc.stays)))saveNow()
  else showSave('Saved to HomeHub')
  if(d.skyStatus==='updating')setTimeout(()=>refresh(),4500)
}
async function init(){
 try{
  const [d]=await Promise.all([api('open'),atlas()])
  cat=art.watchCat(1.7)
  setZones()
  if(!d.fieldMode){
   $('home').href='/quiet-atlas/household'
   $('home').setAttribute('aria-label','Back to Household')
   $('earlier').hidden=false
  }
  applyBook(d)
  $('sound').disabled=$('radioMenu').disabled=$('trips').disabled=false
  requestAnimationFrame(cycle)
  setInterval(()=>refresh(),15000)
 }catch(e){put('title','Couldn’t open this edition');put('prompt',e.message);$('trips').disabled=true;$('radioMenu').disabled=true;$('more').hidden=true;$('info').hidden=true;showSave('Your previous book is untouched')}
}
function routeMap(){
 const canvas=$('route'),g=canvas.getContext('2d')
 canvas.hidden=!stays.length
 if(!stays.length)return
 const mapped=stays.filter(t=>!t.skip);if(!mapped.length){canvas.hidden=true;return}
 const points=mapped.map(t=>locations.get(t.site)),xx=points.map(p=>p.x),yy=points.map(p=>p.y)
 const minX=Math.min(...xx),maxX=Math.max(...xx),minY=Math.min(...yy),maxY=Math.max(...yy)
 const scale=Math.min(4,930/(maxX-minX||1),368/(maxY-minY||1))
 g.clearRect(0,0,1100,430);g.save();g.translate(550,215);g.scale(scale,scale);g.translate(-(minX+maxX)/2,-(minY+maxY)/2)
 for(const st of states){
  const outline=new Path2D(st.path)
  g.fillStyle=points.some(p=>p.state===st)?'#214458':'#132d40'
  g.fill(outline,'evenodd');g.strokeStyle='#527589';g.lineWidth=1.6/scale;g.stroke(outline)
 }
 for(const group of journeys()){
  g.beginPath()
  for(const [i,s] of group.entries()){
   const p=locations.get(s.site)
   if(!i)g.moveTo(p.x,p.y);else g.lineTo(p.x,p.y)
  }
  g.strokeStyle='#f5bb83';g.lineWidth=3/scale;g.stroke()
 }
 for(const [i,p] of points.entries()){
  const col=mapped[i].done?'#ffc276':'#a5e6da'
  oval(g,'#0b1c2d',p.x,p.y,11/scale)
  oval(g,col,p.x,p.y,7/scale)
  if(trip&&key(mapped[i])===key(trip)&&!trip.sample)ring(g,p.x,p.y,17/scale,'#fff1be',2/scale)
 }
 g.restore()
}

init()
