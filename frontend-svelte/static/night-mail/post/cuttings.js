import { fir, halo, lamp, line, oval, paper, random, rect, shape, star, TAU, wash } from '../ink.js'
import { signalSeed } from './switchbox.js'

// Imagined places on the line. Each backdrop extends past the far edge by
// the distance that layer travels. Nothing wraps except the bridge.
const colours = {
  water:['#081532','#105174','#4593a1','#ffc480','#cc6749','#163445','#33838a'],
  air:['#130e37','#543565','#bd5364','#ffac5e','#ffe5ac','#531f35','#b96454'],
  station:['#0e1939','#244776','#7079ab','#eda073','#ffcc88','#282442','#605c81'],
  orbit:['#070d27','#123245','#118297','#aee4d5','#fcffd6','#0a3048','#3286a5'],
  rail:['#130f32','#49223e','#a84138','#fc8035','#ffc875','#371c2d','#a54439'],
  sun:['#090d36','#242259','#3a6481','#54cfb5','#deeead','#132244','#1d7881']
}

const dark='#091328', shine='#fff2cb'

function moon(c,r,x,y,size) {
  halo(c,x,y,size*5,'255,198,121',.43)
  halo(c,x,y,size*1.9,'255,217,124',.83)
  const fill = wash(c,y-size,y+size,'#fffad8','#fff0b7','#ffc581')
  oval(c,fill,x,y,size)
  for(let i=0;i<80;i++) {
    const a=r(0,TAU), d=Math.sqrt(r())*.99
    oval(c,i%4?'#bc6b3821':'#ffffff52',x+Math.cos(a)*d*size,y+Math.sin(a)*d*size,
      size*Math.min(1-d,r(.012,.12)))
  }
  c.strokeStyle='#fff6caaa'
  c.lineWidth=1.2
  c.beginPath()
  c.arc(x,y,size+6,0,TAU)
  c.stroke()
}

function skyline(c,r,tones,moonX) {
  rect(c,wash(c,0,490,...tones.slice(0,5)),0,0,1730,490)
  for(let j=0;j<690;j++) {
    const x=r(0,1730),y=r(0,405)
    if(j%19===0) {
      halo(c,x,y,17,'255,234,193',.45)
      star(c,x,y,r(3,9),shine)
    } else oval(c,j%3?'#ffeecaad':'#caf3ffe3',x,y,r(.35,1.66))
  }
  // Broken ribbons of high cloud, with a brighter edge towards the moon.
  moon(c,r,moonX,r(289,330),r(60,76))
  for(let j=0;j<38;j++) {
    const x=r(-120,1810), y=r(231,463), w=r(60,250)
    c.save()
    c.translate(x,y)
    c.scale(r()<.5?-1:1,r(.3,1.2))
    const dy=r(10,32)
    const ridge=[-w,3,-w*.36,-7,-w*.27,-6,-w*.18,-15,-w*.1,-11,0,-dy,w*.06,-dy*.9,
      w*.14,-dy*.42,w*.26,-dy*.38,w*.38,-4,w,4]
    shape(c,j%3?'#17143725':'#ffeed22f',ridge)
    line(c,'#ffebbb51',1.3,[-w*.72,3,w*.35,4])
    c.restore()
  }
}

function mountains(c,r,tones,snow) {
  const base=tones[5], fog=tones[6]
  const fill = wash(c,242,495,base,fog)
  let x=-355
  while(x<1900){
    x+=r(140,310)
    const y=r(snow?213:308,434), h=515-y
    const pts=[x-2*h,515,x-h*.74,y+.45*h,x-h*.51,y+h*.43,x-.28*h,y+.16*h,
      x-h*.18,y+.16*h,x,y,x+h*.45,y+h*.31,x+h*.6,y+h*.37,x+h*.74,y+h*.32,x+2*h,515]
    shape(c,fill,pts)
    shape(c,'#110b303d',[x,y,x+h*.16,y+h*.32,x+.12*h,y+.4*h,x+h*.68,515,x+2*h,515,x+h*.74,y+h*.32,x+h*.6,y+h*.37,x+h*.45,y+h*.31])
    if(snow) {
      shape(c,'#e5faf79c',[x-h*.45,y+.36*h,x-.28*h,y+.16*h,x-h*.18,y+.16*h,x,y,
        x+h*.45,y+h*.31,x+h*.22,y+h*.21,x+h*.29,y+h*.37,x+.08*h,y+.17*h,x+.04*h,
        y+.28*h,x,y+.095*h,x-.17*h,y+.35*h,x-h*.12,y+h*.21,x-.25*h,y+.19*h])
    } else line(c,'#fecea575',1.6,pts.slice(0,12))
  }
  rect(c,wash(c,395,490,'#edf9ff00','#ffe0b25c'),0,395,2000,101)
}

function water(c,r,tones,moonX) {
  rect(c,wash(c,481,855,tones[6],tones[5],tones[0]),0,481,1860,330)
  halo(c,moonX,476,398,'255,188,108',.61,.25)
  for(let j=0;j<1820;j++){
    const y=r(485,802),dy=(y-485)/317
    const x=j%3?r(0,1860):moonX+r(-1,1)*r(28,122+dy*280)
    const ink=j%3?(j%2?'#06192978':'#ffefc345'):j%7?'#ffc3808c':'#fff3c5db'
    rect(c,ink,x,y,r(2,20+dy*74),r(.6,1.4+dy*2.8))
  }
}

