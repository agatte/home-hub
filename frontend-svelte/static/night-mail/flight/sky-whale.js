// The Starling · the sky whale. The chart is part of the skin.
/** @typedef {CanvasRenderingContext2D} Paint */
import { TAU, halo, line, oval, paper, path, random, rect, star, wash } from '../ink.js'

const { sin, cos } = Math
const deep = '#0a1634', pearl = '#fff7d7', tide = '#7fffee', brass = '#ffc16d'
const spine = 'M-128 -72Q-131 -89 -155 -94Q-141 -105 -121 -100C-87 -91 -12 -133 110 -117Q149 -115 167 -104C200 -102 216 -103 251 -98Q258 -102 274 -95C320 -91 386 -79 409 -64Q430 -54 423 -42Q429 -36 423 -23C394 30 283 84 173 93C63 102 -39 82 -128 29'
const throat = 'M-114 54C54 35 139 28 218 3Q238 -4 254 -5C306 10 381 -20 423 -42L449 12L310 100L63 115Z'
const cheek = 'M254 -5C306 10 381 -20 423 -42'
const route = [-101,-25,-58,-60,0,-51,53,-77,126,-55,178,-76,208,-52,249,-70]
const radii = [7,13,6,28,10,12,5,10]

/** @param {Paint} c */
function pelagic(c) {
  return wash(c,-124,84,'#94e6e4','#237f9f','#143f79','#131b49','#191536','#184c73','#63a7b0')
}

/** @param {Paint} c @param {number} x @param {number} y @param {number} r @param {boolean} gold */
function beacon(c,x,y,r,gold) {
  halo(c,x,y,r*3.3,gold ? '255,149,34' : '61,244,255',.7)
  star(c,x,y,r,gold ? brass : tide)
  star(c,x,y,r*.56,pearl)
  oval(c,'#fffbe9',x,y,r*.146)
}

/** @param {Paint} c */
function heavens(c) {
  const rand = random(795)
  // Veins of luminous plankton run through three translucent swathes of pigment.
  for (let i=0; i<575; i++) {
    const x = rand(-125,315), u = (x-16)/40
    const y = -61-20*sin(u)+rand(-21,21)*rand()+5*cos(x/10)
    const angle = -.42*cos(u)+rand(-.31,.31)
    oval(c,['#a098ff40','#4adee53b','#008eaa1c','#9bfff326'][i%4],x,y,rand(3,19),rand(.8,5.8),angle)
  }
  for (let i=0; i<740; i++) {
    const x = rand(-128,428), y = rand(-123,83)
    const a = x < 190 ? .003*(y+32) : -.005*(y+50)
    oval(c,i%3 ? '#020e3a29' : '#a1faff1d',x,y,rand(1,10),rand(.4,1.6),a+rand(-.25,.25))
  }
  for (let i=0; i<500; i++) {
    const x = rand(-124,317), y = rand(-114,37)
    if (x>185 && y>-34) continue
    const r = .36+rand()**3*1.31
    rect(c,i%7 ? '#dcfff7ad' : '#ffd182',x-r,y-r,1.8*r,1.7*r)
  }
  // A compass rose, with the slant of its ecliptic echoed on the flipper.
  const meridian = '#ffcf85bf'
  c.strokeStyle = meridian
  c.lineWidth = 1
  c.beginPath()
  c.ellipse(53,-77,82,25,-.31,.57,5.65)
  c.stroke()
  c.beginPath()
  c.arc(53,-77,30,-2.1,3.51)
  c.stroke()
  line(c,'#a6fff4c5',1.44,route)
  line(c,'#ffcc818c',1,[-58,-60,3,-24,53,-77,82,-30,126,-55])
  for (let i=0; i<radii.length; i++) beacon(c,route[i*2],route[i*2+1],radii[i],i%2===1)
  star(c,53,-77,16,pearl,1.48)
  star(c,53,-77,11,tide,.92)
  star(c,53,-77,6,pearl)
  beacon(c,3,-24,4,false)
  beacon(c,82,-30,5,true)
  path(c,'M-114 -91Q-1 -127 132 -109Q8 -112 -114 -91M218 -100Q315 -93 382 -74Q303 -89 218 -100','#b8ffffae')
  path(c,'M-106 -88C-2 -114 59 -113 103 -109M134 -110Q150 -107 161 -101',null,'#fff7c8a4',1.5)
}

