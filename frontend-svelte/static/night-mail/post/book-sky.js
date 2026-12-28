import { amber, halo, honey, line, oval, random, rect, shape, star, TAU, wash } from '../ink.js'
import { arc } from './atlas.js'
import { byJourney, totals } from './directory.js'
import { text } from './press.js'

const cream='#ffefcb', gold='#f4b467', serif='Georgia, serif'

// A route in date order for the sky. The actual window lights are recorded
// in original book order, including undated visits and same-day returns.
function constellation(c,index,records) {
  const stops=byJourney(records).map(record=>index.get(record.site))
  const states=new Set(stops.map(p=>p.state.ab))
  const r=random(741)
  c.save()
  c.translate(520,260)
  c.scale(.68,.68)
  const paths=index.states.map(state=>({lit:states.has(state.ab),p:new Path2D(state.path)}))
  for(const {p} of paths) {
    c.strokeStyle='#83f1ea25'
    c.lineWidth=15
    c.stroke(p)
    c.save()
    c.translate(3,9)
    c.fillStyle='#07182e'
    c.fill(p,'evenodd')
    c.restore()
  }
  const litInk=wash(c,0,1160,'#b35b41','#9f4531','#602539')
  const dimInk=wash(c,0,1080,'#205369','#124057','#172d4c')
  for(const {p,lit} of paths) {
    c.fillStyle=lit?litInk:dimInk
    c.fill(p,'evenodd')
    c.lineWidth=lit?3.6:2.4
    c.strokeStyle=lit?'#ffdf94':'#74b5bb'
    c.stroke(p)
  }
  for(const p of index.places){
    if(!p.region)rect(c,states.has(p.state.ab)?'#ffde8fcc':'#8ddfed85',p.x-1,p.y-1,r(1,3.4),2.2)
  }
  c.save()
  c.globalAlpha=Math.min(1,22/stops.length)
  for(let i=1;i<stops.length;i++){
    const step=arc(stops[i-1],stops[i]), pts=[]
    for(let j=0;j<=30;j++)pts.push(...step(j/30))
    line(c,'#4e1c22aa',10,pts)
    line(c,'#ffcf68',4.6,pts)
  }
  c.restore()
  const sites=new Set()
  for(const {x,y,site} of stops) {
    if(sites.has(site))continue
    sites.add(site)
    if(stops.length<96)halo(c,x,y,94,amber,.74)
    const size=stops.length>82?8:16
    oval(c,'#592a28',x,y,size+1)
    oval(c,'#ffb846',x,y,size*.8)
    star(c,x,y,size*2.1,'#fff9d4')
  }
  c.restore()
}

function instrument(c,x,moon,records,index){
  c.save()
  c.translate(x,499)
  if(moon){
    halo(c,0,0,512,amber,.46)
    oval(c,wash(c,-123,123,'#fffbd6','#ffe49b','#fcb468'),0,0,119)
    const r=random(228)
    for(let i=0;i<59;i++){
      const a=r(0,TAU), rr=r(41,102)
      oval(c,'#c26e4517',Math.cos(a)*rr,Math.sin(a)*rr,r(2,14))
    }
  }else{
    oval(c,'#0d233dcb',0,0,120)
    const {states,dc}=totals(records,index)
    const tally=states===0?'DC':states+' '+(states===1?'state':'states')+(dc?' + DC':'')
    text(c,'italic 77px '+serif,cream,String(records.length),-3,-47,166,'center')
    text(c,'bold 21px Arial',gold,records.length===1?'C A R D':'C A R D S',0,11,165,'center')
    line(c,gold,1.4,[-69,34,69,34])
    text(c,'italic 33px '+serif,cream,tally,0,67,158,'center')
  }
  c.strokeStyle=gold
  for(const radius of [127,132,160]){
    c.lineWidth=radius===127?3:1.2
    c.beginPath()
    c.arc(0,0,radius,0,TAU)
    c.stroke()
  }
  for(let i=0;i<64;i++){
    line(c,honey,i%4?1.2:2.5,[0,138,0,i%4?144:i%16?155:181])
    if(i%16===0)star(c,0,179,14,cream)
    c.rotate(TAU/64)
  }
  c.restore()
}

export function skyChart(c,index,records) {
  const r=random(812)
  rect(c,wash(c,0,1370,'#050d22','#0c2645','#12516f','#be7972','#ffca80'),0,0,2400,2400)
  halo(c,1200,586,1672,'60,183,188',.39,.48)
  halo(c,1349,1037,1648,'255,119,48',.61,.25)
  c.save()
  c.globalAlpha=.65
  for(let i=0;i<1360;i++){
    const x=r(47,2353),y=r(68,1120)
    oval(c,i%5?cream:gold,x,y,r(.72,2.86))
    if(i%29===0)star(c,x,y,r(6,19),cream)
  }
  c.strokeStyle='#8ff1e4'
  c.lineWidth=1.3
  c.globalAlpha=.21
  for(let i=0;i<6;i++){
    c.beginPath()
    c.ellipse(1200,3500,3360,3170-i*111,0,3.8,5.65)
    c.stroke()
  }
  for(let i=-9;i<=9;i++)line(c,'#8ff1e4',1.5,[1200+i*111,299,1200+i*174,1150])
  c.restore()
  instrument(c,313,false,records,index)
  instrument(c,2087,true,records,index)
  for(let i=0;i<118;i++){
    const x=r(-86,2380), y=r(763,1155), w=r(11,231)
    shape(c,'#ffcb954d',[x,y,x+w*.47,y-r(4,21),x+w*.79,y-r(1,11),x+w,y])
  }
  for(let i=0;i<12;i++){
    const x=r(1880,2220),y=r(682,812),w=r(9,21)
    line(c,'#201a31',3,[x-w,y-6,x-w*.36,y-5,x,y,x+w*.4,y-7,x+w,y-10])
  }
  constellation(c,index,records)
  text(c,'bold 32px Arial',gold,'N I G H T   M A I L',1200,94,707,'center')
  for(const x of [363,1457])line(c,gold,2,[x,94,x+580,94])
  text(c,'italic bold 118px '+serif,cream,'The lights we kept',1192,198,1250,'center')
  for(const off of [-1,1])star(c,1200+off*666,196,37,gold)
}
