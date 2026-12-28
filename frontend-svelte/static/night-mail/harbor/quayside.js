import { halo, line, oval, path, random, rect, shape, star, wash } from '../ink.js'
import { at, sea } from './harbor.js'
import { gleam } from './sea.js'

const navy='#0a2035', mid='#174052', flame='#ff6534', paper='#ffe7b4', brass='#dc8637'

function mooring(c,x,y,s) {
  at(c,x,y,s,0,()=>{
    path(c,'M-24 0V-98H26L19 0Z',wash(c,-95,0,'#1d313d',navy),navy,3)
    oval(c,'#365464',1,-96,26,9)
    oval(c,navy,1,-96,21,6)
    oval(c,'#775234',0,-96,16,5)
    for(let i=0;i<4;i++){
      path(c,'M-19 -96Q-25 -104 4 -103L5 -100Q-14 -100 -19 -93Z',paper)
      rect(c,mid,-18+i*10,-86,2,62)
    }
    rect(c,brass,-22,-91,2,74)
    for(let i=0;i<4;i++){
      const y=-79+i*6
      path(c,'M-27 '+y+'q23 16 54 2',null,navy,8)
      path(c,'M-27 '+y+'q23 16 54 2',null,brass,4.5)
      path(c,'M-27 '+(y-1.7)+'q23 16 43 6',null,paper,1.4)
    }
  })
}

function lantern(c,day) {
  path(c,'M-15 -45Q-20 -76 0 -76Q20 -76 15 -45',null,navy,5)
  path(c,'M-13 -55H13L24 -44 19 -6 17 -3H-17L-22 -44Z',navy,brass,2)
  path(c,'M-17 -43H17L13 -10H-12Z',day?'#f99b4d':'#ffc85b')
  for(let x of [-12,12])line(c,navy,2,[x,-47,x*.7,-7])
  path(c,'M-5 -11Q-10 -23 2 -33Q11 -15 5 -11Z',paper)
  line(c,paper,1.7,[-20,-44,18,-44])
  halo(c,0,-23,day?43:95,'255,154,35',day?.52:.86)
  oval(c,'#fffcd9',0,-18,3,7)
  line(c,navy,6,[-23,-3,23,-3])
}

// A paper boat as big as the ferry. Two dots of red wax identify
// the crossing even on the little print hanging by the main desk.
export function origami(c,phase) {
  path(c,'M-109 -70L-19 -162 108 -64Z',paper,navy,4)
  path(c,'M-18 -156L99 -63 8 -37Z',wash(c,-153,-40,'#fff3c3','#ffb342'))
  path(c,'M-20 -158L-4 -37 -107 -62Z','#eb9741')
  shape(c,'#fff5d3',[-18,-157,-95,-66,-22,-55])
  shape(c,'#fff5d3',[-15,-151,32,-75,-5,-53])
  line(c,'#a44a35',2,[-18,-156,-10,-49])
  path(c,'M-128 -63L-1 -40 137 -61 66 0H-48Z','#943934',navy,5)
  path(c,'M-137 -84L67 -2H-49Z',wash(c,-82,4,'#fffad5','#fee3a2'))
  path(c,'M140 -84L63 1H-47Z',wash(c,-80,0,'#ffc253','#ea6636'),navy,3)
  path(c,'M141 -84L-48 0H-9L115 -56Z','#ffedaf')
  shape(c,'#f76e44',[-124,-78,-37,-10,-48,-3])
  for(let i=0;i<9;i++){
    const x=7+13*i,y=-22-i*5.85
    line(c,i%2?flame:mid,4,[x,y,x+11,y])
  }
  oval(c,navy,0,-41,21)
  oval(c,'#bb392d',0,-41,18)
  oval(c,'#fc6838',0,-41,14.3)
  oval(c,paper,-5,-41,2.9)
  oval(c,paper,5,-41,2.9)
  line(c,navy,3,[-136,-85,1,-43,141,-84])
  line(c,paper,2.4,[-127,-80,-20,-40])
  if(phase!=='dawn')halo(c,0,-63,110,'255,191,48',.28)
  star(c,-17,-161,10,paper)
}

