import { amber, clamp, halo, honey, line, mod, oval, paper, path, random, rect, shape, star, TAU, wash } from '../ink.js'
import { runningExpress } from './running-express.js'
import { scenery } from './cuttings.js'
import { plane, station } from './carriers.js'

const ink='#080f20', gold='#df9b57', cream='#fff4d1'
const rail=575
const scale=.576
const span=384

function stone(density) {
  // Paint through the joins, then crop each repeat at the middle of a pier.
  const c=paper(span+8,228,density)
  c.translate(span/2+4,0)
  path(c,'M-201 228V0H201V228H163V206A163 155 0 0 0 -163 206V228Z',ink)
  for(let j=0;j<25;j++) {
    const p=(t,h)=>[-Math.cos(t)*h,206-Math.sin(t)*(h-8)]
    const a=Math.PI*j/25, b=a+Math.PI*.0389
    shape(c,j%2?'#473646':'#342d43',[...p(a,166),...p(a,181),...p(b,181),...p(b,166)])
    line(c,'#f1b9748f',1,[...p(a,167),...p(a,177)])
  }
  path(c,'M-163 220V206A163 155 0 0 1 163 206V220',null,gold,2.2)
  for(const s of [-1,1]){
    rect(c,'#262236',s*187-11,38,22,200)
    rect(c,'#90614b',s*185-1,41,2,189)
    for(let y=0;y<5;y++)oval(c,'#eea661',s*180,59+y*41,2)
    rect(c,'#673f3d',s*186-16,192,32,9)
    rect(c,gold,s*186-16,192,32,2)
  }
  shape(c,'#834638',[-12,27,12,27,6,57,-6,57])
  star(c,0,41,7,cream)
  halo(c,0,69,126,amber,.32,.85)
  rect(c,'#10162a',-202,0,404,26)
  for(let x=-192;x<=192;x+=12)rect(c,'#70473d',x+2,9,8,12)
  for(const y of [1,6,24])line(c,gold,2,[-200,y,200,y])
  return c.canvas
}

function viaduct(c,base,distance){
  for(let i=-mod(distance,span);i<1600;i+=span){
    c.drawImage(base,base.width*4/(span+8),0,base.width*span/(span+8),base.height,i,rail,span+.5,228)
  }
}

// Stars are plotted in the book's map projection, including its insets.
// This is the player's own route drawn in lights, not a real star chart.
export function constellation(index,route) {
  const points=route.map(card=>index.get(card.site))
  const x=points.map(p=>p.x), y=points.map(p=>p.y)
  const left=Math.min(...x), top=Math.min(...y)
  const w=Math.max(...x)-left, h=Math.max(...y)-top
  const z=Math.min(980/Math.max(w,1),218/Math.max(h,1))
  return points.map(p=>[809+(p.x-left-w/2)*z,167+(p.y-top-h/2)*z])
}

function join(c,points,reveal) {
  const n=points.length
  const cursor=(n-1)*reveal
  const cloud=n>32
  c.save()
  c.globalAlpha*=clamp(reveal*8)
  halo(c,800,102,940,'3,13,37',.76,.39)
  for(let i=1;i<=Math.ceil(cursor);i++){
    const [x,y]=points[i-1], [a,b]=points[i]
    const k=Math.min(cursor-i+1,1)
    line(c,cloud?'#ffce8273':'#f8b969',cloud?1:2.2,[x,y,x+k*(a-x),y+k*(b-y)])
  }
  for(let i=0;i<=cursor;i++){
    const [x,y]=points[i], end=i===n-1||i===0
    if(!cloud||end)halo(c,x,y,end?71:39,'255,168,73',.97)
    if(end||!cloud)star(c,x,y,end?23:12,cream)
    oval(c,cream,x,y,end?5:cloud?2.5:3.7)
  }
  c.restore()
}

function traffic(c,record,t,u){
  const k=record.kind
  if(k==='station'){
    for(let i=0;i<4;i++){
      const f=mod(t*(.13+.01*record.channel)+i/4,1)
      c.strokeStyle='rgba(255,233,189,'+.7*(1-f)+')'
      c.lineWidth=1.8
      c.beginPath()
      c.arc(1264-636*u,252,13+f*243,-Math.PI*.91,-Math.PI*.09)
      c.stroke()
    }
  }else if(k==='orbit'){
    c.save()
    c.translate(387+755*u,89)
    c.scale(.45,.45)
    station(c,t,Math.max(record.elevation,0)*4)
    c.restore()
  }else if(k==='air'){
    const height=record.speed===null?0:Math.min(record.speed,25)*3
    c.save()
    c.translate(277+831*u,123-height)
    c.scale(.54,.54)
    plane(c,t)
    c.restore()
  }else if(k==='rail'){
    // The tapped lengths are the spacing of the gold dashes in the sky.
    const beats=record.beats.split('')
    let x=730-231*u
    for(const [j,beat] of beats.entries()){
      const width=beat==='-'?81:23
      const y=268+Math.cos(x/153)*20
      const a=.68+.27*Math.cos(t*2.5-j*.71)
      c.save()
      c.globalAlpha*=a
      halo(c,x+width/2,y,105,'255,151,53',.75,.21)
      line(c,cream,7,[x,y,x+width,y])
      c.restore()
      x+=width+28
    }
  }
}

