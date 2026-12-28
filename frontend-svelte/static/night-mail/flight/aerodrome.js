import { amber, clamp, halo, line, oval, paper, path, random, rect, smooth, star, wash } from '../ink.js'

// An after-hours sorting office. All measurements refer to the slot at (0,0).
const ink = '#091525', dark = '#07101d', sea = '#0a434c', blue = '#062734'
const cream = '#ffe5a9', pearl = '#fff8d4', gold = '#f8b958', bronze = '#a3562c'
const red = '#c03424', wine = '#672032'

function brushes(c) {
  const dot = (x,y,r,col) => oval(c,col,x,y,r)
  const box = (x,y,w,h,col) => rect(c,col,x,y,w,h)
  const pen = (col,w,...p) => line(c,col,w,p)
  const fill = (d,col,s=ink,w=3) => path(c,d,col,s,w)
  const brass = (y,h) => wash(c,y,y+h,pearl,gold,bronze,'#662635',gold)
  const enamel = (y,h) => wash(c,y,y+h,'#fa7540',red,'#991b23',wine)
  function stud(x,y,r=2.5) {
    dot(x,y,r,ink)
    dot(x,y-.4,r*.78,gold)
    dot(x-.45,y-1,r*.39,pearl)
  }
  return {dot,box,pen,fill,brass,enamel,stud}
}

function reflect(c,paint) {
  for(const sign of [-1,1]){
    c.save()
    c.scale(sign,1)
    paint()
    c.restore()
  }
}

function metal(c,x,w) {
  const g=c.createLinearGradient(x,0,x+w,0)
  const stops=['#66322f',bronze,gold,pearl,bronze,'#76312c',gold]
  stops.forEach((col,i)=>g.addColorStop(i/6,col))
  return g
}

// The smaller view sees a little farther down the office, past the first floor.
function masonry(c,depth) {
  const {fill,box,pen,dot,brass,stud}=brushes(c)
  const r=random(215)
  box(-80,242,160,depth-242,ink)
  box(-76,247,152,depth-247,wash(c,247,depth,'#563239','#a24d32','#602c36','#281e31'))
  for(let row=0,y=256;y<depth;y+=12,row++){
    pen('#240c2177',1.7,-76,y,76,y)
    for(let x=-74+row%2*14;x<76;x+=28){
      if(r()<.6)box(x,y+2,Math.min(24,76-x),8,r()<.45?'#ffb65c29':'#3a1b3544')
      pen('#f3b07140',1,x,y+1,x,y+10)
    }
  }
  reflect(c,()=>{
    box(60,243,16,depth-243,'#6d3a35')
    box(60,246,10,depth-246,'#e39a58')
    box(58,248,4,depth-248,'#f8d78b')
    box(70,245,3,depth-245,sea)
    for(let y=280;y<depth;y+=24){
      box(60,y,15,3,bronze)
      box(60,y,15,1,cream)
    }
  })
  for(let floor=0;floor<=1;floor++){
    c.save()
    c.translate(0,128*floor)
    for(const x of [-35,0,35]){
      c.save()
      c.translate(x,0)
      fill('M-15 360V296A15 15 0 0 1 15 296V360Z',gold,ink,3.6)
      fill('M-12 357V297A12 12 0 0 1 12 297V357Z',
        wash(c,285,358,'#b73a20','#ff8e2d','#ffdc7f','#c45d2d'),blue,3)
      if(x!==0) {
        path(c,x>0?'M11 294Q-3 304 6 327L11 332Z':'M-11 294Q3 304 -6 327L-11 332Z',wine)
        pen(gold,1.6,x>0?4:-4,322,x>0?10:-10,322)
      } else {
        // Silhouettes of the sorting shelves behind the lower panes.
        for(let i=0;i<3;i++){
          box(-11,333+i*5,22,4,'#863225')
          box(i===1?3:-9,334+i*5,6,1.5,cream)
        }
      }
      pen(ink,3,0,286,0,359)
      for(const y of [301,328])pen(ink,3,-12,y,12,y)
      pen('#fffbce91',1.4,-8,315,-4,305)
      box(-11,346,22,10,wine)
      box(-17,359,34,5,brass(359,5))
      halo(c,2,312,31,amber,.14,1.6)
      box(-14,357,28,1,cream)
      dot(0,274,4,ink)
      stud(0,274,3.5)
      c.restore()
    }
    box(-79,378,158,8,blue)
    box(-79,378,158,3,gold)
    c.restore()
  }
}

