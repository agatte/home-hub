import { amber, halo, honey, lamp, line, oval, path, random, rect, shape, star, TAU, wash } from '../ink.js'
import { blocks, flat, floors, paintBook } from './windows.js'

const dark='#0b192e', copper='#e89b5e'
const brick=['#964438','#296678','#ad5841','#764153','#2a756e','#954033','#296175','#984941']

function cornice(c,x,y,width) {
  rect(c,dark,x-7,y-3,width+14,18)
  rect(c,copper,x-6,y-5,width+12,4)
  rect(c,'#e5824888',x,y+3,width,2)
  for(let i=x+3;i<x+width;i+=12)rect(c,'#814b37',i,y+7,5,5)
}

function clock(c,x,y,r){
  c.save()
  c.translate(x,y)
  halo(c,0,0,r*2.7,amber,.52)
  oval(c,'#16152a',0,0,r+8)
  oval(c,copper,0,0,r+4)
  oval(c,wash(c,-r,r,'#fff6b8','#ffb257'),0,0,r)
  for(let i=0;i<12;i++){
    line(c,'#762f21',2.5,[0,r*.69,0,r*.92])
    c.rotate(TAU/12)
  }
  line(c,dark,3.3,[-r*.49,-r*.13,0,0,r*.4,-r*.53])
  oval(c,dark,0,0,4)
  c.restore()
}

function roof(c,x,y,i) {
  c.save()
  c.translate(x+120,y-27)
  const top=wash(c,-165,0,'#187883','#10283a','#080e21')
  rect(c,'#141f32',-130,-35,260,45)
  if(i===0 || i===7) {
    // A stepped hotel and the clock tower at opposite ends of the street.
    const h=3
    for(let j=0;j<h;j++){
      const w=114-j*23
      const yy=-72-j*55
      rect(c,top,-w,yy,w*2,64)
      for(let k=-w+12;k<w-8;k+=18) {
        rect(c,'#b984568c',k-4,yy+12,2,46)
        rect(c,k%3?'#ffc376':'#5e5c53',k,yy+19,7,22)
      }
      cornice(c,-w,yy,w*2)
    }
    const base=-24-h*55
    if(i===7){
      rect(c,dark,-61,base-25,122,123)
      clock(c,0,base+37,43)
    }
    shape(c,top,[-61,base-16,0,base-82,61,base-16])
    line(c,copper,3,[-61,base-16,0,base-82,0,base-127])
    line(c,copper,2,[-30,base-16,0,base-82,25,base-16])
    lamp(c,0,base-123,6)
    star(c,0,base-123,19,honey)
  }else if(i===1 || i===4) {
    path(c,'M-106 -7 A106 75 0 0 1 106 -7Z',top,copper,4)
    for(let k=-4;k<=4;k++){
      c.beginPath()
      c.moveTo(0,-82)
      c.quadraticCurveTo(k*25,-69,k*20,-8)
      c.lineWidth=2
      c.strokeStyle='#f18c568b'
      c.stroke()
    }
    rect(c,dark,-8,-96,16,17)
    lamp(c,0,-91,4)
  }else if(i===3 || i===6){
    const h=i===6?147:53
    shape(c,top,[-146,0,-86,-h,87,-h,146,0])
    line(c,copper,3,[-146,0,-86,-h,87,-h,146,0])
    rect(c,'#281e2c',70,-h-25,17,h)
    rect(c,dark,66,-h-27,25,6)
    for(const j of [-1,0,1]){
      const u=j*65
      rect(c,brick[i],u-18,-44,36,46)
      rect(c,honey,u-11,-33,22,29)
      line(c,dark,4,[u,-38,u,-4])
      shape(c,dark,[u-24,-42,u,-56,u+24,-42])
    }
    if(i===6)clock(c,0,-97,26)
  }else{
    shape(c,top,[-146,-9,-73,-65,74,-65,146,-9])
    line(c,copper,2,[-146,-9,-73,-65,74,-65])
    for(let j=-4;j<=4;j++)rect(c,'#ffbf68aa',j*22-4,-47,9,25)
  }
  cornice(c,-132,-8,264)
  c.restore()
}

