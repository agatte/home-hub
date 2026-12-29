import { amber, halo, honey, ink, line, oval, paper, random, rect, shape, star, TAU, wash } from '../ink.js'
import { grain } from '../sky.js'

// Positions anchor the abbreviations on the printed map, never the observations.
const centers = {
  AL:[1365,830], AK:[239,1006],AZ:[441,740],AR:[1146,764],CA:[213,570],
  CO:[691,558],CT:[1786,368],DC:[1668,517],DE:[1727,504],FL:[1542,1019],
  GA:[1482,812],HI:[485,1117],ID:[420,312],IL:[1241,532],IN:[1344,517],
  IA:[1100,446],KS:[934,599],KY:[1398,626],LA:[1160,920],ME:[1861,180],
  MD:[1674,496],MA:[1798,324],MI:[1405,361],MN:[1069,264],MS:[1251,843],
  MO:[1142,607],MT:[609,184],NE:[900,459],NV:[312,475],NH:[1800,265],
  NJ:[1740,438],NM:[648,762],NY:[1686,329],NC:[1619,682],ND:[880,196],
  OH:[1466,490],OK:[958,745],OR:[241,254],PA:[1627,438],RI:[1826,351],
  SC:[1565,763],SD:[877,331],TN:[1372,694],TX:[910,929],UT:[486,524],
  VT:[1762,253],VA:[1622,588],WA:[294,114],WI:[1217,317],WV:[1540,555],WY:[644,371]
}

const small = 'CT DC DE MD MA NH NJ RI VT'.split(' ')
const brass = '#d5a569'
const warm = '#ffcf80'
const cool = '#8ae8dc'

function compass(c,x,y) {
  c.save()
  c.translate(x,y)
  c.strokeStyle = '#e4b76ba6'
  c.lineWidth = 1.4
  for (const r of [17,49,82,91]) {
    c.beginPath()
    c.arc(0,0,r,0,TAU)
    c.stroke()
  }
  for (let i=0;i<72;i++){
    line(c,brass,i%3 ? .9 : 1.7,[0,82,0,i%3?86:91])
    c.rotate(TAU/72)
  }
  c.font='bold 21px Georgia, serif'
  c.textAlign='center'
  c.textBaseline='middle'
  for (const [i,name] of ['N','E','S','W'].entries()) {
    const a = i * TAU / 4
    c.fillStyle = '#e7c998'
    c.fillText(name,116*Math.sin(a),-116*Math.cos(a))
  }
  for (let i=0;i<8;i++){
    const l = i % 2 ? 54 : 95, w = i % 2 ? 10 : 15
    shape(c,i === 0?'#ff9e58':'#ffdb93',[0,0,-w,0,0,-l])
    shape(c,i === 0?'#a54835':'#8c7049',[0,0,w,0,0,-l])
    c.rotate(TAU/8)
  }
  oval(c,ink,0,0,10)
  star(c,0,0,11,honey,1)
  c.restore()
}

function ocean(c, r) {
  rect(c,wash(c,0,1200,'#091b33','#0c2942','#081827'),0,0,2000,1200)
  halo(c,930,557,1410,'16,128,154',.23,.52)
  for(let i=0;i<200;i++){
    const x=r(0,2000),y=r(0,1200)
    if(i%15===0) star(c,x,y,r(3,8),'#a2c3c580')
    else oval(c,'#72acbb6e',x,y,r(.5,2.1))
  }
  c.lineWidth=1
  c.strokeStyle='#69afc42a'
  for(let j=0;j<16;j++){
    const x=(j-7.5)*172
    line(c,'#69afc42a',1,[992+x*.63,0,992+x*1.08,1200])
  }
  for(let j=0;j<12;j++){
    c.beginPath()
    c.arc(992,-1680,1700+j*134,0,TAU)
    c.stroke()
  }
  for(let i=0;i<270;i++) {
    const x=r(-10,2000),y=r(67,1198)
    line(c,'#6099b430',1.4,[x,y,x+r(6,36),y])
  }
  line(c,'#90bec34a',1.5,[0,892,342,892,437,996,561,996,654,1200])
  compass(c,1820,909)
  c.save()
  c.translate(1819,664)
  c.rotate(-.53)
  c.textAlign='center'
  c.font='italic 26px Georgia, serif'
  c.fillStyle='#9bc5d3b0'
  c.fillText('A t l a n t i c',0,0)
  c.restore()
  c.save()
  c.translate(135,728)
  c.rotate(.69)
  c.fillStyle='#9bc5d3b0'
  c.font='italic 26px Georgia, serif'
  c.textAlign='center'
  c.fillText('P a c i f i c',0,0)
  c.restore()
}