const arch='M-51 237V171A51 51 0 0 1 51 171V237Z'
function cupola(c) {
  const {box,fill,pen,dot,stud,brass,enamel}=brushes(c)
  const r=random(119)
  box(-81,133,162,112,ink)
  box(-75,145,150,98,sea)
  fill('M-104 144Q-85 134 -76 110C-59 64 59 64 76 110Q85 134 104 144Z',
    wash(c,76,144,'#081a30','#38a59a','#10646b','#082f49','#071426'),ink,4)
  for(let x=-68;x<=68;x+=17){
    const d='M'+x+' 141Q'+(.72*x)+' 120 '+(.78*x)+' '+(83+Math.abs(x)*.18)
    path(c,d,null,'#082b3d',4)
    path(c,d,null,'#8ce2ce93',1.6)
  }
  for(let i=0;i<265;i++)box(r(-67,65),r(106,137),r(.5,4),r(.3,1.1),i%2?'#f3f4ab36':'#0207336b')
  path(c,'M-83 125C-51 100 51 100 83 125',null,'#90d0be7d',1.8)
  fill('M-41 92L-26 74H26L41 92Z',brass(76,20),ink,2)
  box(-43,88,86,8,brass(88,8))
  box(-105,140,210,15,ink)
  box(-103,140,206,11,enamel(140,11))
  pen(gold,3,-104,140,104,140)
  pen(gold,2,-100,151,100,151)
  reflect(c,()=>{
    for(const x of [65,78,91])stud(x,146,2)
    box(65,152,14,84,metal(c,65,14))
    box(62,154,20,10,brass(154,10))
    box(62,222,20,12,brass(222,12))
    for(const y of [168,216])box(63,y,18,4,brass(y,4))
    // Small cast-iron brackets shelter the platform lamps.
    path(c,'M81 193Q84 167 102 158',null,gold,3)
    pen(ink,4,98,152,98,182)
    pen(gold,1.5,98,154,98,179)
    fill('M89 179L98 170L107 179L104 198H92Z',brass(170,27),ink,2)
    box(93,180,10,14,cream)
    pen(bronze,1.6,93,194,103,194)
    pen(gold,2,90,178,106,178)
    halo(c,98,187,28,amber,.62)
    dot(98,187,3,pearl)
    stud(98,198,3)
  })
  // The arched window is left clear for the two pocket shutters.
  path(c,arch,null,ink,21)
  path(c,arch,null,brass(124,110),14)
  path(c,arch,null,cream,9)
  path(c,arch,null,bronze,5)
  path(c,arch,null,ink,3)
  path(c,arch,blue)
  star(c,0,107,10,pearl)
  reflect(c,()=>{
    path(c,'M8 107Q29 98 39 112',null,gold,2)
    dot(42,114,1.7,gold)
  })
  fill('M-99 232H99L91 247H84L76 263H-76L-84 247H-91Z',enamel(232,31),ink,4)
  box(-99,231,198,7,brass(231,7))
  pen(gold,2,-92,247,92,247)
  pen(gold,3,-75,262,75,262)
  box(-73,265,146,4,'#1509267c')
  for(let x=-66;x<=66;x+=12)stud(x,254,2.1)
}

