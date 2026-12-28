// Gannet Light. Cast brass, a fired enamel face and blued steel hands.
// Only the hands and the painted 24-hour sky wheel move.
import { line, mod, oval, paper, path, random, rect, star, TAU, wash } from '../ink.js'

/** @typedef {CanvasRenderingContext2D} Pen */
/** @typedef {string | CanvasGradient} Paint */

const iron = '#101a31', tar = '#231929', blue = '#173653', gold = '#ffd887'
const cream = '#fff2c7', copper = '#8d492c', root = '#3a2430'
const { sin, cos } = Math

/** @param {Pen} c @param {number} radius @param {Paint} ink @param {number} weight */
function ring(c, radius, ink, weight) {
  c.beginPath()
  c.arc(0,0,radius,0,TAU)
  c.lineWidth = weight
  c.strokeStyle = ink
  c.stroke()
}

/** @param {Pen} c @param {number} r @param {...string} stops */
function brass(c, r, ...stops) {
  const g = c.createLinearGradient(-.81*r,-.58*r,.81*r,.58*r)
  stops.forEach((colour,i) => g.addColorStop(i / (stops.length-1), colour))
  return g
}

/** @param {Pen} c @param {number} width */
function turned(c, width) {
  const g = c.createLinearGradient(-width,0,width,0)
  const lut = [root,'#aa5936','#ffdb83','#f7b45d','#ad6034','#6a372c','#965334','#f4af5b',root]
  lut.forEach((tone,i) => g.addColorStop(i/8,tone))
  return g
}

/** @param {Pen} c */
function fittings(c) {
  for (const side of [-1,1]) {
    // A pair of turned, splayed feet seated on a flat sole.
    c.save()
    c.translate(side*151,232)
    c.transform(1,0,side*.235,1,0,0)
    path(c,'M-29 -19H29L27 9Q15 15 22 23Q30 31 16 40Q15 49 27 54L31 61V69H-31V61L-27 54Q-15 49 -16 40Q-28 33 -22 23Q-15 15 -27 9Z',
      turned(c,27),tar,3)
    for (const y of [12,21,39,54]) {
      const r = y<22 ? 23 : y<50 ? 18 : 28
      rect(c,tar,-r,y,2*r,4)
      rect(c,turned(c,r),-r,y-1,2*r,3)
      line(c,gold,1.1,[-r*.8,y-1,-r*.15,y-1])
    }
    path(c,'M-31 59Q-39 62 -33 70H33Q39 62 31 59Z',turned(c,35),root,1.6)
    line(c,cream,1.2,[-30,61,-5,61])
    path(c,'M-34 69H34L36 74Q36 75 33 75H-32Q-36 75 -35 73Z',tar)
    line(c,copper,1.4,[-34,70,34,70])
    c.restore()
    // Hinge on the port side, a ridged clasp opposite.
    c.save()
    c.translate(side*280,0)
    const h=side<0 ? 48 : 28
    rect(c,tar,-12,-h,29,2*h)
    rect(c,turned(c,15),-12,-h+2,27,2*h-4)
    for(let y=-h+4;y<h-2;y+=side<0 ? 20 : 4) {
      line(c,'#4d2626',2,[-11,y,14,y])
      line(c,'#ffd18b',.9,[-4,y+1,13,y+1])
    }
    c.restore()
  }
}

