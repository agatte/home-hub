import { TAU, halo, line, oval, path, random, rect, shape, star, wash } from '../ink.js'
import { at, sea } from './harbor.js'

// Long cuts run across the print. Keep the valley in the open channel of
// the bridge. Colour is hand mixed for each hour of the harbour clock.
function cirrus(c,x,y,w,h,fill,rand) {
  c.save()
  c.translate(x,y)
  c.scale(w/480,h/100)
  for(let i=0;i<2;i++){
    const u=rand(-100,52)
    const d=rand(-7,5)
    path(c,'M'+u+' '+d+' q40 -3 97 -4 q10 -8 22 -13 q23 -2 30 -12 q13 -8 24 -11 q5 -7 21 -8 q10 -19 35 -23 q28 -20 53 2 q21 -7 27 10 q20 -7 44 7 q12 11 23 19 q47 -7 89 8 l23 8 q94 5 126 4 q-91 9 -189 5 q-102 1 -187 3 q-68 6 -180 5 Z',fill)
    c.translate(210,-14)
    c.scale(.72,.68)
  }
  c.restore()
}

function sunrise(c,L,phase) {
  const {sunX:x,sunY:y,r,w,waterline:h}=L
  const p=sea[phase], night=phase==='night'
  const R=night?r*.73:r
  halo(c,x,y,R*4.8,night?'117,251,222':'255,205,88',night?.22:.46)
  c.save()
  c.translate(x,y)
  for(let i=0;i<94;i++) {
    c.rotate(TAU/94)
    const end=R*(1.68+(i%3)*.31)
    shape(c,night?'#adffff10':'#ffecd52b',[0,R,2,end,4,R])
    if(i%2===0)line(c,night?'#a7f9e554':'#ffce8c55',1,[0,1.1*R,0,1.36*R])
  }
  c.restore()
  oval(c,night?'#c8efd81b':'#fffcd822',x,y,R*1.29)
  for(let j=1;j<=2;j++){
    c.beginPath()
    c.strokeStyle=night?'#cefff976':'#fff3c888'
    c.lineWidth=j===1?1.5:.8
    c.arc(x,y,R*(1.06+j*.106),0,TAU)
    c.stroke()
  }
  oval(c,wash(c,y-R,y+R,p.sun,'#fff2c0',night?'#ddd99d':'#ffb44f'),x,y,R)
  c.save()
  c.clip()
  const rand=random(24)
  if(night){
    for(let i=0;i<64;i++){
      const X=x+rand(-R,R), Y=y+rand(-R,R)
      oval(c,'#b3865324',X,Y,rand(.02,.15)*R)
    }
  } else {
    for(let i=0;i<36;i++){
      const z=i/35
      rect(c,'#ffefd386',x-R,y+z*R,R*2,1+z*1.7)
    }
  }
  c.restore()
  c.save()
  c.globalAlpha=.32
  for(let i=0;i<14;i++){
    const u=x+rand(-R*1.95,R*1.41)
    const a=rand(.2,.9)*R, v=y+rand(.28,.94)*R
    shape(c,p.cloud,[u,v,u+a,v-3,u+1.94*a,v+1,u+a*.86,v+rand(1,4)])
  }
  c.restore()
  // A few fine glints run well past the circle.
  if(!night)for(let i=0;i<9;i++){
    const u=rand(.3,.78)*w, v=rand(y+.65*R,h)
    line(c,'#ffe39d9d',rand(.5,2.2),[u,v,u+rand(48,200),v])
  }
}

function ranges(c,L,phase) {
  const {w,waterline:h,sunX:x}=L
  const p=sea[phase],rand=random(661)
  for(let k=0;k<3;k++){
    const inc=w/(k===0?203:120)
    const Y=u=>h-((.31-.062*k)*Math.pow(Math.abs((x-u)/(.57*w)),1.1)+.08-.021*k)*h
        +h*(.04*Math.sin(u*.012+4*k)+.014*Math.sin(.031*u+1.8*k))-.0065*h*Math.sin(u*.113)
    const height=k===0?1.28:k===1?1.04:.75
    const pts=[0,h]
    for(let u=-inc;u<=w+inc;u+=inc)pts.push(u,h-(h-Y(u))*height+rand(-4,4))
    pts.push(w,h+8)
    const fill=[p.far,p.shore,p.town][k]
    shape(c,fill,pts)
    if(k===2)continue
    // Cut a few light facets into the near side of each shoulder.
    for(let i=6;i<pts.length-4;i+=2){
      const X=pts[i],y=pts[i+1]
      if(y>pts[i-1]||y>pts[i+3])continue
      const dir=X<x?1:-1, d=rand(9,28)*dir
      const f=phase==='night'?'#8ab9ab3f':'#ffd59653'
      shape(c,f,[X,y,X+d*.34,y+4,X+1.64*d,y+18,X+1.3*d,y+24,X+2.1*d,y+53,X+d,y+35,X+.49*d,y+16])
      for(let j=1;j<5;j++)line(c,f,1.4,[X+j*6*dir,y+j*5,X+(j*6+11)*dir,y+j*5+10])
    }
    c.save()
    c.globalAlpha=.35
    rect(c,wash(c,h*.76,h,'#00000000',p.haze),0,h*.68,w,h*.33)
    c.restore()
  }
}

