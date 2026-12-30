'use strict';
// These optional tuning hints do not create a visit, open a radio, or unlock a letter.
let planTicket=0,planTopic='',planReading=false
function resetPlan(){
 ++planTicket;planReading=false
 put('planTune',$('band').value==='picture'?'Show ISS passes':'Find a channel')
 $('tuneResult').replaceChildren()
 $('planTune').disabled=rxBusy
}
function townHints(mode,town){
 const id=mode+'/'+(town?.site||'')
 if(id!==planTopic){planTopic=id;resetPlan()}
 $('tuning').hidden=!(mode==='picture'||mode==='weather'&&!town)
 $('pictureHelp').hidden=mode!=='picture'
 $('lookupLabel').hidden=!!town
 $('lookupTown').disabled=rxBusy
 $('planTune').disabled=rxBusy||planReading
 put('planTune',planReading?'Checking…':mode==='weather'?'Find a channel':'Show ISS passes')
}
function suggestedStation(town){
 if(stationCache.has(town.site))return stationCache.get(town.site)
 const rows=db.radio.map(r=>{
  const distance=mapKit.route(town,{lat:r[4]/1000,lon:r[5]/1000}).km
  const same=distance<105&&town.state.ab===r[2]&&town.name.toLowerCase()===r[1].toLowerCase()
  return {frequency:162400000+r[3]*25000,name:r[0],distance,same}
 }).filter(r=>bands.weather.hz.includes(r.frequency)).sort((a,b)=>Number(b.same)-Number(a.same)||a.distance-b.distance)
 const result=rows[0]||null
 if(result){
  const other=rows.find(s=>s.frequency!==result.frequency&&s.distance<105)
  result.hint='Try '+result.name+' on '+frequencyLabel(result.frequency)+' first.'+(other?' If it’s unclear, try '+frequencyLabel(other.frequency)+' ('+other.name+').':'')
 }
 stationCache.set(town.site,result)
 return result
}
function listeningWindows(data,p,now=Date.now()){
 if(!Number.isInteger(data.start)||data.start>now||data.start<now-2*3600000)throw Error('Refresh the forecast before planning a listen.')
 const points=Uint8Array.from(atob(data.positions),v=>v.charCodeAt(0))
 if(points.length!==6*(38*60+1))throw Error('Incomplete forecast. Try again later.')
 const xyz=[],view=new DataView(points.buffer)
 let prior=null
 for(let i=0;i<points.length;i+=6){
  const row=[0,2,4].map(j=>view.getInt16(i+j,true)/4)
  const radius=Math.hypot(...row),step=prior?Math.hypot(...row.map((z,i)=>z-prior[i])):445
  prior=radius>6600&&radius<7000&&step>410&&step<470?row:null
  xyz.push(prior)
 }
 // The observer receives a dense array, but no missing minute is eligible for a pass.
 const observe=geo.observerForSeries({start:data.start,xyz:xyz.map(row=>row||[0,0,0])},p.lat,p.lon)
 const chances=[]
 let rise=0,peak=null,known=false
 for(let i=0;i<xyz.length;i++){
  if(!xyz[i]){rise=0;peak=null;known=false;continue}
  const point=observe(i)
  if(point.elevation<=0){
   if(known&&peak&&peak.elevation>=15){
    const start=peak.time-105000,end=peak.time+105000
    if(start>=rise&&end<=point.time-MIN&&start>=now&&start<now+36*3600000){
     chances.push({start,end,peak:peak.time,elevation:Math.round(peak.elevation)})
    }
   }
   known=true;rise=0;peak=null
  }else if(known){
   if(!rise)rise=point.time
   if(!peak||peak.elevation<point.elevation)peak=point
  }
 }
 return chances
}
function timeField(ms,tz){
 return fmt(ms,{weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'},tz)
}
async function planReception(){
 if(rxBusy)return
 resetPlan()
 const mode=$('band').value
 if(mode!=='picture'&&mode!=='weather')return
 const town=locations.get(+$('where').value)||resolve($('lookupTown').value.trim())
 if(!town||town.region||!town.zone){put('tuneResult','Use the city and two-letter state, like Portland, OR.');return}
 if(mode==='weather'){
  const near=suggestedStation(town)
  if(!near||!bands.weather.hz.includes(near.frequency)){put('tuneResult','Try the seven NOAA channels.');return}
  $('frequency').value=String(near.frequency)
  put('tuneResult',town.label+' · '+near.hint+' Check the broadcast by ear.')
  return
 }
 const ticket=planTicket
 const zone=stays.find(t=>t.site===town.site&&signalNight({start:Date.now(),seconds:1},t)>=0)?.tz||town.zone
 planReading=true;$('planTune').disabled=true;put('planTune','Checking…')
 try{
  const data=await api('passes')
  if(ticket!==planTicket)return
  const passes=listeningWindows(data,town)
  const panel=$('tuneResult')
  panel.append(tag('strong',town.label+' · Estimated starts for a 3½-minute listen'))
  if(!passes.length)panel.append(tag('p','No complete high pass in the available forecast for the next 36 hours.','note'))
  for(const pass of passes.slice(0,3)){
   const at=Math.round(pass.start/MIN)*MIN
   panel.append(tag('div',timeField(at,zone)+' · peak near '+pass.elevation+'°'))
  }
  panel.append(tag('div','NASA estimates only. Check again before listening. No recording is scheduled.','note'))
 }catch(e){if(ticket===planTicket)put('tuneResult','No forecast available. Check the laptop’s clock and connection, then try again. The receiver works offline.')}
 finally{
  if(ticket===planTicket){planReading=false;$('planTune').disabled=rxBusy;put('planTune','Show ISS passes')}
 }
}
$('planTune').onclick=planReception
$('lookupTown').oninput=()=>{resetPlan();townHints($('band').value,null)}
$('lookupTown').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();planReception()}}
$('frequency').onchange=()=>{if($('band').value==='weather')resetPlan()}
