import { amber, clamp, halo, honey, line, mod, oval, paper, path, random, rect, smooth, star, wash } from '../ink.js'
import { grain } from '../sky.js'
import { envelope } from '../home/marks.js'
import { watchCat } from '../watch/watch-cat.js'
import { landscape, width } from './country.js'

const walnut='#261525', brass='#ea974b', shell='#fff1c5', brown='#7d3826'
function box(c,x,y,w,h,r,fill,edge='',weight=1) {
  c.beginPath()
  c.roundRect(x,y,w,h,r)
  c.fillStyle=fill
  c.fill()
  if(edge){
    c.strokeStyle=edge
    c.lineWidth=weight
    c.stroke()
  }
}
function bolt(c,x,y,size) {
  oval(c,walnut,x+1,y+2,size+1)
  oval(c,wash(c,y-size,y+size,brass,shell,'#a94825'),x,y,size)
  line(c,brown,size*.23,[x-size*.58,y+size*.52,x+size*.58,y-size*.52])
}

// A stained-wood carriage, a green leather mail trunk and a brass lamp.
// Draw each textured surface once. Only the figure, lamp and view move.
function trunk(c,r) {
  const metal=wash(c,8,121,'#a54b28','#ffd999','#a25323','#de8436')
  box(c,3,10,422,121,15,'#140e1a55')
  box(c,1,1,414,129,17,wash(c,0,130,'#688a72','#164e4d','#0c292c'),walnut,4)
  for(let i=0;i<640;i++)oval(c,i%2?'#b5d18a0e':'#090e2019',r(10,410),r(12,124),r(1,6),r(.2,1.4))
  box(c,1,3,414,35,11,wash(c,1,39,'#699e83','#2d6863','#164244'),walnut,2)
  rect(c,'#783122',1,35,414,6)
  rect(c,'#e7b161',1,35,414,2)
  line(c,'#e7a964',1.8,[2,107,413,107])
  c.setLineDash([3,4])
  box(c,12,9,389,91,8,'#00000000','#eed78a9f')
  c.setLineDash([])
  for(const x of [66,342]){
    box(c,x-13,0,27,124,4,wash(c,0,108,'#d68442','#934029','#672622'),walnut,2)
    for(const i of [-10,9])line(c,'#ed9651',1.2,[x+i,4,x+i,116])
    box(c,x-18,31,36,32,6,'#6d291e',metal,5)
    line(c,brass,4,[x,39,x,61])
    bolt(c,x,80,3)
  }
  for(const d of [-1,1]){
    c.save()
    c.translate(d>0?0:415,0)
    c.scale(d,1)
    path(c,'M0 32V15Q0 0 16 0H37V12H26Q12 12 12 27V32Z',metal,walnut,1.5)
    path(c,'M0 87Q32 87 36 116H1Z',metal,walnut,1.5)
    bolt(c,9,101,4)
    c.restore()
  }
  box(c,108,46,196,47,5,'#2c161a','#643529',3)
  box(c,109,44,194,45,5,'#173134',metal,3)
  for(const x of [120,292])bolt(c,x,66,3.8)
  c.fillStyle=shell
  c.textAlign='center'
  c.font='bold 19px Georgia, serif'
  c.fillText('N I G H T   M A I L',206,74,147)
}

function panelling(c,h,n) {
  const r=random(117+n)
  for(const dir of [-1,1]){
    c.save()
    if(dir===-1){c.translate(width,0);c.scale(-1,1)}
    rect(c,'#241427',0,0,36,h)
    for(const [x,w,colour] of [[19,3,brass],[0,8,'#110f20'],[12,4,brown],[30,6,brown],[34,2,honey]]){
      rect(c,colour,x,0,w,h)
    }
    path(c,'M4 87 Q14 50 98 4H4Z','#44202a')
    path(c,'M35 91Q40 27 124 18H22Z',walnut)
    path(c,'M21 74Q40 16 105 16M35 90 Q40 27 124 18',null,brass,2)
    for(let i=35;i<h-20;i+=96)bolt(c,12,i,5)
    for(let i=29;i<90;i+=17)star(c,i,16+21000/i/i,4.1,honey)
    c.restore()
  }
  rect(c,wash(c,0,25,'#100d1a','#943f23','#3d1924'),0,0,width,22)
  rect(c,'#fbc272',0,18,width,1.8)
  rect(c,'#361827',0,h-37,width,37)
  rect(c,wash(c,h-37,h,'#6b2b24','#cd7642','#62302a','#251322','#82452e'),0,h-36,width,36)
  for(let i=0;i<560;i++){
    const x=r(3,width),y=r(h-33,h-7)
    line(c,i%2?'#ffe1ae40':'#310d173b',r(.19,1.12),[x,y,x+r(11,122),y+r(-1,1)])
  }
  rect(c,'#edb471',0,h-31,width,2)
  for(let i=0;i<11;i++){
    const x=r(54,width-58)
    line(c,'#ffefd30b',r(1,7),[x,23,x-142,h-37])
  }
  rect(c,c.createPattern(grain(),'repeat'),0,0,width,h)
}