/** @param {Pen} c */
function casework(c) {
  const dark = brass(c,280,'#e3a356','#ac6038','#75402a','#4a2729','#1b1522')
  const shine = brass(c,275,'#8d492b','#ffe998','#bd7542','#65352d','#f4b25b','#fff0ad','#a05732')
  const bevel = brass(c,275,'#ffefbb','#da9454','#7a3c29','#9e5533','#e7ab5e','#62362d','#cd8550')
  fittings(c)
  oval(c,tar,0,7,286)
  oval(c,dark,0,6,283)
  oval(c,shine,0,1,282)
  ring(c,279,bevel,4)
  ring(c,276,root,2.2)
  ring(c,272,bevel,6)
  c.save()
  for(let i=0;i<240;i++) {
    c.rotate(TAU/240)
    line(c,'#47202993',1.2,[-1,-269,1,-275])
    line(c,'#fff0b586',1,[.5,-269,2.5,-275])
  }
  c.restore()
  ring(c,268,shine,2.5)
  oval(c,root,0,0,266)
  oval(c,brass(c,264,'#365171','#16283f','#122034','#162d46','#091327'),0,0,264)
  ring(c,261,'#b48455',.9)
  ring(c,247,'#af7146',1)
  // Fine two-strand cable inlay, interrupted by slot screws and the winds.
  c.save()
  for(let j=0;j<144;j++) {
    const a=TAU*j/144
    if (j%18>1 && j%18<17) {
      line(c,'#b08755',1.15,[-5.5,-254,0,-257.2,5.5,-254])
      line(c,'#dda867',1.05,[-5.5,-254,0,-250.8,5.5,-254])
    } else if(j%36===0) {
      star(c,0,-254,8.5,gold,1.84)
      oval(c,'#1a8290',0,-254,3.25)
      oval(c,cream,-.8,-255,1.2)
    } else if(j%18===0) {
      oval(c,tar,0,-254,8.8)
      oval(c,shine,0,-254,7.3)
      oval(c,root,0,-253.5,6.1)
      oval(c,bevel,0,-254.5,5.3)
      oval(c,'#ffe3a595',-1.7,-257,2.5,1.1,-.48)
      const dx = 4.6*cos(a*3+.48), dy = 4.6*sin(a*3+.48)
      line(c,tar,1.9,[-dx,-255-dy,dx,-255+dy])
    }
    c.rotate(TAU/144)
  }
  c.restore()
  oval(c,shine,0,0,245)
  oval(c,bevel,0,0,242)
  ring(c,239,copper,1)
  oval(c,dark,0,0,238)
  ring(c,236,shine,2.3)
  ring(c,233,root,3)
}

/** @param {Pen} c */
function enamel(c) {
  const g=c.createRadialGradient(-58,-74,36,0,0,233)
  g.addColorStop(0,'#fff6d5')
  g.addColorStop(.6,'#fbe8bb')
  g.addColorStop(.88,'#f6d79e')
  g.addColorStop(.97,'#dba96d')
  g.addColorStop(1,'#915632')
  oval(c,g,0,0,232)
  // Mottled porcelain and the fine scratches of a well-used bezel.
  const r=random(1583)
  for(let i=0;i<5400;i++){
    const a=r(0,TAU), d=282*Math.sqrt(r())
    const x=cos(a)*d,y=sin(a)*d
    oval(c,i%2 ? '#49212317' : '#fff8ca2d',x,y,r(.26,1.6),r(.24,.82),a)
    if(d>238&&i%12===0)line(c,i%3 ? '#47253562' : '#fff6ad45',r(.3,.95),[x,y,x+r(-4,4),y+r(-2,2)])
  }
  // Oxidation collects under the rolled rim and along the enamel edge.
  for(let i=0;i<36;i++) {
    const a=r(0,TAU), d=i%3 ? r(237,244) : r(269,277)
    for(let j=0;j<34;j++) {
      const u=a+r(-.054,.054), v=d+r(-2.9,2.9)
      oval(c,j%3 ? '#21656639':'#341d313d',v*cos(u),v*sin(u),r(.3,1.7),r(.35,4),u)
    }
  }
  for (let i=0;i<390;i++) {
    const a=r(0,TAU),d=r(191,228)
    oval(c,'#90402723',d*cos(a),d*sin(a),r(.15,1.35),r(.3,1.25),a)
  }
  path(c,'M-225 -46A230 230 0 0 1 71 -218Q-140 -125 -225 -46','#fff6d02a')
  // Railway minute register, with five-minute pips.
  ring(c,221,iron,1.9)
  ring(c,206.5,blue,1)
  c.save()
  c.lineCap='butt'
  for(let i=0;i<60;i++) {
    const hour=i%5===0
    line(c,iron,hour?5.8:2.65,[0,-221,0,hour?-204:-210])
    if(hour)oval(c,'#a44430',0,-213.5,2.05)
    c.rotate(TAU/60)
  }
  c.restore()
  ring(c,142,'#a5653f9e',1.4)
  ring(c,139,'#ae714351',1.2)
  // A quiet, blind-stamped compass in the enamel behind the hands.
  c.save()
  for(let j=0;j<16;j++) {
    const length=j%2?50:76
    path(c,'M-11 -11L0 -76L0 -6Z',j%2?'#c7894e13':'#b0704220')
    line(c,'#a770482b',1,[0,-37,0,-length])
    c.rotate(TAU/16)
  }
  c.restore()
  ring(c,60,'#bd905143',1)
}

