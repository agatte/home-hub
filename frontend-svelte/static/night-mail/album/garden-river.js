// Two very different kinds of still water.
import { line, oval, path, random, rect, shape, star, wash } from '../ink.js'
import { butter, coral, cut, disk, gull, jade, leaf, mint, navy, paper, pine, place, plate, sky } from './garden-orchard.js'

function cypress(c,x,y,s,seed,col,light) {
  place(c,x,y,0,s)
  const r=random(seed)
  shape(c,col,[-32,0,-12,-42,-9,-149,-19,-208,-6,-180,3,-227,8,-178,41,-201,9,-161,7,-83,17,-22,37,0])
  for(let i=0;i<18;i++) {
    const k=r(-104,94),h=r(-218,-168)-15*Math.cos(k*.018),w=r(15,48)
    line(c,col,5,[0,-135,k*.55,h+31,k,h])
    for(let j=0;j<7;j++) {
      const u=k+r(-w,w)
      cut(c,col,u,h,4,r(14,92),r(1,7),-4)
    }
    oval(c,col,k,h,w,r(9,23))
    cut(c,light,k-w,h-10,w+19,-4,5,5)
  }
  for(let i=0;i<23;i++) {
    const x=r(-102,90),y=r(-203,-153)
    cut(c,light,x,y,r(4,16),r(0,4),r(1,3))
  }
  for(let i=0;i<8;i++)cut(c,light,-24+i*6,-1,19-i*5,r(-31,-74),2,-4)
  c.restore()
}

function magnolia(c,x,y,s,a) {
  place(c,x,y,a,s)
  for(const j of [-2,-1,0,1,2,-3,3,4]) {
    place(c,0,0,j*.78,j===4?1.04:1,j===0?.94:1)
    path(c,'M0 1Q-40 -31 -37 -73Q-33 -100 -10 -107Q29 -113 39 -77Q45 -32 0 1Z',paper,navy,3)
    path(c,'M0 0Q27 -38 34 -75Q35 -35 0 0M-10 -16Q-48 -67 -21 -93Q-32 -65 -10 -16','#8dc0aa')
    for(let k=0;k<4;k++)cut(c,k%2?'#e59768':butter,-3+k*2,-17,k*4-13,-29-k*6,2.2,-4)
    c.restore()
  }
  oval(c,pine,0,0,25,20)
  for(let k=0;k<37;k++) {
    const b=2.4*k,r=4*Math.sqrt(k)
    oval(c,k%3?butter:coral,r*Math.cos(b),r*Math.sin(b)-6,3.5,6,b)
  }
  c.restore()
}

function egret(c) {
  const plumage='#fffae2',shade='#7eb7ad',deep='#337b7e'
  for(const [x,k,m] of [[502,551,457],[548,579,518]]) {
    line(c,navy,10,[x,318,k,406,m,492])
    oval(c,navy,k,406,8,10)
    line(c,shade,2,[x-4,322,k-5,403,m-5,491])
    line(c,butter,6,[m+12,479,m,494,m-54,496])
    line(c,butter,4,[m-2,494,m-36,501])
  }
  // The edge along the throat is one unbroken sweep.
  path(c,'M311 125Q329 71 385 88Q509 92 481 183Q469 213 422 237Q498 177 589 226Q682 287 722 333L660 323L706 353L653 340Q589 380 479 353Q376 348 361 297C340 239 400 209 425 176Q452 141 397 134Q348 155 311 125Z',plumage,navy,5)
  path(c,'M313 125Q345 66 437 59Q419 71 375 84Q434 64 504 84Q461 83 424 94Q389 103 363 113Z',plumage)
  path(c,'M376 87Q424 68 492 72M395 89Q479 77 532 109M386 97Q481 82 524 126',null,plumage,3)
  path(c,'M357 135Q398 115 438 134Q477 155 418 207Q463 149 410 138Q368 142 357 135M422 236Q492 170 478 141Q503 192 422 236Z',shade)
  path(c,'M493 224C438 239 395 282 498 308Q571 321 655 328L677 337Q574 371 488 350Q407 339 389 305Q368 250 493 224Z',shade)
  path(c,'M429 263Q477 162 592 230Q652 268 715 330L598 298L672 332Q516 335 445 293Z',plumage)
  path(c,'M434 261C485 201 553 217 611 248Q565 229 536 234L553 251L519 239L536 258L507 247L522 264L488 251L499 271L471 261L477 278Z',paper)
  for(let j=0;j<18;j++) {
    const a=Math.sin(j*.15)
    cut(c,j%3?shade:deep,445+j*9,255-a*30,13+j,14-j*.3,j%4===2?4:2,-5)
    cut(c,j%2?deep:paper,444+j*5,314+j,17,18-j*.47,1.6,4)
  }
  for(let j=0;j<11;j++) {
    cut(c,j%3===0?deep:shade,465+j*10,266-j*3,105+j*6,54+j*3,3+j%4,24)
    cut(c,paper,409+j*7,304+j*3,97,31-j*2,3,15)
  }
  for(let j=0;j<6;j++) {
    cut(c,plumage,471+j*21,272-j*5,154,48+j*9,4.3,-17)
    cut(c,plumage,387+j*3,276,28+j*6,66,3.5,19)
    cut(c,shade,452+j*5,161-j,1-j*4,27+j*7,1.8,-5)
  }
  shape(c,navy,[326,111,348,127,307,143,163,189,283,132])
  shape(c,butter,[308,117,334,111,351,127,328,137,315,132,263,150])
  line(c,navy,2.5,[189,178,319,130,346,121])
  oval(c,navy,341,118,14)
  oval(c,butter,341,118,10)
  oval(c,navy,339,118,6)
  oval(c,plumage,337,115,2.6)
  cut(c,deep,352,113,52,-7,4,-4)
  for(let j=0;j<7;j++)cut(c,shade,354+j*6,126-j,16,-9,2.5)
}