// Slit windows and alternating rooflines from the eight print-shop buildings.
function town(c,r,x,width,high,tones) {
  const fog=tones[6], base=tones[5]
  for(let k=0;k<2;k++) {
    let a=x-k*60
    while(a<x+width) {
      const w=r(14,53), y=479-r(19,high*(k?.62:1)), cx=a+w/2
      rect(c,base,a,y,w,495-y)
      rect(c,k?dark:fog,a,y+3,w*.84,488-y)
      rect(c,'#ffd691c4',a-2,y-1,w+4,2)
      if(w>30) {
        rect(c,base,cx-w*.31,y-9,w*.62,9)
        if(r()<.46){
          shape(c,base,[a-1,y,cx,y-29,a+w+1,y])
          line(c,'#ffe1aaab',1.2,[a,y,cx,y-29,cx,y-45])
          oval(c,'#ffbd81',cx,y-45,1.7)
        }
      }
      for(let b=a+3;b<a+w*.84-3;b+=6)for(let z=y+8;z<479;z+=9) {
        if(r()<.44)rect(c,r()<.34?'#ffb259':'#fff1baa8',b,z,2.8,5)
      }
      if(r()<.25){
        lamp(c,cx,478,2)
        for(let j=0;j<30;j++)rect(c,'#ffb76865',cx+r(-12,11),r(486,722),r(2,21),r(.8,3))
      }
      a+=w+r(-6,5)
    }
  }
}

function point(c,r,x,y,h,flare) {
  c.save()
  c.translate(x,y)
  c.scale(h/200,h/200)
  shape(c,dark,[-120,3,-71,-21,-39,-23,-30,-29,0,-16,26,-27,43,-18,68,-15,111,4])
  shape(c,wash(c,-170,0,'#fff9c9','#ce7a48'),[-24,-15,-13,-161,13,-161,24,-15])
  shape(c,'#54283c',[-20,-67,-18,-96,16,-127,19,-97])
  shape(c,'#4820369c',[0,-160,13,-160,24,-15,5,-15])
  for(const z of [-140,-79,-34])rect(c,dark,-7,z,5,11)
  rect(c,dark,-25,-162,50,6)
  rect(c,dark,-17,-188,34,27)
  rect(c,'#ffc356',-14,-183,28,19)
  for(const dx of [-8,8])rect(c,dark,dx,-185,2,23)
  shape(c,dark,[-23,-187,0,-209,23,-187])
  line(c,dark,2,[0,-203,0,-224])
  if(flare)shape(c,'#ffdd8f46',[0,-173,600,-268,600,-194])
  lamp(c,0,-174,9)
  for(let j=0;j<58;j++)rect(c,'#ffd6898c',r(-17,9),r(5,160),r(5,22),2)
  c.restore()
}

function mast(c,x,height) {
  const y=481-height
  for(const s of [-1,1])line(c,'#1a1735',2,[x+s*104,482,x,y,x+s*28,485])
  for(let j=0;j<10;j++){
    const z=y+j*height/10,w=28*j/10
    line(c,j%2?'#701e35':'#f3c397',3,[x-w,z,x+w,z,x-w-2.8,z+height/10])
  }
  line(c,dark,3,[x,480,x,y-27])
  for(const z of [y,y+20,y+40])line(c,dark,2,[x-12,z,x+12,z])
  lamp(c,x,y-27,4)
}

function shore(c,r,tones,kind) {
  const silhouette=tones[5], city=kind==='air'||kind==='station'||kind==='rail'
  if(city)town(c,r,40,2190,kind==='air'?173:121,tones)
  else {
    town(c,r,753,410,94,tones)
    town(c,r,1843,390,117,tones)
  }
  for(let i=0;i<4;i++) {
    const cx=i*692 + r(-100,100)
    const pts=[]
    for(let j=-300;j<311;j+=16){
      const y=502-Math.cos(.005*j)**2*r(26,37)
      pts.push(cx+j,y)
      if(!city||i%2===0)fir(c,r,cx+j,y,r(12,city?39:80),silhouette,null)
    }
    shape(c,silhouette,pts)
  }
  if(kind==='water'){
    point(c,r,1228,488,199,true)
    point(c,r,2010,486,128,false)
  }
  if(kind==='station') {
    mast(c,1264,202)
    mast(c,1343,143)
  }
}

function aurora(c,trace,r) {
  // Heights of the curtain follow the eight successive field measurements.
  for(let i=0;i<540;i++){
    const u=i/540, k=Math.floor(7*u), f=u*7-k
    const value=trace[k]*(1-f)+trace[k+1]*f
    const x=u*1770, y=281-4*value+37*Math.cos(9*u)+25*Math.sin(14*u)
    const h=r(115,215)+Math.sin(u*76)*39, g=wash(c,y-h,y,'#839dff00','#60ebca39','#77f8c4bb')
    shape(c,g,[x-2,y,x+3,y,x+108,y-h,x+102,y-h])
  }
}

export function scenery(record,density) {
  const r=random(signalSeed(record)), k=record.kind, tones=colours[k]
  const sky=paper(1730,483,density)
  const peaks=paper(1858,800,density)
  const coast=paper(2240,762,density)
  const moonX=r(233,441)
  skyline(sky,r,tones,moonX)
  if(k==='sun')aurora(sky,record.trace,r)
  mountains(peaks,r,tones,k==='orbit'||k==='sun')
  water(peaks,r,tones,moonX)
  shore(coast,r,tones,k)
  return (c,u)=>{
    c.drawImage(sky.canvas,-125*u,0,1730,483)
    c.drawImage(peaks.canvas,-250*u,0,1858,800)
    c.drawImage(coast.canvas,-636*u,0,2240,762)
  }
}
