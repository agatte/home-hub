import { TAU, halo, line, oval, path, random, rect, star, wash } from '../ink.js'

// A window seat for the last leg. All dimensions are in the 1200 × 500 print.
const ink='#092434', black='#081623', teal='#115258', verdigris='#297575'
const scarlet='#b53727', wine='#702b29', ochre='#af6230', foil='#eeb153'
const vellum='#f8e1ab', ivory='#fff4d2'

function brush(c) {
  const pen=(color,w,...pts)=>line(c,color,w,pts)
  const dot=(x,y,r,color)=>oval(c,color,x,y,r)
  const paint=(d,col,edge=ink,w=2)=>path(c,d,col,edge,w)
  const brass=(y,h)=>wash(c,y,y+h,ivory,'#f9c265',ochre,'#733a29',foil)
  return {pen,dot,paint,brass}
}

function savedClip(c,d) {
  c.save()
  c.clip(new Path2D(d))
}

function frame(c,x,y,a,b) {
  c.save()
  c.beginPath()
  c.ellipse(x,y,a,b,0,0,TAU)
  c.clip()
}

function doubled(c,draw) {
  for(const side of [1,-1]){
    c.save();c.scale(side,1)
    draw()
    c.restore()
  }
}

// The holes are real knockouts. A fine opposing lip lifts the torn paper.
const outline='M19 1H932A12 12 0 0 0 956 1H1181Q1199 1 1199 19V230A20 20 0 0 0 1199 270V481Q1199 499 1181 499H956A12 12 0 0 0 932 499H19Q1 499 1 481V270A20 20 0 0 0 1 230V19Q1 1 19 1Z'
function stock(c) {
  const cut=new Path2D(outline)
  for(let y=25;y<=475;y+=15){
    cut.moveTo(948.6,y)
    cut.arc(944,y,4.6,0,TAU)
  }
  c.clip(cut,'evenodd')
  rect(c,wash(c,0,500,'#d7a46c','#f6deb1','#fceac3','#f2d39f','#d8a467'),0,0,1200,500)
  halo(c,626,203,760,'255,253,214',.64,.48)
  const r=random(751)
  for(let i=0;i<100;i++){
    halo(c,r(0,1200),r(0,500),r(12,66),'161,58,16',r(.035,.118))
  }
  path(c,outline,null,'#70452f',3.4)
  path(c,outline,null,'#fff2b960',8)
  for(let y=25;y<=475;y+=15){
    oval(c,'#fff9d3',944,1+y,5.9,5.7)
    oval(c,'#8c553a',944,y-.7,5.6,5)
  }
  const g=c.createLinearGradient(928,0,960,0)
  g.addColorStop(0,'#88402100');g.addColorStop(.4,'#78342536')
  g.addColorStop(.55,'#fff0d285');g.addColorStop(1,'#bf783f00')
  rect(c,g,928,0,32,500)
}

// Paired lathe cuts run in opposite phases, like the lining of a banknote.
function braid(c,x,y,length,angle) {
  c.save();c.translate(x,y);c.rotate(angle)
  for(const dir of [-1,1])line(c,teal,1.4,[0,dir*6,length,dir*6])
  for(let j=0;j<4;j++){
    const pts=[]
    for(let i=0;i<=length;i+=1.6){
      const a=i*TAU/31
      pts.push(i,4.4*Math.sin(a+j*Math.PI/2))
    }
    line(c,j%2?teal:ochre,.86,pts)
  }
  c.restore()
}

function rose(c,x,y,z) {
  c.save();c.translate(x,y);c.scale(z,z)
  const {dot}=brush(c)
  for(let i=0;i<16;i++){
    c.rotate(TAU/16)
    oval(c,teal,0,-12,4.7,9)
    oval(c,foil,0,-13,2.3,5.5)
  }
  dot(0,0,12,teal);dot(0,0,10,vellum);dot(0,0,8,scarlet)
  star(c,0,0,7.5,ivory)
  c.restore()
}

function border(c) {
  const {pen}=brush(c)
  // The two long edges carry the same oblique air-mail bands.
  for(const [start,end] of [[24,918],[971,1170]]){
    for(const y of [12,480]){
      for(let x=start;x<end-11;x+=22){
        const col=(x-start)%44?scarlet:teal
        path(c,'M'+x+' '+(y+8)+'l6 -8h11l-6 8Z',col)
      }
      pen(ochre,1,start,y===12?23:477,end,y===12?23:477)
    }
    braid(c,start+8,34,end-start-16,0)
    braid(c,start+8,466,end-start-16,0)
    for(const x of [start+9,end-9]){
      braid(c,x,34,432,Math.PI/2)
      for(const y of [34,466])rose(c,x,y,.95)
    }
  }
  for(const x of [23,1178])pen(ochre,1,x,47,x,453)
}