function bayou(c) {
  const r=random(803)
  sky(c,280,968,['#226b77','#e97965','#f99054',butter])
  disk(c,239,181,137,butter,'#e97b4c')
  for(let i=0;i<92;i++) {
    const x=r(-8,806),y=259+Math.sin(x*.024)*9
    oval(c,'#905265',x,y,r(9,42),r(15,26))
  }
  for(let i=0;i<17;i++)cypress(c,i*56-25,296,r(.19,.34),321+i,pine,jade)
  cypress(c,65,294,.44,1123,pine,jade)
  cypress(c,663,275,.56,71,pine,jade)
  rect(c,wash(c,267,570,'#f5a251','#27938a','#146775'),0,267,800,303)
  for(let j=0;j<200;j++) {
    const y=r(271,548),x=r(-45,795)
    const u=r(13,124),w=r(1,4)
    if(y<405||y>454||x+u<688||x>740)cut(c,j%3?pine:mint,x,y,u,0,w)
    if(j<105)cut(c,j%3?butter:paper,227+r(-136,78),y,r(13,107),1,r(2,6))
  }
  cypress(c,764,344,1.49,84,navy,jade)
  cypress(c,-39,336,1.36,843,navy,jade)
  path(c,'M-1 289L74 312L165 318L75 324L197 333L99 344L162 348H-1M802 304L712 322L663 347L755 353L698 364H802',navy)
  for(let j=0;j<90;j++) {
    const x=r(0,780),y=r(270,378)
    cut(c,j%3?pine:butter,x,y,Math.min(746-x,r(35,160)),0,r(.8,1.8))
  }
  for(const [x,y,s] of [[344,396,.51],[279,466,.87],[181,375,.69],[722,454,1.21],[646,501,.66],[107,512,1.4]]) {
    oval(c,pine,x,y+4,68*s,12*s)
    oval(c,jade,x,y,68*s,12*s)
    cut(c,mint,x-55*s,y-5,89*s,-4,3,-5)
  }
  for(const x of [458,518]) {
    for(let j=0;j<6;j++)cut(c,navy,x+r(-34,8),502+7*j,r(15,62),0,5)
    cut(c,paper,x-45,501,86,0,2,4)
  }
  egret(c)
  // Two dragonfly wings catch the last light.
  place(c,227,204,-.34)
  for(const d of [-1,1]) {
    cut(c,paper,-5,0,-35,17*d,9,7)
    cut(c,paper,0,0,30,20*d,8,-6)
  }
  cut(c,navy,-32,1,45,0,6)
  oval(c,navy,12,1,5)
  c.restore()
  star(c,185,214,8,paper)
  path(c,'M0 342Q66 393 211 562L337 579H0M810 474Q719 488 597 578H805',navy)
  for(const [x,y,a,s] of [[16,554,-1.57,1.8],[82,530,-.93,1.9],[103,548,-.49,2.1],[188,592,-.23,1.84],[829,552,3.65,1.63],[798,536,2.97,1.54]]) {
    leaf(c,x,y,a,s,jade,mint)
  }
  magnolia(c,229,553,.58,-.12)
  magnolia(c,103,442,.99,.28)
  magnolia(c,772,562,.65,-.24)
}

export function mississippi(c) {
  plate(c,bayou)
}

