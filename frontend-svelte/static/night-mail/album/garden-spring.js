// Flowering dogwood in the Blue Ridge, and cherries over the Tidal Basin.
import { line, oval, path, random, rect, shape, star, wash } from '../ink.js'
import { butter, coral, cut, disk, gull, jade, leaf, mint, navy, paper, pine, place, plate, sky } from './garden-orchard.js'

const berry='#ac263c',scarlet='#ed3725',pearl='#fff6d9'

function dogwood(c,x,y,s,a) {
  place(c,x,y,a,s)
  for(let j=0;j<4;j++) {
    c.rotate(Math.PI/2)
    path(c,'M0 0Q-58 -27 -53 -78Q-50 -110 -18 -111L-4 -103L12 -112Q52 -113 55 -72Q45 -20 0 0Z',pearl,navy,3)
    path(c,'M1 -11Q-52 -56 -30 -95Q-65 -56 1 -11M1 -17Q20 -55 38 -74Q36 -48 1 -17','#f2988f')
    for(let i=0;i<6;i++)cut(c,i%3?'#efb99e':coral,0,-16,(i-3)*10,-44-(i%3)*14,2,i*4-12)
    shape(c,berry,[-18,-110,-5,-103,12,-112,4,-98,-10,-98])
  }
  oval(c,pine,0,0,24)
  for(let j=0;j<22;j++) {
    const a=j*2.4,r=Math.sqrt(j/22)
    oval(c,j%3?butter:mint,20*r*Math.sin(a),20*r*Math.cos(a),4)
  }
  c.restore()
}

function cardinal(c) {
  const dark='#53253b',orange='#fd852e'
  // Tail and the two feet tuck under the wing and breast.
  path(c,'M235 252L16 475L30 491L17 513L44 498L33 527L268 333Z',berry,navy,6)
  path(c,'M219 275L17 478L48 462L90 434L33 494L251 296L181 356Z',scarlet)
  for(let j=0;j<5;j++)cut(c,j%2?navy:orange,227+j*8,292+j*6,-183,186,4)
  for(const [x,y] of [[225,350],[295,364]]) {
    line(c,navy,8,[x,y,x+12,y+58,x+44,y+63])
    line(c,orange,3,[x,y,x+12,y+55,x+40,y+61])
    for(let k=0;k<3;k++)cut(c,navy,x+7+k*9,y+53,15,18,6,-11)
  }
  // Crown and ruff.
  path(c,'M124 371Q122 295 165 213Q178 182 212 146Q226 121 215 104L239 114L212 72L243 84L198 25L262 52L247 25Q340 55 355 122Q364 147 366 185C435 276 383 358 339 375Q300 409 203 369L159 364Z',scarlet,navy,6)
  path(c,'M198 25Q318 60 345 105L290 72L299 100Q277 72 243 84L262 76L212 72L239 114L205 99L220 141L168 212L140 277L166 242L291 154L282 118L248 95Z',berry)
  path(c,'M351 144L394 157L354 181L329 180L319 213L304 196L284 204Q269 185 267 157L245 135L270 134L269 112L317 96L349 111Z',navy)
  path(c,'M323 135L345 116Q398 123 415 155L364 158L340 152L366 162L365 184L342 176L322 152Z',orange,navy,5)
  cut(c,paper,344,126,55,18,7,-9)
  line(c,navy,4,[328,146,368,157,409,155])
  oval(c,berry,303,128,19)
  oval(c,navy,304,127,16)
  oval(c,pearl,310,122,5.2)
  cut(c,orange,282,115,40,-14,4,-12)
  path(c,'M169 347Q249 357 311 357Q369 337 394 273Q383 427 197 366Z',berry)
  for(let j=0;j<20;j++) {
    const a=j*.22,x=313+j*3.7,y=333-103*Math.pow(j/20,1.9)
    cut(c,j%3?orange:berry,x-8+Math.sin(a)*9,y-24,8+Math.cos(a)*7,32,4,-8)
    if(j<12)cut(c,j%3?berry:orange,292-j*4,219+j*6,11,24,5,-6)
    cut(c,j%3?scarlet:orange,217+j*5,40+j*1.6,18,24-j*.48,3,2)
  }
  for(let j=0;j<11;j++) {
    cut(c,j%3?berry:'#f97836',279+j*7,225-j*2,17,47,3.2,-3)
    cut(c,j%3?berry:'#f97836',204+j*5,335,20,15,2.8,4)
  }
  // The long primaries have a cool edge in shadow.
  path(c,'M266 192C276 249 224 313 128 349L81 365L116 328L88 336L132 295L98 311Q138 243 182 201Q223 159 266 192Z',dark,navy,5)
  for(let j=0;j<7;j++) {
    cut(c,j%3?scarlet:'#527484',203+j*7,208+j*7,-90-j*7,88+j*4,8,j*5-24)
    cut(c,orange,188+j*8,223+j*6,-69,62+j*5,2,j*5-21)
  }
  path(c,'M151 243Q193 160 251 176Q305 203 227 272L222 254L181 275L195 247L159 266L184 230Z',berry)
  for(let j=0;j<17;j++) {
    const x=181+(j%6)*16,y=219+Math.floor(j/6)*17-23*Math.sin((x-181)*.027)
    cut(c,j%3?scarlet:orange,x+8,y,-18,17,7,-6)
  }
}

