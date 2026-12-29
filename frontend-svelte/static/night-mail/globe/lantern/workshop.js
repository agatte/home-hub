import { fir, halo, line, oval, paper, path, random, rect, shape, star, wash } from '../../ink.js'
import { grain } from '../../sky.js'

export const width=1120,height=940

function bay(c,r) {
  rect(c,wash(c,0,536,'#090c23','#1b2447','#454577','#b05e72','#fca15e'),0,0,width,594)
  for(let i=0;i<850;i++){
    const x=r(0,width),y=r(0,384),a=r()
    if(a>.93){
      halo(c,x,y,a*16,'255,187,94',.43)
      star(c,x,y,r(2,5),'#fff6c9')
    }else oval(c,a>.5?'#ffdf9f88':'#fbf9ed',x,y,r(.23,1.1))
  }
  for(let i=0;i<44;i++)oval(c,r()>.41?'#fbad871c':'#191e4622',r(0,width),r(225,402),r(52,130),r(.5,12),r(-.064,.064))
  for(let j=0;j<4;j++) {
    const hills=[-10,523]
    for(let x=-10;x<1170;x+=18){
      const y=279+j*52+35*Math.sin(x*.009+2.1*j)+r(-13,13)
      hills.push(x,y)
    }
    hills.push(1166,524)
    shape(c,['#33325b','#252444','#181d38','#11162b'][j],hills)
    line(c,'#fcc78151',1.3,hills)
  }
  for(let i=0;i<86;i++){
    const x=i*14,y=r(433,474),w=r(20,42)
    const n=r()>.3?'#101830':'#1b2442'
    rect(c,n,x,y,w,75)
    shape(c,n,[x-4,y,x+w*.5,y-r(7,16),x+w+4,y])
    for(let u=x+4;u<x+w-3;u+=8)for(let v=y+5;v<484;v+=10){
      if(r()<.45)continue
      halo(c,u,v,9,'255,126,36',.4)
      rect(c,r()>.7?'#fedb8a':'#ca784b',u,v,3.5,5)
    }
  }
  rect(c,wash(c,482,612,'#293056','#181634','#181322'),0,482,width,160)
  for(let i=0;i<1750;i++){
    const x=r(0,width),y=r(482,637)
    const bright=Math.cos(x/14.3)>.81&&r()>.37
    rect(c,bright?'#ed8a473b':'#91779427',x,y,r(1,29),r(.5,1.9))
  }
  // Gannet Light across the water.
  c.save()
  c.translate(151,473)
  shape(c,'#14182c',[-72,0,-11,-20,62,6,98,16,-68,17])
  shape(c,'#0e1227',[-21,0,-10,-113,10,-113,20,0])
  shape(c,'#c18469',[-16,-4,-10,-110,-4,-111,-7,-12])
  for(let j=0;j<3;j++)rect(c,'#ecaa61',1,-35-25*j,4,7)
  rect(c,'#ffc972',-11,-129,22,16)
  for(const x of [-12,-4,5,12])rect(c,'#1e243a',x,-131,2,21)
  path(c,'M-20 -109 H20 L14 -114 H-14 Z M-17 -130 L0 -144 L18 -130 Z','#11152d')
  line(c,'#15182c',2,[0,-142,0,-152])
  shape(c,'#ffcd8854',[0,-122,361,-185,340,-114,0,-117])
  halo(c,0,-121,78,'254,176,85',.84)
  halo(c,0,-121,30,'255,246,176',.94)
  star(c,0,-121,9,'#fff4ce')
  c.restore()
  for(const sign of [1,-1]){
    for(let n=0;n<10;n++)fir(c,r,560+sign*r(466,567),610,r(80,sign>0?377:255),'#0e1429','#654751')
  }
}

function ledge(c,r){
  rect(c,wash(c,565,605,'#1d1120','#784631','#cc8456','#493039','#180e1b'),0,567,width,55)
  line(c,'#cf8a55',2,[0,572,width,572])
  rect(c,wash(c,605,940,'#2c1425','#60302a','#421f28','#1e1724'),0,605,width,342)
  halo(c,561,677,670,'229,109,37',.64,.44)
  for(let i=0;i<2300;i++){
    const x=r(-185,width),y=r(605,940),w=r(7,370)
    const dye=r()<.58?'#120b2052':'#ffbf7123'
    oval(c,dye,x,y,w*.54,r(.25,1.84),r(-.009,.009))
  }
  for(const y of [614,636,671,734,837]){
    line(c,'#1c0e1bbb',2.5,[0,y,width,y])
    line(c,'#ffd17e57',.9,[0,y+3,width,y+3])
  }
  for(const [x,y,dir] of [[112,797,-1],[950,705,1],[510,645,-1]]){
    for(let i=0;i<6;i++){
      oval(c,i%2?'#ffca7738':'#2510225e',x,y,62-i*10,8-i,dir*.014)
    }
  }
}

function casework(c){
  /** @type {Array<[number,number,string]>} */
  const frame=[[545,46,'#110d1e'],[536,8,'#5c352b'],[529,5,'#b16c3a'],[520,9,'#492830'],[497,9,'#161027'],[484,4,'#7e553d']]
  for(const flip of [1,-1]){
    c.save()
    c.translate(560,0)
    c.scale(flip,1)
    for(const [x,w,ink] of frame){
      const shift=x-512
      c.beginPath()
      c.moveTo(x,570)
      c.lineTo(x,227)
      c.bezierCurveTo(x,72,348+shift,-40,48,-50+shift)
      c.strokeStyle=ink;c.lineWidth=w;c.stroke()
    }
    path(c,'M566 -2 V216 Q531 85 410 28 L336 -4 Z','#1a1021')
    path(c,'M546 -1 Q497 18 456 16 Q509 49 536 90 L545 56 L519 67',null,'#b1713d',2.8)
    star(c,506,29,11,'#e89f58')
    c.restore()
  }
}

// Only the printed shell moves. Bake the city, harbour, table and
// paper grain once, with no timers or background animation.
export function workshop(){
  const c=paper(width,height), r=random(4501)
  bay(c,r)
  casework(c)
  ledge(c,r)
  const shade=c.createRadialGradient(560,446,265,560,446,697)
  shade.addColorStop(0,'#070c1a00');shade.addColorStop(1,'#100c22b7')
  rect(c,shade,0,0,width,height)
  const flecks=c.createPattern(grain(),'repeat')
  if(flecks)rect(c,flecks,0,0,width,height)
  return c.canvas
}
