'use strict';
const $=id=>document.getElementById(id)
const DAY=86400000, MIN=60000,begin=Date.UTC(2026,6,1),rad=Math.PI/180
let riverKit,companion="Fig"
const named=text=>typeof text==="string"?text.replace(/\bFig\b/g,()=>companion):text
let ink,art,sky,moon,geo,mapKit,match,radioKit,clamp,random,halo,star,oval,wash,line,path
const view=$('view'),c=view.getContext('2d'),bg=document.createElement('canvas'),b=bg.getContext('2d')
const reduce=matchMedia('(prefers-reduced-motion: reduce)').matches
let places,locations,raw,index,resolve,states,db,cat,trip,night,playhead=0,playing=false,startTime,stage='cover',scene,ctx,osc,gain,sound=false,tail=0,frame=0,active=true,grace=0
let memories={}, updateBytes=0,activity=new Map(),channels=[], syncedAt=null
const windows=new Map(),stationCache=new Map()
let stays=[], op=0, mode='window'
const zoneNames={'America/New_York':'Eastern','America/Chicago':'Central','America/Denver':'Mountain','America/Los_Angeles':'Pacific','America/Phoenix':'Arizona','America/Anchorage':'Alaska','Pacific/Honolulu':'Hawaii'}
const fmt=(ms,opt={},zone='UTC')=>new Intl.DateTimeFormat('en-US',{timeZone:zone,...opt}).format(ms)
const dayName=day=>fmt(Date.parse(day),{month:'short',day:'numeric',weekday:'short'})
const dateLabel=(t)=>fmt(Date.parse(t.a),{month:'short',day:'numeric',...(t.a.slice(0,4)!==t.z.slice(0,4)?{year:'numeric'}:{})})+(t.a===t.z?'':' – '+fmt(Date.parse(t.z),{month:'short',day:'numeric'}))+', '+t.z.slice(0,4)
const tm=(ms,t=trip)=>fmt(ms,{hour:'numeric',minute:'2-digit',timeZoneName:'short'},t.tz)
const dateOf=(a,n)=>new Date(Date.parse(a)+n*DAY).toISOString().slice(0,10)
const nights=t=>(Date.parse(t.z)-Date.parse(t.a))/DAY
const key=t=>[t.site,t.a,t.z].join('/')
const compass=a=>['N','NE','E','SE','S','SW','W','NW'][Math.round(a/45)%8]
function local(date,h,tz){
 const goal=Date.parse(date+'T00:00:00Z')+h*3600000
 let ms=goal
 for(let i=0;i<3;i++){
  const parts=Object.fromEntries(new Intl.DateTimeFormat('en-US',{year:'numeric',month:'2-digit',day:'2-digit',hour:'numeric',minute:'2-digit',hourCycle:'h23',timeZone:tz}).formatToParts(ms).map(r=>[r.type,r.value]))
  ms+=goal-Date.UTC(+parts.year,parts.month-1,parts.day,parts.hour,parts.minute)
 }
 return ms
}
async function unpack(encoded){
 const bytes=Uint8Array.from(atob(encoded),x=>x.charCodeAt(0))
 return await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
}
async function atlas(){
 let bundle
 ;[ink,art,sky,moon,geo,mapKit,match,radioKit,bundle,riverKit]=await Promise.all([
  import('../ink.js'),import('../watch/watch-cat.js'),import('../post/navigators.js'),
  import('../post/almanac.js'),import('../post/orbit.js'),import('../flight/country.js'),
  import('../globe/stops.js'),import('../post/radio.js'),api('atlas'),import('../travels/river.js')
 ])
 ;({clamp,random,halo,star,oval,wash,line,path}=ink)
 const {placeData,trackData}=bundle
 const [packed,positions]=await Promise.all([unpack(placeData),unpack(trackData)])
 db=JSON.parse(new TextDecoder().decode(packed))
 raw=new Int16Array(positions)
 for(let j=0;j<3;j++)for(let i=3;i<raw.length;i++)raw[i]+=raw[i-3]
 if(raw.length!==3*(182*1440+1))throw Error('Missing orbit data')
 states=Object.entries(db.states).map(([ab,s])=>({...s,ab,site:s.fips*100000}))
 const lookup=new Map(states.map(s=>[s.fips,s]))
 places=db.places.map(([site,name,lat,lon,x,y],i)=>{
   name=name.replace(/-Richmond County(?: consolidated government.*)?$/i,'')
   const state=lookup.get(Math.floor(site/100000))
   return {site,name,zone:db.zones[0][db.zones[1][i]],lat:lat/1000,lon:lon/1000,x,y,state,label:name+', '+state.ab}
 })
 locations=new Map(places.map(p=>[p.site,p]))
 index={states,places,get:id=>locations.get(id)||{region:true,state:states.find(s=>s.site===id)}}
 const gazetteer=match.stationList(index)
 const shortNames={'boise, id':'Boise City, ID','nashville, tn':'Nashville-Davidson, TN','athens, ga':'Athens-Clarke County, GA','macon, ga':'Macon-Bibb County, GA','lexington, ky':'Lexington-Fayette, KY','butte, mt':'Butte-Silver Bow, MT','honolulu, hi':'Urban Honolulu, HI','louisville, ky':'Louisville/Jefferson County, KY'}
 resolve=label=>gazetteer(label)||gazetteer(shortNames[label.trim().toLowerCase().replace(/,\s*/,', ')]||'')
}