// Original upright numerals. The counters are cut with even-odd fills so
// the same thick-and-thin strokes survive on small displays, with no fonts.
const numbers = [
  'M0 -22C21 -22 21 22 0 22C-21 22 -21 -22 0 -22ZM0 -19C-9 -19 -9 19 0 19C9 19 9 -19 0 -19Z',
  'M-11 -14Q-2 -17 3 -22L5 -22V14Q5 19 13 19V22H-12V19Q-4 19 -4 14V-13L-11 -11Z',
  'M-14 -10C-14 -25 15 -28 15 -11C15 -1 1 4 -8 14H5Q11 14 13 7H16L14 22H-15V18C-8 9 6 1 6 -11C6 -21 -7 -21 -10 -14C-2 -14 -3 -4 -10 -5Q-14 -6 -14 -10Z',
  'M-14 -12C-12 -27 14 -25 13 -13Q12 -6 3 -3C23 -1 17 22 -2 22C-20 22 -17 6 -10 10C-7 12 -7 16 -10 17C3 25 13 1 -2 0L-6 1V-3C7 -5 8 -19 -1 -19Q-9 -18 -9 -15C-3 -14 -5 -6 -10 -7Q-14 -7 -14 -12Z',
  'M5 -22H10V5H16V10H10V15Q10 19 15 19V22H-6V19Q2 19 2 15V10H-16V5ZM2 -11L-10 5H2Z',
  'M-11 -21H6Q12 -21 14 -23Q12 -11 4 -13H-8L-9 -4C21 -12 22 23 -3 22C-16 22 -18 9 -11 9C-6 9 -5 15 -10 17C1 25 15 0 -4 0Q-9 0 -13 3Z',
  'M14 -22C-1 -21 -15 -10 -15 5C-15 29 15 27 15 7Q14 -9 -6 -3Q-3 -15 14 -19ZM-6 3C-1 -4 6 -2 6 9C6 25 -9 21 -6 3Z',
  'M-14 -22H16V-18Q4 0 3 16C3 25 -8 24 -7 16Q-6 6 10 -13H-2Q-11 -14 -12 -6H-16Z',
  'M-7 0C-30 -27 25 -31 7 -3C33 19 -9 33 -15 14Q-18 5 -7 0ZM3 -5C12 -10 7 -22 -3 -18Q-13 -12 3 -5ZM-4 2C-16 14 2 26 7 15Q10 8 -4 2Z',
  'M-14 22C1 21 15 10 15 -5C15 -29 -15 -27 -15 -7Q-14 9 6 3C3 15 -3 17 -14 19ZM6 -3C1 4 -6 2 -6 -9C-6 -25 9 -21 6 -3Z'
]

/** @param {Pen} c */
function figures(c) {
  const type = numbers.map(s => new Path2D(s))
  for (let i=1;i<=12;i++) {
    const a=i*TAU/12
    const pair=i===10 || i===11
    const radius=pair ? 174.5 : 176
    const x=radius*sin(a), y=-radius*cos(a)
    const label=String(i)
    for(let j=0;j<label.length;j++){
      c.save()
      c.translate(x+(j-(label.length-1)/2)*(pair?27:34),y)
      c.scale(pair ? .83 : 1,pair ? .93 : 1.015)
      const digit=type[Number(label[j])]
      c.translate(.45,1.4)
      c.fillStyle='#b67a43b0'
      c.fill(digit,'evenodd')
      c.translate(-.45,-1.4)
      c.fillStyle=iron
      c.fill(digit,'evenodd')
      c.restore()
    }
  }
}

// Punch marks above a tiny diving sea bird, below twelve.
/** @type {Record<string,string>} */
const dies = {
  G:'M6 2C6 -1 0 -1 0 5S6 11 6 8V6H4', A:'M0 10L3 0L6 10M1 7H5',
  N:'M0 10V0L6 10V0', E:'M6 0H0V10H6M0 5H4', T:'M0 0H6M3 0V10',
  L:'M0 0V10H6', I:'M1 0H5M3 0V10M1 10H5', H:'M0 0V10M6 0V10M0 5H6'
}