function palmetto(c,x,y,s,angle) {
  place(c,x,y,angle,s)
  path(c,'M-26 0Q2 -151 -4 -281L15 -285Q23 -131 20 0Z',navy)
  path(c,'M-22 0L-10 -36L-15 -31Q7 -188 0 -269L8 -270L2 -110L-8 -116L-4 -98L0 -104L-2 -48L-12 0Z',pine)
  for(let j=0;j<22;j++) {
    const y=-j*12
    cut(c,j%3?jade:butter,-17+j*.95,y,24-j*.37,-14,4,-2)
    cut(c,'#bc7045',15,y-8,-13,-11,3)
  }
  // The blades fold in fans along the bowed stems of the palmetto.
  const r=random(814)
  for(const [a,h] of [[-2.34,116],[1.98,108],[-.15,174],[.49,146],[1.38,154],[-1.48,142],[-.88,174],[2.48,94],[-1.87,137],[1,175],[.21,141],[-.61,131],[1.65,141],[-1.19,158],[-2.58,95],[2.17,103],[-1.56,93],[.28,91],[1.68,81],[-.81,76],[2.5,57],[-2.8,65]]) {
    const d=Math.sign(a)
    place(c,3,-254,a,d*h/167,h/167)
    const col=r()>.55?navy:pine
    cut(c,navy,0,0,0,-97,11,-20)
    cut(c,jade,2,-4,3,-77,2,-12)
    shape(c,col,[0,-66,-32,-105,-24,-114,4,-122,36,-108,46,-97,18,-80])
    for(let j=-5;j<=6;j++) {
      const x=j*10,y=-161+.019*x*x+r(-29,8)
      const droop=r(6,24),side=Math.sign(j)
      const u=x+side*droop
      shape(c,col,[-2,-65,x-8,y+35,x,y,x+4,y+28,u,y+32,u+side*5,y+droop+37,x+7,y+38,11,-81])
      cut(c,j%3?jade:mint,2,-72,x-5,y+78,r(1,3),-9)
    }
    c.restore()
  }
  for(let j=0;j<28;j++) {
    const a=2.4*j
    cut(c,j%2?navy:pine,5,-256,r(31,56)*Math.sin(a),r(28,59)*Math.cos(a),r(7,16),-7)
  }
  for(let j=0;j<21;j++) {
    const a=j*.84,r=4*Math.sqrt(j)
    oval(c,j%4?navy:'#9d5c31',5+Math.sin(a)*r,-249+Math.cos(a)*r,4,5)
  }
  c.restore()
}

function shrimpBoat(c) {
  const red='#c9352b', gold='#f29c40'
  // The two raised trawling outriggers have separate lead lines.
  for(const [x,y] of [[23,170],[407,140]]) {
    line(c,navy,6,[224,294,x,y])
    line(c,navy,2.5,[225,98,x,y,225,151,x,y,226,272])
    line(c,paper,2.5,[222,289,x+2,y-3])
    oval(c,navy,x,y,6)
    for(let i=0;i<5;i++) {
      const side=x<200?1:-1
      cut(c,pine,x+i*8*side,y+i*6,16*side-i*5*side,94-i*6,4,-1)
    }
    line(c,navy,2,[x+8,y+12,x+10,y+66,x+18,y+92])
    oval(c,red,x+(x<200?16:-16),y+93,7,9)
  }
  rect(c,navy,221,93,10,206)
  rect(c,butter,222,94,3,186)
  line(c,navy,4,[183,148,273,148,226,176,185,148])
  line(c,navy,3,[56,288,226,93,368,253])
  shape(c,red,[226,93,175,101,126,99,159,113,148,123,202,117,226,112])
  cut(c,paper,164,109,59,-10,4,5)
  star(c,190,110,7,paper)
  rect(c,navy,108,257,18,41)
  rect(c,red,105,251,23,12)
  for(let j=0;j<4;j++) {
    const x=137+j*18
    oval(c,navy,x,282,14,19)
    oval(c,j%2?gold:red,x,282,10,15)
    line(c,paper,3,[x-6,271,x-7,290])
  }
  rect(c,navy,251,204,23,81)
  rect(c,red,250,210,25,24)
  shape(c,navy,[230,300,230,269,268,269,268,226,365,226,358,273,382,273,382,305])
  shape(c,paper,[237,302,237,272,273,272,273,229,360,229,353,267,377,275,377,302])
  for(let i=0;i<4;i++) {
    const x=277+i*20
    shape(c,pine,[x,235,x+16,235,x+13,256,x,256])
    cut(c,jade,x+1,248,12,-12,5)
    oval(c,navy,x+2,285,7)
    oval(c,butter,x,283,3)
  }
  line(c,navy,9,[261,226,372,226])
  line(c,coral,6,[262,222,374,222])
  line(c,navy,3,[292,224,296,182,301,223,322,219,324,200])
  line(c,navy,3,[284,195,310,195])
  line(c,red,5,[264,264,354,264])
  for(let j=0;j<3;j++)cut(c,gold,329,266+j*1.8,22,0,1)
  // Break in the high rail above the bow gives the lookout room.
  line(c,navy,3,[64,299,64,279,221,279])
  for(let k=0;k<8;k++)line(c,navy,2.5,[65+k*20,279,65+k*20,310])
  path(c,'M46 291Q301 313 491 281Q473 333 419 358H79Z',red,navy,6)
  path(c,'M52 295Q247 313 487 285L471 310Q309 333 65 319Z',paper)
  path(c,'M67 331Q301 350 462 320L433 350Q278 369 80 355Z',navy)
  cut(c,coral,115,345,311,-6,5,12)
  for(const x of [103,208,378]) {
    oval(c,navy,x,316,17)
    oval(c,jade,x,316,9)
    oval(c,navy,x,316,6)
    cut(c,butter,x-14,309,24,-4,3,-8)
  }
  oval(c,navy,446,302,5)
  cut(c,paper,38,358,418,1,9,-8)
}

