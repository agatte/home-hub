'use strict';
let version=0,signature='',skyStatus='cached',blockSave=false,inFlight=null,waiting=null,saveProblem='',dirty=false,loaded=false
let scanReport=null,scanWarnings=[],amendments=new Map(),held=new Set(),activeScreen=false,settingsBefore=null
let mix={music:38,effects:58,guide:50,receiver:40,muted:false},bookMarks=[],attachments={},lastResume=null
let checking=false
// Travel pages suppress referrers. Preserve Origin only on same-origin API requests.
const transport={mode:'same-origin',referrerPolicy:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error'}
const canUnlock=location.protocol==='https:'||(location.protocol==='http:'&&['localhost','127.0.0.1','[::1]'].includes(location.hostname))

function lockBook(){
 wheelhouse.leave()
 if($('owner').open)return
 if(loaded){quiet();pauseMusic()}
 $('login').hidden=!canUnlock
 if(!canUnlock)put('loginHelp','Open your direct HTTPS HomeHub address to unlock Night Mail.')
 $('owner').showModal()
}
$('owner').oncancel=e=>e.preventDefault()
let ownerEvents
try{
 ownerEvents=new BroadcastChannel('homehub-owner-session')
 ownerEvents.onmessage=e=>{if(e.data==='locked')lockBook()}
}catch{/* Expired sessions are also detected by the book check. */}
$('login').onsubmit=async event=>{
 event.preventDefault()
 if(!canUnlock||$('unlock').disabled)return
 $('unlock').disabled=true
 put('loginError','')
 const password=$('password').value
 $('password').value=''
 try{
  const response=await fetch('/api/owner/session',{
   ...transport,method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password})
  })
  if(!response.ok){
   const message=response.status===429?'Too many attempts. Try again later.':
    response.status===403?'HomeHub rejected this connection. Reopen Night Mail at its direct address.':
    response.status===401?'HomeHub could not verify the owner password.':'HomeHub could not complete sign-in. Try again later.'
   put('loginError',message)
   return
  }
  if(!loaded){location.reload();return}
  $('owner').close()
  wheelhouse.sync()
  if(dirty&&!blockSave){saveProblem='';await saveNow()}
  await refresh()
  if($('receiver').open){await detect();await checkListening()}
 }catch{put('loginError','Couldn’t reach HomeHub.')}
 finally{$('unlock').disabled=false}
}
async function api(route,body={},options={}){
 if(!canUnlock||$('owner').open){lockBook();throw Error('Unlock HomeHub to continue.')}
 const read=route==='atlas'
 const response=await fetch('/api/night-mail/'+route,{
  ...transport,method:read?'GET':'POST',keepalive:!!options.keepalive,
  headers:{'Content-Type':'application/json','X-Night-Mail':'window-2'},
  body:read?undefined:JSON.stringify(body)
 })
 if(!response.ok){
  if([401,403].includes(response.status))lockBook()
  const info=await response.json().catch(()=>({}))
  const err=Error(info.error||(typeof info.detail==='string'&&info.detail)||'Night Mail couldn’t complete that step.')
  err.status=response.status
  throw err
 }
 return options.binary?response.arrayBuffer():response.json()
}
function validDate(s){return typeof s==='string'&&/^(19[789]\d|20\d\d)-[01]\d-[0-3]\d$/.test(s)&&Number.isFinite(Date.parse(s))&&dateOf(s,0)===s}
function checkDates(a,z){if(!validDate(a)||!validDate(z)||z<a||nights({a,z})>366)throw Error('Choose local dates in order, up to 366 nights apart.')}
const stayId=(site,a,z)=>[site,a,z].join('/')
function safeStay(t){
 if(!t||!locations.has(t.site)||!Number.isInteger(t.night)||t.night<0||typeof t.done!=='boolean')throw Error('Check the saved town and night.')
 checkDates(t.a,t.z)
 if(t.night>=Math.max(1,nights(t)))throw Error('That night is outside the stay.')
 try{if(!t.tz||typeof t.tz!=='string'||t.tz.length>60)throw Error();new Intl.DateTimeFormat('en-US',{timeZone:t.tz}).format(0)}catch{throw Error('Choose a valid time zone.')}
 const a=t.bookedA??t.a,z=t.bookedZ??t.z
 checkDates(a,z)
 const id=t.id??stayId(t.site,a,z)
 const ids=id.split('/')
 if(+ids[0]!==t.site||ids.length!==3)throw Error('Unknown receipt for a stay.')
 checkDates(ids[1],ids[2])
 const source=t.source??''
 if(!/^(?:[a-f0-9]{24})?$/.test(source))throw Error('The itinerary record couldn’t be matched.')
 const set=t.signed??(t.done?[dateOf(t.a,t.night)]:[])
 if(!Array.isArray(set)||set.length>400||set.some(d=>!validDate(d)))throw Error('Invalid postmark date.')
 const signed=[...new Set(set)].sort()
 return {id,site:t.site,a:t.a,z:t.z,tz:t.tz,bookedA:a,bookedZ:z,source,night:t.night,signed,done:signed.includes(dateOf(t.a,t.night)),flight:!!t.flight,manual:!!t.manual,skip:!!t.skip,
  ...(t.voyages?{voyages:checkedLog(t.voyages)}:{}),
  ...(validDate(t.returnDate)&&t.returnDate<t.a?{returnDate:t.returnDate}:{}),
  ...(typeof t.approved==='string'&&/^[\d./-]{1,60}$/.test(t.approved)?{approved:t.approved}:{})}
}
const byTime=(a,b)=>a.a.localeCompare(b.a)||a.z.localeCompare(b.z)||a.id.localeCompare(b.id)
const overlaps=(a,b)=>!a.skip&&!b.skip&&a.a<b.z&&a.z>b.a&&nights(a)>0&&nights(b)>0
function validateStays(items){
 if(!Array.isArray(items)||items.length>1000)throw Error('The book supports up to 1,000 stays.')
 const seen=new Set(),rows=items.map(safeStay).sort(byTime)
 let previous
 for(const t of rows){
  if(seen.has(t.id))throw Error('This work stay already exists.')
  if(!t.skip&&nights(t)){
   if(previous&&overlaps(previous,t))throw Error('Those dates overlap '+locations.get(previous.site).label+' and '+locations.get(t.site).label+'. Review both stays.')
   previous=t
  }
  seen.add(t.id)
 }
 return rows
}
function stayByName(city,a,z,zone,source='',flight=false){
 const p=resolve(city.trim().replace(/Augusta-Richmond County(?: consolidated government[^,]*)?, GA/i,'Augusta, GA'))
 if(!p||p.region)throw Error('Check the US city and state. Try a nearby spelling from the atlas.')
 if(!zone)zone=p.zone
 const id=stayId(p.site,a,z),known=memories[id]
 const row=safeStay({id,site:p.site,a,z:source&&known?.correctedZ||z,bookedA:a,bookedZ:z,tz:zone,night:0,done:false,manual:!!(source&&known?.correctedZ),source,flight})
 return row
}
function safeMix(m){
 const next={...mix}
 for(const k of ['music','effects','guide','receiver'])if(Number.isInteger(m?.[k])&&m[k]>=0&&m[k]<=100)next[k]=m[k]
 next.muted=m?.muted===true
 return next
}
function acceptScan(data){
 scanReport=data.scan
 signature=data.version
 scanWarnings=[...scanReport.warnings]
 amendments=new Map()
 for(const h of scanReport.held)held.add(h)
 for(const record of scanReport.stays)if(!scanReport.held.includes(record.source))held.delete(record.source)
 if(data.fileErrors)scanWarnings.push('A recording needs review on the Latitude.')
 const newRows=[]
 for(const raw of scanReport.stays){
  try{
   const row=stayByName(raw.city,raw.a,raw.z,'',raw.source,raw.flight)
   const exists=stays.find(s=>s.site===row.site&&s.bookedA===row.bookedA&&s.bookedZ===row.bookedZ)
   if(exists){
    if(exists.source!==row.source||exists.flight!==row.flight){
     exists.source=row.source;exists.flight=row.flight
     newRows.push(exists)
    }
    continue
   }
   const exact=stays.find(s=>!s.source&&key(s)===key(row))
   if(exact){
    Object.assign(exact,{source:row.source,flight:row.flight,bookedA:row.bookedA,bookedZ:row.bookedZ})
    newRows.push(exact);continue
   }
   const candidates=stays.filter(s=>s.site===row.site&&(s.id===row.id||s.bookedA===row.bookedA||overlaps({...s,skip:false,a:s.bookedA,z:s.bookedZ},row)))
   if(candidates.length>1){scanWarnings.push(raw.city+' overlaps multiple bookings. Check the dates.');continue}
   const changed=candidates[0]
   if(changed){
    amendments.set(changed.id,row)
    continue
   }
   const conflict=stays.find(s=>overlaps(s,row))
   if(conflict){scanWarnings.push(raw.city+' overlaps '+locations.get(conflict.site).label+'. Check the dates before adding it.');continue}
   if(stays.length>=1000){scanWarnings.push('The travel book is full.');break}
   chooseNight(row,true)
   stays.push(row);newRows.push(row)
  }catch{scanWarnings.push(raw.city+' · '+raw.a+' to '+raw.z+' needs a town or date check. Use Add a work stay.')}
 }
 stays.sort(byTime)
 if(held.size)scanWarnings.push('A cancellation or conflict needs review. The original stays are still here. Open Edit dates to exclude any cancelled stay.')
 if(amendments.size)scanWarnings.push('A booking changed. Open Edit dates on the marked stay to review it. Your dates are unchanged.')
 if(Array.isArray(data.signals))channels=data.signals
 return newRows
}
function edited(t,arrive,leave,zone,skip=false,booking=null){
 checkDates(arrive,leave)
 const current=dateOf(t.a,t.night),days=nights({a:arrive,z:leave})
 const night=Math.max(0,Math.min(days-1,Math.round((Date.parse(current)-Date.parse(arrive))/DAY)))
 const bookedA=booking?.bookedA||t.bookedA,bookedZ=booking?.bookedZ||t.bookedZ
 const next=safeStay({...t,a:arrive,z:leave,tz:zone,bookedA,bookedZ,source:booking?.source||t.source,flight:booking?.flight??t.flight,
  night,skip,manual:arrive!==bookedA||leave!==bookedZ||zone!==locations.get(t.site).zone,...(booking?{approved:booking.id}:{})})
 const candidate=stays.map(s=>s.id===t.id?next:s)
 validateStays(candidate)
 chooseNight(next)
 next.done=next.signed.includes(dateOf(next.a,next.night))
 return next
}
function docState(){
 const preserve=trip&&!trip.sample&&!trip.skip&&stays.some(t=>t.id===trip.id)
 const resume=preserve?{id:trip.id,phase:['cover','letter','tune','reply','sail'].includes(stage)?stage:'cover',u:Math.round(clamp(playhead)*1000)/1000}:null
 return {edition:'window-2',stays:stays.map(safeStay),resume,mix:{...mix},marks:[...bookMarks],links:{...attachments},holds:[...held].sort()}
}
function showSave(label,problem=false){
 put('saved',label);$('saved').classList.toggle('problem',problem)
 $('fixSave').hidden=!problem
 put('saveWarning',problem?saveProblem:'')
}
function saveNow(){
 if(!loaded)return
 try{waiting=docState()}catch(e){saveProblem=e.message;showSave('Unsaved',true);return}
 dirty=true
 if(blockSave||saveProblem)return
 if(!inFlight)inFlight=flushSaves()
 return inFlight
}
async function flushSaves(){
 showSave('Saving…')
 try{
  while(waiting){
   const send=waiting;waiting=null
   try{
    const r=await api('save',{rev:version,doc:send},{keepalive:JSON.stringify(send).length<42000})
    version=r.rev
   }catch(err){
    waiting=waiting||send
    blockSave=err.status===409
    saveProblem=blockSave?'Another window saved first. Keep a backup of these changes, then open the current book.':'Couldn’t save to HomeHub. Keep this window open and retry, or export a backup.'
    showSave('Changes unsaved',true)
    return
   }
  }
  dirty=false;showSave('Saved to HomeHub')
 }finally{inFlight=null}
}
function download(content,type,name){
 const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([content],{type}));link.download=name;link.click()
 setTimeout(()=>URL.revokeObjectURL(link.href),60000)
}

