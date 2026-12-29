// The parcel is on a sill at the sorting office. Only the lamps in
// the windows and the Starling are above the open box on the first beat.
import { fir, halo, line, oval, path, random, rect, star, wash } from '../ink.js'
import { glaze } from '../watch/brush.js'

const ink='#141325', amber='#ffb358', paper='#ffe9b0'
function ridge(c,r,y,depth) {
  const color=['#a75751','#61374a','#31253d'][depth]
  const peak=x=>y-85*(x/400)**2+14*Math.sin(x*.035+depth*4)+r(-5,4)
  c.beginPath()
  c.moveTo(-420,540)
  for(let x=-420;x<=420;x+=9)c.lineTo(x,peak(x))
  c.lineTo(420,540)
  c.fillStyle=color
  c.fill()
  for(let i=0;i<48;i++){
    const x=r(-408,408)
    fir(c,r,x,peak(x)+11,r(18,depth*18+23),color)
  }
}

function village(c,r,street) {
  let x=-393
  const wall=street?'#222037':'#44344b'
  const roof=street?'#16172c':'#28203b'
  while(x<401) {
    const w=r(27,57)
    const y=397+street*56+r(-30,30)+23*Math.sin(.042*x+street*5)
    rect(c,wall,x,y,w,137)
    const peak=y-r(12,31)
    rect(c,roof,x+6,peak+2,6,29)
    path(c,'M'+(x-3)+' '+y+'L'+(x+w*.5)+' '+peak+'L'+(x+w+3)+' '+y+'Z',roof)
    line(c,street?'#9c665a':'#eb9d74',1.5,[x-3,y,x+w*.5,peak,x+w*.8,y-5])
    for(let u=x+6;u<x+w-4;u+=10)for(let v=y+7;v<y+72;v+=16) {
      if(r()>.53)continue
      rect(c,r()>.55?amber:'#ffe792',u,v,5,9)
      if(r()>.7)halo(c,u+3,v+4,14,'255,133,33',.76)
      line(c,wall,.85,[u,v+3,u+5,v+3])
    }
    x+=w-1
  }
}

function mullions(c) {
  for (const side of [-1,1]) {
    c.save()
    c.scale(side,1)
    path(c,'M40-4Q290 10 381 197V547H425V-5Z',ink)
    path(c,'M92 0Q279 21 369 199V539H413V484H395V190Q348 61 138-4Z','#3b2630',ink,4)
    path(c,'M94 0Q300 25 368 202V514M378 195V502',null,'#c97647',2.1)
    path(c,'M179 0Q338 46 380 179M396 259V491',null,'#734036',3)
    for (const x of [318,333]){
      line(c,ink,x===318?8:3,[x,15,x,503])
      line(c,'#cf734c',1.6,[x+3,72,x+3,503])
    }
    for(let i=0;i<3;i++){
      star(c,376-i*24,36+10*i,i===0?13:5,amber)
    }
    c.restore()
  }
}

export function windowSeat(c) {
  const r=random(591)
  rect(c,wash(c,0,483,'#0f1734','#143553','#4b647c','#ef8961','#ffcd70','#995044'),-420,0,840,700)
  halo(c,-202,144,228,'255,201,94',.56)
  for (let j=0;j<164;j++) {
    const x=r(-412,411), y=r(6,283)
    oval(c,'#fbf3dcbc',x,y,r(.5,1.7))
    if(j%9===1)star(c,x,y,4+j%6,paper)
  }
  const x=-212, y=151
  halo(c,x,y,148,'255,229,135',.62)
  oval(c,wash(c,55,244,'#fff9df','#fff2c2','#f6bc79'),x,y,93)
  for(let i=0;i<51;i++){
    const a=r(0,6.28),d=r(29,83)
    oval(c,'#c480460e',x+d*Math.cos(a),y+d*Math.sin(a),r(1,10))
  }
  for(let i=0;i<29;i++){
    const y=r(184,327), x=r(-466,416)
    rect(c,i%3?'#ffdc9b4a':'#ffc19779',x,y,r(27,154),r(.9,3))
  }
  ridge(c,r,334,0)
  ridge(c,r,371,1)
  ridge(c,r,416,2)
  village(c,r,0)
  village(c,r,1)
  for(const side of [-1,1])for(let i=0;i<6;i++){
    const x=side*r(269,421)
    fir(c,r,x,538,r(83,239),ink,'#603743')
  }
  rect(c,ink,-420,493,840,75)
  mullions(c)
  rect(c,wash(c,506,541,'#8f4532','#431d2a',ink),-420,506,840,38)
  rect(c,'#e69554',-420,510,840,3)
  rect(c,wash(c,533,700,'#67312d','#c46b43','#733035','#512337'),-420,533,840,167)
  for(let i=0;i<460;i++){
    rect(c,i%3?'#ffd0792b':'#310e256d',r(-488,419),r(534,700),r(8,105),r(.3,1.3))
  }
  for(let y of [554,596,661]){
    rect(c,'#3a2028',-420,y,840,3)
    rect(c,'#dfa15d',-420,y+3,840,1.2)
  }
  // Sidelight and a small pile of unclaimed correspondence.
  for(let i=0;i<3;i++){
    c.save()
    c.translate(-318+i*16,640-i*21)
    c.rotate(-.26+.28*i)
    rect(c,'#180c18a3',-102,-45,224,101)
    rect(c,i===1?'#c47357':glaze(c,-80,-30,113,12,'#fff0b9','#d79458','#f5cc86'),-105,-50,215,101)
    path(c,'M-103 45L0 -9L106 46M-103-46L0 16L106-46',null,'#8d4236',2)
    for(let j=0;j<11;j++)rect(c,j%2?'#2f6375':'#bb3a2d',-104+j*20,-48,13,5)
    oval(c,'#8e272b',0,10,20,14)
    star(c,0,10,11,amber)
    c.restore()
  }
  halo(c,357,543,247,'255,141,37',.71)
  oval(c,'#2311258e',6,645,338,40)
  oval(c,'#170924c2',3,666,279,19)
  for(let j=0;j<25430;j++){
    rect(c,j%3?'#ffe6a51c':'#020c243d',r(-420,420),r(0,700),r(.42,2),r(.5,1.65))
  }
}