/** @param {Paint} c */
function pleats(c) {
  c.save()
  c.clip(new Path2D(throat))
  rect(c,wash(c,-52,106,'#80a8c4','#d8e3db','#ffeeb6','#ecb684','#5c81a5'),-170,-55,640,198)
  halo(c,89,57,215,'70,121,176',.76,.62)
  halo(c,370,14,117,'255,255,223',.8,.6)
  for (let i=0; i<17; i++) {
    const u = i/16
    c.beginPath()
    c.moveTo(230+199*u,-13-38*u*u)
    c.bezierCurveTo(205+217*u,16-31*u*u,49+295*u,40+28*u,-105+350*u,48+70*u+21*u*u)
    c.lineWidth = 3.1
    c.strokeStyle = '#fffadcb8'
    c.stroke()
    c.save()
    c.translate(0,-1.35)
    c.lineWidth = 1.7
    c.strokeStyle = '#24416abf'
    c.stroke()
    c.restore()
  }
  c.restore()
  path(c,'M-30 48Q163 21 214 1C132 31 84 37 -30 48','#6bbbcf')
  path(c,cheek,null,deep,4.8)
  path(c,'M256 -1C305 14 379 -15 422 -38',null,pearl,2.8)
  path(c,'M243 2Q249 -17 268 -8Q253 -7 252 3',deep)
  path(c,'M279 -5Q356 -10 410 -40M246 -9Q253 -15 271 -11',null,'#5397bc',1.55)
}

/** @param {Paint} c */
function face(c) {
  const rand = random(834)
  for (let i=0; i<28; i++) {
    const x = 280+i*4.86, y = -88+(x-279)*.22+rand(2,28)
    const r = rand(2,6)
    oval(c,'#0d2951b9',x,y,r*1.55,r*.69,.25)
    oval(c,'#6193a4',x+1,y-1,r*1.17,r*.58,.29)
    oval(c,i%4 ? '#f7edb8' : tide,x+1,y-r*.5,r*.69,r*.32,.31)
  }
  path(c,'M189 4C211 -6 215 -27 242 -14C234 -13 224 8 189 4',deep)
  path(c,'M201 -12Q226 -40 246 -15Q226 -28 201 -12M202 6Q223 9 239 -5Q229 13 202 6','#4784a0')
  path(c,'M208 -18Q226 -31 241 -20M183 3Q202 -3 207 -9',null,'#83cfd6',1.6)
}

/** @param {Paint} c */
function shoulder(c) {
  path(c,spine,pelagic(c))
  c.save()
  c.clip(new Path2D(spine))
  heavens(c)
  const fade = c.createLinearGradient(-128,0,-75,0)
  fade.addColorStop(0,'#ffffff00')
  fade.addColorStop(1,'#ffffff')
  c.globalCompositeOperation = 'destination-in'
  rect(c,fade,-157,-130,600,240)
  c.globalCompositeOperation = 'destination-over'
  path(c,spine,pelagic(c))
  c.globalCompositeOperation = 'source-over'
  pleats(c)
  face(c)
  c.restore()
  path(c,spine,null,deep,3)
  path(c,'M-148 -95Q-136 -101 -113 -96Q-72 -97 -33 -108 M4 -115Q97 -129 153 -108M171 -103Q221 -102 253 -97 M275 -94Q370 -82 400 -66',null,'#fff4ba',2.2)
  path(c,'M-147 -95Q-124 -96 -116 -80Q-130 -93 -147 -95',tide)
  path(c,'M-44 64Q59 103 170 91C245 85 334 54 382 19',null,'#ffcb84',2)
}

const wing = 'M-24 -13C-74 -9 -93 10 -130 40Q-192 94 -285 90C-253 128 -186 116 -151 104Q-132 101 -128 96Q-110 94 -105 87Q-88 86 -82 78Q-67 79 -62 70Q-46 69 -42 60Q-25 59 -21 48Q-7 47 -2 37Q13 32 16 21Q26 4 12 -5'