function importedRows(data){
 if(!['window-1','window-2'].includes(data?.edition)||!Array.isArray(data.stays))throw Error('Choose a Night Mail backup.')
 const legacy=data.edition==='window-1'
 return validateStays(data.stays.map(item=>{
  const t=safeStay(item)
  forgetLocalReels(t)
  if(!legacy)return t
  const original=Object.entries(memories).find(([id,h])=>h.at===key(t))
  if(!original)return {...t,source:''}
  const [id,h]=original,[,a,z]=id.split('/')
  return safeStay({...t,id,bookedA:a,bookedZ:z,manual:!!h.correctedZ,source:''})
 }))
}
function backupConflict(data){
 const rows=importedRows(data)
 const conflicts=[]
 for(const item of rows){
  const old=stays.find(t=>t.id===item.id||key(t)===key(item)||memories[t.id]?.at===key(item))
  if(old&&(key(old)!==key(item)||old.skip!==item.skip||old.tz!==item.tz))conflicts.push(locations.get(old.site).label)
 }
 return {conflicts:[...new Set(conflicts)],count:rows.length}
}
function restoreBackup(data,useBackup=false){
 const rows=importedRows(data),result=stays.slice()
 const legacy=data.edition==='window-1'
 let different=0,changes=0
 const remap=new Map()
 for(const item of rows){
  const idx=result.findIndex(t=>t.id===item.id||key(t)===key(item)||memories[t.id]?.at===key(item))
  if(idx<0){result.push(item);changes++;remap.set(item.id,item.id);continue}
  const old=result[idx]
  if(key(item)!==key(old)||old.skip!==item.skip||old.tz!==item.tz)different++
  const chosen=useBackup?item:old
  const signed=[...new Set([...old.signed,...item.signed])].sort()
  let night=chosen.night
  if(legacy&&!old.done){
   const first=signed.find(d=>d>=chosen.a&&(nights(chosen)?d<chosen.z:d===chosen.a))
   if(first)night=Math.round((Date.parse(first)-Date.parse(chosen.a))/DAY)
  }
  const merged=safeStay({...chosen,id:old.id,source:old.source||item.source,flight:old.flight||item.flight,
   bookedA:old.bookedA,bookedZ:old.bookedZ,manual:chosen.manual||chosen.a!==old.bookedA||chosen.z!==old.bookedZ,
   ...(old.voyages||item.voyages?{voyages:mergeLog(old.voyages,item.voyages,useBackup)}:{}),
   signed,night,returnDate:old.returnDate||item.returnDate})
  remap.set(item.id,merged.id)
  if(JSON.stringify(merged)!==JSON.stringify(old)){result[idx]=merged;changes++}
 }
 const checked=validateStays(result)
 let cursor=null
 if(useBackup&&!legacy&&data.resume&&['cover','tune','letter','reply','sail'].includes(data.resume.phase)&&Number.isFinite(data.resume.u)){
  cursor={id:remap.get(data.resume.id),phase:data.resume.phase,u:clamp(data.resume.u)}
 }
 stays=checked
 if(useBackup&&!legacy&&data.mix){
  mix=safeMix(data.mix);quiet();pauseMusic();sound=false;adjust();initMix()
 }
 return {rows:changes,different,cursor}
}
let oldAvailable=''
function availabilityKey(){return stays.map(t=>!t.skip?Math.floor((Date.now()-local(t.a,nights(t)?18:9,t.tz))/3600000):0).join('/')}
function busyBook(){
 return dirty||inFlight||blockSave||$('owner').open||$('edit').open||$('restore').open||$('soundPanel').open
}
function canFollow(){
 return !busyBook()&&stage!=='sail'&&active&&!playing&&!rxBusy&&!rxLocked&&!clipNode&&!$('receiver').open&&
  !$('nights').open&&!$('details').open&&!$('manual').open&&!$('scrub').matches(':active')
}
async function refresh(force=false){
 if(checking||!loaded||busyBook()||!active)return
 checking=true
 try{
  const data=await api('check',{version:signature,size:updateBytes,force})
  if(data.rev<version||busyBook()||!active)return
  const syncChanged=syncedAt!==data.syncedAt
  syncedAt=data.syncedAt
  if(data.rev>version){
   if(!canFollow()){showSave('Newer progress on HomeHub');return}
   const previous=version
   const latest=await api('open')
   // An edit can begin while the new book is in flight.
   if(version!==previous||latest.rev<=version||!canFollow())return
   applyBook(latest)
   if($('book').open)renderBook()
   return
  }
  if(!saveProblem)showSave('Saved to HomeHub')
  skyStatus=data.skyStatus
  const skyChanged=!!data.sky&&data.sky.length>0
  if(skyChanged)growArchive(data.sky)
  const lastHeld=JSON.stringify([...held].sort())
  if(data.notes)memories=data.notes
  const extras=data.scan?acceptScan(data):[]
  wheelhouse.sync()
  const holdChanged=lastHeld!==JSON.stringify([...held].sort())
  const timed=availabilityKey()
  const timeChanged=timed!==oldAvailable
  oldAvailable=timed
  if(!trip||!eligible(trip)){
   const entered=firstStop()
   if(entered){chooseNight(entered,!hasLetter(entered));openTrip(entered)}
   else if(trip||timeChanged||extras.length)landing()
  }else if((skyChanged||timeChanged)&&night&&stage!=='tune'&&stage!=='reply'&&stage!=='sail')openTrip(trip,false)
  if(extras.length||holdChanged)saveNow()
  if($('book').open&&!$('edit').open&&(force||syncChanged||data.scan||skyChanged||timeChanged))renderBook()
  if(data.scan||skyChanged||timeChanged){
   showNotice()
   if($('receiver').open&&!rxBusy)renderCaptures()
   if(data.scan&&stage==='cover'&&trip&&eligible(trip))openTrip(trip,false)
   if(data.scan&&stage==='letter'&&trip){stamp();paintReceipt()}
  }
  if(force)put('error',scanWarnings.length?'HomeHub checked. Review the notes above.':extras.length?extras.length+' stays added or updated.':'HomeHub checked. No trip changes.')
 }catch{
  if(!dirty&&!blockSave)showSave('Sync paused · reconnecting…')
  if(force)put('error','Couldn’t refresh the book. Check your HomeHub connection.')
 }
 finally{checking=false}
}
addEventListener('beforeunload',e=>{if(dirty||inFlight){e.preventDefault();e.returnValue=''}})