/** @param {Pen} c */
function signature(c) {
  c.save()
  c.translate(0,-94)
  path(c,'M-40 -15Q-18 -21 -4 -4Q-5 -14 16 -26Q8 -13 8 -5Q17 -10 22 -7L32 -5L21 -4Q9 6 -8 3L-22 6L-15 1L-22 -2L-13 -2Q-26 -14 -40 -15Z',blue)
  path(c,'M-29 -14L-10 -5M10 -17L3 -6M-4 2L10 0',null,'#f9d096',1.5)
  star(c,-7,-20,5,copper)
  for (const d of [-1,1]) {
    line(c,copper,1,[d*38,-4,d*60,-4])
    oval(c,blue,d*64,-4,1.85)
  }
  const label='GANNET LIGHT'
  for(let i=0;i<label.length;i++){
    const d=dies[label[i]]
    if(!d)continue
    c.save()
    c.translate((i-5.5)*11.7-3.5,13)
    c.scale(1.15,1.15)
    path(c,d,null,blue,1.52)
    c.restore()
  }
  c.restore()
}

// One revolution per supplied day. The opposed sun and crescent indicate
// the half of the day, with no claim about local sunrise or lunar phase.
const opening='M-78 100Q-62 40 0 40Q62 40 78 100Q47 125 0 125Q-47 125 -78 100Z'

/** @param {Pen} c */
function socket(c) {
  path(c,opening,null,'#7b402c',9)
  path(c,opening,null,wash(c,40,125,'#fff0b8','#d08443','#ffdf88'),6)
  path(c,opening,null,iron,2.6)
  for (const side of [-1,1]) {
    oval(c,root,side*86,85,3.8)
    oval(c,gold,side*86,85,2.45)
  }
}

/** @param {Pen} c */
function sky(c) {
  c.translate(84,84)
  oval(c,wash(c,-84,84,'#316da0','#87c7c5','#f4bb79','#51436e','#173150','#0a162e'),0,0,84)
  for(let i=0;i<16;i++) {
    c.save()
    c.translate(0,-53)
    c.rotate(i*TAU/16)
    path(c,i%2 ? 'M-2 -12L0 -19L2 -12Z' : 'M-3 -12L0 -23L3 -12Z','#ffe28c')
    c.restore()
  }
  oval(c,'#c26d39',0,-53,13)
  oval(c,'#fff1a3',0,-54,12.4)
  c.rotate(TAU/2)
  const r=random(1905)
  for(let i=0;i<45;i++){
    const a=r(-1.18,1.18), d=r(21,78)
    oval(c,'#fdf4c3ac',d*sin(a),-d*cos(a),r(.42,1))
  }
  line(c,'#baccdc91',.65,[21,-41,30,-53,40,-50,52,-39])
  for (const [x,y] of [[21,-41],[30,-53],[40,-50],[52,-39],[-31,-44],[-19,-53]]) star(c,x,y,3,gold)
  path(c,'M6 -69C-18 -62 -5 -34 16 -48C10 -30 -20 -34 -17 -56Q-11 -73 6 -69Z','#ffe498')
  path(c,'M6 -69C-12 -63 -6 -43 9 -45Q-11 -46 -5 -62Z','#fff2c1')
}

/** @param {Pen} c */
function harbour(c) {
  path(c,'M-82 91Q-53 79 -42 89L-13 105L-78 100ZM23 98Q35 87 45 91L68 86L81 93V108Z','#3f4865')
  rect(c,blue,-81,98,162,30)
  path(c,'M-70 104L-31 102L-57 106ZM18 102L62 100L33 104ZM-9 111L37 109L8 112Z','#5899a0')
  path(c,'M-27 102L-23 77H-14L-9 101Z',cream,iron,1.6)
  path(c,'M-24 83H-13L-12 89H-25Z','#b24f38')
  rect(c,iron,-25,69,13,11)
  rect(c,gold,-22,71,7,6)
  path(c,'M-28 70L-19 63L-9 70Z','#ab4230',iron,1.4)
  path(c,'M-68 97L-49 93L-40 95L-26 92L-8 96L6 104L-53 111Z',iron)
  path(c,'M-15 72L53 61L55 70L-15 75Z','#ffebad5e')
  path(c,'M29 98V81L40 98ZM28 98H19L28 88Z','#ffdf9c')
  path(c,'M15 98H43L38 101H20Z',iron)
  oval(c,cream,-18.5,74,2.5)
  line(c,gold,1.1,[-25,110,-12,110,-19,113,-14,113])
  line(c,gold,1.1,[-21,116,-16,116])
}

