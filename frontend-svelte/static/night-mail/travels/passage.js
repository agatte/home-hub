'use strict';
// The crossing is fiction. Only the clock, chart and explicitly linked receiver item
// describe the real stop. These functions also run without audio, network or a clock.
const quays=[
 {x:56,kind:'mill',label:'West Mill',card:'A sheet of light',find:'Pressed fern',detail:'A fern ran through the rollers with the paper. Every little vein came out in green.',clue:'A broad wheel takes the river up and lets it fall in ribbons.',gift:'A fern was drying under the wheel. I pressed it flat between our pages.'},
 {x:204,kind:'bridges',label:'Twin Bridges',card:'The back of the envelope',find:'Train ticket',detail:'A ticket is caught under the second rail. Two tiny holes, side by side. Fig pats it into your pocket.',clue:'Two arches carry one line of freight over the water.',gift:'Your ticket says one passenger. I fit in your pocket so I think it counts.'},
 {x:352,kind:'shed',label:'Boat Shed',card:'A pattern for the sail',find:'Red thread',detail:'There’s a spool of red thread in the rafters. Fig unravels just enough to follow you back to the boat.',clue:'Look for the low red roof where the spare sails sleep.',gift:'I borrowed some red thread and sewed the fold of the map. You tugged on the other end.'},
 {x:500,kind:'post',label:'Post Office',find:'Paw print',detail:'In the sorting tray is a single ink pad. Fig steps in it. Now the blank envelope has a return address.'},
 {x:648,kind:'canal',label:'Two Lakes',card:'The short water between',find:'Lock key',detail:'A little brass key was left in the gate. Fig has found the one warm patch of metal.',clue:'One lake is higher than the other. Find the narrow water between.',gift:'For a moment we floated exactly level with the grass on the bank. I could almost step off.'},
 {x:796,kind:'light',label:'East Light',card:'The lantern keeper',find:'Sea glass',detail:'The lantern turns a chip of green glass into a small bright fish. Fig has nearly caught it twice.',clue:'A revolving beam combs the eastern bank for a boat.',gift:'I put the green glass on the sill. Now there’s a little patch of sea inside the cabin.'},
 {x:944,kind:'stars',label:'Star House',card:'The roof that opens',find:'Brass star',detail:'A brass star has worked loose from the dome. It fits in a buttonhole on your coat.',clue:'The last roof upriver opens in the middle to let the sky in.',gift:'I stood in the open roof until my whiskers were wet. You had the towel ready.'}
]
const sailSteps=['dial','river','works','sky','paper','sent']
const lanes=['Far','Middle','Near']
const logLimits={port:6,lane:2,berth:2,dial:100,x:1000,visits:127,press:63,turn:23,record:Number.MAX_SAFE_INTEGER,flags:31}
function checkedLog(entries){
 const out={}
 if(!entries||Array.isArray(entries)||typeof entries!=='object'||Object.keys(entries).length>400)throw Error('Check the boat log.')
 for(const [date,v] of Object.entries(entries)){
  if(!validDate(date)||!sailSteps.includes(v?.step)||v.port===3||Object.keys(v).length!==Object.keys(logLimits).length+1+Number('sealed' in v))throw Error('Check the date and landing in the boat log.')
  for(const [k,max] of Object.entries(logLimits)){
   if(!Number.isSafeInteger(v[k])||v[k]<0||v[k]>max)throw Error('Check the boat’s position in the backup.')
  }
  const row={...v}
  if('sealed' in v){
   const a=v.sealed
   if(!a||Object.keys(a).length!==5||a.port===3||!['port','berth','visits','flags','record'].every(k=>Number.isInteger(a[k])&&a[k]>=0&&a[k]<=logLimits[k]))throw Error('Check the sealed crossing.')
   row.sealed={...a}
  }
  out[date]=row
 }
 return out
}
function forgetLocalReels(t){
 for(const v of Object.values(t.voyages||{})){
  v.record=0
  if(v.sealed)v.sealed.record=0
 }
}
function mergeLog(local={},backup={},preferBackup=false){
 const out={...local,...backup}
 for(const day of Object.keys(backup)){
  const a=local[day],b=backup[day]
  if(!a)continue
  const chosen=preferBackup?b:a
  const v={...chosen,visits:a.visits|b.visits,flags:chosen.flags|((a.flags|b.flags)&1)}
  const localPrint=printOf(a),stamp=printOf(chosen)||localPrint||printOf(b)
  if(stamp&&v.step!=='sent')v.sealed={...stamp}
  // Backups contain no recording IDs. Two unrelated recordings can share
  // a port and a berth. Keep the entire local print, never splice in a reel ID.
  if(localPrint){
   if(v.step==='sent')Object.assign(v,localPrint,{visits:v.visits,flags:localPrint.flags|(v.flags&1)})
   else v.sealed={...localPrint}
  }
  out[day]=v
 }
 return out
}
const passageSeed=(t,n)=>(Math.imul(t.site,2654435761)^Math.imul(Date.parse(n.date)/DAY,1597334677))>>>0
const voyageAt=(t,n)=>t?.voyages?.[n.date]
const firstCrossing=(t,n)=>stays.find(s=>!s.skip)?.id===t.id&&t.a===n.date
function signalRoute(r){
 // The strongest interval or busiest second chooses a berth.
 // Ties keep the first occurrence. Position conveys no direction to the sender.
 const port={picture:6,air:1,weather:5,sea:4,fm:2}[r.mode]
 const i=peakBin(r),berth=Math.min(2,Math.floor(3*(i+.5)/r.bins.length))
 const what=['picture','weather'].includes(r.mode)?'strongest audio level':'busiest second'
 const position='second '+(i+1)+' of '+r.bins.length
 return {port,berth,what,position}
}
function lightPrint(r){
 if(!r||!r.bins?.length)return null
 // Emphasize peaks in long captures. Never invent fixes, headings or callsigns.
 const width=Math.min(36,r.bins.length),scale=Math.max(1,...r.bins)
 const bars=Array(width).fill(0)
 r.bins.forEach((v,i)=>{
  const bin=Math.floor(width*i/r.bins.length)
  bars[bin]=Math.max(bars[bin],v/scale)
 })
 return {mode:r.mode,bars,peak:Math.floor(width*peakBin(r)/r.bins.length)}
}
function lightMeaning(r){
 const place={weather:'lanterns on the bank',air:'lights above the bridges',sea:'buoy lights on the water',fm:'lights on the shed',picture:'lights above the dome'}[r.mode]
 return 'The '+place+' follow your '+(['weather','picture'].includes(r.mode)?'recorded audio levels':'report counts')+' from left to right. Gold marks the first peak.'
}
function archivePort(t,n){
 const stops=stays.filter(s=>!s.skip)
 const i=stops.findIndex(s=>s.id===t.id)
 // First four stops make a small paper chart together. Subsequent nights vary
 // with the stay, season and weather of the sky, never with a live location ping.
 if(n.date===t.a&&i>=0&&i<4)return [0,1,2,5][i]
 if(n.lore)return 6
 const month=Number(n.date.slice(5,7))
 if(n.date===t.a&&n.p.lat>43&&(month<=2||month===12))return 4
 return [1,5,2,0,6,4][passageSeed(t,n)%6]
}
function ticketOf(n){
 const visit=stays.find(s=>!s.skip&&Object.entries(s.voyages||{}).some(([d,v])=>
  d>=s.a&&d<=n.date&&(s.a===s.z?d===s.a:d<s.z)&&(v.visits&2)))
 return visit?locations.get(visit.site).name:''
}
function printOf(v){
 if(v?.step==='sent'){
  const {port,berth,visits,flags,record}=v
  return {port,berth,visits,flags,record}
 }
 return v?.sealed
}
function newCrossing(t,n,r,old){
 const seed=passageSeed(t,n)
 const {port,berth}=r?signalRoute(r):{port:archivePort(t,n),berth:firstCrossing(t,n)?1:(seed>>>6)%3}
 const sealed=printOf(old)
 return {...(sealed?{sealed}:{}),port,berth,lane:0,dial:8,x:500,visits:old?.visits||0,record:r?.id||0,step:'dial',
  flags:(old?.flags||0)&1,press:startMachine(port,seed),turn:(northNotch(seed)+5+((seed>>>7)%15))%24}
}
function sailed(t){
 return Object.keys(t.voyages||{}).some(d=>printOf(t.voyages[d])&&d>=t.a&&(t.z===t.a?d===t.a:d<t.z))
}
function paperTrail(t){
 const group=journeys().find(row=>row.some(s=>s.id===t.id))||[t]
 return group.map(s=>{
  const day=Object.keys(s.voyages||{}).sort().find(d=>printOf(s.voyages[d])&&d>=s.a&&(s.z===s.a?d===s.a:d<s.z))
  return {label:locations.get(s.site).name,stamped:!!day,port:day?printOf(s.voyages[day]).port:null,current:s.id===t.id}
 })
}
const souvenirs=v=>quays.filter((q,i)=>v.visits&(1<<i))
// The notch starts at a different bearing for each date. Keep the offset
// relative to the paper so a later orbit update cannot invalidate a save.
const northNotch=seed=>2+(seed>>>14)%20
const paperGap=(v,seed)=>(v.turn-northNotch(seed)+24)%24
const compassBank=v=>v.port<3?'west':'east'
const passageDial=(v,seed)=>24+((seed%56+v.record%56+v.port*7)%56)
const nearestQuay=x=>quays.reduce((a,q)=>Math.abs(q.x-x)<Math.abs(a.x-x)?q:a)
function skyPattern(n){
 const stars=n.stars.filter(s=>s.alt>3)
 const triangle=['Vega','Altair','Deneb'].map(name=>stars.find(s=>s.name===name))
 const chosen=[]
 const add=s=>{if(s&&!chosen.includes(s)&&chosen.length<3)chosen.push(s)}
 if(n.lore){
  add(stars.find(s=>s.name===n.lore.star))
  if(n.lore.companion)add(stars.find(s=>s.name===n.lore.companion.star))
 }else if(triangle.every(s=>s&&s.alt>14))return triangle
 add(stars.find(s=>s.name===n.focus.name))
 // Maximize separation on the same azimuth chart used to print the letter.
 const project=s=>[Math.sin(s.az*rad)*(90-s.alt),Math.cos(s.az*rad)*(90-s.alt)]
 const distance=s=>Math.min(...chosen.map(v=>{
  const [a,b]=project(v),[x,y]=project(s)
  return Math.hypot(x-a,y-b)
 }))
 while(chosen.length<3&&stars.length>chosen.length){
  const options=stars.filter(s=>!chosen.includes(s))
  add(options.sort((a,b)=>distance(b)-distance(a))[0])
 }
 return chosen
}

