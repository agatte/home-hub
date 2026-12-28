import { amber, halo, honey, line, oval, paper, path, random, rect, shape, star, wash } from '../ink.js'
import { skyChart } from './book-sky.js'
import { street, illuminate } from './book-street.js'
import { express } from './express.js'
import { byJourney } from './directory.js'
import { text } from './press.js'
import { square } from './windows.js'

const gold='#d59657', ink='#0a1529', cream='#ffedbb'

function viaduct(c) {
  rect(c,wash(c,1790,2240,'#15283c','#0b162e','#bc7758','#1a4857','#0e243c'),0,1690,2400,608)
  const r=random(52)
  for(let j=0;j<530;j++) {
    const x=r(0,2400),y=r(2065,2246)
    rect(c,j%3?'#ffc17280':'#17283fce',x,y,r(2,55),r(.7,3.1))
  }
  for(let j=-1;j<=8;j++){
    c.save()
    c.translate(1200+(j-3.5)*300,0)
    path(c,'M-156 2210V2024H156V2210H131V2178A131 112 0 0 0 -131 2178V2210Z',ink)
    for(let k=0;k<20;k++){
      const a=Math.PI*k/20, b=Math.PI*(k+.91)/20
      const p=(s,w,h)=>[Math.cos(s)*w,2179-Math.sin(s)*h]
      shape(c,k%2?'#3d3540':'#4f4144',[...p(a,133,114),...p(a,149,132),...p(b,149,132),...p(b,133,114)])
    }
    path(c,'M-130 2178A130 112 0 0 1 130 2178',null,gold,2.4)
    rect(c,'#30313d',-170,2153,35,72)
    rect(c,gold,-169,2151,38,3)
    halo(c,0,2103,112,amber,.42,.57)
    c.restore()
  }
  rect(c,ink,0,1996,2400,48)
  for(const y of [1999,2010,2039])line(c,gold,3,[0,y,2400,y])
  for(let i=0;i<230;i++)rect(c,i%3?'#916145':'#675043',i*11,2017,8,12)
}

function train(c) {
  halo(c,1193,1990,1610,'0,6,23',.98,.062)
  c.save()
  c.translate(87,1701)
  c.scale(1.07,1.07)
  const r=random(235)
  for(let j=0;j<84;j++){
    const v=j/83
    const radius=7+r(0,11)+v*44
    const x=1900-755*v+r(-14,13), y=12-Math.sin(2.3*v)*64+r(-12,12)
    oval(c,v<.22?'#ffebbf27':'#afc4ca19',x,y,radius*1.4,radius)
  }
  express(c)
  halo(c,20,166,63,'254,42,22',.56)
  halo(c,1992,92,213,amber,.62)
  halo(c,1992,92,59,'255,228,154',.91)
  shape(c,'#ffd58049',[1992,87,2165,32,2165,169,1992,99])
  c.restore()
}

function finish(c,index,records) {
  const stops=byJourney(records)
  const first=index.get(stops[0].site).label,last=index.get(stops.at(-1).site).label
  const title=first!==last ? first+'    to    '+last :
    stops.some(p=>p.site!==stops[0].site) ? first+' and back' : first
  rect(c,wash(c,2188,2400,'#12273a',ink),0,2192,2400,250)
  for(const y of [2192,2201])line(c,gold,3,[0,y,2400,y])
  text(c,'italic bold 56px Georgia, serif',cream,title,1200,2257,1940,'center')
  text(c,'29px Arial, sans-serif','#e4b579','Private book   ·   The windows hold places, dates and signals   ·   Open the original PNG in Night Mail',1200,2320,2070,'center')
  for(const [x,k] of [[0,1],[2400,-1]]) {
    c.save()
    c.translate(x,0)
    c.scale(k,1)
    rect(c,ink,0,0,38,2400)
    rect(c,ink,0,0,1202,37)
    rect(c,ink,0,2363,1202,37)
    for(const d of [19,37,49])line(c,gold,d===37?5:2,[1200,d,d,d,d,2400-d,1200,2400-d])
    for(const d of [72,94,124])line(c,gold,2,[48,48+d,d+48,48])
    for(const d of [91,118])line(c,gold,2,[48,2352-d,d+48,2352])
    for(const y of [100,2259]){
      star(c,210,y,24,gold)
      star(c,266,y,11,gold)
    }
    c.restore()
  }
}

// The city itself is the save. Put the windows on last so steam, shadows
// and antialiasing cannot change the center of a two-pixel light.
export function pictureBook(index,records) {
  const c=paper(square,square)
  skyChart(c,index,records)
  street(c)
  viaduct(c)
  train(c)
  finish(c,index,records)
  illuminate(c,records)
  return c.canvas
}
