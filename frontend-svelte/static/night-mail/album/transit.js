import { indiana } from './indiana.js'
import { plate, navy, gold, ivory, red } from './transit-print.js'
import { taxi, elevated, streetcar } from './transit-city.js'
import { runabout, paddle, ferry } from './transit-water.js'

// A home-built biplane banks above the Outer Banks.
function firstFlight(c){
  const p=plate(c,762,'#165065','#388b98','#f3ac77','#ffe49b')
  const {r,tone,box,dot,pen,poly,mark,fill,gleam,glow,rays,bird}=p
  const bronze='#8b4526', linen='#fff1c3', sand='#efa53f', pine='#224538'
  rays(649,245,33,'#ffeab923')
  dot(tone(133,306,linen,'#ffc26e'),649,246,105)
  glow(649,316,225,.7)
  for(let i=0;i<44;i++){
    const x=r(-226,703),y=r(92,364)
    poly('#ffdeb990',x,y,x+r(120,378),y-51,x+85,y-7)
  }
  fill('M0 114L51 94Q54 62 83 71Q104 16 141 59Q178 48 192 79L338 67Z',linen)
  fill('M598 54Q636 31 658 44Q677 7 711 35Q769 7 805 12V61L747 71Z','#ffd990')
  bird(39,163,33);bird(80,143,20);bird(741,126,40)
  // Low islands and one striped light.
  box(tone(337,570,'#4fa095','#1f6373',navy),0,336,800,234)
  for(let i=0;i<244;i++)box(i%2?'#9fdfbc':linen,r(-58,790),r(336,465),r(6,79),r(.5,3))
  fill('M0 349Q125 295 218 346L305 352L0 366Z',pine)
  c.save();c.translate(-39,0)
  fill('M100 323L112 268H124L135 323Z',ivory,navy,2)
  for(const y of [279,300])poly(navy,109-(y-279)*.23,y-4,127+(y-279)*.2,y+4,129+(y-279)*.2,y+14,107-(y-279)*.23,y+6)
  box(navy,105,264,26,6);box(navy,110,253,16,12)
  poly(red,106,254,118,244,131,254)
  gleam(118,259,9)
  c.restore()
  for(const x of [20,110]){
    box(ivory,x,314,42,21)
    poly(red,x-9,316,x+4,302,x+27,302,x+44,317)
    for(let j=0;j<3;j++)box(navy,x+5+11*j,320,5,11)
  }
  // Silk over spars. Each rib follows the taper to the far tip.
  const wing=(y)=>{
    const edge='M121 159Q131 143 165 144L581 58Q657 45 697 94Q694 104 668 106L265 206Q171 223 121 180Z'
    c.save();c.translate(22,y)
    fill(edge,tone(68,225,y<0?linen:'#fabb45','#efb052','#c87535'),navy,5)
    for(let j=0;j<14;j++){
      const x=154+j*32,v=149-j*6.46
      pen(bronze,2,x,v,x+92-j*1.7,v+55-j*.9)
      pen('#fff6bf',1.5,x+5,v-1,x+96-j*1.7,v+53-j*.9)
    }
    mark('M136 154L580 62Q641 50 675 77',ivory,2.5)
    mark('M130 176Q180 210 247 201L683 97',red,6)
    c.restore()
  }
  // Tailplane and tapered wooden body.
  fill('M128 239Q67 136 147 181L233 222L402 178L473 187L499 247Q417 277 128 239Z',
    tone(169,260,red,'#ff9324','#e86123',bronze),navy,4)
  mark('M126 228L392 234',linen,6)
  fill('M83 234L164 214L238 220L131 246Q89 248 83 234Z',linen,navy)
  wing(97)
  for(const x of [213,327,474,628]){
    const y=x<250?175:175-.244*(x-285)
    pen(navy,6,x,y-12,x+4,y+123)
    pen(ivory,1.8,x+1,y,x+7,y+121)
    pen(navy,3,x-49,y-31,x-45,y+77)
    if(x<600){
      pen(navy,1.9,x,y-10,x+134,y+84)
      pen(navy,1.6,x+3,y+121,x+131,y-48)
    }
  }
  fill('M241 222L409 174Q441 170 484 189L491 244Q425 278 241 222Z',
    tone(175,262,gold,red,'#8a241c'),navy,4)
  mark('M246 221Q362 236 461 208',ivory,5)
  dot(navy,364,191,36,10,-.18)
  dot(navy,368,176,11,14)
  pen(navy,11,369,182,380,193)
  fill('M360 178Q301 157 270 196L359 186Z',red)
  pen(ivory,2,369,174,378,172)
  for(let i=0;i<8;i++)pen(bronze,3,377+7*i,227,380+7*i,239)
  mark('M293 213L389 193L427 184',gold,2)
  wing(-29)
  fill('M619 29L664 68L682 63L640 27Z',red)
  mark('M617 31L664 69',bronze,2)
  gleam(176,118,10)
  // Spatted landing gear, rotary engine and propeller.
  for(const x of [359,436]){
    pen(navy,6,x-47,271,x,324,x+31,252)
    dot(navy,x,320,19,24,-.2)
    dot(sand,x+1,320,10,13,-.2)
    dot(navy,x+2,320,5)
  }
  dot(navy,475,215,36,41,-.2)
  for(let i=0;i<10;i++){
    const a=i*Math.PI/5
    pen('#77a8aa',7,479,215,475+26*Math.cos(a),215+31*Math.sin(a))
  }
  dot(bronze,487,215,18)
  mark('M418 221Q419 168 480 147M574 207Q580 264 522 276','#fffac5a2',2.8)
  fill('M492 218Q520 102 537 132Q547 147 505 218Q476 340 458 319Q449 295 492 218Z',bronze,navy,2.5)
  mark('M462 315L495 217L533 137',sand,3)
  dot(gold,501,217,14)
  gleam(504,213,12)
  poly(navy,702,366,759,366,747,374,713,374)
  poly(ivory,730,364,707,364,730,308)
  poly(red,735,364,735,313,752,364)
  // Wind-built sand, marram grass and a satchel on the crest.
  fill('M0 395Q93 445 240 403Q470 348 626 409Q726 454 800 408V576H0Z',sand)
  fill('M0 371Q160 426 378 480Q458 508 800 370V570H0Z',linen)
  fill('M0 425Q226 461 322 570H0ZM290 570Q640 462 800 473V570Z','#da832d')
  for(let j=0;j<45;j++){
    const x=r(66,399),y=r(472,572)
    pen('#8f442962',r(.6,2),x,y,x+88,y+16)
  }
  for(let j=0;j<58;j++){
    const x=r(-70,179),y=r(353,531)
    mark('M'+x+' 585Q'+(x+22)+' 428 '+(x+95)+' '+y,j%3?pine:bronze,r(2,5))
    dot(j%2?bronze:sand,x+105,y-3,24,4,-.3)
  }
  dot('#9a44267a',608,532,159,13)
  mark('M580 508Q488 509 509 429Q528 374 565 418Q625 476 683 508',navy,13)
  mark('M580 508Q488 509 509 429Q528 374 565 418Q625 476 683 508',bronze,7)
  fill('M552 524L563 459Q591 420 668 443L687 523Z',bronze,navy,5)
  fill('M570 482L576 442Q614 411 668 442L672 486Z',sand,navy)
  fill('M550 475L686 478L695 531L552 535Z',red,navy,5)
  for(let j=0;j<6;j++)pen(ivory,6,561+j*20,480,569+j*20,491)
  box(bronze,612,477,20,48);box(gold,611,501,24,13)
  for(let i=0;i<15;i++)pen(gold,1.2,558+i*9,527,563+i*9,527)
  pen(navy,2,618,507,628,507)
  p.finish()
}