function distress(c) {
  const r=random(418)
  for(let j=0;j<17000;j++){
    const x=r(0,1200),y=r(0,500)
    const color=j%3?'#fff9ce31':'#38131732'
    rect(c,color,x,y,r(.35,2.9),r(.23,1.2))
  }
  for(let j=0;j<380;j++){
    const x=r(0,1200),y=r(0,500)
    line(c,j%2?'#fffdd82f':'#6428251c',.7,[x,y,x+r(3,10),y+r(-5,5)])
  }
}

// Center type by its actual ink. Narrower systems keep their native outlines.
function lettering(c,face,words,col,x,y,w) {
  c.save()
  c.font=face+' Georgia, "Times New Roman", serif'
  c.textAlign='center'
  c.textBaseline='alphabetic'
  const m=c.measureText(words)
  c.translate(x,y+(m.actualBoundingBoxAscent-m.actualBoundingBoxDescent)/2)
  c.scale(Math.min(1,w/m.width),1)
  c.fillStyle=col
  c.fillText(words,0,0)
  c.restore()
}

// Written by hand, with an open capital and a long last stroke.
function home(c) {
  c.save()
  c.translate(551,319)
  c.transform(1,0,-.06,.96,0,0)
  const hair=d=>path(c,d,null,scarlet,3.5)
  const down=d=>path(c,d,scarlet)
  hair('M30 41C-12 59 7 -1 59 5M6 109Q21 101 28 86')
  down('M49 5Q65 0 70 6L31 87Q23 102 6 109Q20 90 49 5')
  down('M112 8Q121 3 133 3C117 22 79 107 91 105L77 103Q72 98 84 71Z')
  hair('M18 71Q53 51 113 55M88 104Q100 113 122 77')
  hair('M106 31C88 14 125 -3 135 6C146 19 130 34 120 38')
  down('M155 49C130 50 106 106 131 106C91 111 116 42 155 49')
  hair('M155 50C191 60 141 126 122 100C110 81 139 44 155 50M150 56Q149 83 183 60')
  down('M189 55Q197 50 203 54L177 106L165 106ZM224 55Q229 48 237 54L211 106L199 106Z')
  hair('M166 78Q183 51 196 54M183 88Q216 42 232 54M217 92C243 46 275 40 267 63')
  down('M258 54Q266 48 270 57L253 94Q250 102 255 104Q238 109 240 96Z')
  hair('M253 104Q261 104 279 81M276 86C316 80 335 43 306 51C296 53 282 69 279 85Q274 103 290 105Q319 107 347 75')
  down('M307 50Q275 79 285 104Q267 99 276 77Q286 55 307 50')
  down('M347 75Q318 123 207 121Q126 117 48 132Q83 113 202 115Q304 120 347 75')
  c.restore()
}

function service(c) {
  const {paint,pen,dot}=brush(c)
  c.save()
  c.translate(678,0)
  lettering(c,'bold 29px','N I G H T   M A I L',scarlet,0,79,284)
  doubled(c,()=>{
    pen(ochre,1.4,141,79,210,79)
    star(c,164,79,12,scarlet)
    dot(145,79,2.7,teal)
    dot(210,79,2.7,teal)
  })
  lettering(c,'bold 86px','The Starling',ivory,1,156,431)
  lettering(c,'bold 86px','The Starling',ochre,1,154,431)
  lettering(c,'bold 86px','The Starling',ink,0,152,431)
  // The seat is printed in reverse on a rolled green band.
  doubled(c,()=>{
    paint('M176 236H222L205 263L222 287H174Z',scarlet,wine,2.2)
    pen(foil,1.9,187,241,211,241,196,263,210,282,183,282)
  })
  paint('M-190 224Q0 206 190 224V288Q0 303 -190 288Z',
    wash(c,217,295,verdigris,teal,'#0b4046',ink),ink,3)
  path(c,'M-185 230Q0 213 185 230V282Q0 295 -185 282Z',null,foil,2)
  lettering(c,'bold 55px','Window seat',ivory,0,254,300)
  for(const x of [-167,167]){
    for(const dy of [-1,1])pen('#e6d4917d',1.5,x-5,255+17*dy,x+5,255+17*dy)
    star(c,x,255,13,foil)
  }
  c.restore()
  lettering(c,'italic 52px','To',ink,493,375,65)
  path(c,'M464 411Q489 406 520 410',null,ochre,2)
  star(c,491,410,8,teal)
  home(c)
}