function lantern(c) {
  const metal=wash(c,55,145,'#653221',brass,'#57212b','#ec9954','#542028')
  halo(c,0,128,169,amber,.54)
  halo(c,0,147,147,amber,.48)
  rect(c,'#1e1022',-5,0,10,75)
  rect(c,'#c68a4c',-4,0,2,73)
  for(let i=8;i<68;i+=17) {
    oval(c,'#261020',0,i,9,3)
    oval(c,'#eda656',0,i-2,8,2)
  }
  oval(c,metal,0,76,24,12)
  path(c,'M-43 108Q-14 88 -12 70H12Q14 86 43 108Z',metal,walnut,2)
  path(c,'M-27 103C-72 158 -12 182 0 186C18 180 69 151 27 103Z',
    wash(c,103,186,'#ffba49','#fff7cf','#ffed8d','#eb7c29'),brown,2)
  for(let i=-2;i<=2;i++)path(c,'M'+16*i+' 103q'+8*i+' 44 '+(-11*i)+' 75',null,'#a75b3280',1.6)
  oval(c,metal,0,106,49,7)
  oval(c,'#ffd17d',0,110,47,2)
  oval(c,metal,0,180,19,6)
  oval(c,walnut,0,187,7,6)
  for(let i=-3;i<=3;i++)star(c,8*i,141,4,brass)
  halo(c,0,134,96,'255,219,120',.54)
}

export function carriage(n,h,d) {
  const city=landscape(n,h,d)
  const frame=paper(width,h,d)
  panelling(frame,h,n)
  const luggage=paper(450,145,d)
  luggage.translate(12,4)
  trunk(luggage,random(298))
  const fig=watchCat(d)
  const lamp=paper(356,308,d)
  lamp.translate(178,0)
  lantern(lamp)
  const scale=Math.min(.951,(h-77)/451)
  const seat=932,top=h-30-114*scale
  const stack=paper(330,170,d)
  envelope(stack,168,104,1.08,-.1)
  envelope(stack,148,89,1.04,.09)
  const b=frame.createRadialGradient(656,h*.45,320,656,h*.45,729)
  b.addColorStop(0,'#0f092200')
  b.addColorStop(1,'#030222a1')
  rect(frame,b,0,0,width,h)

  return (c,t,rub,done)=>{
    c.save()
    city(c,174+t*64)
    if(n===1||n===3||n===7) {
      for(let i=0;i<122;i++){
        const x=mod(777*i-t*(127+7*(i%5)),width)
        const y=mod(419*i+t*(n===3?407:26+i%23),h)
        if(n===3)line(c,'#c5dfff50',1,[x,y,x-12,y+23])
        else oval(c,n===7?'#ffd0bca8':'#eeffffbb',x,y,1+(i%3)*.67,n===7?4:1.3,t+i)
      }
    }
    c.drawImage(frame.canvas,0,0,width,h)
    c.save()
    c.translate(1101,9)
    const lampScale=Math.min(h/493,.91)
    c.scale(lampScale,lampScale)
    c.rotate(.04*Math.sin(1.39*t)+.018*Math.cos(.8*t))
    c.drawImage(lamp.canvas,-178,0,356,308)
    c.restore()
    c.translate(seat,top)
    c.scale(scale,scale)
    halo(c,0,-80,258,amber,.25,.9)
    c.drawImage(luggage.canvas,-219,-4,450,145)
    c.drawImage(stack.canvas,-319,14,215,111)
    // The lowest paw rests on the top seam of the trunk.
    c.translate(227,-340)
    c.scale(-1,1)
    fig(c,t,{watch:.37+.62*Math.sin(t*.53),touch:smooth(clamp(rub)),doze:done?.5:.04})
    c.restore()
  }
}