function ridge(c) {
  const r=random(460)
  sky(c,269,723,['#ffcf91','#ffecc0','#b6dbcb'])
  disk(c,540,160,127,'#ed6040','#f9944d')
  for(const [x,y,a,s] of [[417,86,-.2,.72],[451,62,.16,.48],[477,80,.3,.4]])gull(c,x,y,a,s,navy)
  path(c,'M0 118L140 205L185 166L353 197L393 189L426 195L556 117L586 130L647 92L800 194V580H0','#80b5b0')
  path(c,'M0 160L124 217L261 244L371 224L475 274L614 197L694 179L800 147V571H0','#468899')
  path(c,'M0 203L86 229L196 244L296 203L408 239L493 280L606 303L737 248L800 256V575H0','#295478')
  path(c,'M0 252L141 300L277 383L499 327L614 329L811 258V581H0',pine)
  for(let j=0;j<142;j++) {
    const x=r(0,791),y=392-Math.abs(x-305)*.26,h=r(8,33)
    shape(c,pine,[x-10,y,x+2,y-h,x+8,y])
    if(y>300)cut(c,jade,x,y,17,-11,4,-2)
  }
  for(let j=0;j<37;j++)cut(c,j%3?'#bdd6b7':'#70b4ab',r(-71,790),r(215,321),r(55,235),-3,r(1,5),3)
  path(c,'M-2 360Q252 439 489 343L405 379Q516 360 612 342L530 431H0Z','#3c8b8e')
  path(c,'M241 396Q350 399 535 341Q429 385 340 393Q424 388 551 350L454 390L491 386L391 443Z','#61a5a1')
  // A bend in the river shows below the lowest blue ridge.
  path(c,'M227 578Q246 474 432 478C639 459 412 387 539 340Q477 413 576 430Q659 493 450 502Q296 518 375 578Z','#65b9ba')
  path(c,'M803 353Q580 374 496 405Q315 437 186 399L172 426Q279 471 439 446L815 409Z',navy)
  cut(c,'#be6445',173,406,280,22,7,26)
  cut(c,butter,371,423,146,-19,4,9)
  for(let j=0;j<24;j++)cut(c,j%3?'#914547':butter,207+j*12,421+13*Math.sin(j*.16),13,2,3)
  cardinal(c)
  path(c,'M802 36Q705 117 684 235L591 371L627 361L706 251L769 188L721 194L806 95M600 568L556 458L470 412L485 441Z',navy)
  for(const [x,y,a,s] of [[703,199,-1.55,1.65],[742,165,-2.57,1.14],[726,230,-.06,1.23],[693,293,-2.72,1.27],[595,382,-2.21,1.53],[615,407,-.2,2],[500,433,1.5,1.73],[579,537,-.06,2.5],[15,579,-.45,1.89]])leaf(c,x,y,a,s,jade,mint)
  for(const [x,y,s,a] of [[750,65,.83,.39],[666,199,.51,.58],[741,574,1.28,.83],[528,459,.61,.44],[664,370,1.11,.38],[101,561,.51,.67]])dogwood(c,x,y,s,a)
}

