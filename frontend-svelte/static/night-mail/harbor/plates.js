import { clamp, halo, lerp, line, mod, oval, paper, path, random, rect, shape, smooth, star } from '../ink.js'
import { plate } from '../album/press.js'
import { airship } from '../flight/airship.js'
import { at, compose } from './harbor.js'
import { horizon, birds } from './horizon.js'
import { glints, mirror, tides } from './sea.js'
import { viaduct, local } from './rail.js'
import { light } from './beacon.js'
import { postHouse } from './post-house.js'
import { crossing, origami, pier, pierStamp } from './quayside.js'

function ridge(c,sheet,x,y,w,h,rand) {
  mirror(c,sheet,x,y,w,h,.64,.61,rand)
  c.drawImage(sheet,x,y-h,w,h)
}

// All expensive lines and inking are resolved once. The two shores share
// a transparent foreground so that the train can run behind the buildings.
function plates(L,phase,density) {
  const {w,h,waterline,railX,railY,railScale:s,towerScale:z,shoreScale:g}=L
  const rand=random(4771)
  const far=paper(w,h,density)
  const front=paper(w,h,density)
  const ridgeSky=paper(w,waterline+5,density)
  horizon(ridgeSky,L,phase)
  at(ridgeSky,railX,railY,s,0,()=>viaduct(ridgeSky,phase))
  tides(far,L,phase)
  mirror(far,ridgeSky.canvas,0,waterline,w,waterline,.64,.89,rand)
  far.drawImage(ridgeSky.canvas,0,0,w,waterline+5)

  const lamp=paper(520,460,z*density)
  light(lamp,phase)
  const town=paper(510,422,g*density)
  postHouse(town,phase)
  ridge(front,town.canvas,0,L.leftY+6*g,510*g,422*g,rand)
  ridge(front,lamp.canvas,w-520*z,L.rightY+16*z,520*z,460*z,rand)
  pier(front,L,phase)
  const rail=paper(500,75,s*density)
  rail.translate(0,75)
  local(rail,phase)
  const fold=paper(294,182,L.stampScale*density)
  fold.translate(147,176)
  origami(fold,phase)
  return {far:far.canvas, front:front.canvas, rail:rail.canvas, boat:fold.canvas}
}

function smoke(c,x,y,t,phase) {
  const rand=random(245)
  for(let i=0;i<23;i++){
    const p=mod(.41*t+i/23,1)
    const vx=x+99*p+rand(-12,12)*p
    const vy=y-(46*p+14*Math.sin(3.7*p))*rand(.79,1.13)
    const r=Math.max(.5,4+14*p)
    c.globalAlpha=(1-p)*.72
    oval(c,phase==='night'?'#aedbde':'#ffe4c9',vx,vy,r*1.4,r)
    oval(c,'#fff3d1',vx+2,vy-r*.45,r*.79,.37*r)
  }
  c.globalAlpha=1
}

// The local waits beneath the station light. Only the last run takes
// it all the way across the bridge and back into the mountain.
function train(c,L,t,phase,coach,progress) {
  const u=progress>0?progress:0
  const x=u<.54?lerp(349,-501,smooth(u/.54)):lerp(1200,349,smooth((u-.54)/.46))
  at(c,L.railX,L.railY,L.railScale,0,()=>{
    c.beginPath()
    c.rect(0,-208,1200,211)
    c.clip()
    smoke(c,x+31,-71,t,phase)
    const headlight=c.createLinearGradient(x,-40,x-136,-40)
    headlight.addColorStop(0,'#ffd3735c')
    headlight.addColorStop(1,'#ffd37300')
    path(c,'M'+(x+9)+' -42l-156 -10v38l156 -20Z',headlight)
    c.drawImage(coach,x,-75,500,75)
    halo(c,x+8,-38,37,'255,193,68',.84)
    star(c,x+8,-38,10,'#ffffd9')
  })
}

function beacon(c,L,t,phase) {
  const {beamX:x,beamY:y, towerScale:s}=L
  at(c,x,y,s,0,()=>{
    const dx=1.2*L.w/s
    const v=Math.cos(t*.52-1.21)
    c.globalAlpha=(phase==='dawn'?.34:phase==='dusk'?.74:1)*clamp(v*1.66)
    const torch=c.createLinearGradient(0,0,-dx,0)
    torch.addColorStop(0,'#fff5b6a3')
    torch.addColorStop(.39,'#fff8c132')
    torch.addColorStop(1,'#ffedb600')
    c.rotate(.12*Math.sin(t*.52-1.21))
    shape(c,torch,[-6,-7,-dx,-dx*.083,-dx,dx*.08,-6,9])
  })
  halo(c,x,y,s*85,'255,185,75',.28+.23*Math.cos(t*.53)**2)
  star(c,x,y,s*(15+4*Math.cos(t*.52)),'#fffede')
  const X=144*L.shoreScale, Y=L.leftY-395*L.shoreScale
  halo(c,X,Y,31*L.shoreScale,'255,67,39',.66)
  oval(c,'#fff4ce',X,Y,2.8*L.shoreScale)
  for(let i=0;i<3;i++){
    const u=mod(t*.34+i/3,1)
    c.strokeStyle='#ffef9b'
    c.globalAlpha=(1-u)*.58
    c.lineWidth=L.shoreScale*(2.6-1.4*u)
    for(const d of [-1,1]){
      c.beginPath()
      const a=d>0?0:Math.PI
      c.arc(X,Y,(12+48*u)*L.shoreScale,a-.72,a+.72)
      c.stroke()
    }
  }
  c.globalAlpha=1
}

function printTexture(c,w,h) {
  // Fine carved accents, a narrow rim and an edge vignette.
  const vignette=c.createRadialGradient(w*.5,h*.54,h*.34,w*.5,h*.5,Math.hypot(w,h)*.5)
  vignette.addColorStop(0,'#05132200')
  vignette.addColorStop(.8,'#08142924')
  vignette.addColorStop(1,'#060e1c87')
  rect(c,vignette,0,0,w,h)
  const r=random(762)
  for(let i=0;i<12000;i++) {
    const x=r(0,w),y=r(0,h)
    line(c,i%3?'#10142123':'#ffe7bd3b',r(.4,1.7),[x,y,x+r(.8,3.6),y-r(.1,.46)])
  }
}

// A full-size scene has a central mail launch, three moving vehicles and
// one small print. No town, route, clock or file enters the artist's API.
export function scenery(width,height,phase,print) {
  const L=compose(width/height)
  const {w,h,shipX,shipY,shipScale:s}=L
  const density=clamp(width/w,.64,1.53)
  const images=plates(L,phase,density)
  let paperStamp=plate(print,.47)
  function restamp(next){paperStamp=plate(next,.47)}
  const air=airship(.5*density,false)
  const texture=paper(w,h,density*.72)
  printTexture(texture,w,h)
  /** @param {((ctx: CanvasRenderingContext2D) => void) | null} [sky] */
  function back(c,t,parade=0,sky=null){
    c.drawImage(images.far,0,0,w,h)
    sky?.(c)
    birds(c,L,t)
    train(c,L,t,phase,images.rail,parade)
    at(c,shipX+s*14*Math.cos(.22*t),shipY+s*7*Math.sin(.74*t),s*.449,.027*Math.sin(.5*t),()=>air(c,t))
    glints(c,L,phase,t)
    c.drawImage(images.front,0,0,w,h)
    pierStamp(c,L,paperStamp)
    beacon(c,L,t,phase)
    crossing(c,L,t,images.boat)
  }
  function finish(c){c.drawImage(texture.canvas,0,0,w,h)}
  return {L, back, restamp, finish}
}