// Down from the Alleghenies, with the last leaves falling.
function steam(c){
  const p=plate(c,278,'#205260','#76ac94','#ffde85','#eda345')
  const {r,tone,box,dot,pen,poly,fill,mark,glow,gleam,clip}=p
  const pine='#103735', steel='#517975', rust='#822b20', coal='#121b24'
  fill('M0 149L114 90L207 138L308 99L535 204L680 161L824 72V374H0Z','#40746c')
  fill('M0 221Q213 121 418 232Q584 227 736 120L800 103V409H0Z',pine)
  for(let i=0;i<270;i++){
    const x=r(0,809),y=181+54*Math.sin(x/192)-r(0,42)
    poly(pine,x-9,y+68,x,y,x+7,y+62)
  }
  for(let i=0;i<126;i++){
    const x=r(-35,821), y=225+57*Math.sin(x/148)-r(0,46)
    const autumn=[red,gold,'#d16428',rust,'#ff9a28'][i%5]
    for(let j=0;j<14;j++)dot(autumn,x+r(-24,24),y+r(-20,19),r(2,13))
  }
  pen(navy,8,65,145,68,361)
  for(const y of [160,181]){
    pen(navy,7,35,y,97,y)
    for(const x of [45,77]){
      dot(steel,x,y-6,5)
      mark('M-36 '+(y+4)+'Q10 '+(y+10)+' '+x+' '+(y-5)+'q49 36 120 45',navy,2)
    }
  }
  box(pine,0,326,800,244)
  // Stone arches below the rails.
  const track=x=>531-.222*x+.000068*x*x
  box(tone(405,572,'#567c77',pine,'#0c3541'),0,393,800,177)
  for(let i=0;i<64;i++)box(steel,r(430,790),r(513,570),r(6,83),1.5)
  for(let x=87;x<930;x+=174){
    const y=track(x)
    fill('M'+(x-87)+' '+(y+14)+'l174 -29v168h-24v-35q-63 -157 -126 0v35h-24Z','#783921')
    for(let j=0;j<14;j++){
      const a=(j+.5)*Math.PI/14
      pen(j%3?'#ab5b32':'#cf8143',11,x+67*Math.cos(a),y+116-77*Math.sin(a),x+79*Math.cos(a),y+115-101*Math.sin(a))
    }
  }
  mark('M-7 546Q400 452 807 409',coal,37)
  for(let i=0;i<20;i++){
    const x=i*43,y=track(x)
    pen('#8f502c',9,x-17,y-4,x+18,y+17)
  }
  mark('M-7 532Q400 439 807 397',steel,8)
  mark('M-7 550Q400 457 807 415',coal,8)
  mark('M-7 547Q400 454 807 412',gold,3)
  // Backlit steam against the slopes.
  for(let i=0;i<67;i++){
    const t=r(),x=232+t*564,y=60+Math.cos(t*7)*25+r(-17,32)
    dot(i%2?'#b8cbb2':'#eac792',x,y,32+r(0,39),24+r(0,23))
  }
  fill('M235 131Q168 89 221 50Q221 22 267 24Q280 -5 323 16Q344 -4 389 12L544 -17Q663 -12 674 14Q716 -4 748 24Q804 9 825 66Q775 106 717 63Q672 99 636 60Q575 102 526 74Q456 96 401 77Q379 121 347 99Q329 157 275 127Z','#ffe1ac')
  mark('M238 53Q294 19 335 47Q371 14 450 42M441 36Q491 13 518 30Q562 -6 607 35',ivory,7)
  fill('M204 126Q187 112 195 85Q197 64 221 49Q228 88 304 111L261 129Z','#ffe1ac')
  mark('M221 64Q252 111 284 85Q336 115 372 81M585 71Q617 79 636 48Q708 61 717 38','#d59765',6)
  // Amber coach windows.
  fill('M513 229Q657 203 820 257L819 365Q707 372 513 407Z',rust,coal,5)
  fill('M505 248V225Q635 187 811 246V268Q682 227 505 248Z',pine,coal,5)
  mark('M513 239Q631 215 803 257',gold,4)
  for(const x of [515,578,646,707,761]){
    const y=247+Math.max(0,x-633)*.131,w=x>675?44:58
    box(coal,x,y,w+5,69)
    box(tone(y,y+60,gold,ivory),x+4,y+3,w-3,60)
    if(x!==578){
      dot(rust,x+25,y+48,10)
      dot(rust,x+25,y+62,17,9)
      pen(steel,2,x+8,y+12,x+w-7,y+12)
    }
  }
  mark('M523 330L801 341M522 380L800 356',gold,3)
  fill('M539 387L800 359V382L539 414Z',coal)
  for(let x=558;x<825;x+=56){
    const y=track(x)-21
    dot(coal,x,y,17,21);dot(steel,x,y,9,12)
  }

  // Cab, chimney, bell and long boiler.
  fill('M415 184H548L554 378L417 395Z',tone(187,362,red,rust,coal),coal,6)
  fill('M393 186L410 165L543 168L565 187Z',pine,coal,5)
  pen(gold,3,404,184,550,185)
  for(const x of [437,488]){
    box(coal,x,201,45,85)
    box(gold,x+4,206,36,73)
    pen(rust,4,x+5,222,x+38,222)
  }
  dot(coal,506,252,12);dot(coal,505,273,19,12)
  pen(coal,5,491,245,524,245);pen(ivory,2,497,241,514,241)
  for(const x of [364,425]){
    dot(gold,x,219,26,38)
    box('#9c582d',x-25,213,50,47)
  }
  pen(coal,8,298,209,298,154,340,154,340,199)
  fill('M297 192Q308 184 307 164Q316 149 329 164Q329 185 340 192Z',gold,navy)
  dot(gold,318,196,5)
  fill('M216 218L217 174L196 130L259 123L257 169L267 227Z',tone(130,207,steel,navy,pine),coal,5)
  pen(coal,17,192,129,269,124)
  pen(gold,4,191,126,270,121)
  pen(gold,6,215,174,258,170)
  const boiler='M171 205Q303 183 442 222Q493 256 468 366L174 417Z'
  fill(boiler,tone(198,413,'#afac78',steel,pine,coal,navy),navy,6)
  clip(boiler,()=>{
    for(const x of [241,305,370,432]){
      const d='M'+x+' 196q61 55 26 206'
      mark(d,coal,10);mark(d,gold,3)
    }
    for(let i=0;i<14;i++)pen('#a3e0c025',2,173,208+i*3,517,222+i*3)
    pen(navy,11,254,277,477,274)
    pen(ivory,2,244,271,477,268)
  })
  mark('M309 306L446 302L467 318L534 302','#0c1524',13)
  mark('M309 304L446 300L467 316L534 300',steel,5)
  pen(coal,24,228,382,555,339)
  pen(red,13,231,379,556,336)
  pen(gold,3,229,373,554,330)
  for(let x=297;x<542;x+=17)dot(ivory,x,375-(x-263)*.137,1.8)
  // Wheels, coupling rod and a fluted pilot.
  for(const [x,y,z] of [[338,414,52],[435,402,46],[520,397,39]]){
    dot(coal,x,y,z*.83,z)
    dot(gold,x,y,z*.72,z*.92)
    dot(rust,x,y,z*.66,z*.85)
    for(let i=0;i<16;i++){
      const a=i*Math.PI/8
      pen(coal,5,x,y,x+z*.6*Math.cos(a),y+z*.8*Math.sin(a))
    }
    dot(gold,x,y,12)
  }
  pen(coal,16,267,445,341,427,519,402)
  pen(steel,10,267,445,341,427,519,402)
  pen(ivory,2.5,267,441,341,423,519,398)
  for(const x of [339,436,521])dot(gold,x,426-(x-339)*.144,7)
  fill('M115 397L282 410L330 465L87 526L53 512Z',coal,navy)
  for(let i=0;i<13;i++)pen(red,10,107+14*i,410,59+21*i,512-i*4)
  pen(red,13,57,517,322,463)
  pen(gold,3,58,511,323,457)
  for(const [rx,ry,col] of [[118,118,coal],[111,113,gold],[105,109,navy],[94,97,steel],[89,92,coal]])dot(col,195,317,rx,ry)
  for(let i=0;i<24;i++){
    const a=i*Math.PI/12
    dot('#c69746',195+99*Math.cos(a),317+101*Math.sin(a),3)
  }
  mark('M137 300Q192 278 252 300M149 371Q194 402 244 371',steel,2.5)
  dot(red,195,343,32);dot(gold,195,343,21)
  gleam(195,343,16)
  pen(steel,9,119,365,169,353);pen(steel,9,220,352,272,359)
  dot(coal,192,243,53);dot(gold,192,243,44);dot(ivory,192,243,34)
  poly('#ffd96f57',175,217,210,275,0,407,0,254)
  glow(191,244,119,.99)
  gleam(192,243,42)
  for(let i=0;i<68;i++){
    const x=r(0,820),y=r(408,606)
    if(x<104||x>500||y>522)dot([gold,rust,red][i%3],x,y,r(2,16),r(1,5),r(-1,1))
  }
  // A canopy at the near edge makes the wind visible.
  fill('M-12 14Q53 3 159 65Q58 36 18 46L85 94L-8 56Z',coal)
  const leaf=(x,y,sz,a,col)=>{
    c.save();c.translate(x,y);c.rotate(a);c.scale(sz,sz)
    fill('M0 18L-4 10L-18 3L-14 -4L-15 -10L-5 -6L0 -20L6 -6L17 -11L14 -4L18 3L5 8Z',col)
    pen('#6a301d',1,0,-13,0,15)
    c.restore()
  }
  for(let i=0;i<50;i++)leaf(r(-32,156),r(-6,70),r(.25,1.2),r(-1,1),[gold,red,rust][i%3])
  for(const [x,y,a] of [[165,103,.88],[771,333,.53],[611,502,-1],[50,424,-.55],[437,528,.65]])leaf(x,y,1.1,a,red)
  gleam(119,245,8)
  gleam(268,127,11)
  p.finish()
}