// The round window opens onto the sky above Gannet Light.
function port(c) {
  const {pen,dot,brass}=brush(c)
  const r=random(6227)
  oval(c,ink,0,0,198,222)
  oval(c,brass(-216,432),0,0,194,218)
  oval(c,teal,0,0,188,212)
  for(let i=0;i<108;i++){
    const a=i*TAU/108
    pen(foil,1.6,182*Math.cos(a),205*Math.sin(a),191*Math.cos(a-.031),216*Math.sin(a-.031))
  }
  oval(c,ivory,0,0,180,204)
  oval(c,ink,0,0,177,201)
  oval(c,wash(c,-197,197,ink,'#106075','#328d83','#f3b762','#963e31'),0,0,171,195)
  frame(c,0,0,171,195)
  for(let i=0;i<11;i++)path(c,'M-176 -67Q-45 '+(-128-i*8)+' 197 -24',null,'#f3d8874d',1.3)
  for(let i=0;i<80;i++){
    const a=i*TAU/80
    pen(i%2?'#8ccfcc40':'#09172936',1.7,0,5,238*Math.cos(a),238*Math.sin(a))
  }
  for(let i=0;i<135;i++){
    dot(r(-164,164),r(-196,56),r(.6,2.2),i%2?ivory:foil)
  }
  for(const [x,y,size] of [[-53,-152,12],[58,-148,8],[-152,8,13],[141,40,21],[0,-164,20]]){
    halo(c,x,y,size*2.6,'255,188,80',.73)
    star(c,x,y,size,ivory)
  }
  path(c,'M-175 41L-163 21L-158 36L-146 13L-92 47L106 67L150 38L181 55V199H-185Z','#206064')
  path(c,'M-176 61L-146 30L-77 88H105L130 58L178 72V200H-177Z',teal)
  for(let i=0;i<12;i++){
    const x=102+i*7, y=r(41,79)
    path(c,'M'+x+' '+y+'l-9 28h4l-10 20h30l-9 -20h3Z',ink)
  }
  c.restore()
  for(const side of [-1,1]){
    for(let i=0;i<5;i++){
      const a=-.93+.465*i
      const x=186*Math.cos(a)*side,y=210*Math.sin(a)
      dot(x,y,7,ink);dot(x,y,5.2,foil);pen(ochre,2,x-3,y+2,x+3,y-2)
    }
  }
}

function fur(c,r,n,x,y,w,h,originX,originY) {
  for(let i=0;i<n;i++){
    const a=r(x,x+w),b=r(y,y+h)
    const theta=Math.atan2(b-originY,a-originX)+r(-.23,.22)
    const d=r(4,17),dx=Math.cos(theta),dy=Math.sin(theta)
    c.beginPath()
    c.moveTo(a,b)
    c.quadraticCurveTo(a+dx*d*.55-dy*r(.5,2),b+dy*d*.55+dx*r(.5,2),a+dx*d,b+dy*d)
    c.fillStyle=i%4===0?'#ffe4ad59':i%2?'#02091873':'#73b7c550'
    c.fill()
  }
}

function lenses(c) {
  const {dot,pen,paint,brass}=brush(c)
  path(c,'M-120 -34Q-64 -109 113 -75',null,black,27)
  path(c,'M-120 -34Q-64 -109 113 -75',null,wine,19)
  path(c,'M-120 -38Q-64 -111 111 -80',null,'#cd7940',3)
  c.save()
  c.translate(-110,-50);c.rotate(-.77)
  paint('M-11 -14H12V14H-11Z',brass(-14,28),ink,2)
  rect(c,wine,-6,-8,12,16)
  pen(foil,3,-6,-2,8,-2)
  c.restore()
  pen(black,14,-12,-84,25,-88)
  pen(foil,8,-12,-86,25,-90)
  for(const s of [-1,1]){
    c.save()
    c.translate(s<0?-46:42,s<0?-77:-87)
    c.rotate(s*.16-.05)
    c.scale(s<0?1:.91,1)
    oval(c,black,0,4,47,35)
    oval(c,brass(-31,66),0,0,45,33)
    oval(c,ink,0,0,38,27)
    oval(c,wash(c,-26,25,ink,'#126283','#8bd2ce'),0,0,34,23)
    frame(c,0,0,34,23)
    path(c,'M-38 18L-17 4L-7 11L13 -3L22 6L29 2L40 12V27H-38Z',teal)
    path(c,'M-39 20Q-18 8 -7 17L13 10L40 20V30H-39Z',ink)
    pen('#fff9d980',7,-26,12,-4,-20)
    pen(ivory,2.5,-33,11,-14,-17)
    for(let j=0;j<7;j++)pen('#bfecdd65',1,-32,-16+4*j,-16,-21+4*j)
    star(c,15,-12,5,ivory)
    c.restore()
    path(c,'M-38 -11Q-27 -32 -5 -30',null,ivory,2.8)
    for(const x of [-41,41])dot(x,-1,2,ink)
    c.restore()
  }
}