function village(c,L,phase) {
  const {w,waterline:h}=L
  const p=sea[phase], rand=random(1918)
  const edge=phase==='dusk'?'#65344b':p.town
  const scale=Math.min(h/450,w/1380)
  c.save()
  c.translate(0,h)
  c.scale(scale,scale)
  for(let i=0;i<w/scale;i+=rand(2.5,7)){
    const u=i*scale/w
    const y=-8-27*Math.pow(Math.sin(u*10+.8),2)-16*Math.abs(.44-u)
    const size=rand(.5,1.3)
    if(rand()<.16){
      shape(c,edge,[i-8,y,i,y-28*size,i+9,y,i,3])
      continue
    }
    const high=y-rand(2,26)
    const width=rand(9,28)
    const ink=rand()<.54?edge:p.shore
    rect(c,ink,i,high,width,2-high)
    if(rand()>.57)shape(c,ink,[i-1,high,i+width*.44,high-11,i+width+2,high])
    if(rand()>.84)rect(c,ink,i+4,high-14,3,16)
    for(let r=0;r<4;r++){
      if(rand()>.34)continue
      const X=i+3+(r%2)*6,Y=high+6+Math.floor(r/2)*7
      rect(c,p.spark,X,Y,2.4,3.3)
    }
  }
  rect(c,'#112943',0,-9,w/scale,12)
  c.restore()
}

export function horizon(c,L,phase) {
  const p=sea[phase], rand=random(24)
  const {w,waterline:h}=L
  const dark=phase==='night'
  rect(c,wash(c,0,h,...p.air),0,0,w,h+5)
  for(let n=0;n<470;n++){
    const x=rand(0,w), y=rand(0,h*.93)
    const v=dark?1:phase==='dawn'?.23:.51
    const r=rand(.1,1.6)*v
    if(r>1.44)star(c,x,y,r*3,'#d9e8c7')
    else oval(c,'#ffe9c4bf',x,y,r)
  }
  for(let n=0;n<26;n++){
    const f=rand(.14,.85)
    c.save()
    c.globalAlpha=rand(0,.15)*f+.055
    const u=n%2?rand(-.38,.25):rand(.68,.99)
    cirrus(c,u*w,f*h,rand(88,361),rand(12,108)*(1.2-f),p.cloud,rand)
    c.restore()
  }
  for(let n=0;n<115;n++){
    const x=rand(0,w), y=rand(.11*h,h)
    shape(c,dark?'#a3e5e625':'#ffeac638',[x,y,x+rand(52,204),y-3,x+rand(96,252),y,x+26,y+1])
  }
  sunrise(c,L,phase)
  ranges(c,L,phase)
  village(c,L,phase)
}

// Two strokes of a wing, at slightly different times for each bird.
export function birds(c,L,t) {
  const {w,waterline:h}=L
  for(let i=0;i<8;i++) {
    const size=(6+(7*i)%8)*Math.min(w/1440,1.09)
    const u=w*(.38+.046*Math.sin(t*.083)+.051*(i%6))
    const v=h*(.32+.07*Math.cos(i*2.4)+.043*Math.sin(t*.33+i*2))
    const arc=Math.sin(t*(1.4+i*.36)+i)*.59
    at(c,u,v,size,.18*Math.cos(t*.32+i*4),()=>{
      shape(c,'#122942',[-1.1,arc,-.31,.31*arc-.08,0,.08,.38,.3*arc-.16,1.3,arc-.19,.46,.21*arc-.03,0,.33,-.38,.28*arc+.11])
    })
  }
}
