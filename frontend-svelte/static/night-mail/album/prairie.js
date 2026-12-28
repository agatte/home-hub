import { line, oval, path, random, rect, shape, star, wash } from '../ink.js'

const blue='#132746', navy='#091c39', frost='#bcefeb', ice='#f7f8e6'
function aurora(c,r) {
  rect(c,wash(c,0,387,'#0f183e','#154e6e','#57b9bb','#f6d789'),0,0,800,570)
  for(let i=0;i<173;i++)oval(c,i%6===0?ice:frost,r(0,800),r(0,284),r(.24,1.63))
  for(let i=0;i<3;i++){
    c.save()
    c.globalAlpha=[.59,.61,.94][i]
    const shade=i===1?'#b792eb':'#47ffc7'
    const ribbon=[]
    for(let x=-90;x<900;x+=2.72){
      const y=38+49*i+42*Math.sin(x/168-2*i)+27*Math.sin(x/57-i)+14*Math.sin(x/34+i)
      const s=r(.38,1)*(1.42+.52*Math.sin(x/93+i))
      const h=r(73,162)*s
      const pen=wash(c,y-h,y,shade+'00',shade+'4d',shade)
      line(c,pen,r(.5,4),[x,y,x+(x-460)*s*.107,y-h])
      ribbon.push(x,y)
    }
    line(c,shade,2,ribbon)
    c.restore()
  }
  for(const [x,y,s] of [[385,191,10],[560,63,6],[137,72,7],[722,41,5],[403,24,4]])star(c,x,y,s,ice)
}
function elevator(c) {
  // A cluster of corrugated bins and one white prairie sentinel.
  for(const [x,h] of [[537,67],[716,71],[487,49],[578,92],[668,86]]){
    const y=363-h
    rect(c,'#356389',x,y,63,h)
    rect(c,'#19416a',x+36,y,29,h)
    shape(c,blue,[x-4,y,x+32,y-27,x+68,y])
    shape(c,frost,[x-4,y,x+32,y-27,x+21,y-3])
    for(let j=5;j<h;j+=6)rect(c,blue,x,y+j,65,1)
    line(c,ice,2,[x,y,x,y+h])
  }
  shape(c,'#367b99',[569,361,569,230,602,210,662,209,683,227,683,361])
  shape(c,ice,[573,234,604,214,666,212,686,228,670,219,608,220])
  shape(c,blue,[626,217,668,217,685,228,685,361,626,361])
  rect(c,navy,607,187,40,166)
  rect(c,'#5ebac3',579,188,35,163)
  shape(c,blue,[573,190,599,164,631,164,653,190])
  shape(c,ice,[573,190,599,164,631,164,640,174,604,172])
  rect(c,'#277092',572,254,54,105)
  for(let k=0;k<6;k++)rect(c,'#1e567c',578+k*8,260,2,84)
  for(const x of [585,596,623,634])rect(c,'#ffcb6e',x,199,6,10)
  rect(c,'#ec914e',641,329,22,22)
  rect(c,ice,578,233,35,2)
  line(c,navy,2,[626,165,626,131])
  oval(c,'#ff6c42',626,131,3)
}
function mailbox(c) {
  const scarlet='#da413c',bright='#ff7650', ox='#601d40'
  shape(c,blue,[225,394,286,405,267,592,234,592])
  shape(c,'#3f6b8d',[225,398,249,404,244,578,227,565])
  line(c,frost,4,[234,421,232,560])
  line(c,blue,17,[247,505,334,411])
  line(c,'#5894ab',5,[249,491,330,407])
  shape(c,navy,[103,365,394,383,390,405,194,421,99,395])
  shape(c,frost,[103,360,194,392,393,375,394,392,192,412,99,386])
  path(c,'M100 367 L100 291 Q99 229 163 225 L343 232 Q403 234 402 286 L395 380 L204 399 Z',scarlet,ox,5)
  shape(c,ox,[191,332,396,312,394,380,199,397])
  shape(c,'#a22236',[192,280,397,275,397,302,192,312])
  line(c,bright,4,[199,294,391,283])
  line(c,'#ed5450',5,[202,378,393,359])
  for(let i=210;i<392;i+=13)line(c,scarlet,1.9,[i,388-(i-210)*.087,i+9,365-(i-210)*.087])
  path(c,'M99 373 L99 280 C108 203 207 212 217 286 L215 397 Z',bright,ox,5)
  path(c,'M110 363 L113 289 C116 230 200 229 205 286 L203 380 Z',navy,ox,4)
  oval(c,'#275471',160,309,36,35)
  shape(c,'#e59d58',[115,342,203,350,204,380,108,369])
  line(c,ice,5,[116,347,196,356])
  shape(c,ice,[106,355,195,364,225,381,124,380])
  shape(c,'#76b0bf',[118,358,161,373,190,364,161,369])
  path(c,'M108 368 L210 386 Q210 429 161 440 Q99 447 98 406 Z','#891e37',ox,7)
  path(c,'M109 394 Q111 443 165 430 Q201 419 204 401 Q192 429 169 434 Q110 447 109 394',bright)
  path(c,'M93 277 C88 246 124 215 171 214 Q228 214 294 219 Q383 216 399 249 Q394 263 361 254 Q341 249 334 257 Q310 272 282 257 Q264 255 263 273 Q261 295 255 273 Q253 257 225 263 Q201 264 182 245 Q128 223 93 277',frost)
  path(c,'M93 269 Q103 204 192 212 L309 214 Q372 211 392 238 L234 242 L196 230 Q134 212 93 269',ice)
  shape(c,ox,[312,315,311,156,367,150,370,190,328,192,329,318])
  shape(c,'#f64835',[309,309,309,150,364,146,364,182,322,185,323,310])
  line(c,'#ffb85d',3,[313,294,313,154,360,150])
  oval(c,ox,318,312,16)
  oval(c,bright,317,309,12)
  oval(c,ice,317,309,4)
}
export function dakota(c) {
  const r=random(571)
  aurora(c,r)
  elevator(c)
  for(let x=-12;x<833;x+=6){
    const y=369-6*Math.cos(x/58),h=r(9,45)*(x<465?.97:.52)
    shape(c,blue,[x-12,y,x,y-h,x+4,y-h*.63,x+12,y])
  }
  path(c,'M-40 352 Q159 331 378 356 T810 352 L810 580 L-30 580Z',frost)
  path(c,'M-5 400 Q235 359 470 372 Q721 384 821 355 L850 590 L-10 590Z',ice)
  path(c,'M531 357 C610 373 768 374 732 409 C681 446 402 461 265 567 L266 602 L596 581 C593 507 821 444 788 401 Q784 375 531 357','#62a2bc')
  path(c,'M800 395 Q792 473 541 583 H412 Q536 512 609 484 Q769 437 800 395','#366b95')
  path(c,'M755 403 Q742 424 689 437 Q663 452 532 491 Q590 470 634 451',ice)
  for(let i=0;i<31;i++)rect(c,'#4f91ae',r(12,533),r(394,546),r(2,57),r(.5,1.61))
  let last=''
  for(const [x,y,k] of [[490,379,.18],[550,413,.29],[668,475,.62],[788,558,1.29]]){
    const top=y-222*k
    if(last)path(c,'M'+last+' Q'+(x-k*88)+' '+(top+39*k)+' '+x+' '+top,null,blue,2)
    line(c,blue,13*k,[x,top,x-8*k,y])
    line(c,blue,6*k,[x-37*k,top+16*k,x+35*k,top+16*k])
    last=x+' '+top
  }
  path(c,'M230 542 L87 571 L-10 582 L-30 562 L97 548 L-20 496 L244 506 L388 505','#669db5')
  mailbox(c)
  path(c,'M-10 500 Q42 492 114 528 L219 550 Q329 526 399 563 L415 580 L-5 590Z',ice)
  path(c,'M495 586 Q646 536 824 483 L816 585Z',frost)
  for(let i=0;i<20;i++){
    const x=i<9?r(0,145):r(650,800),y=x<400?556:568-(x-650)/3,h=r(12,54)
    line(c,blue,2,[x,y,x+16,y-h])
    line(c,blue,3,[x+14,y-h+6,x+21,y-h-10])
  }
}