// Wide pupils, reflected window light and the copper spokes of the irises.
function eye(c,x,y,side) {
  c.save();c.translate(x,y);c.rotate(.1*side)
  c.scale(side>0 ? .86 : 1,1)
  const {pen,dot}=brush(c)
  oval(c,black,0,0,42,44)
  oval(c,wash(c,-36,38,'#883621','#f6a039','#ffe68e'),0,0,36,37)
  for(let i=0;i<56;i++){
    const a=TAU*i/56, v=Math.cos(a), u=Math.sin(a)
    pen(i%3?'#7c392589':'#fff4b7a0',1.2,35*v,36*u,25*v,26*u)
  }
  oval(c,black,6,-2,27,34)
  oval(c,'#0d2b36',6,-10,23,20)
  oval(c,black,8,2,23,24)
  dot(14,-18,9,ivory)
  dot(19,-21,4,'#fff')
  dot(0,11,3,ivory)
  path(c,'M-29 20Q-13 39 3 36',null,ivory,2)
  path(c,'M-36 -28Q-17 -53 17 -45M-29 -38Q-16 -51 7 -50',null,'#aecfc694',1.8)
  c.restore()
}

function face(c) {
  const {paint,pen,dot}=brush(c)
  const r=random(23854)
  const outline='M-117 -39Q-115 -86 -139 -133Q-105 -137 -60 -87Q-20 -113 43 -95Q81 -137 113 -148Q108 -99 119 -69L114 -72Q121 -54 119 -40Q133 -18 125 4L132 6L123 9Q120 41 95 55L99 57Q72 79 21 84Q-42 88 -79 63L-88 65L-87 58Q-110 46 -120 21L-126 23L-121 14Q-132 -20 -117 -39Z'
  paint(outline,wash(c,-145,90,'#8dafb1','#365569','#192b42','#0e192c',black,'#354457'),ink,5)
  savedClip(c,outline)
  halo(c,8,-28,164,'2,9,20',.91)
  halo(c,124,10,82,'248,158,75',.38)
  fur(c,r,2100,-135,-121,269,201,17,-31)
  halo(c,11,5,119,'2,4,10',.84)
  c.restore()
  // Backlit ears with the lower tufts coming forward over the leather.
  for(const d of [
    'M-120 -115Q-100 -110 -79 -81L-108 -62Z',
    'M64 -94L105 -129L99 -73Z'
  ])paint(d,wash(c,-126,-73,'#feb477',wine,'#422134'),ink,3)
  path(c,'M-133 -130Q-109 -133 -82 -101M48 -92Q80 -136 111 -145Q111 -116 114 -96',null,ivory,2.6)
  path(c,'M-114 -74L-114 -100L-104 -85L-100 -98L-93 -80M81 -94L91 -104L92 -95L102 -113L98 -94',null,'#ce8664',2)
  path(c,'M-120 -32L-124 -3L-119 -11L-115 4M124 -23L127 -3L122 -7L123 5M118 21Q106 47 94 48',null,vellum,1.7)
  eye(c,-37,2,-1)
  eye(c,65,-6,1)
  lenses(c)
  // Muzzle and smile.
  oval(c,black,19,49,37,20)
  oval(c,'#714740',20,55,13,7)
  oval(c,wash(c,31,56,'#314052','#796255'),-3,43,27,16,-.13)
  oval(c,wash(c,26,53,'#76635a','#967360'),41,40,21,15,.22)
  paint('M4 29Q14 21 35 26L20 42Z',wash(c,24,40,'#ffb176','#b54b42'),black,3)
  pen(ivory,1.8,10,29,17,27,24,27)
  path(c,'M-10 50Q8 60 20 41Q37 58 54 45',null,black,3.2)
  path(c,'M3 60Q10 69 32 64',null,'#b8a379',2)
  for(const s of [-1,1]){
    for(let i=0;i<3;i++){
      const x=20+s*(22+3*i)
      dot(x,39+i*5,1.5,ink)
      path(c,'M'+(x+s*4)+' '+(39+i*5)+'Q'+(s*75)+' '+(24+15*i)+' '+(s*(144+i*7))+' '+(18+25*i),null,'#fff2c6cc',1.4)
    }
  }
}

