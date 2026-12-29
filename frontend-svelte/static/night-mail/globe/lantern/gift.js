import { fig } from '../../album/frame.js'
import { halo, line, oval, paper, path, random, rect, shape, star, TAU, wash } from '../../ink.js'

// The postmark at the foot of a finished lantern doubles as a note.
// Pick it by sheet number, independently of places and dates.
const letters=[
  ['I kept your chair warm.', 'I’m still in it.'],
  ['I heard your key', 'before the door did.'],
  ['I’m glad you’re back.', 'So is my bowl.'],
  ['The kettle sang.', 'I sang along.'],
  ['I sat with your map', 'until you got home.'],
  ['I left the light on.', 'The moon helped.'],
  ['I saved your pillow.', 'You get the cool side.'],
  ['I took the night shift.', 'You take the nap.']
]
export const message=part=>letters[(part-1)%letters.length]

const blue='#102539',white='#fff1c9',gold='#ffb84a'
export function note(part){
  const c=paper(1000,868),r=random(702)
  c.translate(500,434)
  // A regular hexagon. The same artwork lies flat inside the model
  // and fits inside the printed fold guide.
  const edge=[]
  for(let i=0;i<6;i++)edge.push(500*Math.cos(i*TAU/6),500*Math.sin(i*TAU/6))
  shape(c,blue,edge)
  c.save()
  for(let j=0;j<6;j++){
    for(let i=0;i<10;i++){
      const x=50*i-250
      shape(c,i%2?'#306975':'#af5032',[x+3,-426,x+47,-426,x+25,-397])
      star(c,x+25,-414,8,white)
    }
    c.rotate(TAU/6)
  }
  c.restore()
  /** @type {Array<[number,string]>} */
  const layers=[[.92,gold],[.909,blue],[.885,white]]
  for(const [radius,tone] of layers){
    c.save();c.scale(radius,radius);shape(c,tone,edge);c.restore()
  }
  c.save()
  c.beginPath()
  c.arc(0,-100,268,Math.PI,TAU)
  c.lineTo(268,0);c.lineTo(-268,0)
  c.closePath()
  c.clip()
  rect(c,wash(c,-370,0,'#0a1d37','#195877','#ec8550','#ffdc8c'),-280,-370,560,380)
  for(let i=0;i<87;i++)star(c,r(-275,275),r(-365,-159),r(1,5),white)
  halo(c,0,-159,200,'251,177,78',.71)
  oval(c,'#ffe39a',0,-159,141)
  for(let i=0;i<16;i++){
    const x=-262+i*34,y=r(-143,-67)
    rect(c,blue,x,y,36,163)
    shape(c,blue,[x-3,y,x+19,y-r(7,24),x+42,y])
    for(let a=0;a<5;a++)for(const dx of [6,21])rect(c,r()>.4?gold:'#39737c',x+dx,y+11+a*19,7,9)
  }
  rect(c,'#7a3024',-270,-35,540,37)
  rect(c,gold,-268,-32,536,7)
  c.restore()
  path(c,'M-270 -3 V-98 A270 270 0 0 1 270 -98 V-3',null,blue,10)
  path(c,'M-276 -3 V-98 A276 276 0 0 1 276 -98 V-3',null,'#c38b45',3)
  c.save()
  c.translate(0,-126);c.scale(7.65,7.65)
  fig(c,0,0)
  c.restore()
  for(const d of [-1,1]){
    star(c,d*307,-81,26,'#bd5829')
    star(c,d*337,-56,9,blue)
    star(c,d*303,129,9,'#bd5829')
    line(c,'#b37737',3,[d*231,271,d*119,271])
    star(c,d*122,271,10,'#b85425')
  }
  const lines=message(part)
  c.textAlign='center'
  c.fillStyle=blue
  c.font='bold 60px Georgia,serif'
  lines.forEach((s,i)=>c.fillText(s,0,94+79*i,551))
  c.font='italic bold 78px Georgia,serif'
  c.fillStyle='#9f3e24'
  c.fillText('Fig',0,294)
  return c.canvas
}