function walls(c,x,y,i,r){
  const bottom=y+390
  rect(c,wash(c,y-30,1700,brick[i],dark),x-17,y-33,274,1744-y)
  for(let k=0;k<670;k++){
    const u=x+r(-16,256),v=r(y,1676)
    rect(c,r()<.5?'#00091765':'#ffd78831',u,v,r(1,7),2)
  }
  for(const side of [-13,243]){
    const u=x+side
    rect(c,'#07172f82',u,y-16,11,1688-y)
    line(c,'#ffad62a1',2,[u,y-16,u,1660])
    for(let j=y;j<1647;j+=48)rect(c,copper,u-2,j,13,3)
  }
  roof(c,x,y,i)
  cornice(c,x-13,bottom,266)
  for(const u of [x+25,x+87,x+153,x+215]){
    const h=1646-bottom
    if(h<46)break
    for(let k=0;k<46;k+=9)rect(c,k%2?'#feba5e':'#844931',u-22+k,bottom+38,7,h-36)
    oval(c,'#ffba5c',u,bottom+38,23,19)
    line(c,dark,3,[u-24,bottom+38,u+23,bottom+38])
    line(c,dark,3,[u,bottom+19,u,1648])
  }
}

export function street(c) {
  const r=random(678)
  for(let i=0;i<155;i++){
    const x=r(-10,2400)
    // Leave the whole atlas visible, especially the Alaska and Hawaii insets.
    const y=x>450 && x<1750 ? r(1110,1210) : r(889,1154)
    const color=['#433148','#774755','#a76153'][i%3]
    rect(c,color,x,y,52,1700-y)
    if(i%3)rect(c,color,x+24,y-21,6,24)
    for(let j=0;j<12;j++)rect(c,honey,x+r(3,43),y+r(4,116),4,7)
  }
  blocks.forEach(({x,y},i)=>walls(c,x,y,i,r))
  rect(c,wash(c,1641,1754,'#322030','#201d33','#0e1527'),0,1642,2400,244)
  for(const y of [1645,1677])line(c,copper,3,[0,y,2400,y])
  for(let i=0;i<=8;i++){
    const x=64+i*284
    line(c,dark,7,[x,1550,x,1782])
    line(c,copper,2,[x-3,1552,x-3,1725])
    shape(c,dark,[x-14,1560,x,1540,x+14,1560])
    rect(c,honey,x-8,1560,16,24)
    lamp(c,x,1572,8)
  }
}

function pane(c,x,y,pitch,bright,live) {
  const glass=bright?'#ffe7a6':'#274358'
  const w=pitch===24?14:pitch===12?7:pitch===6?4:2
  const h=pitch===24?18:pitch===12?9:w
  const left=x-Math.floor(w/2), top=y-Math.floor(h/2)
  if(pitch>6){
    rect(c,dark,left-2,top-2,w+4,h+4)
    if(bright)rect(c,'#f8813d',left-1,top-1,w+2,h+2)
  }
  rect(c,live?glass:bright?'#d99555':'#303c53',left,top,w,h)
  if(pitch===24){
    rect(c,bright?'#ebac61':'#40536b',left,top,w,4)
    rect(c,dark,left,top+4,w,2)
    rect(c,bright?'#d17f4b':'#19233b',left+3,top,1,h)
    rect(c,'#ad6942',left-2,top+h+1,w+4,2)
  }
}

// No varnish over the encoded window centers. On big books a pane can be
// only two pixels wide. Keep the empty flats visibly dimmer.
export function illuminate(c,records){
  const n=floors(records.length),r=random(231)
  for(let i=records.length;i<8*n*n;i++){
    const {x,y,pitch:p}=flat(i,n),mid=Math.floor(p/2)
    for(let row=0;row<16;row++)for(let col=0;col<10;col++){
      pane(c,x+col*p+mid,y+row*p+mid,p,r()<.3,false)
    }
  }
  paintBook(records,(x,y,pitch,bright)=>pane(c,x,y,pitch,bright,true))
}