function steam(c,record,t,pace){
  const speed=record.kind==='water' ? clamp((record.speed||0)/19) : 0
  // Advect a trail of distinct puffs. Faster motion stretches the plume
  // behind the stack. The trailing edge of each puff dissolves first.
  for(let i=48;i>=0;i--) {
    const u=mod(t*.315+i/49,1)
    const size=(14+u*72)*(.87+.18*Math.sin(i*21))
    const x=1900-u*(280+pace*974+speed*210)+Math.sin(u*18+i)*17*u
    const y=12-(226-pace*93)*Math.sqrt(u)+Math.sin(u*32+i*1.1)*size*.52
    c.globalAlpha=(1-u)**1.22*.47
    oval(c,i%4?'#aec5d4':'#e3d7c7',x,y,size*1.28,size)
    c.globalAlpha*=.35
    oval(c,'#fffade',x+5,y-size*.38,size,size*.62)
  }
  for(let i=0;i<14;i++){
    const u=mod(t*.63+i/14,1)
    c.globalAlpha=1-u
    oval(c,honey,1900-(90+pace*270)*u+i*1.2,8-(114+i*9)*u+14*Math.sin(i*36),1.4+i%3)
  }
  c.globalAlpha=1
}

function semaphore(c,x,go) {
  c.save()
  c.translate(x,rail)
  line(c,ink,12,[0,-256,0,0])
  line(c,gold,2,[-3,-253,-3,0])
  rect(c,ink,-16,-35,32,39)
  rect(c,'#5c4a42',-13,-27,26,20)
  for(let i=0;i<3;i++)rect(c,ink,-15,-26+i*8,30,2)
  c.translate(0,-235)
  c.save()
  c.rotate(go?.72:0)
  path(c,'M0 -11H-92L-79 0L-92 11H0Z','#b63c33',ink,4)
  rect(c,'#ffe5bb',-59,-10,16,20)
  c.restore()
  for(let y=0;y<=42;y+=42) {
    const active=go===(y>0)
    const signal=go?'74,255,178':'255,75,48'
    oval(c,ink,0,y,26)
    oval(c,'#bc7548',0,y,20)
    oval(c,ink,0,y,18)
    if(active)halo(c,0,y,66,signal,1)
    oval(c,active?'rgb('+signal+')':'#203143',0,y,14.5)
    if(active)oval(c,cream,-2,y-3,7)
  }
  c.restore()
}

// One shared running gear and one landscape in memory, even for long books.
export function railway(density) {
  const draw=runningExpress(density*scale), bridge=stone(density)
  let last, view
  return (c,record,t,progress,green,stars=/** @type {number[][]} */ ([]),reveal=0)=>{
    if(last!==record){
      view=scenery(record,density)
      last=record
    }
    const u=progress*progress*(3-2*progress)
    const pace=4*progress*(1-progress)
    const distance=u*3360
    const shift=Math.sin(u*TAU)*-58
    const x=176+shift
    view(c,u)
    if(reveal<1){
      c.save()
      c.globalAlpha=1-reveal
      traffic(c,record,t,u)
      c.restore()
    }
    if(reveal>0 && stars.length)join(c,stars,reveal)
    // The lamplit carriages cast broken reflections through the arches.
    for(let i=0;i<60;i++){
      const px=x+12+i*10.1
      const y=676+24*Math.sin(i*28+t*2.5)
      rect(c,'#ffc58626',px,y,7,38)
      rect(c,'#ffd37678',px-5,y+3,15,2)
      rect(c,'#ffd37655',px+4,y+19,27,3)
    }
    halo(c,x+690,rail,889,'6,13,33',.94,.23)
    viaduct(c,bridge,distance)
    semaphore(c,1507-distance,green)
    if(distance>2990)semaphore(c,1507+3360-distance,false)
    c.save()
    c.translate(x,rail-279*scale)
    c.scale(scale,scale)
    steam(c,record,t,pace)
    draw(c,(distance+shift)/scale)
    halo(c,20,166,70,'254,42,22',.64)
    const beam=c.createLinearGradient(1992,0,2620,0)
    beam.addColorStop(0,'#ffda829a')
    beam.addColorStop(1,'#ffe48100')
    shape(c,beam,[1992,87,2620,-57,2620,287,1992,99])
    halo(c,1992,92,226,amber,.84)
    halo(c,1992,92,60,'255,250,183',.98)
    c.restore()
  }
}