function plate(index, paths, density) {
  const c=paper(2000,1200,density)
  const r=random(131973)
  ocean(c,r)
  /** @type {Array<[number, string]>} */
  const coastline = [[23,'#6198a00f'],[12,'#5999ac14'],[5,'#70b4b42e']]
  for (const [w,stroke] of coastline){
    c.lineWidth=w
    c.strokeStyle=stroke
    for(const p of paths.values())c.stroke(p)
  }
  for(const p of paths.values()){
    c.fillStyle = r()<.4 ? '#163b52' : '#13364a'
    c.fill(p,'evenodd')
    c.strokeStyle='#71a0acbe'
    c.lineWidth=2.3
    c.stroke(p)
  }
  // Each light is a public place reference point, not a population or a visit.
  for (const p of index.places) {
    if (p.region) continue
    const size = r(.6,2.4)
    const capital=p.site===p.state.capital
    if (capital || r()>.977) halo(c,p.x,p.y,capital?42:17,amber,capital?.47:.27)
    rect(c,capital?'#fff3b5':size>1.82?'#ffcc78b0':'#95d5d975',p.x-size/2,p.y-size/2,size,size)
  }
  rect(c,c.createPattern(grain(),'repeat'),0,0,2000,1200)
  c.textAlign='center'
  c.textBaseline='middle'
  for(const [code,[x,y]] of Object.entries(centers)){
    if(small.includes(code))continue
    c.font='600 25px Arial, sans-serif'
    c.lineWidth=6
    c.strokeStyle='#102335a4'
    c.strokeText(code,x,y)
    c.fillStyle='#add2d8c9'
    c.fillText(code,x,y)
  }
  return c.canvas
}

export function arc(a,b) {
  const h=Math.min(164,Math.hypot(a.x-b.x, a.y-b.y)*.21,(a.y+b.y)*.44)
  const mid={x:(a.x+b.x)/2, y:(a.y+b.y)/2 - h}
  return u=>{
    const v=1-u
    return [v*v*a.x+u*u*b.x+2*u*v*mid.x,v*v*a.y+u*u*b.y+2*u*v*mid.y]
  }
}

function thread(c,a,b,f=1){
  if(a.site===b.site)return
  const point=arc(a,b), pts=[]
  for(let j=0;j<=40;j++)pts.push(...point(j/40*f))
  line(c,'#50241d88',8,pts)
  line(c,warm,3,pts)
}

function pin(c,p,chose=false) {
  const col=chose?cool:warm
  halo(c,p.x,p.y,49,chose?'79,236,236':amber,.6)
  oval(c,ink,p.x,p.y,14)
  oval(c,col,p.x,p.y,10)
  oval(c,'#fffbdf',p.x,p.y,5)
}

function stamp(c,path,selected=false) {
  c.strokeStyle = selected?cool:'#f7b567'
  c.lineWidth=selected?4:3
  c.fillStyle=selected?'#4fe9cd3d':'#ff8b344d'
  c.fill(path,'evenodd')
  c.stroke(path)
}

function pulse(c,p,t) {
  c.save()
  for(const offset of [0,.5]){
    const f=(t*.42+offset)%1
    c.beginPath()
    c.arc(p.x,p.y,16+45*f,0,TAU)
    c.globalAlpha=(1-f)*.9
    c.lineWidth=4
    c.strokeStyle=cool
    c.stroke()
  }
  c.restore()
}