// Cut glass, enamel and brass repeat the markings on Fig's letter.
function postmark(c,x,y,z) {
  const {box,pen,dot,brass}=brushes(c)
  c.save()
  c.translate(x,y)
  c.scale(z,z)
  box(-29,-16,58,34,ink)
  box(-27,-14,54,30,brass(-14,35))
  box(-25,-13,50,26,pearl)
  pen(bronze,1.4,-25,12,0,-3,25,12)
  pen(red,2.3,-25,-12,0,4,25,-12)
  dot(0,4,6,red)
  star(c,0,4,4,cream)
  c.restore()
}

function feather(c) {
  const {fill,brass,pen}=brushes(c)
  fill('M0 -17Q40 -14 91 -55Q90 -22 20 0L0 1Z',brass(-51,48),ink,4.5)
  path(c,'M11 -13Q45 -15 86 -48Q66 -23 21 -9Z',pearl)
  fill('M7 -5Q53 -12 82 -31Q70 -8 13 8Z',cream,ink,3)
  fill('M10 4Q39 1 65 -11Q50 8 16 14Z',gold,ink,2.5)
  pen(bronze,1.8,20,0,51,-11,68,-19)
  pen(cream,1.5,24,6,45,1)
}

function dial(c) {
  const {dot,fill,box,pen,stud,brass,enamel}=brushes(c)
  pen(ink,9,0,-77,0,-109)
  pen(gold,4,0,-77,0,-109)
  dot(0,-98,10,ink)
  star(c,0,-99,19,gold)
  star(c,0,-99,13,pearl)
  dot(0,2,87,ink)
  dot(0,0,83,brass(-83,166))
  dot(0,0,78,ink)
  dot(0,0,76,cream)
  // The bias-cut airmail stripe remains continuous around the round aperture.
  for(let j=0;j<24;j++){
    c.save()
    c.rotate(j*Math.PI/12)
    path(c,'M-10 -76H3L11 -64H-2Z',j%2?red:sea)
    c.restore()
  }
  halo(c,-36,-48,47,'255,255,213',.24,.82)
  dot(0,0,66,ink)
  dot(0,0,64,brass(-66,134))
  dot(0,0,60,wash(c,-60,60,'#167573','#0a454b','#072a39','#0b313b'))
  const r=random(682)
  for(let j=0;j<310;j++){
    const a=r(0,Math.PI*2),d=r(8,57)
    box(d*Math.cos(a),d*Math.sin(a),r(.5,2.4),1,j%2?'#fff8a31d':'#0d051543')
  }
  for(let j=0;j<16;j++){
    const a=(j+.5)*Math.PI/8
    stud(80*Math.cos(a),80*Math.sin(a),1.9)
  }
  reflect(c,()=>{
    path(c,'M10 42Q40 47 45 25Q40 34 31 34Q25 33 28 29',null,gold,2)
    star(c,37,-30,6,cream)
  })
  star(c,0,38,16,gold)
  star(c,0,38,10,pearl)
  postmark(c,0,-36,.97)
  fill('M-57 -18H57Q65 -18 65 -10V12Q65 20 56 20H-56Q-65 20 -65 12V-10Q-65 -18 -57 -18Z',
    brass(-18,39),ink,4)
  box(-58,-12,116,25,dark)
  box(-56,-10,112,21,wash(c,-10,12,'#040a13','#0b1220','#3d2028'))
  fill('M-68 13H68L58 22H-58Z',enamel(13,9),ink,2)
  pen(cream,2.6,-65,12,65,12)
  pen(gold,1.5,-58,21,58,21)
  pen(cream,2,-57,-16,57,-16)
  pen(bronze,1.6,-55,-10,55,-10)
  reflect(c,()=>{
    stud(61,0,2.7)
    stud(71,0,3.5)
  })
}