export const transit = {
  IN: {
    draw: indiana, x: 407, y: 208, printed: true,
    name: 'A Whisker Ahead',
    alt: 'A scarlet open-wheel racer flies past the checkered flag at sunset.',
    hint: 'What did the driver see behind him?',
    note: 'I won by a whisker, going backwards in the mirror.'
  },
  NY: {
    draw: taxi, x: 514, y: 268,
    name: 'After the Cloudburst',
    alt: 'A yellow cab cuts through the lights of a rainy Manhattan avenue.',
    hint: 'Somebody hailed that cab.',
    note: 'I asked for the long way so I could count the lights.'
  },
  IL: {
    draw: elevated, x: 676, y: 170,
    name: 'Above the Sails',
    alt: 'A silver Chicago train crosses red girders high above three sailboats.',
    hint: 'The motorman has company.',
    note: 'I saw a sailboat go right under my seat.'
  },
  MI: {
    draw: runabout, x: 616, y: 321,
    name: 'Varnish and Spray',
    alt: 'A mahogany speedboat skips past the towers of the Mackinac Bridge.',
    hint: 'Round, striped and ready to float.',
    note: 'I counted six waves before one counted me.'
  },
  LA: {
    draw: streetcar, x: 683, y: 210,
    name: 'A Nickel Serenade',
    alt: 'A cornet player greets a green New Orleans streetcar under a full moon.',
    hint: 'The best seats are upstairs.',
    note: 'I sang the high part from a balcony.'
  },
  NC: {
    draw: firstFlight, x: 625, y: 456,
    name: 'Over the Dunes',
    alt: 'A fabric-winged biplane banks above an Outer Banks beach and striped lighthouse.',
    hint: 'Check the mailbag on the sand.',
    note: 'I packed a tailwind for the trip home.'
  },
  PA: {
    draw: steam, x: 610, y: 277,
    name: 'The October Limited',
    alt: 'A steam locomotive rounds a stone viaduct through the autumn Alleghenies.',
    hint: 'Try the first coach behind the engine.',
    note: 'I pressed a red leaf between two timetables.'
  },
  MO: {
    draw: paddle, x: 107, y: 446,
    name: 'Palace Afloat',
    alt: 'A red paddlewheel churns the Mississippi below the Gateway Arch.',
    hint: 'Which end of the rope stays ashore?',
    note: 'I kept the rope company until the boat came back.'
  },
  WA: {
    draw: ferry, x: 536, y: 362,
    name: 'When Rainier Wakes',
    alt: 'Two orcas surface beside a car ferry beneath a pink mountain summit.',
    hint: 'One passenger brought a house on wheels.',
    note: 'I saw two fins and waved my tail back.'
  }
}
