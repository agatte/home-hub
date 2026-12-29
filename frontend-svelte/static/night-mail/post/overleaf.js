import { amber, halo, honey, ink, line, oval, paper, rect, star, TAU, wash } from '../ink.js'
import { grain } from '../sky.js'
import { atNine } from './navigators.js'
import { almanac } from './almanac.js'
import { calendar, direction } from './directory.js'
import { text, trim } from './press.js'
import { encode } from './code.js'

const serif='Georgia, "Times New Roman", serif'
const sans='Arial, sans-serif'
const brass='#ffca7c'
const sea='#88d0d2'
const pale='#fff6d9'
const blue='#163956'
const red='#a63b32'
const replies={
  station:['Fig sits on the receiver each night.','He says it’s for the warmth.','He has learned the sound of your key.'],
  orbit:['The boat used to be the fastest thing','on our route. I’ve taken the news well.','Fig has asked to speak to the pilot.'],
  sun:['All that way for a little line of gold.','I propped your card against the kettle','and it caught the morning sun.'],
  air:['I was folding a paper plane when','your letter came in. By the time I’d','finished it, you were already there.'],
  water:['A swell lifted the whole post office','the moment your card arrived. I’ll','take that as a very good sign.'],
  rail:['We heard the wheels in your letter.','The tailor and I laid the spoons out','like tracks along the breakfast table.']
}

export function wheel(c,stars) {
  c.save()
  c.translate(345,390)
  const R=253
  halo(c,0,0,358,'34,116,138',.38)
  for(const r of [R/3,2*R/3,R,R+10,R+17]) {
    c.strokeStyle = r<R ? '#6794a3b5' : brass
    c.lineWidth = r===R+17?2.4:1.1
    c.beginPath()
    c.arc(0,0,r,0,TAU)
    c.stroke()
  }
  for(let i=0;i<120;i++) {
    line(c,brass,1.15,[0,R+2,0,R+(i%5?7:16)])
    if(i%10===0)line(c,'#90dce252',1,[0,0,0,R])
    c.rotate(TAU/120)
  }
  for(const [i,word] of ['N','W','S','E'].entries()){
    const a=i*TAU/4
    text(c,'bold 21px '+serif,brass,word,293*Math.sin(a),-293*Math.cos(a),40,'center')
  }
  const points = stars.map(s=>{
    const d=R*(90-s.alt)/90, angle=s.az*Math.PI/180
    return {...s,x:-Math.sin(angle)*d,y:-Math.cos(angle)*d}
  })
  for(const [i,p] of points.entries()){
    const radius=i===0?16:p.bright?9:4
    const primary=i===0
    const mark=primary?brass:p.n===0?sea:pale
    halo(c,p.x,p.y,radius*3.1,primary?amber:'167,217,250',.46)
    oval(c,mark,p.x,p.y,Math.max(2.4,radius*.36))
    star(c,p.x,p.y,radius,mark,.83)
  }
  const boxes=[]
  for(const [i,p] of points.entries()){
    if(i!==0 && !p.bright)continue
    if(boxes.length>=6)break
    const face=(i===0?'bold ':'')+'19px '+serif
    c.font=face
    const w=c.measureText(p.name).width/2+5
    const clear=(x,y,ox,oy,dx,dy)=>Math.abs(x-ox)>dx+w || Math.abs(y-oy)>dy+10
    for (const [x,y] of [[p.x,p.y+29],[p.x,p.y-29],[p.x+w+15,p.y],[p.x-w-15,p.y]]){
      if(Math.hypot(Math.abs(x)+w,Math.abs(y)+12)>R-5)continue
      if(points.some(o=>!clear(x,y,o.x,o.y,8,8)) || boxes.some(b=>!clear(x,y,b.x,b.y,b.w,14)))continue
      text(c,face,i===0?brass:p.n===0?sea:pale,p.name,x,y,2*w,'center')
      boxes.push({x,y,w})
      break
    }
  }
  c.restore()
}