function welcome(c,t,joy) {
  // The highlights wait at the two ends. The center stays available for the courier.
  const pulse=.5+.5*Math.sin(t*2.9)
  const arrive=Math.sin(Math.PI*smooth(joy*1.78))
  const {pen,dot}=brushes(c)
  c.save()
  c.globalAlpha*=.55+.36*pulse
  halo(c,0,-99,23,amber,.54+.35*arrive)
  halo(c,0,38,22,amber,.45)
  halo(c,0,10,95,amber,.56,.27)
  c.restore()
  pen('#e76624',3,-54,9,54,9)
  pen(cream,1.6,-50,10,50,10)
  for(const x of [-53,53]){
    halo(c,x,1,23+5*pulse,amber,.73)
    dot(x,1,2.7,pearl)
  }
  if(arrive>.001){
    halo(c,0,0,123,amber,arrive,.75)
    halo(c,0,0,72,'255,247,166',arrive,.29)
    c.save()
    c.globalAlpha*=arrive
    star(c,0,0,18+10*arrive,pearl)
    c.restore()
  }
}

// The sliding shutters disappear into the pilasters before the reply is raised.
function shutters(c,open) {
  const {box,fill,pen,dot,stud,brass}=brushes(c)
  reflect(c,()=>{
    c.translate(54*open,0)
    box(.8,155,54,79,wash(c,155,233,'#ce4232','#91242a','#4e1b2f'))
    fill('M8 227V173H44V227Z','#86222b',wine,3)
    pen(gold,1.5,6,166,47,166)
    pen('#dc7b48',1.4,9,228,44,228,44,174)
    for(let y=180;y<225;y+=8)pen(wine,2,13,y,40,y)
    box(0,156,4,76,metal(c,0,4))
    box(0,154,52,8,brass(154,8))
    dot(9,198,5,ink)
    stud(9,197,4)
    for(const y of [174,216])pen(gold,2.2,32,y,49,y)
  })
}

function postmaster(c,joy) {
  const {fill,pen,dot,stud,enamel}=brushes(c)
  const peek=smooth((joy-.135)/.455)
  const nod=Math.sin(Math.PI*smooth((joy-.48)/.34))
  const y=188+116*(1-peek)+nod*3
  c.save()
  c.translate(7,y)
  fill('M-31 48Q-32 22 -13 19L17 19Q35 26 32 54Z',wash(c,20,48,'#248d82',blue),ink,3)
  pen(gold,2,-19,22,-11,36,-10,43)
  fill('M-17 24L-4 34L10 21L5 41L-5 36L-15 42Z',red,ink,2)
  stud(-4,44,3)
  c.save()
  c.translate(0,nod)
  c.rotate(-.07-.14*nod)
  for(const dir of [-1,1]){
    c.save()
    c.translate(14*dir,-14)
    c.rotate(dir*(.17+.13*Math.sin(9*joy+dir)))
    oval(c,ink,0,-20,11.5,28)
    oval(c,cream,0,-20,9.2,25.5)
    oval(c,'#e48b68',0,-22,4.7,18)
    pen('#ffcf92',1.2,-2,-36,-3,-26,-2,-18)
    c.restore()
  }
  fill('M-32 -3Q-30 -30 0 -29Q28 -29 31 -4Q40 23 2 28Q-35 27 -32 -3Z',
    wash(c,-27,30,'#ffc379',pearl,'#ffdb9c'),ink,3.5)
  for(const x of [-16,10]){
    oval(c,'#e98765',x*1.28,10,7,3.4)
    oval(c,ink,x,1,5.5,7)
    dot(x-2,-1,1.8,pearl)
    dot(x+2,4,.9,gold)
    pen(bronze,1.6,x-5,-8,x,-10,x+5,-9)
  }
  fill('M-9 7Q-4 4 1 7L-4 11Z',red,wine,1)
  path(c,'M-12 12Q-10 17 -4 11Q2 17 5 11',null,wine,1.6)
  fill('M-29 -19Q-34 -29 -25 -32Q11 -45 29 -28L25 -14L-27 -13Z',enamel(-35,22),ink,3)
  pen(gold,2,-27,-19,-4,-18,25,-21)
  fill('M-36 -14Q-7 -18 22 -16Q-2 -9 -34 -9Z',blue,ink,2)
  path(c,'M-24 -31Q0 -38 19 -32',null,'#ffbf64',1.4)
  dot(-4,-26,6,ink)
  star(c,-4,-26,5.6,gold)
  c.restore()
  // A little white glove rests on the sill.
  oval(c,ink,23,41,11,9)
  oval(c,pearl,23,40,9.5,7)
  for(const x of [20,25])pen(bronze,1,x,43,x,46)
  c.restore()
}