/** @param {Paint} c @param {boolean} near */
function flipper(c,near) {
  const rand = random(902)
  const dark = near ? '#0d1f48' : '#233956'
  const light = near ? '#a8f1e3' : '#5284a0'
  path(c,wing,wash(c,-22,116,'#295887','#1d335d',dark,'#2e6a96',light))
  c.save()
  c.clip(new Path2D(wing))
  path(c,'M-288 92C-217 109 -149 95 -84 62L-107 80Q-45 63 19 12L19 49L-120 111L-278 147',light)
  path(c,'M-288 91Q-222 120 -131 92Q-39 62 21 17L11 65L-160 133L-270 122',near ? pearl : '#91beca')
  for (let i=0; i<170; i++) {
    const u = rand(), x = 12-280*u
    const y = 27+85*u+rand(-17,15)
    oval(c,i%3 ? '#0929556e' : '#fceacfbe',x,y,rand(.6,4),rand(.5,2),-.42)
  }
  if (near) {
    path(c,'M-25 -8Q-95 -3 -127 43Q-80 4 -25 -8M-63 8Q-140 51 -166 79Q-120 43 -63 8','#5896b5bc')
    path(c,'M-8 19C-75 24 -103 73 -226 95',null,'#ffe398a8',1.6)
    for (let j=0; j<11; j++) {
      const x = -20-j*18, y = 27+j*7.3-4*cos(j*.72)
      star(c,x,y,j%3 ? 3 : 7,j%2 ? tide : pearl)
    }
  }
  c.restore()
  path(c,wing,null,deep,2.7)
  path(c,'M-271 102Q-225 125 -161 103',null,near ? pearl : '#87ceda',2.5)
}

// Humpback flukes seen obliquely. The far lobe shows its top, the near one its underside.
const fan = 'M7 -15C-45 -14 -75 -86 -132 -95Q-118 -80 -118 -68Q-117 -53 -107 -47Q-104 -31 -91 -28Q-84 -16 -72 -15Q-66 -6 -54 -7L-42 1Q-55 8 -64 6Q-69 15 -80 17Q-83 26 -95 34Q-93 44 -102 52Q-99 67 -103 73Q-98 86 -100 91Q-93 101 -77 111C-70 67 -37 16 7 15'

/** @param {Paint} c */
function flukes(c) {
  const rand = random(271)
  path(c,fan,wash(c,-103,120,'#c7fffc','#206b97','#101b47','#2a6191','#89ded8'),deep,3)
  c.save()
  c.clip(new Path2D(fan))
  path(c,'M-125 -90Q-109 -73 -66 -50L-81 -54Q-57 -29 -7 -13Q-48 -27 -125 -90',tide)
  path(c,'M-92 109Q-108 27 -30 4Q-72 22 -77 47Q-52 17 -10 11Q-69 38 -80 110','#93e8e7')
  path(c,'M-77 111Q-97 44 -22 15Q-56 34 -65 61Q-32 23 -2 17L-28 87',pearl)
  path(c,'M-125 -89Q-111 -56 -82 -46Q-103 -60 -125 -89M-108 -59Q-97 -36 -66 -31Q-89 -44 -108 -59',pearl)
  for (let i=0; i<110; i++) {
    const x = rand(-115,-29), y = rand(-87,98)
    oval(c,i%4 ? '#05133666' : '#fffde2b2',x,y,rand(.6,3.8),rand(.4,1.6),y>0 ? -.86 : .78)
  }
  path(c,'M-105 -58Q-76 -24 -25 -12M-82 89Q-71 31 -15 14',null,'#ffe395',1.6)
  c.restore()
  star(c,-65,-31,7,brass)
  star(c,-65,43,8,pearl)
}


/** @param {(c:Paint)=>void} draw @param {number} x @param {number} y @param {number} w @param {number} h */
function plate(draw,x,y,w,h) {
  const p = paper(w,h)
  p.translate(-x,-y)
  draw(p)
  /** @param {Paint} c */
  return (c) => c.drawImage(p.canvas,x,y)
}

function engrave() {
  return {
    body: plate(shoulder,-162,-133,596,245),
    near: plate(c=>flipper(c,true),-293,-20,325,148),
    far: plate(c=>flipper(c,false),-293,-20,325,148),
    fan: plate(flukes,-137,-101,150,218)
  }
}

/** @type {ReturnType<typeof engrave> | undefined} */
let plates