function growArchive(data){
 const extension=Uint8Array.from(atob(data),s=>s.charCodeAt(0))
 if(extension.length%6||extension.length<updateBytes)throw Error('Unrecognized orbit update')
 if(extension.length===updateBytes)return
 const base=3*(182*1440+1),archive=new Int16Array(base+extension.length/2)
 archive.set(raw.subarray(0,base))
 archive.set(new Int16Array(extension.buffer),base)
 for(let i=base;i<archive.length;i+=3){
  const radius=Math.hypot(archive[i],archive[i+1],archive[i+2])/4
  const step=Math.hypot(archive[i]-archive[i-3],archive[i+1]-archive[i-2],archive[i+2]-archive[i-1])/4
  if(radius&&(!(6600<radius&&radius<7000)||((archive[i-3]||archive[i-2]||archive[i-1])&&(step<410||step>470))))archive.fill(0,i,i+3)
 }
 raw=archive;updateBytes=extension.length;windows.clear()
}
const archiveEnd=()=>begin+(raw.length/3-1)*MIN
const windowBounds=(t,i=t.night)=>{
 const date=dateOf(t.a,i),day=!nights(t)
 return {date,day,lo:local(date,day?9:18,t.tz),hi:local(date,day?17:30,t.tz)}
}
const isAvailable=(t,i=t.night)=>!t.skip&&windowBounds(t,i).lo<=Date.now()
const playable=t=>isAvailable(t,0)
function findPasses(p,lo,hi,target){
 const limit=Math.min(hi,Date.now())
 let full=lo>=begin&&hi<=Math.min(archiveEnd(),Date.now())
 const first=Math.max(0,Math.ceil((lo-begin)/MIN)),last=Math.min(raw.length/3-1,Math.floor((limit-begin)/MIN))
 if(last-first<6)return {passes:[],full:false}
 const xyz=[]
 for(let i=first;i<=last;i++)xyz.push([raw[i*3]/4,raw[i*3+1]/4,raw[i*3+2]/4])
 const read=geo.observerForSeries({start:begin+first*MIN,xyz},p.lat,p.lon)
 let group=[],prior=false,options=[]
 for(let i=0;i<xyz.length;i++){
  const row=xyz[i]
  if(!row.some(Boolean)){group=[];prior=false;full=false;continue}
  const v=read(i)
  if(v.elevation<=0){
   if(group.length>=5){
    const low=group.reduce((a,b)=>a.range<b.range?a:b)
    const high=group.reduce((a,b)=>a.elevation>b.elevation?a:b)
    if(high.elevation>4&&low!==group[0]&&low!==group.at(-1)){
      const dark=moon.solarHeight(low.time,p)<-6
      const score=(dark?50:0)-Math.abs(target-low.time)/3600000*7+Math.min(20,high.elevation)
      options.push({samples:group,low,high,dark,score})
    }
   }
   group=[];prior=true
  }else if(prior)group.push(v)
 }
 return {passes:options.sort((a,b)=>b.score-a.score),full}
}