function passenger(c) {
  const {paint,pen,dot,brass}=brush(c)
  const r=random(818)
  c.save()
  c.translate(235,250)
  port(c)
  // The jacket and scarf overlap the brass rim.
  frame(c,0,0,172,195)
  const coat='M-147 186Q-153 54 -68 33L74 29Q150 61 160 177L159 214H-143Z'
  paint(coat,wash(c,36,173,'#608684','#233f52',black),black,4)
  savedClip(c,coat)
  fur(c,r,850,-155,57,301,115,0,-10)
  c.restore()
  paint('M-54 78L15 110L81 79L60 154L-38 164Z','#294a55',black,4)
  pen(foil,3,-97,111,-77,126,-82,148)
  pen(foil,3,99,86,77,124,81,148)
  c.restore()
  face(c)
  paint('M-73 84C-125 96 -168 28 -206 75Q-169 65 -163 115Q-135 149 -74 115Z',
    wash(c,55,128,'#eb6230','#ad2729',wine),ink,4)
  path(c,'M-192 67Q-166 59 -139 79T-92 91M-170 87Q-154 137 -102 120',null,foil,2.4)
  paint('M-80 70Q-7 103 84 60L92 91Q11 140 -73 108Z',wash(c,59,114,'#f78139',scarlet,wine),ink,4)
  path(c,'M-71 81Q-17 101 68 72M-62 100Q-2 125 80 90',null,foil,2)
  for(let i=0;i<24;i++){
    const x=-60+i*6
    const y=103-.0015*(x+18)**2
    pen('#fff1b68a',1,x,y,x+2,y-5)
  }
  paint('M-100 81Q-92 65 -71 72L-56 88L-69 115Q-104 120 -100 81Z',scarlet,ink,4)
  dot(-82,94,14,wine);star(c,-82,94,12,ivory)
  // Pale forepaws over the sill make the window a seat.
  frame(c,0,0,177,201)
  path(c,'M-169 117Q-4 172 170 110V229H-170Z',brass(128,74),ink,4)
  path(c,'M-162 125Q-8 181 167 115M-128 147Q-11 194 140 139',null,ink,3)
  path(c,'M-141 133Q-10 181 153 123',null,ivory,3)
  c.restore()
  c.restore()
  for(const s of [-1,1]){
    c.save();c.translate(229+s*61,390-s*9);c.rotate(-s*.15)
    const paw='M-49 2C-43 -35 -19 -38 2 -25C18 -32 36 -18 37 -10Q52 -4 48 19Q40 35 13 31Q-6 39 -21 29Q-50 32 -49 2Z'
    halo(c,2,20,71,'8,3,8',.72,.48)
    paint(paw,wash(c,-33,35,ivory,'#f2d299','#976143'),ink,4)
    savedClip(c,paw)
    fur(c,r,205,-53,-35,107,53,-14,-53)
    c.restore()
    path(c,'M-19 27Q-25 7 -14 -2M14 30Q19 10 10 -2',null,'#794034',2.3)
    path(c,'M-44 -1Q-32 -32 -13 -27M2 -24Q14 -29 28 -14',null,ivory,2)
    c.restore()
  }
}