export function virginia(c) {
  plate(c,ridge)
}

function cherries(c,x,y,s,a) {
  for(const [u,v,z] of [[-35,12,.67],[32,18,.62],[0,-19,.93]]) {
    place(c,x+s*u,y+s*v,a,s*z)
    const color=u>0?'#ff93a3':u<0?'#f7677b':'#ffd7c6'
    for(let j=0;j<5;j++) {
      c.rotate(2*Math.PI/5)
      path(c,'M0 2C-21 -9 -29 -42 -7 -46L0 -40L6 -46C31 -44 18 -11 0 2Z',color,berry,1.7)
      cut(c,pearl,-8,-9,-3,-28,4,-6)
      cut(c,coral,1,-4,11,-21,4,2)
      cut(c,berry,-3,-3,2,-18,2,-4)
      oval(c,butter,-2,-20,3)
    }
    oval(c,berry,0,0,8)
    oval(c,butter,0,0,4)
    c.restore()
  }
}

function memorial(c) {
  const blue='#41577b',sand='#f2b572',gray='#7494a5'
  // A low saucer dome and the colonnade along the water.
  path(c,'M329 247Q339 167 490 163Q644 165 654 246Z',blue,navy,4)
  path(c,'M333 235Q360 166 489 165Q414 176 400 238Z',gray)
  for(let i=0;i<20;i++) {
    const x=349+i*15
    c.beginPath()
    c.moveTo(491,166)
    c.quadraticCurveTo(x,179,x,227)
    c.strokeStyle=i%4?gray:paper
    c.lineWidth=1.15
    c.stroke()
  }
  rect(c,navy,307,235,364,98)
  rect(c,gray,322,231,339,19)
  rect(c,pearl,310,226,365,11)
  for(let i=0;i<17;i++) {
    const x=317+i*21
    rect(c,gray,x,246,12,72)
    rect(c,paper,x,246,6,72)
    rect(c,sand,x-2,246,16,5)
  }
  shape(c,blue,[384,318,384,235,491,190,602,235,602,318])
  for(let i=0;i<8;i++) {
    const x=389+i*27
    rect(c,navy,x+3,246,23,72)
    rect(c,sand,x,243,17,74)
    rect(c,pearl,x,243,11,74)
    for(let j=0;j<3;j++)cut(c,sand,x+j*4,248,0,62,1.3)
    rect(c,pearl,x-3,245,22,6)
    rect(c,paper,x-3,313,22,5)
    for(const d of [-1,1]) {
      oval(c,sand,x+8+d*8,249,4)
      oval(c,blue,x+8+d*8,249,1.7)
    }
  }
  shape(c,sand,[368,235,491,189,615,235,615,246,368,246])
  shape(c,pearl,[368,232,491,184,615,232,615,237,368,237])
  shape(c,blue,[390,231,491,193,593,231])
  for(let j=0;j<16;j++) {
    const x=j*11+403,y=227-Math.sin(j*.21)*13
    cut(c,gray,x,y,16,2,7,-1)
    cut(c,paper,x+1,y+1,14,1,3,-2)
  }
  for(let j=0;j<6;j++) {
    rect(c,j%2?blue:pearl,290-j*8,318+5*j,400+16*j,6)
  }
}

