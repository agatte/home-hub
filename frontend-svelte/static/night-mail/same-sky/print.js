import { line, paper, rect, star, wash } from '../ink.js'
import { timestamp } from '../post/directory.js'
import { bearing, light, skies } from './clock.js'
import { colours, fabric } from './fabric.js'
import { braid, weave } from './linen.js'
import { celestial } from './atlas.js'
import { knot } from './silk.js'

// A picture only. Share exactly the town names, selected UTC time and
// calculated charts shown in the proof. No travel records or private tags.
export function clothPrint(plan,t) {
  const H=612
  const c=paper(1100,1100,2.2)
  const views=skies(plan.pair,t)
  const ink='#101d3a', warm='#854226',cream='#fff0cb'
  const type=(msg,x,y,font,col=ink,limit=950)=>{
    c.fillStyle=col
    c.font=font
    c.textAlign='center'
    c.fillText(msg,x,y,limit)
  }
  rect(c,ink,0,0,1100,1100)
  rect(c,wash(c,25,1075,cream,'#e9c485',cream,'#ffdd9c'),23,23,1054,1054)
  braid(c,11,11,1078,1078,'#dba562',11)
  braid(c,30,30,1040,1040,warm,9)
  type('Same Sky',550,89,'italic 63px Georgia, serif')
  type(timestamp(t),550,125,'bold 20px Georgia, serif',warm)
  for(const x of [225,875]){
    line(c,warm,1,[x-123,83,x+123,83])
    star(c,x,83,17,warm)
    star(c,x,83,10,cream)
    for(const side of [-1,1])star(c,x+21*side,83,4,warm)
  }
  c.save()
  c.translate(50,145)
  const surface=fabric(plan,H,2.2,weave(2.2),colours(views))
  c.drawImage(surface,0,0,1000,H)
  celestial(c,H,views,plan.threads,-1,0,3,true)
  c.restore()
  const small='bold 18px Georgia, serif'
  const normal='23px Georgia, serif'
  type(light(views[0].sun).toUpperCase(),223,794,small,warm)
  type('THE  THREE  STITCHES',550,794,small,warm)
  type(light(views[1].sun).toUpperCase(),877,794,small,warm)
  for(const [i,p] of plan.threads.entries()) {
    const y=834+51*i
    line(c,'#b5714166',1.2,[117,y-23,983,y-23])
    type(bearing(views[0].above.get(p.n)),223,y+8,normal)
    type(bearing(views[1].above.get(p.n)),877,y+8,normal)
    knot(c,p.slot,447,y,.86)
    type(p.name,569,y+9,'bold 27px Georgia, serif',ink,164)
  }
  line(c,warm,1.5,[117,970,983,970])
  type('“I thought we’d have to face the same way.”',550,1014,'italic 33px Georgia, serif')
  type('NIGHT MAIL   ·   CALCULATED SKY   ·   NORTH AT TOP, EAST AT LEFT',550,1051,'bold 16px Georgia, serif',warm)
  return c.canvas
}