function makeNight(t){
 const {date,day,lo,hi}=windowBounds(t)
 const tag=[t.site,date,day,t.tz,Date.now()<hi?Math.floor(Date.now()/MIN):0].join(':')
 if(windows.has(tag))return windows.get(tag)
 const p=locations.get(t.site)
 if(!p)throw Error('This town isn’t in the installed US atlas.')
 const target=Math.max(lo,Math.min(Date.now(),local(date,day?13:22,t.tz)))
 const {passes,full}=findPasses(p,lo,hi,target)
 const pass=passes[0]??null
 const instant=pass?.low.time??target
 const stars=sky.navigators(instant,p.lat,p.lon)
 const a=moon.almanac(date,p.lat,p.lon)
 const focus=stars.find(s=>s.bright&&s.alt<73&&s.alt>23)||stars[0]
 const n={p,day,date,lo,hi,pass,passes,stars,a,focus,instant,full,tz:t.tz,valid:lo<=Date.now(),near:null,matchStar:false}
 n.lore=discoverNight(n)
 if(n.lore){
  const h=n.lore
  n.instant=h.when
  n.stars=sky.navigators(h.when,p.lat,p.lon)
  const near=n.stars.find(s=>s.name===h.star)
  if(h.kind==='alignment'){
   n.pass=passes[h.passIndex]
   n.matchStar=true
   n.near={...near,name:h.star,i:h.sampleIndex,time:h.when,angle:h.angle}
  }else if(near)n.focus=near
 }
 n.dark=moon.solarHeight(n.instant,p)<-6
 if(windows.size>=256)windows.delete(windows.keys().next().value)
 windows.set(tag,n)
 return n
}
function summaries(t){
 const xs=[]
 for(let i=0;i<Math.max(1,nights(t));i++){
  if(!isAvailable(t,i))break
  const n=makeNight({...t,night:i})
  xs.push({date:n.date,index:i,lore:n.lore,full:n.full,stamp:n.instant,open:n.hi>Date.now()})
 }
 return xs
}
function chooseNight(t,fromStart=false){
 // Rare skies stay marked in Change night and in the letter follow-up.
 if(fromStart||!playable(t)||!isAvailable(t))t.night=0
}
function stampTime(ms,t=trip){
 return fmt(Math.round(ms/MIN)*MIN,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'},t.tz)
}
function whySky(n=night){
 if(n.lore)return 'Fig found a connection'
 if(n.hi>Date.now())return 'This night is unfolding'
 return n.full?'A quiet '+(n.day?'day':'night'):'Orbit data incomplete'
}
function marker(n,u){
 const a=n.pass?.samples
 if(!a){
  const diff=u*360-n.focus.az
  return {range:Math.min(Math.abs(diff),360-Math.abs(diff)),elevation:n.focus.alt,azimuth:u*360,hz:310+clamp(1-Math.abs(Math.sin(diff*rad/2)))*340,time:n.instant}
 }
 const pos=clamp(u)*(a.length-1),k=Math.min(a.length-2,Math.floor(pos)),f=pos-k
 const lerp=key=>a[k][key]+(a[k+1][key]-a[k][key])*f
 const v=i=>(a[Math.min(a.length-1,i+1)].range-a[Math.max(i-1,0)].range)/(i&&i<a.length-1?120:60)
 const velocity=v(k)+(v(k+1)-v(k))*f
 const azimuth=(a[k].azimuth+((a[k+1].azimuth-a[k].azimuth+540)%360-180)*f+360)%360
 if(n.matchStar){const pt=loreMarker(n.pass,pos,n.p,n.near.name);return {...pt,hz:280+480*Math.exp(-pt.gap/17),velocity}}
 const gap=0
 return {range:lerp('range'),elevation:lerp('elevation'),azimuth,time:lerp('time'),gap,hz:500-40*velocity,velocity}
}
const bull=n=>n.pass?(n.matchStar?n.near.i:n.pass.samples.indexOf(n.pass.low))/(n.pass.samples.length-1):n.focus.az/360
const onTarget=(n,u)=>n.pass?Math.abs(u-bull(n))<=.071:marker(n,u).range<10
function previous(t){return stays.filter(s=>!s.skip&&s.id!==t.id&&s.site===t.site&&s.z<t.a).sort((a,b)=>b.a.localeCompare(a.a))[0]}
function figLetter(t,n){
 const earlier=t.sample||!t.returnDate?null:{a:t.returnDate}
 const memory=!t.sample&&memories[t.id]?.at===key(t)?memories[t.id].words:null
 const letterIndex=(t.site+Math.floor(Date.parse(n.date)/DAY))%6
 const greeting=memory?memory[0]:earlier?'I knew this window. Last time we were here it was '+dayName(earlier.a)+'.':nights(t)>1?'You left the suitcase open. I kept your place in it.':'I put my chin on the sill in '+n.p.name+'. You always leave just enough room for me.'
 const a=n.pass
 const middle=n.lore?n.lore.letter:a?passLine(a,n,t,letterIndex):'I put a circle around '+n.focus.name+' on our chart of '+n.p.name+'. Look '+compass(n.focus.az)+' and up '+Math.round(n.focus.alt)+'°.'
 const closing=memory?memory[1]:earlier?'I like knowing which places we come back to.':n.day?'Next time, I get the window seat.':a?'I folded the bend in its path into this letter. You can take it home.':'I saved a little of this sky for the road home.'
 const crossing=passageLetter(t,n,voyageAt(t,n))
 return [greeting,middle,closing,crossing].filter(Boolean).join('\n\n')+'\n— '+companion
}
function passLine(a,n,t,i){
 const clock=tm(a.low.time,t),miles=Math.round(a.low.range*.621371),elev=Math.round(a.high.elevation)
 const direction=v=>({N:'north',S:'south',W:'west',E:'east',NE:'northeast',SE:'southeast',NW:'northwest',SW:'southwest'})[compass(v)]
 const start=direction(a.samples[0].azimuth),end=direction(a.samples.at(-1).azimuth)
 const lines=[
  'At '+clock+', the station was about '+miles+' miles away. I pressed my nose to the glass to get a little closer.',
  'It came from the '+start+' and slipped away to the '+end+'. The pitch fell. My ears followed.',
  'At '+clock+' I put a paw on the dial, right where that high whistle sank into a hum.',
  'The station traced a line from the '+start+' to the '+end+'. I drew it again here so you could keep it.',
  'It got as high as '+elev+'° on our chart. Then the sound dropped and I knew the station was on its way out.',
  'At '+clock+' there were about '+miles+' miles between us and the station. A long way to send a letter.'
 ]
 return lines[(i<0?n.p.site:i)%lines.length]
}
function journeys(){
 const out=[]
 for(const s of stays.filter(t=>!t.skip)){
  const last=out.at(-1)
  if(last&&((s.source&&last[0].source===s.source)||(!s.source&&!last[0].source&&last.at(-1).z===s.a&&nights(s)&&nights(last.at(-1)))))last.push(s)
  else out.push([s])
 }
 return out
}
function travelOrder(t){
 const groups=journeys(),i=groups.findIndex(g=>g.some(s=>key(s)===key(t)))
 if(i<0||t.sample)return ''
 const items=groups[i],k=items.findIndex(s=>key(s)===key(t))
 return 'Trip '+(i+1)+' of '+groups.length+(items.length>1?' · Stop '+(k+1)+' of '+items.length:'')
}
function nightLabel(t){
 const date=dateOf(t.a,t.night)
 return (nights(t)>0?dayName(date)+' night':dayName(date))
}
function clockLabel(n,t){
 const localEvent=fmt(n.instant,{weekday:'short',day:'numeric',month:'short'},t.tz)
 return (localEvent!==dayName(n.date)?nightLabel(t)+' · ':'')+stampTime(n.instant,t)
}

// The receiver never identifies the ISS. Only a strong clock coincidence earns this note.
// Look at the first busiest decoded second or the middle of a saved audio listen.
function sharedMinute(r,t){
 if(t?.sample||!r||!t||!Number.isFinite(r.start))return null
 const i=signalNight(r,t)
 if(i<0||!eligible(t,i)||linkedStay(r)?.id!==t.id)return null
 const fields=fieldMode(r.mode)
 const j=fields?peakBin(r):Math.floor(r.seconds/2)
 if(!r.bins?.length||fields&&r.bins[j]<1)return null
 const at=r.start+j*1000+500
 if(at>Date.now()||at<begin||at>=archiveEnd())return null
 const p=locations.get(t.site)
 const {passes}=findPasses(p,at-16*MIN,at+16*MIN,at)
 for(const pass of passes){
  const k=pass.samples.findIndex(s=>s.time<=at&&at<s.time+MIN)
  if(k<0||k+1>=pass.samples.length)continue
  const left=pass.samples[k],right=pass.samples[k+1]
  if(right.time-left.time!==MIN||right.time>Date.now()||Math.min(left.elevation,right.elevation)<30)continue
  const stamp=fmt(at,{hour:'numeric',minute:'2-digit',timeZoneName:'short'},t.tz)
  const which=fields?'the busiest second':'the middle'
  return {at,stamp,caption:'At '+stamp+', '+which+' of your listen fell between two NASA positions that both put the ISS at least 30° above '+p.name+'’s horizon. The times line up. This doesn’t identify the transmitter.'}
 }
 return null
}
function letterFollowUp(t){
 const index=s=>s.index!==t.night
 const xs=summaries(t).filter(index)
 const recorded=xs.find(s=>signalsFor(t,s.index).some(r=>!bookMarks.includes(r.id)))
 const found=recorded||xs.find(s=>s.lore&&!openDay(t,s.index))
 if(!found)return null
 return {index:found.index,label:(recorded?'Recording':'Sky note')+' · '+dayName(found.date)+'  →'}
}