const rust='#b53831', plum='#4e2543', yellow='#ffcc60', milk='#fff2c6'
function crane(c,x,y,s,fold) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  // Paired trailing legs, the primary feathers and long outstretched neck.
  line(c,plum,5,[-62,7,-173,18,-265,31,-278,37])
  line(c,plum,5,[-52,10,-195,28,-239,43,-257,43])
  path(c,'M-32 -4 Q-126 -33 -156 -133 Q-86 -76 -48 -96 Q23 -130 44 0',plum)
  path(c,'M-61 3 L-164 -42 L-130 -43 L-145 -61 L-96 -46 L-139 -85 L-80 -62 L-150 -120 Q-126 -107 -75 -87 L33 -1','#693048')
  path(c,'M-86 -9 Q-92 -4 -138 9 Q-94 17 -72 16 C5 43 35 25 78 16 Q153 4 191 0 Q206 4 211 -8 Q211 -19 191 -17 Q142 -5 71 -5 Q21 -42 -86 -9Z',plum,plum,3)
  path(c,'M-85 2 Q-14 -32 58 -6 Q113 3 190 -12 L200 -5 Q117 5 78 8 Q22 27 -20 17Z','#dfa384')
  path(c,'M32 5 Q149 3 181 -11 L202 -12 Q190 -5 67 8 L14 16Z',milk)
  shape(c,plum,[207,-14,260,-14,209,-5])
  oval(c,plum,195,-10,20,10,-.14)
  path(c,'M176 -11 Q184 -25 205 -20 L214 -13 L198 -14 L182 -10',rust)
  oval(c,yellow,198,-11,2.5)
  if(fold){
    path(c,'M-74 -3 C-111 66 -186 70 -196 99 L-147 89 Q-159 97 -186 114 Q-174 118 -124 104 L-170 131 Q-121 127 -96 112 L-127 148 Q-75 133 -54 102 Q-45 124 -78 147 C0 126 64 15 33 1Z',plum)
    path(c,'M44 6 Q28 73 -74 113 L-61 91 L-94 102 L-44 52 L-120 82 L-21 10Z','#bc675a')
    path(c,'M35 10 Q-1 52 -81 85 L-21 25Z',milk)
  }else{
    path(c,'M-83 2 Q-112 -108 -158 -218 Q-124 -208 -111 -172 Q-119 -200 -138 -239 Q-109 -234 -86 -178 L-96 -245 Q-78 -233 -65 -195 Q-69 -218 -58 -242 L-43 -190 L-31 -226 Q-24 -218 -9 -176 Q34 -137 45 -17 Q-8 11 -83 2',plum)
    path(c,'M-89 -68 L-122 -158 L-93 -127 L-96 -164 L-68 -130 L-74 -172 L-42 -132 L-42 -167 Q-1 -150 31 -40 L12 -13 L-72 -4Z','#b66358')
    path(c,'M-82 -32 L-102 -119 L-76 -80 L-83 -120 L-52 -79 L-57 -118 L-17 -70 L-28 -124 L22 -61 L36 -20 L-24 -3 L-75 -6Z','#e0a984')
    path(c,'M-85 0 L-42 -24 Q3 -35 5 -78 Q12 -41 36 -30 L42 -9 Q-31 0 -85 0',milk)
    for(let j=0;j<7;j++)line(c,plum,2,[-84+j*13,-71+j*3,-58+j*11,-32+j*1.5])
  }
  c.restore()
}
export function nebraska(c) {
  const r=random(822)
  rect(c,wash(c,0,319,'#643069','#e26068','#ff9754','#ffdb85'),0,0,800,570)
  oval(c,milk,532,181,122)
  for(let i=0;i<46;i++){
    const y=r(8,310),x=r(-220,829)
    shape(c,i%3===1?'#ffe5868a':'#ef885e73',[x,y,x+r(19,80),y-4,x+r(98,352),y])
  }
  for(let i=0;i<33;i++){
    const j=(i*7)%36,x=244+15*j,y=40+Math.sin(j/6)*25+j*1.6+r(-17,13)
    line(c,plum,1.4,[x-7,y-3,x,y,x+3,y-4])
  }
  path(c,'M-20 303 C226 280 300 302 498 305 C656 314 691 286 820 287 L820 330 L-20 327Z','#db6053')
  rect(c,wash(c,317,575,'#ffda87','#f89169','#9d4460'),0,317,800,258)
  for(let i=0;i<160;i++){
    let x=r(0,800),y=r(318,570)
    rect(c,Math.abs(x-511)<r(20,175)?milk:rust,x,y,r(5,118),r(1,2))
  }
  for(let i=0;i<30;i++)oval(c,i%4?plum:rust,r(0,800),315,r(7,43),r(2,17))
  path(c,'M-10 323 Q174 327 354 343 C206 346 187 328 -10 391Z',plum)
  path(c,'M810 333 Q545 371 303 365 C427 378 723 381 810 364Z',rust)
  path(c,'M-10 392 Q358 363 579 410 C352 385 82 432 -10 410Z',plum)
  path(c,'M810 391 Q681 418 294 426 L649 436 L478 455 L820 446Z','#a63547')
  path(c,'M-10 420 L449 460 L228 454 L332 474 L-10 542Z','#85314a')
  path(c,'M-10 541 Q140 484 427 481 L196 528 L320 517 L286 580 L-10 590Z',plum)
  crane(c,572,128,.67,true)
  crane(c,274,246,.91,false)
  path(c,'M225 592 Q433 546 695 466 L824 399 L818 593Z',plum)
  for(let i=0;i<105;i++){
    const x=r(316,824),y=579-(x-300)*.35+r(15,96),h=r(36,129)
    if(x>621&&x<702)continue
    shape(c,i%4===1?'#974148':plum,[x-33,y-h,x+6,y-24,x+23,y-h*.92,x,y])
    if(i%9===0)line(c,'#381e39',5,[x-39,y-h-12,x-26,y-h+20])
  }
}
export function flight(c,t) {
  for(let k=0;k<6;k++){
    const phase=t*.98+k*2.4
    c.globalAlpha=.27+.25*Math.sin(phase)
    rect(c,milk,430+k*43+Math.sin(phase)*25,355+k*13,33,1.6)
  }
}