function tidalBasin(c) {
  const r=random(915)
  const pink='#ff8f98',water='#378da0',blue='#28395b'
  sky(c,330,611,['#5177ab','#f1a4a2','#ffe5b7'])
  disk(c,270,162,100,paper,'#ffb080')
  path(c,'M0 112L186 95L131 108L276 117L23 124M295 181L520 152L435 177L505 181Z','#fbcbab')
  for(const [x,y,a,s] of [[375,106,-.28,.65],[421,86,.09,.41],[410,115,.35,.38]])gull(c,x,y,a,s,blue)
  place(c,35,14,0)
  shape(c,blue,[193,311,199,108,216,69,233,108,241,311])
  shape(c,pearl,[196,311,202,108,216,77,216,311])
  shape(c,'#b36b73',[216,77,231,109,216,111])
  shape(c,'#ffc38b',[216,110,230,108,236,311,216,311])
  for(let j=0;j<19;j++)cut(c,j%3?paper:blue,202,114+j*10,22,0,1)
  c.restore()
  for(let j=0;j<72;j++) {
    const x=r(-40,841),y=r(280,314)
    oval(c,j%4?blue:'#455877',x,y,r(22,52),r(31,58))
  }
  memorial(c)
  for(const d of [-1,1]) {
    for(let j=0;j<76;j++) {
      const x=d===1?r(664,830):r(-14,309),y=r(270,350)
      if(j<14)line(c,navy,5,[x,352,x+8,y])
      const col=j%3?pink:berry
      for(let m=0;m<7;m++) {
        const a=2.4*m,dx=x+Math.sin(a)*16,dy=y+Math.cos(a)*9
        oval(c,col,dx,dy,13,9)
        cut(c,j%2?pearl:'#fa5265',dx-9,dy-5,13,-2,3,-4)
      }
    }
  }
  rect(c,navy,0,350,800,17)
  rect(c,wash(c,364,573,water,'#3f718e',blue),0,364,800,210)
  for(let j=0;j<218;j++) {
    const x=r(-20,826),y=r(365,573)
    const w=r(9,121),h=r(1,6)
    if(x>286||x+w<229||y<399||y>455)cut(c,j%3?blue:water,x,y,w,0,h,2)
    if(j<138) {
      const u=r(284,624),v=r(368,473),k=Math.abs(u-479)
      if(v<481-k*.22)cut(c,j%3?'#98c5c1':paper,u,v,r(7,69),0,r(2,5))
    }
    if(j<44)cut(c,j%3?pink:paper,r(144,179),y,r(12,53),0,4)
    if(j<59)cut(c,pink,j%2?r(2,118):r(656,789),r(363,433),r(16,87),0,3)
  }
  for(let j=0;j<8;j++)star(c,r(337,672),r(383,499),r(4,10),paper)
  // A little hired skiff with one trailing oar.
  path(c,'M145 436Q257 456 368 426L334 467Q263 484 177 468Z',berry,navy,5)
  cut(c,paper,148,436,217,-9,10,37)
  cut(c,pink,165,452,184,-7,5,26)
  line(c,navy,6,[290,435,325,492])
  cut(c,butter,317,484,32,23,17,-3)
  cut(c,paper,154,479,199,0,4,5)
  for(let j=0;j<31;j++)cut(c,j%3?berry:pink,r(156,293),r(477,500),r(12,32),1,2.3)
  path(c,'M803 -2Q778 116 698 206L662 316L705 253L740 190L789 163L801 144M793 142L687 97L634 87L506 5L534 45L436 18L470 47L581 71L669 121L769 209Z',navy)
  path(c,'M-1 4L136 17L183 1L231 20L139 40L52 72L0 193M-4 303L93 380L228 517L346 576H173L125 481L-4 462M740 576L685 520L579 487L608 486L492 433L552 448L540 416L575 450L680 484L808 480V572Z',navy)
  for(const [x,y,a,s] of [[489,36,0,1.3],[577,75,.52,.8],[734,126,2.79,1.4],[141,484,2.41,1.45],[86,412,-.45,1],[664,509,-2.18,1.2],[579,464,2.97,1.3]])leaf(c,x,y,a,s,jade,mint)
  for(const [x,y,s] of [[149,35,1.54],[54,65,1.72],[12,170,.84],[472,17,.85],[604,15,1.52],[686,109,1.45],[738,26,1.82],[790,176,1.27],[719,233,.74],[11,379,1.42],[88,456,1.1],[117,561,1.95],[254,556,1.04],[576,480,.59],[651,518,1.31],[769,450,1.4],[795,577,2.31]])cherries(c,x,y,s,r(-.58,.58))
  for(let j=0;j<35;j++) {
    const x=r(80,742),y=r(40,570)
    if((x>221&&x<282&&y<296)||(x>296&&x<629&&y>120&&y<450)||(x>169&&x<346&&y>390&&y<474))continue
    cut(c,pink,x,y,-15,9,7,3)
  }
}

export function district(c) {
  plate(c,tidalBasin)
}