export function placeFlag(c,p,name=p.label,small=false) {
  c.save()
  c.font=small?'bold 58px Georgia, serif':'bold 33px Georgia, serif'
  const height=small?94:60
  const width = Math.min(small?950:585,c.measureText(name).width+48)
  const x=Math.max(16,Math.min(1982-width,p.x-width*.5))
  const y=p.y<height+70?p.y+36:p.y-height-39
  c.fillStyle='#f6dba2'
  c.beginPath()
  c.roundRect(x,y,width,height,9)
  c.fill()
  c.fillStyle=ink
  c.textBaseline='middle'
  c.textAlign='center'
  c.fillText(name,x+width/2,y+height/2+1,width-24)
  c.restore()
}

export function chart(index, density=1) {
  const paths=new Map(index.states.map(s=>[s.ab,new Path2D(s.path)]))
  const base=plate(index,paths,density)
  const hit=paper(1,1)
  function stateAt(x,y) {
    for (const s of index.states) {
      if(hit.isPointInPath(paths.get(s.ab),x,y,'evenodd'))return s
    }
    return null
  }
  // Cache the completed route behind the active pin, even for a 500-card volume.
  let sheet, last
  function print(stops,focus,hovered,route,moving){
    if(!sheet)sheet=paper(2000,1200,density)
    const c=sheet
    c.drawImage(base,0,0,2000,1200)
    const pins=new Map(), lit=new Set()
    for (const p of stops) {
      pins.set(p.site,p)
      if (!lit.has(p.state.ab)) stamp(c,paths.get(p.state.ab))
      lit.add(p.state.ab)
    }
    if (focus) stamp(c,paths.get(focus.state.ab),true)
    if (hovered) stamp(c,paths.get(hovered.ab),true)
    if (route) {
      const end=stops.length-(moving?1:0)
      for (let i=1;i<end;i++)thread(c,stops[i-1],stops[i])
    }
    for (const p of pins.values())pin(c,p)
    last={focus,hovered,route,moving,stops:stops.slice()}
  }
  function paint(c, stops, focus, options={}) {
    const {hovered, progress=1, t=0, label=true, pulseOn=true, route=true, small=false} = options
    const moving=route && stops.length>=2 && progress<1
    if(!last || last.focus!==focus || last.hovered!==hovered || last.moving!==moving ||
        last.route!==route || last.stops.length!==stops.length || stops.some((p,i)=>p!==last.stops[i])){
      print(stops,focus,hovered,route,moving)
    }
    c.drawImage(sheet.canvas,0,0,2000,1200)
    if(moving)thread(c,stops[stops.length-2],stops[stops.length-1],progress)
    if (focus) {
      if (pulseOn) pulse(c,focus,t)
      pin(c,focus,true)
      if (label)placeFlag(c,focus,focus.label,small)
    }
  }
  // The year print shows recorded places. A state alone lights its outline
  // without implying a visit to the capital. Never draw guessed journeys.
  /** @param {{place:{state:{ab:string}, x:number, y:number, region?:boolean}} | null} [focus] */
  function lights(c, stops, focus=null){
    c.save()
    c.drawImage(base,0,0,2000,1200)
    if(focus)rect(c,'#03122450',0,0,2000,1200)
    const lit=new Set(), towns=new Map()
    for(const {place:p,date} of stops){
      if(!lit.has(p.state.ab))stamp(c,paths.get(p.state.ab))
      lit.add(p.state.ab)
      if(p.region)continue
      if(!towns.has(p))towns.set(p,0)
      if(date)towns.set(p,towns.get(p)+1)
    }
    if(focus)stamp(c,paths.get(focus.place.state.ab),true)
    for(const [p,n] of towns){
      halo(c,p.x,p.y,n>1?80:54,amber,.79)
      oval(c,ink,p.x,p.y,13)
      star(c,p.x,p.y,23,'#ffdb83',.85)
      oval(c,'#fffad9',p.x,p.y,7)
      if(n>1){
        c.beginPath()
        c.arc(p.x,p.y,28,0,TAU)
        c.strokeStyle=warm
        c.lineWidth=4
        c.stroke()
      }
    }
    if(focus&&!focus.place.region){
      const {x,y}=focus.place
      halo(c,x,y,104,'138,232,220',.8)
      if(towns.get(focus.place)>1)oval(c,warm,x,y,37)
      oval(c,ink,x,y,31)
      star(c,x,y,31,cool,.94)
      oval(c,'#f3ffff',x,y,10)
    }
    c.restore()
  }
  return { paint, stateAt, lights }
}