export function pier(c,L,phase) {
  const {w,h,stampScale:s,deskX:x,deskY:y}=L
  const rand=random(181)
  const ink=sea[phase]
  at(c,x,y,s,0,()=>{
    // The rack is above the water. The dark pier has room for the mail.
    rect(c,navy,-129,40,(w-x)/s+149,34)
    for(let u=-103;u<(w-x)/s;u+=129){
      rect(c,navy,u,65,22,236)
      rect(c,mid,u+3,66,5,236)
      line(c,navy,12,[u+6,66,u+114,159])
      line(c,navy,9,[u+6,167,u+116,60])
      line(c,brass,2,[u+5,91,u+5,164])
    }
    rect(c,'#532f2b',-137,42,(w-x)/s+153,20)
    rect(c,brass,-137,42,(w-x)/s+153,4)
    for(let u=-126;u<(w-x)/s;u+=35)oval(c,ink.spark,u,54,2)
    shape(c,wash(c,13,45,'#713932','#ba6940'),[-137,42,-102,1,460,1,460,42])
    for(let u=-99;u<460;u+=43){
      line(c,navy,3,[u,1,u*1.28,40])
      for(let j=0;j<4;j++){
        const q=rand(2,37),y=rand(2,39)
        line(c,'#edac6083',1.5,[u+q+y*u*.007,y,u+q+7+y*u*.007,y+1])
      }
    }
    rect(c,navy,-86,-73,24,88)
    rect(c,navy,60,-73,24,88)
    rect(c,navy,-120,-164,242,169)
    rect(c,'#a04829',-115,-160,232,169)
    rect(c,brass,-112,-156,226,163)
    rect(c,navy,-106,-152,214,153)
    for(const u of [-112,114])oval(c,paper,u,-154,2.3)
    rect(c,navy,-127,-174,256,14)
    rect(c,'#cc482c',-128,-176,257,8)
    rect(c,paper,-129,-176,258,2)
    rect(c,navy,-131,0,263,11)
    rect(c,ink.spark,-131,-2,263,4)
    mooring(c,151,89,1.26)
    path(c,'M151 -5q36 60 136 14T451 45',null,navy,7)
    at(c,157,-44,1.16,0,()=>lantern(c,phase==='dawn'))
  })
  const a=Math.min(1,(w/1600))*L.stampScale**.3
  at(c,0,h,a,0,()=>{
    path(c,'M-16 -144 Q125 -7 315 -32L430 26H-16Z',navy)
    for(let i=0;i<25;i++){
      const x=rand(-14,411),y=-118+x*.31
      path(c,'M'+x+' '+y+'q-37 51 -28 72l54 12Z',i%2?mid:navy)
    }
    path(c,'M-70 -164Q133 49 341 -45Q407 -5 550 13',null,navy,15)
    path(c,'M-70 -168Q133 45 341 -49Q407 -9 550 9',null,'#9b603e',4)
    mooring(c,41,-2,1.7)
    mooring(c,339,38,1.31)
    at(c,39,-181,1.4,0,()=>lantern(c,phase==='dawn'))
  })
}

export function pierStamp(c,L,print) {
  at(c,L.deskX,L.deskY-76*L.stampScale,L.stampScale,0,()=>{
    c.drawImage(print,-84,-72,168,146)
  })
}

export function crossing(c,L,t,card) {
  const {skiffX:x,skiffY:y,stampScale:s}=L
  at(c,x+6*Math.cos(t*.45),y+3*Math.sin(t*1.57),s,0,()=>{
    oval(c,'#081a2a72',-2,8,116,12)
    c.save()
    c.scale(1,-.44)
    c.globalAlpha=.23
    c.drawImage(card,-147,-176,294,182)
    c.restore()
    gleam(c,1,7,213,t)
    c.rotate(.054*Math.sin(t*1.13))
    c.drawImage(card,-147,-176,294,182)
  })
}