// The counterfoil is the window Fig keeps. A small lighthouse is coming into view.
function counterfoil(c) {
  const {dot,pen,paint,brass}=brush(c)
  const r=random(8373)
  c.save();c.translate(1070,181)
  star(c,0,-116,16,teal)
  for(const s of [-1,1])pen(ochre,1.8,17*s,-115,66*s,-115)
  oval(c,ink,0,15,82,109)
  oval(c,brass(-98,227),0,15,78,105)
  oval(c,teal,0,15,73,100)
  oval(c,vellum,0,15,68,96)
  frame(c,0,15,65,92)
  rect(c,wash(c,-76,116,ink,teal,'#43958a','#ffc366','#f07030'),-67,-82,134,200)
  for(let i=0;i<77;i++)dot(r(-67,67),r(-93,10),r(.4,1.4),ivory)
  halo(c,18,-29,59,'252,161,67',.55)
  for(let i=0;i<40;i++){
    const a=TAU*i/40,v=Math.cos(a),u=Math.sin(a)
    pen('#f9db7954',1.2,18+v*26,-29+u*26,18+v*46,-29+u*46)
  }
  dot(18,-29,26,'#ffd574')
  path(c,'M10 -37q6 -3 11 2q3 -7 10 -7M31 -22q5 -1 7 3q3 -4 7 -4',null,teal,1.8)
  star(c,-28,-54,8,ivory)
  path(c,'M-70 30Q-38 1 -14 21L21 45L67 16V79H-70Z','#3f6262')
  path(c,'M-69 51L-19 29L20 44L69 38V128H-70Z',ink)
  for(let i=0;i<60;i++){
    const x=r(-51,53),y=r(63,117)
    pen(i%2?foil:verdigris,r(.5,2),x,y,x+r(4,16),y)
  }
  for(let i=0;i<10;i++){
    const y=72+3*i,x=r(10,26)
    pen('#ffefafde',1.4,x-10,y,x+6,y)
  }
  path(c,'M-18 -17L68 -45V-1Z','#fffbd17b')
  paint('M-23 -10H-10L-2 58H-31Z',ivory,ink,2.3)
  path(c,'M-25 5H-8L-5 22H-27Z',scarlet)
  rect(c,ink,-30,-13,27,5);rect(c,ink,-26,-25,20,13)
  rect(c,foil,-24,-24,16,9)
  paint('M-32 -24L-16 -36L-2 -24Z',scarlet)
  dot(-16,-19,5,ivory)
  halo(c,-16,-19,33,'255,182,56',.72)
  pen(ink,1.7,-16,-45,-16,-35)
  dot(-16,-45,2,foil)
  pen(ink,1.5,-29,-19,-29,-9,-4,-9,-4,-19)
  rect(c,'#722f244f',-22,-9,5,59)
  rect(c,ink,-19,33,6,17)
  rect(c,ink,-19,-5,5,8)
  paint('M-10 37H27V57H-10Z',vellum)
  paint('M-17 40L8 25L34 40Z',scarlet)
  for(let i=0;i<3;i++)rect(c,ink,-6+11*i,44,5,8)
  path(c,'M-67 66Q-31 42 27 56L67 75Q-8 56 -70 76Z',ink)
  c.restore()
  c.restore()
}

function cancel(c) {
  const {pen,dot}=brush(c)
  c.save()
  c.translate(1064,370)
  c.rotate(-.21)
  c.globalAlpha*=.88
  for(let i=0;i<5;i++){
    const a=6*i-15
    path(c,'M-167 '+a+'q15 -9 32 -2t31 0t36 1',null,scarlet,2.2)
  }
  for(const [a,w] of [[72,4.6],[66,1.5],[51,2]]){
    c.beginPath();c.arc(0,0,a,0,TAU)
    c.lineWidth=w;c.strokeStyle=scarlet;c.stroke()
  }
  for(let i=0;i<36;i++){
    c.rotate(TAU/36)
    if(i%9)pen(scarlet,2.5,0,57,0,62)
    else star(c,0,59,8,scarlet)
  }
  path(c,'M-25 12C-14 1 -13 -9 -2 -9Q10 -9 20 7Q41 36 6 29Q-4 27 -16 30Q-38 31 -25 12',scarlet)
  for (const s of [-1,1]) {
    oval(c,scarlet,s*30,-9,8,12,s*.53)
    oval(c,scarlet,s*11,-26,8,12,s*.2)
  }
  // The stamp is thinner wherever the paper grain fought the rubber.
  const r=random(238)
  for(let i=0;i<620;i++){
    const x=r(-75,75),y=r(-75,75)
    if(x*x+y*y<5500)pen('#fee6ae79',r(.3,1.7),x,y,x+r(1,4),y-.6)
  }
  dot(-68,28,1.5,scarlet)
  c.restore()
}

/** @param {CanvasRenderingContext2D} c */
export function homeTicket(c) {
  c.save()
  c.lineCap=c.lineJoin='round'
  stock(c)
  border(c)
  service(c)
  passenger(c)
  counterfoil(c)
  cancel(c)
  distress(c)
  c.restore()
}