// The short spade, spear and red sweep all turn about the same pivot.
const spade='M-6 30L-9 -17L-6 -72C-20 -84 -21 -94 -10 -106Q-3 -115 0 -141Q4 -114 10 -106C21 -94 20 -84 6 -72L9 -17L6 30L0 36Z'
const spear='M-4 32L-6 -22L-4 -118L-7 -147L0 -213L7 -147L4 -118L6 -22L4 32L0 38Z'

/** @param {Pen} c @param {number} a @param {boolean} short */
function hand(c,a,short) {
  const d = short ? spade : spear
  c.save()
  c.translate(1.7,3.8)
  c.rotate(a)
  path(c,d,'#4f211944','#4f211922',2.6)
  c.restore()
  c.save()
  c.rotate(a)
  path(c,d,iron,'#ffe19c',1.5)
  path(c,short?'M0 30L0 -130Q3 -112 9 -104Q21 -85 4 -72L7 -16L4 28Z':
    'M0 -201L5 -147L2.6 -120L4 -24L0 0Z',short?'#284665':'#245679')
  if(short) {
    star(c,0,-92,12,gold,.58)
    line(c,'#6d8f9f',1.2,[4,-72,6,-28])
  } else {
    line(c,'#fed993',1.25,[0,-24,0,-161])
  }
  c.restore()
}

/** @param {Pen} c @param {number} a */
function sweep(c,a) {
  c.save()
  c.rotate(a)
  path(c,'M-2.5 40L-1.6 -191L0 -219L1.6 -191L2.5 40L0 45Z','#b03224','#ffda91',.66)
  // The sweep's counterpoise is a sealed letter.
  path(c,'M-11 26H11V40H-11Z',wash(c,26,40,'#fff1b4','#f5b360'),'#703328',1.6)
  path(c,'M-11 26L0 34L11 26M-10 40L-3 32M10 40L3 32',null,'#79352b',1.3)
  oval(c,'#a2222b',0,33,3)
  oval(c,'#f7975c',-.65,32,1)
  c.restore()
  oval(c,iron,0,0,16)
  oval(c,wash(c,-14,14,'#fff0ab','#c9843f','#78363a'),0,0,14)
  oval(c,root,0,0,9.5)
  oval(c,wash(c,-8,8,'#fea470','#c03b39','#631933'),0,0,7.5)
  oval(c,cream,-2.5,-3.5,2.1,1.4,-.48)
}

/**
 * A transparent 620-square. Build once per display scale and pass
 * 24-hour clock parts, including any fractional second, at each frame.
 * @param {number} density
 */
export function watchDial(density = 1) {
  const d=Number.isFinite(density) ? Math.min(2,Math.max(.6,density)) : 1
  const base=paper(620,620,Math.ceil(620*d)/620)
  base.translate(310,292)
  casework(base)
  enamel(base)
  figures(base)
  signature(base)
  socket(base)
  const wheel=paper(168,168,Math.ceil(168*d)/168)
  sky(wheel)
  const mask=new Path2D(opening)

  /** @param {Pen} c @param {number} hour @param {number} minute @param {number} second */
  return function draw(c,hour,minute,second,moving=true) {
    const seconds=mod((hour*60+minute)*60+second,86400)
    c.save()
    c.drawImage(base.canvas,0,0,620,620)
    c.translate(310,292)
    c.lineJoin=c.lineCap='round'
    c.save()
    c.clip(mask)
    c.save()
    c.translate(0,121)
    c.rotate(TAU*(seconds/86400-.5))
    c.drawImage(wheel.canvas,-84,-84,168,168)
    c.restore()
    harbour(c)
    c.restore()
    hand(c,TAU*(seconds%43200)/43200,true)
    hand(c,TAU*(seconds%3600)/3600,false)
    if(moving)sweep(c,TAU*(seconds%60)/60)
    c.restore()
  }
}