function greeting(c,joy) {
  const reach=smooth((joy-.47)/.34)
  if(reach<=0)return
  const {pen,dot}=brushes(c)
  const wave=Math.sin(2*Math.PI*smooth((joy-.65)/.35))
  const x=-37-17*reach, y=261-56*reach
  c.save()
  c.beginPath();c.rect(-95,145,103,86);c.clip()
  if(reach>.15){
    c.save()
    c.globalAlpha*=smooth((reach-.15)/.3)
    pen(ink,16,-12,224,x,y)
    pen(sea,11,-12,224,x,y)
    pen(gold,3,x+7,y-1,x+3,y+9)
    c.restore()
  }
  c.translate(x,y)
  c.rotate(-.29*reach+.32*wave)
  c.scale(.82+.18*reach,.82+.18*reach)
  postmark(c,0,-14,.81)
  dot(0,0,10,ink)
  dot(0,-.5,8,cream)
  pen(bronze,1,0,-5,0,-2)
  c.restore()
}

function windowLight(c,joy) {
  const open=smooth((joy-.055)/.36)
  const {box,pen}=brushes(c)
  c.save()
  c.clip(new Path2D(arch))
  c.beginPath();c.rect(-52,116,104,115);c.clip()
  box(-52,117,104,120,wash(c,117,234,'#a32c20','#fe7c1e','#ffdb71','#ad4524'))
  for(const x of [-36,-12,12,36])pen(bronze,2,x,116,0,157)
  pen(ink,3,-48,157,51,157)
  halo(c,0,152,68,amber,.7)
  if(joy>.135)postmaster(c,joy)
  if(open<1)shutters(c,open)
  c.restore()
  greeting(c,joy)
}

/**
 * Prepare once. The aperture is centered on the caller's origin.
 * Depth measures the amount of tower below the slot, in artwork units.
 * Joy advances from 0 to 1 over the delivery and then holds at 1.
 */
export function receivingTower(density=1,depth=400) {
  const z=clamp(density,.5,2), h=clamp(depth,300,560)
  const tower=paper(320,h+120,z)
  tower.translate(160,120)
  masonry(tower,h)
  cupola(tower)
  dial(tower)
  const wing=paper(100,88,z)
  wing.translate(3,63)
  feather(wing)
  // Only the hatch changes during the 1.3 second delivery. Reuse its last pose.
  const booth=paper(192,122,z)
  booth.translate(96,-112)
  let previous=-1
  return (c,time=0,joy=0)=>{
    joy=clamp(joy)
    const lift=Math.sin(Math.PI*smooth(joy*1.7))
    c.save()
    c.lineCap=c.lineJoin='round'
    halo(c,0,0,115+18*lift,amber,.49+.2*lift)
    reflect(c,()=>{
      c.translate(60,-8)
      c.rotate(-.29*lift-.066*joy+.014*Math.sin(time*1.9))
      c.drawImage(wing.canvas,-3,-63,wing.canvas.width/z,wing.canvas.height/z)
    })
    c.drawImage(tower.canvas,-160,-120,tower.canvas.width/z,tower.canvas.height/z)
    if(joy!==previous){
      booth.clearRect(-96,112,192,122)
      windowLight(booth,joy)
      previous=joy
    }
    c.drawImage(booth.canvas,-96,112,booth.canvas.width/z,booth.canvas.height/z)
    welcome(c,time,joy)
    c.restore()
  }
}
