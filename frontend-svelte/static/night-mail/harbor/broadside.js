import { line, oval, paper, random, rect, star, wash } from '../ink.js'
import { plate, paw } from '../album/press.js'
import { at } from './harbor.js'
import { nameOf, stops } from './shipment.js'
import { panorama } from './panorama.js'

const deep='#0d253a', blue='#153951', night='#10243e', cream='#ffeec4', amber='#ffc467'

// A letter-sized landscape broadside. Six public stamps plus the six
// addresses. Never include a place name below state level or a date.
export function souvenir(phase,charts,{bags,seals,sent}) {
  if(!sent || new Set(seals.map(s=>s.key)).size!==stops.length)throw new Error('Finish the run first')
  const w=2640,h=2040
  const c=paper(w,h)
  rect(c,cream,0,0,w,h)
  const rand=random(91)
  for(let i=0;i<82;i++) {
    const x=rand(10,w-10),y=rand(10,h-10)
    oval(c,'#9c682e19',x,y,rand(2,15),rand(1,3))
  }
  rect(c,deep,27,27,w-54,h-54)
  rect(c,wash(c,33,h,blue,night,blue),36,36,w-72,h-72)
  c.strokeStyle=amber
  c.lineWidth=3
  c.strokeRect(45,45,w-90,h-90)
  for(let x of [46,w-46])for(let y of [46,h-46]){
    oval(c,night,x,y,23)
    star(c,x,y,19,amber)
  }
  const title='The Lantern Run'
  c.textAlign='center'
  c.fillStyle=cream
  c.font='bold 115px Georgia, serif'
  c.fillText(title,1320,201,1030)
  c.font='bold 31px Georgia, serif'
  c.fillStyle=amber
  c.fillText('G A N N E T     H A R B O U R',1320,93)
  for(let side of [-1,1]) {
    const x=1320+side*913
    c.fillText(side<0?'N I G H T    M A I L':'S I X    D E L I V E R I E S',x,157,462)
    for(let j of [-1,1]){
      const y=146+j*49
      const gap=side<0?174:224
      line(c,amber,2,[x-gap,y,x+gap,y])
      star(c,x-gap,y,10,amber)
      star(c,x+gap,y,10,amber)
    }
    paw(c,1320+side*600,146,1.09,amber)
  }

  // The print uses the same framing as the player at sunset, dawn or night.
  // Clip the picture at its own edges before adding the lower row.
  c.save()
  c.translate(80,241)
  c.beginPath()
  c.rect(0,0,2480,1250)
  c.clip()
  const scene=panorama(2480,1250,phase,charts,seals.at(-1).ab)
  scene.draw(c,7.19,{bags,seals,sent},{still:true})
  c.restore()
  c.strokeStyle=amber
  c.lineWidth=4
  c.strokeRect(77,238,2486,1256)
  for(let i=0;i<seals.length;i++){
    const {key,ab}=seals[i]
    const x=280+i*416
    const print=charts.get(ab).print
    at(c,x,1701,1,0,()=>{
      const block=plate(print,.58)
      c.drawImage(block,-195,-169,390,338)
      line(c,'#e0985f',2,[-176,185,176,185])
      c.fillStyle=cream
      c.font='bold 34px Georgia, serif'
      c.fillText(nameOf(key),0,235,292)
      for(let a of [-162,162])star(c,a,223,10,amber)
    })
  }
  return c.canvas
}