/** @param {Paint} c @param {number} q @param {(c:Paint)=>void} draw */
function tail(c,q,draw) {
  const beat = sin(q)
  const x = -282+7*beat*beat, y = -10-43*beat
  const a = -.035+.31*cos(q)+.18*beat
  const rx = 15*sin(a), ry = 15*cos(a)
  const tx = x+rx, ty = y-ry, bx = x-rx, by = y+ry
  const k = 57*cos(a), h = 57*sin(a), sway = -11*sin(q+.71)
  // Both edges meet the flukes along their rotating tangent.
  c.beginPath()
  c.moveTo(-126,-73)
  c.bezierCurveTo(-173,-47+sway,tx+k,ty+h,tx,ty)
  c.lineTo(bx,by)
  c.bezierCurveTo(bx+k,by+h,-174,9+sway,-126,30)
  c.fillStyle = pelagic(c)
  c.fill()
  c.strokeStyle = deep
  c.lineWidth = 3
  c.stroke()
  // Pigment follows the body wave, including the little lights along its spine.
  c.beginPath()
  c.moveTo(-127,-69)
  c.bezierCurveTo(-173,-42+sway,tx+k,ty+3+h,tx,ty+4)
  c.bezierCurveTo(tx+k,ty+5+h,-176,-31+sway,-127,-69)
  c.fillStyle = '#73d8eaac'
  c.fill()
  c.beginPath()
  c.moveTo(-127,25)
  c.bezierCurveTo(-176,5+sway,bx+k,by-3+h,bx,by-3)
  c.bezierCurveTo(bx+k,by-4+h,-187,-9+sway,-127,25)
  c.fillStyle = '#76c1cfb4'
  c.fill()
  c.save()
  c.translate(x,y)
  c.rotate(a)
  draw(c)
  c.restore()
  const m = -18+sway, n = y+h
  const y1 = -.512*22+.384*m+.096*n+.008*y
  const y2 = -.125*22+.375*m+.375*n+.125*y
  line(c,'#bbffefb5',1.3,[-101,-25,-156,y1+5,-203,y2-3,x+12,y])
  beacon(c,-156,y1+5,5,true)
  beacon(c,-203,y2-3,8,false)
  beacon(c,x+12,y,11,true)
  for (let i=0; i<29; i++) {
    const u = i/29, v = 1-u
    const mid = v*v*(-22*v+3*u*m)+u*u*(3*v*n+u*y)
    const size = 1+1.3*sin(i)**2
    rect(c,i%6 ? '#d9fdfa9c' : brass,-128-147*u,mid+(9+19*v*v)*sin(i*45),size,size)
  }
}

/** @param {Paint} c @param {number} t */
function gaze(c,t) {
  const glance = t%12.8-7.14
  const lid = Math.min(1,Math.max(0,(Math.abs(glance)-.04)/(glance<0 ? .14 : .21)))
  c.save()
  c.translate(225,-8)
  c.scale(1.14,1.12)
  c.rotate(-.14)
  oval(c,deep,0,0,13,9)
  if (lid<1) {
    c.save()
    c.beginPath()
    c.moveTo(-12,.5)
    c.quadraticCurveTo(0,4-25*lid,12,.5)
    c.quadraticCurveTo(0,4+21*lid,-12,.5)
    c.clip()
  }
  oval(c,'#f8be5d',0,0,8.6,8.2)
  oval(c,'#fff5b4',0,1,7,6.7)
  oval(c,deep,2*sin(t*TAU/7.6),1.55,5.9)
  oval(c,pearl,2.5,-2.1,2.35)
  oval(c,tide,-3.1,3.7,1.1)
  if (lid<1) {
    c.restore()
    c.globalAlpha *= 1-lid
    path(c,'M-12 0Q0 7 12 0',null,'#b7e8d1',1.85)
  }
  c.restore()
}

/** Draw about the origin in a 900 × 380 box. The caller steers the ascent.
 * @param {Paint} c @param {number} timeSeconds Elapsed time, in seconds.
 */
export function drawWhale(c,timeSeconds) {
  const art = plates ??= engrave()
  const q = TAU*timeSeconds/7.6
  c.save()
  c.translate(0,-5-6*sin(q-.6))
  c.rotate(-.037+.033*sin(q-.25))
  c.save()
  c.translate(245,15)
  c.rotate(-.14+.12*sin(q+1.12))
  c.scale(.68,.92)
  art.far(c)
  c.restore()
  art.body(c)
  tail(c,q+.4,art.fan)
  c.save()
  c.translate(119,17)
  c.rotate(-.01+.153*sin(q-.47))
  art.near(c)
  const drift = .5+.5*sin(q-.4)
  star(c,-20-180*drift,26+73*drift-4*cos(7.2*drift),6.5,pearl)
  c.restore()
  gaze(c,timeSeconds)
  for (let i=1; i<radii.length; i+=2) {
    const pulse = .5+.5*sin(2*q-i*1.7)
    const x = route[2*i], y = route[2*i+1]
    star(c,x,y,radii[i]*(.36+.55*pulse),i===3 ? '#fff8ceb0' : pearl)
    if (i===3) {
      const a = q
      star(c,x+30*cos(a),y+30*sin(a),4+2*pulse,pearl)
    }
  }
  c.restore()
}