function marsh(c) {
  const r=random(9512)
  sky(c,318,713,['#247f89','#69c3b6','#fae6ac'])
  disk(c,536,197,117,'#ff844a',butter)
  path(c,'M0 132L102 112L151 115L223 104L102 129L42 132L153 139L0 143M297 165L489 141L583 153L677 150L742 158L522 165L446 161L480 170Z',paper)
  for(const [x,y,a,s] of [[324,65,-.1,.89],[379,76,.14,.49],[361,43,-.31,.54],[45,65,.26,.79]])gull(c,x,y,a,s,navy)
  // A few spires mark the city beyond the salt grass.
  for(let j=0;j<68;j++) {
    const x=r(-4,806),y=r(251,269),w=r(6,24)
    if(x>391&&x<456)continue
    rect(c,j%3===0?pine:jade,x,y,w,38)
    shape(c,pine,[x,y,x+w*.5,y-5,x+w,y])
  }
  for(const [x,y] of [[80,216],[153,209],[475,194],[527,218],[721,206]]) {
    shape(c,pine,[x-17,286,x-15,244,x-6,241,x-6,230,x,y,x+6,230,x+6,252,x+21,266,x+21,286])
    cut(c,paper,x-3,241,3,y-241,2)
  }
  rect(c,wash(c,280,570,'#68bfa8','#208782','#145969'),0,275,800,300)
  for(let k=0;k<171;k++) {
    const y=r(281,566)
    cut(c,k%3===0?paper:pine,r(-40,788),y,r(9,127),0,r(1,3))
    if(k<54)cut(c,butter,r(436,601),y,r(12,92),0,r(1,4))
  }
  path(c,'M0 360L362 359L423 370L289 374L403 382L332 389L39 380Z',pine)
  for(let j=0;j<57;j++)cut(c,j%3?coral:paper,r(59,388),r(358,385),r(15,82),0,3)
  path(c,'M800 299L655 291L489 301L607 324L549 331L797 341M0 386L178 373L309 393L468 400L272 424L101 419L229 430L0 448M800 367L583 368L520 385L697 400L500 424L471 442L801 431M0 488L258 463L470 479L330 504L0 515',jade)
  for(const [x,y,w] of [[0,392,412],[0,487,315],[494,428,320],[522,380,263],[535,304,284]]) {
    for(let j=0;j<163;j++) {
      const u=r(x,x+w),v=y+r(-9,11)+Math.sin(u*.034)*7
      cut(c,j%4?butter:pine,u,v,r(-11,5),r(-22,-3),r(1.5,4),r(-4,5))
      if(j%3===0)cut(c,pine,u,v+7,65,0,4)
      if(j%4===0)cut(c,mint,u,v+12,-62,1,2)
    }
  }
  for(let j=0;j<88;j++) {
    const y=r(291,526)
    cut(c,j%3?pine:mint,r(-40,730),y,r(39,173),0,r(.7,2))
  }
  shrimpBoat(c)
  path(c,'M0 477L154 512L271 571H0M804 375L711 407L567 482L461 512L354 579H805',navy)
  palmetto(c,707,468,1.06,-.13)
  for(let k=0;k<233;k++) {
    const x=r(-3,836),y=x<314?500+x*.36:593-(x-376)*.42
    const h=r(18,90)
    cut(c,k%3?pine:jade,x,y+19,r(-41,40),-h,6,-13)
    if(y<511)cut(c,pine,x+27,y+125,8,-67,11,-19)
    if(k%2)cut(c,k%5?butter:coral,x,y,r(-24,14),-h*.87,3,-12)
    if(k%4===0)cut(c,jade,x,y+45,31,-43,7,-8)
  }
}

export function carolina(c) {
  plate(c,marsh)
}
