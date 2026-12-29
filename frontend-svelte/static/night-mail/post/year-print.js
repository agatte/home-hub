import { amber, halo, honey, ink, line, oval, paper, random, rect, star, TAU, wash } from '../ink.js'
import { ruff } from '../watch/brush.js'
import { printHead } from '../watch/tabby.js'
import { airship } from '../flight/airship.js'
import { grain } from '../sky.js'
import { text } from './press.js'
import { months, plural } from './journeys.js'

const navy='#172941', rust='#8e3b2d', cream='#ffebc1', brass='#e8b575'
const face=' Georgia,serif'
export const perSheet=60

function sky(c,w,h,seed) {
  rect(c,wash(c,0,h,'#101932','#1b3954','#41717b','#cd8056'),0,0,w,h)
  halo(c,.82*w,h,1.65*h,amber,.55,.52)
  const r=random(seed)
  for(let i=0;i<w/8;i++) {
    const x=r(0,w), y=r(0,h*.89)
    if(w>1000&&x>350&&x<1120&&y>99&&y<270)continue
    if(i%15) oval(c,'#fff6d18a',x,y,r(.6,2.2))
    else star(c,x,y,r(4,12),honey)
  }
  for(let i=0;i<w/10;i++){
    const y=r(.55,1)*h
    const x=r(-80,w)
    oval(c,i%2?'#fff4bb22':'#19335330',x,y,r(6,94),r(1,6))
  }
}

// A little engraved portrait for the writing desk and the larger print.
export function seal(c) {
  c.save()
  c.beginPath()
  c.arc(0,0,150,0,TAU)
  c.clip()
  c.translate(-150,-150)
  sky(c,300,280,37)
  c.translate(150,150)
  oval(c,'#3a323b',0,149,125,100)
  ruff(c)
  c.rotate(-.085)
  printHead(c,{gaze:-.3})
  c.restore()
  c.save()
  for(const [r,color,w] of [[151,ink,16],[149,honey,7],[138,brass,2]]){
    c.beginPath()
    c.arc(0,0,r,0,TAU)
    c.strokeStyle=color
    c.lineWidth=w
    c.stroke()
  }
  for(let i=0;i<100;i++) {
    c.rotate(TAU/100)
    line(c,ink,i%5?1.5:3,[0,148,0,153])
  }
  c.restore()
}

function masthead(c,caption) {
  sky(c,1800,352,112)
  c.save()
  c.translate(1428,185)
  c.rotate(-.055)
  c.scale(.69,.69)
  airship(1,false)(c,2)
  c.restore()
  c.save()
  c.translate(210,174)
  c.scale(.8,.8)
  seal(c)
  c.restore()
  const x=731
  text(c,'bold 25px Arial',honey,'N I G H T    M A I L',x,86,535,'center')
  text(c,'italic bold 103px'+face,cream,caption,x,179,724,'center')
  for(const dx of [-1,1]){
    star(c,x+dx*235,84,12,honey)
    line(c,brass,2,[x+dx*258,84,x+dx*330,84])
    line(c,honey,2,[x+dx*33,264,x+dx*303,264])
  }
  star(c,x,264,19,honey)
}

function edge(c,w,h) {
  for(const a of [16,26]){
    c.strokeStyle=a===16?brass:'#d2a863a0'
    c.lineWidth=a===16?3:1.5
    c.strokeRect(a,a,w-2*a,h-2*a)
  }
  for(const x of [21,w-21])for(const y of [21,h-21]){
    oval(c,navy,x,y,16)
    star(c,x,y,17,honey,1)
  }
}

export function summary(v) {
  return [plural(v.days,'date'),plural(v.places,'town'),plural(v.states,'state')+(v.dc?' + DC':''),
    plural(v.count,'card')].join('  ·  ')
}

export function caption(year) {
  return year==='all'?'All my travels':year==='undated'?'Without dates':year+' by Post'
}

// The chart covers the full selection on every sheet. Only the register
// below it is paged. Allow for a dense month and for a full 500-card bag.
export function yearPrint(map, v, year, page, sample=false) {
  const pages=Math.ceil(v.stops.length/perSheet)
  const list=v.stops.slice(page*perSheet,(page+1)*perSheet)
  const columns=list.length>10?3:list.length>3?2:1
  const rows=Math.ceil(list.length/columns)
  const base=1508, h=base+208+rows*52
  const c=paper(1800,h)
  rect(c,ink,0,0,1800,h)
  masthead(c,caption(year))
  c.save()
  c.translate(40,352)
  c.scale(.86,.86)
  map.lights(c,v.stops)
  c.restore()
  c.strokeStyle=brass
  c.lineWidth=2
  c.strokeRect(40,352,1720,1032)
  const legend=v.repeats?'Ringed stars mark towns on several dates':'Stars mark towns   ·   Gold marks regions'
  text(c,'bold 32px'+face,cream,summary(v),70,1446,855)
  text(c,'italic 32px'+face,honey,legend,1730,1446,776,'right')

  rect(c,wash(c,base,h,'#f5d598','#fff3d2','#f7d99f'),40,base,1720,h-base-40)
  const width=1650/columns, top=base+129
  const title=sample?'E X A M P L E    Y E A R':'T R A V E L    B O O K'
  text(c,'bold 25px Arial',rust,title,91,base+57,542)
  const folio=pages>1?'    /    Sheet '+(page+1)+' of '+pages:''
  text(c,'italic 31px'+face,navy,plural(v.dated,'dated stop')+
    (v.stops.length>v.dated?'    ·    '+(v.stops.length-v.dated)+' undated':'')+folio,1709,base+57,1050,'right')
  line(c,'#7e4c2f9a',2,[88,base+92,1712,base+92])
  for(let i=1;i<columns;i++)line(c,'#8849286e',2,[75+i*width,top-13,75+i*width,h-82])
  for(const [i,{date,place}] of list.entries()){
    const x=92+Math.floor(i/rows)*width, y=top+(i%rows)*52
    const d=date?months[Number(date.slice(5,7))-1]+' '+date.slice(-2)+(year==='all'?' '+date.slice(0,4):''):'Undated'
    const margin=year==='all'?174:year==='undated'?139:108
    text(c,'bold 25px Arial',rust,d,x,y,margin-15)
    text(c,'bold 32px'+face,navy,place.label,x+margin,y,width-margin-36)
    if(i%rows!==rows-1)line(c,'#98503440',1.5,[x,y+25,x+width-36,y+25])
  }
  c.globalAlpha=.38
  rect(c,c.createPattern(grain(),'repeat'),0,0,1800,h)
  c.globalAlpha=1
  edge(c,1800,h)
  return c.canvas
}