// Illustrated undated reverse. The outline is the actual state, scaled to fit.
function homeState(c, p) {
  const points=[...p.state.path.matchAll(/(\d+),(\d+)/g)]
  const xs=points.map(q=>+q[1]), ys=points.map(q=>+q[2])
  const left=Math.min(...xs), top=Math.min(...ys)
  const width=Math.max(...xs)-left, height=Math.max(...ys)-top
  const k=Math.min(480/width,405/height)
  c.save()
  c.translate(345,363)
  halo(c,0,0,369,'61,161,162',.45)
  for(let i=0;i<36;i++){
    line(c,'#b29263',2,[0,257,0,i%3?263:274])
    c.rotate(TAU/36)
  }
  c.scale(k,k)
  c.translate(-left-width/2,-top-height/2)
  const path=new Path2D(p.state.path)
  c.fillStyle='#2a566f'
  c.fill(path,'evenodd')
  c.strokeStyle=honey
  c.lineWidth=2.5/k
  c.stroke(path)
  if(!p.region) {
    halo(c,p.x,p.y,48/k,amber,.86)
    star(c,p.x,p.y,19/k,pale)
  }
  c.restore()
  text(c,'italic 34px '+serif,pale,p.state.name,345,688,493,'center')
}

export function skyAt(p,date) {
  const stars=atNine(date,p)
  const solarDate=p.lon>0?new Date(Date.parse(date)+86400000).toISOString().slice(0,10):date
  const a=almanac(solarDate,p.lat,p.lon)
  if(!a || !stars.length)throw new Error('No chart for this place and date.')
  const minutes=Math.round(a.daylightMinutes), lead=stars[0]
  const day=a.polar==='day'?'Midnight sun':a.polar==='night'?'Polar night':
    Math.floor(minutes/60)+'h '+String(minutes%60).padStart(2,'0')+'m of daylight'
  const moon=a.phase+' · '+Math.round(100*a.fraction)+'% lit'
  const starLine=lead.name+' · '+Math.round(lead.alt)+'° '+direction(lead.az)
  return {stars,day,moon,starLine}
}

export function reverse(index,r) {
  const c=paper(1200,800,1.5)
  const p=index.get(r.site)
  trim(c,1200,800)
  rect(c,wash(c,30,770,ink,'#12374d',ink),31,31,630,738)
  const small=(words,y)=>text(c,'bold 17px '+sans,red,words,713,y,411)
  const body=(words,y,size=25)=>text(c,'italic '+size+'px '+serif,blue,words,713,y,410)
  small('N I G H T   M A I L     /     R E T U R N',98)
  text(c,'bold 40px '+serif,blue,p.label,712,162,410)
  body(calendar(r.date)||'For the captain',209,24)
  line(c,'#b99777',1.5,[710,251,1120,251])
  let description
  if(r.date){
    const {stars,day,moon,starLine}=skyAt(p,r.date)
    wheel(c,stars)
    text(c,'18px '+sans,sea,'9 PM   ·   LOCAL MEAN SOLAR TIME',345,723,560,'center')
    small('NEAREST THE ZENITH',307)
    body(starLine,351,33)
    small('SUN & MOON',420)
    body(day,461)
    body(moon,502)
    if (p.region) {
      body('Reference at ' + p.reference,572,23)
    } else body('“Save me a place under it.”',588,23)
    body('— Nell, at Gannet Light',626,22)
    const ref=p.region?'Reference at '+p.reference+'. ':''
    description=ref+'At 9 pm local mean solar time, the nearest navigation star to the zenith was '+starLine+'. '+day+'. '+moon+' at solar noon.'
  }else{
    homeState(c,p)
    body('Dear Captain,',312,31)
    replies[r.kind].forEach((words,i)=>body(words,380+i*43))
    body('Write again soon.',550)
    body('Nell, at Gannet Light',610,29)
    description='Dear Captain, '+replies[r.kind].join(' ')+' Write again soon. Nell, at Gannet Light.'
  }
  line(c,'#b99777',1.5,[710,662,1120,662])
  text(c,'bold 17px monospace',blue,encode(r),711,703,410)
  rect(c,c.createPattern(grain(),'repeat'),0,0,1200,800)
  return {canvas:c.canvas,description}
}