// Every mechanism is reversible or has a reset. Search only for a nudge, never
// to auto-solve it. The same controls work on a keyboard or by touch.
const machines={
 0:{name:'The watermark press',rule:'Bring all three dies to the gold line. Each handle advances two wheels. The marks wrap after three.',buttons:['Left pair','Outer pair','Right pair'],finish:'Pull the press',win:'Warm paper slips out of the rollers. Three tiny holes let the sky through.'},
 1:{name:'A line across the river',rule:'Join the rails from left to right. Each switch flips a pair of track pieces.',buttons:['Switch 1–2','Switch 2–3','Switch 3–4'],finish:'Send the mail train',win:'A narrow rail line prints on the back of the envelope. Fig follows it with a claw.'},
 2:{name:'The sailmaker’s frame',rule:'Weave a stripe of light straight across the cloth. Each treadle lifts two threads. The top thread drops back down.',buttons:['Left treadle','Cross treadle','Right treadle'],finish:'Cut the sail',win:'The sail lifts in the draught. Pinpricks of light fall on the table.'},
 4:{name:'The lower lock',rule:'Match the chamber to the far lake. The inlet lifts three marks. The drain lowers two. Neither valve can pass the limits.',buttons:['Fill +3','Drain −2'],finish:'Open the gates',win:'The two lines of water meet. A paper boat drifts out of the chamber.'},
 5:{name:'The shutter code',rule:'Match the lanterns to the pattern scratched in the brass. A handle flips the two lamps above it.',buttons:['Lamps 1–2','Lamps 2–3','Lamps 3–4'],finish:'Turn the lamp',win:'The beam sweeps the bank and shines right through the envelope.'},
 6:{name:'The dome shutters',rule:'Slide the roof panels until the openings line up with the three brass marks. Each handle moves two panels one step.',buttons:['West pair','Outer pair','East pair'],finish:'Open the roof',win:'The dome opens. In the quiet, you hear a little paper crackle under a paw.'}
}
function machineKind(port){return port===4?'water':[1,5].includes(port)?'switch':'wheel'}
function machineGoal(port,seed){
 if(port===4)return [1,2,4,5,7][seed%5]
 if(port===1)return 0
 if(port===5)return [5,6,9,10][seed%4]
 return port===6?(seed>>>8)%27:13
}
function cogs(k){return [k%3,Math.floor(k/3)%3,Math.floor(k/9)%3]}
function wind(port,k,choice){
 if(port===4){const next=k+(choice?-2:3);return next<0||next>8?k:next}
 if(machineKind(port)==='switch')return k^(3<<choice)
 const pair=[[0,1],[0,2],[1,2]][choice]
 return cogs(k).reduce((acc,n,i)=>acc+((n+Number(pair.includes(i)))%3)*3**i,0)
}
function nudgeMachine(port,k,goal){
 const queue=[[k,[]]],seen=new Set([k])
 for(const [state,steps] of queue){
  if(state===goal)return steps
  machines[port].buttons.forEach((_,i)=>{
   const next=wind(port,state,i)
   if(!seen.has(next)){seen.add(next);queue.push([next,[...steps,i]])}
  })
 }
 return null
}
function startMachine(port,seed){
 const goal=machineGoal(port,seed)
 if(port===4)return 0
 if(machineKind(port)==='switch')return goal^((seed&1)?15:9)
 const moves=[0,1,2].slice(0,2+(seed&1))
 return moves.reduce((v,i)=>wind(port,v,(i+seed)%3),goal)
}
function passageLetter(t,n,v){
 v=printOf(v)
 if(!v)return ''
 const finds=souvenirs(v),q=quays[v.port]
 const visit=finds.find(f=>f.kind==='bridges')||finds.find(f=>f.gift)
 const boat=v.flags&1?'I liked it best when you cut the motor. For a little while the whole river was breathing at the same speed as us.':visit?.gift||q.gift
 const lines=[
  'I could tell which whistle was the echo. The second one sounded the way the first one felt against my paws.',
  'The line you drew across the fold goes all the way home. I tried standing on it to make sure.',
  'I left a loose thread in one corner. Now you can tell which way the wind was going even when we’re indoors.',
  '',
  'When the water rose, the bank got close enough to touch. I put one foot out. Just to see.',
  'When you opened the shutters I saw your hand on the wheel in the glass. I sat beside the reflection too.',
  'You slid the roof back and all that sky came in. I had to move over to make room for it.'
 ]
 const close=firstCrossing(t,n)?'Keep the envelope. We’ll need the back of it tomorrow.':boat
 return lines[v.port]+'\n\n'+(firstCrossing(t,n)&&(visit||v.flags&1)?boat+'\n\n':'')+close
}
