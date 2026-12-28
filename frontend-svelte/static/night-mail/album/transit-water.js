import { plate, navy, gold, ivory, red } from './transit-print.js'

// Varnish, chromium and the foam on the Straits.
export function runabout(c){
  const p=plate(c,58,'#1271a7','#1cadd0','#84e3d1',ivory)
  const {r,box,dot,fill,pen,poly,mark,clip,tone,gleam,bird}=p
  const lake='#0f618a', pine='#064257', foam='#fffbd9'
  fill('M0 104Q4 97 49 93C38 49 81 52 108 62C120 26 175 28 185 63Q224 51 258 82L435 80L318 96L417 99Z',foam)
  fill('M558 82Q582 70 619 67Q602 36 654 52Q677 9 746 42Q799 17 810 42V73Z',foam)
  pen('#ade6de',3,0,115,290,102)
  bird(149,128,48);bird(180,109,27);bird(205,117,20)
  // Suspension cables climb two pale stone towers.
  for(const x of [323,594]){
    for(const dx of [-13,13]){
      pen(pine,10,x+dx,54,x+dx,222)
      pen('#ffe49a',7,x+dx,50,x+dx,222)
    }
    for(let y=60;y<205;y+=25){
      pen(pine,7,x-13,y,x+13,y)
      pen(ivory,4,x-13,y-2,x+13,y-2)
      pen(pine,2.5,x-10,y,x+10,y+24)
    }
  }
  for(const [x,y,w,h] of [[49,186,274,55],[323,55,271,55],[594,55,250,185]]){
    const mid=x===323?247:183
    for(let i=1;i<=27;i++){
      const t=i/28,q=1-t,a=x+w*t,b=q*q*y+2*t*q*mid+t*t*h
      pen(pine,1.2,a,b,a,185)
    }
    mark('M'+x+' '+y+'q'+w/2+' '+(mid-y)+' '+w+' '+(h-y),pine,4)
  }
  box(pine,0,179,800,13);box(ivory,0,179,800,4)
  for(let x=18;x<798;x+=12)pen('#7fb394',1.4,x,189,x+6,185,x+12,189)
  fill('M0 166Q47 207 180 217H0ZM605 218Q753 196 800 178V220Z',pine)
  for(let i=0;i<168;i++){
    const x=r(0,800),h=r(10,63)*(Math.abs(x-390)/342)**3
    poly(pine,x-8,220,x,218-h,x+6,220)
  }
  box(tone(219,546,'#6dd5d8',lake,'#0e355c'),0,218,800,357)
  for(let j=0;j<370;j++){
    const x=r(-70,800),y=r(217,571)
    poly(j%2?'#68e9e19c':pine,x,y,x+r(18,144),y-12,x+16,y+3)
  }
  // Mahogany is laid in long curved strakes from the stem.
  const hull='M60 216Q302 220 748 291L699 397Q199 465 60 216Z'
  fill(hull,tone(222,414,'#d97431','#8c321f','#491e26',navy),navy,6)
  clip(hull,()=>{
    for(let i=0;i<13;i++){
      const d='M62 218Q275 '+(230+24*i)+' 778 '+(305+14*i)
      mark(d,i%3?'#e88442':'#ffbb5d',2.1)
      for(let j=0;j<8;j++)box('#ffbc6144',r(102,680),r(231,412),r(12,117),1)
    }
  })
  clip(hull,()=>fill('M95 270Q267 394 707 361L696 421H95Z',navy))
  mark('M92 266Q274 404 708 365',ivory,7)
  mark('M125 300Q283 416 677 381',red,7)
  fill('M62 218Q95 198 270 208L727 264L747 295Q315 235 62 218Z',tone(205,300,'#ffbf6f','#da5825',red),navy,3)
  mark('M99 212Q339 218 724 276',ivory,2.5)
  mark('M64 218Q344 233 751 295',foam,6)
  for(let j=0;j<3;j++){
    const x=183+65*j,y=261+9*j
    dot(navy,x,y,19,15);dot(foam,x,y,16,12);dot(lake,x,y,12,10)
    dot('#8ee3df',x-5,y-4,4,3)
  }
  // Twin cockpits, a scarf and a split windscreen.
  for(const x of [389,533]){
    const y=230+(x-389)*.118
    dot(navy,x,y,60,11,.11)
    dot(navy,x+38,y-6,22,14,.2)
    dot(foam,x+38,y-6,19,11,.2)
    pen('#adaa76',2,x+39,y-15,x+42,y+3)
    dot('#723226',x-5,y-34,15,16)
    fill('M'+(x-20)+' '+(y-37)+'q14 -29 33 -8l-1 9Z',foam,navy,2)
    pen(navy,5,x-22,y-34,x,y-34)
    poly('#773325',x-16,y-34,x-24,y-29,x-11,y-27)
    pen(foam,2,x-8,y-33,x-4,y-33)
    fill('M'+(x-19)+' '+(y-2)+'l4 -21q23 -12 40 26Z',x===389?ivory:red,navy,2)
    mark('M'+(x-4)+' '+(y-17)+'l-21 14l-17 -7',navy,5)
    pen(x===389?gold:ivory,3,x-4,y-18,x-25,y-4,x-42,y-11)
    pen('#d9662c',6,x-61,y,x+57,y+10)
    pen(foam,2,x-57,y,x+54,y+9)
  }
  fill('M532 223Q572 192 647 211Q592 210 539 229Z',red,navy,2)
  fill('M264 209L304 158L351 166L377 226Z','#126f8de0',navy,4)
  pen(foam,4,273,208,307,162,349,169,374,226)
  pen('#89e7de',4,286,211,329,173,310,205)
  pen(navy,5,699,267,730,140);pen(ivory,2,702,266,732,141)
  fill('M730 143Q751 153 791 143L722 179Z',red,navy,2)
  dot(foam,731,140,6)
  pen(navy,3,103,206,110,185)
  dot(foam,110,185,5)
  mark('M407 252L494 261M159 228L360 247',navy,2)
  pen(foam,2,247,234,586,268)
  // A white and scarlet life ring.
  dot(navy,616,321,47);dot(foam,616,321,44)
  for(let j=0;j<4;j++){
    c.save();c.translate(616,321);c.rotate(j*Math.PI/2+.45)
    poly(red,-11,-43,11,-43,7,-28,-8,-28)
    c.restore()
  }
  dot(pine,616,321,29);dot('#e39b5f',616,321,26)
  // The wake curls back against the grain of the planking.
  fill('M0 313Q40 271 136 329Q300 391 495 402Q697 445 800 310V426Q689 541 377 461Q89 381 0 427Z','#60d6da')
  fill('M-6 362Q70 261 161 323Q282 411 606 399Q705 396 833 283Q787 359 727 386L795 361Q719 443 465 427Q236 413 143 343Q44 306 0 402Z',foam)
  fill('M63 419Q197 374 415 452Q563 501 800 418Q678 513 437 476Q301 427 63 419Z',foam)
  mark('M11 468Q145 399 378 481Q579 553 792 455','#38bcce',11)
  for(let i=0;i<190;i++){
    const x=r(0,800),y=412-117*((x-446)/384)**2
    dot(i%3?foam:'#35bac7',x,y+r(-24,32),r(1.5,10),r(1,4),(x-360)*-.002)
  }
  for(const [x,y] of [[96,347],[163,327],[703,423],[610,465],[750,390],[277,394]]){
    c.save();c.translate(x,y)
    fill('M-45 3Q-19 -14 -9 -8Q5 -29 19 -9Q30 -15 56 3Q19 -1 -45 3Z',foam)
    c.restore()
  }
  for(const [x,y] of [[102,214],[304,160],[377,259],[598,282],[135,466],[708,478]])gleam(x,y,11)
  p.finish()
}

// A palace on the Mississippi.
export function paddle(c){
  const p=plate(c,173,'#39204d','#c14f68','#fc7452','#ffcb71')
  const {r,box,tone,dot,mark,pen,glow,fill,poly,rays,gleam,bird}=p
  const plum='#351938', ember='#ef4830', peach='#ffb765', lilac='#bc9ab4'
  rays(221,157,38,'#ffbec721')
  dot(tone(71,210,ivory,'#ff9e44'),221,157,85)
  glow(220,179,222,.76)
  for(let i=0;i<50;i++)box('#ffe78092',r(-90,710),r(112,228),r(21,230),r(.7,3))
  for(let i=0;i<25;i++){
    const x=i*33-5,y=r(104,210)+(i>3&&i<9?42:0),w=r(28,64)
    box('#834357',x,y,w,233-y)
    box('#653453',x,y,w*.45,232-y)
    for(let j=y+7;j<227;j+=10)for(let k=x+4;k<x+w-6;k+=9)
      if(r()<.5)box(peach,k,j,3,6)
  }
  // The bright outer rim and the inner face of the arch.
  fill('M41 245C175 -55 271 -55 404 244L370 245C281 -36 163 -36 75 245Z',
    tone(20,239,ivory,lilac,plum),plum,3)
  mark('M50 241C175 -51 269 -51 392 241',ivory,4)
  mark('M57 218Q80 161 125 97','#fff6be96',2)
  mark('M400 241Q326 63 246 26',gold,2.5)
  bird(224,121,36,plum);bird(200,102,22,plum)
  gleam(136,76,10)
  for(let i=0;i<81;i++)dot(plum,i*10,r(227,245),r(11,27))
  box(tone(246,570,'#f58350','#8d3558','#502046',navy),0,247,800,323)
  for(let i=0;i<780;i++){
    const y=r(249,572),x=r(-150,800)
    box(i%3?plum:'#ff7b51a9',x,y,r(13,122),r(.6,4))
  }
  for(const x of [40,81,543,701])for(let i=0;i<25;i++){
    const y=r(386,570)
    box(i%2?peach:ember,x+r(-59,22),y,r(21,91),r(1,5))
  }
  // Red funnels with pierced, fluted crowns.
  fill('M490 114Q433 87 420 68Q374 70 349 47Q308 48 298 20Q271 13 262 -4H359Q362 27 419 26Q436 25 454 60Q510 48 501 111Z','#efa482')
  for(const x of [499,562]){
    for(let i=0;i<10;i++)dot('#ffc58b4e',x-i*17,86-i*9,9+i*4,10+i*1.8)
    box(navy,x-14,98,28,176)
    box(ember,x-10,101,9,154)
    for(const y of [108,121,157,185])box(gold,x-15,y,30,5)
    for(let j=-2;j<3;j++)pen(navy,6,x+j*6,108,x+j*10,81)
    pen(navy,6,x-19,94,x+19,94)
    pen(peach,2,x-19,90,x+19,90)
  }
  // Pilot house and mast.
  pen(navy,4,391,80,391,235)
  fill('M390 83Q351 71 330 84L390 104Z',ember,plum,2)
  fill('M329 162Q337 124 389 121Q443 121 458 162Z',ember,plum,5)
  mark('M340 144Q387 106 445 144',gold,2)
  box(plum,343,158,105,62);box(ivory,334,154,122,8)
  for(let i=0;i<5;i++)box(gold,349+i*20,168,13,34)
  pen(ivory,2,342,183,446,183)
  dot(plum,393,187,7);dot(plum,391,201,13,9)
  for(const x of [261,688]){
    pen(plum,4,x,179,x,351)
    dot(gold,x,181,6)
    fill('M'+x+' 186l-58 10l58 12Z',red)
  }
  mark('M261 177Q425 260 688 177',plum,2)
  for(let i=0;i<=29;i++){
    const t=i/29,s=1-t
    dot(ivory,261*s*s+850*s*t+688*t*t,177+166*t*s,3.6)
  }
  // Three galleries with backlit doors, a lace canopy and painted rails.
  for(let i=0;i<3;i++){
    const x=289-31*i,y=206+54*i,w=302+i*71
    box(plum,x,y,w,56)
    for(let j=x+6;j<x+w-18;j+=28){
      box(tone(y+8,y+38,red,gold),j,y+9,20,33)
      if(r()<.32)dot(plum,j+10,y+33,5,12)
      pen('#a64638',2,j+10,y+8,j+10,y+39)
      pen(ivory,4,j-3,y,j-3,y+56)
      mark('M'+(j-3)+' '+(y+24)+'q13 -34 27 -1',ivory,3)
    }
    box(ivory,x-10,y,w+21,5)
    box(red,x-10,y+4,w+21,5)
    for(let j=x-4;j<x+w;j+=8)pen(ivory,2.5,j,y+39,j,y+53)
    pen(ivory,3,x-8,y+38,x+w+9,y+38)
  }
  fill('M218 366H665Q711 352 766 319Q717 410 619 412H265Z',navy,plum,5)
  mark('M217 366H666Q711 352 766 319',ivory,5)
  mark('M241 386H647Q700 377 740 358',ember,7)
  for(let i=0;i<16;i++)dot(gold,308+20*i,397,3)
  gleam(746,331,12)
  c.save();c.translate(205,339)
  pen(plum,15,-92,1,90,1)
  for(let i=0;i<14;i++){
    c.rotate(Math.PI/7)
    pen(ember,7,0,0,0,-75)
    pen(peach,2,3,-68,3,-19)
    box(plum,-19,-85,39,14);box(red,-17,-82,34,7)
  }
  for(const [radius,col,w] of [[67,plum,10],[67,ember,6],[54,peach,3]]){
    c.beginPath();c.arc(0,0,radius,0,Math.PI*2)
    c.strokeStyle=col;c.lineWidth=w;c.stroke()
  }
  dot(plum,0,0,24);dot(gold,0,0,18);dot(red,0,0,14)
  gleam(0,0,11)
  c.restore()
  fill('M58 419Q118 390 160 405Q228 420 281 399L303 418L194 425Z',ember)
  for(let i=0;i<115;i++)dot(i%2?peach:ivory,r(79,293),r(389,418),r(2,14),r(1,6))
  for(let j=0;j<4;j++)mark('M84 '+(418+6*j)+'q248 27 620 -12',j%2?ember:peach,2)
  for(let i=0;i<121;i++)box(i%4?ember:peach,r(213,720),r(440,560),r(2,29),r(1,3))
  glow(106,447,64,.97,'255,191,89',.85)
  // Mooring rope and the timber landing.
  poly(plum,0,468,334,570,0,570)
  for(let i=0;i<4;i++)pen(ember,1.7,0,472+23*i,314-i*76,570)
  for(const [x,y] of [[107,473],[223,521]]){
    box(navy,x-32,y,64,119);dot(peach,x,y,32,10)
    for(let j=0;j<7;j++)box('#653151',x-25+j*8,y+9,3,100)
    for(let j=0;j<3;j++)mark('M'+(x-33)+' '+(y+20+j*6)+'q32 12 67 -1',gold,4)
  }
  mark('M121 506Q153 547 223 555',gold,7)
  mark('M121 506Q153 547 223 555',ivory,2)
  p.finish()
}

// The mountain is out.
export function ferry(c){
  const p=plate(c,122,'#1b6675','#97cbb9','#ffe4aa','#ffc07b')
  const {r,box,tone,dot,pen,fill,mark,poly,bird,gleam}=p
  const mist='#c6e8d2', spruce='#093f42', green='#00745c', apricot='#f8af7e'
  for(let i=0;i<34;i++){
    const x=r(-170,675),y=r(30,197)
    poly('#fff8d793',x,y,x+r(150,430),y-5,x+38,y+5)
  }
  fill('M0 180L90 137L142 169L221 130L347 207L549 110L657 153L711 127L810 156V320H0Z','#598d93')
  // Glaciers running down the south face, just before the last pink light fades.
  fill('M52 205L147 183L201 151L218 152L254 123L290 115L321 85L341 83L363 58L391 54L403 42L458 41L478 58L501 68L530 102L548 109L579 134L619 142L682 192L732 213V300H44Z',
    tone(39,218,'#253957','#39798c','#75a9a1'))
  fill('M59 205L149 180L201 148L220 150L254 122L292 112L320 82L339 81L362 54L392 52L404 39L459 38L481 57L501 65L532 101L552 111L578 134L519 108L550 144L491 99L483 77L465 66L492 117L442 72L434 85L465 152L427 101L417 61L381 133L405 73L358 121L372 88L295 153L334 107L316 107L277 147L281 131L203 172L208 160Z',mist)
  fill('M218 152L319 83L341 80L361 55L392 52L404 39L459 38L482 57L502 66L473 62L449 51L461 68L429 55L400 64L363 77L383 58L333 90L308 112Z',ivory)
  fill('M280 141L370 74L356 96L404 62L383 92L395 61L433 47L403 46L364 61L328 91Z',apricot)
  mark('M185 184L308 140L266 161M570 158L599 163L542 124M353 133L424 54L496 165',mist,3)
  for(let j=0;j<3;j++){
    const y=161+j*36
    for(let i=0;i<168;i++){
      const x=i*5,h=y-45*Math.cos(x*.016+j)+r(-12,16)
      const col=['#437c80','#255461',spruce][j]
      box(col,x-3,h+17,6,312-h)
      poly(col,x-9,h+35,x,h,x+9,h+35)
    }
    pen('#fff0c158',5,0,y+11,730,y-16)
  }
  for(const [x,y,w] of [[111,75,48],[156,64,25],[665,109,30],[697,85,52]])bird(x,y,w,spruce)
  box(tone(280,576,'#84cec4','#1a7d83','#123249'),0,277,800,296)
  for(let i=0;i<580;i++){
    const x=r(-80,800),y=r(279,571)
    poly([spruce,mist,'#138b8a','#f4c381'][i%4],x,y,x+r(10,117),y+2,x+11,y+r(1,5))
  }
  // A working ferry with wheelhouses at both ends.
  fill('M54 390H765L721 441H111Z',navy)
  fill('M54 390H765L744 410H76Z',green)
  pen(ivory,4,54,391,765,391)
  box(navy,166,317,479,72)
  box(ivory,134,293,532,37)
  for(let x=146;x<646;x+=20)box(spruce,x,302,14,17)
  box(green,114,284,578,12)
  box(ivory,189,258,408,27)
  for(let x=201;x<591;x+=24)box(r()<.32?gold:spruce,x,264,17,15)
  for(const x of [216,586]){
    fill('M'+(x-49)+' 288l-11 -60h117l-13 60Z',ivory,navy,2.5)
    box(green,x-64,222,126,11)
    for(let j=-2;j<=2;j++)box(spruce,x-8+j*19,238,15,22)
    pen(navy,4,x,220,x,167)
    pen(green,4,x-42,279,x+40,279)
    for(const dx of [-38,0,37])pen(mist,1.6,x+dx-5,253,x+dx+4,241)
    for(let j=-4;j<=4;j++)box(spruce,x+j*8,267,4,4)
    pen(navy,2,x-38,222,x,176,x+36,222)
    pen(navy,3,x-22,188,x+22,188)
    gleam(x,168,7)
  }
  for(const x of [361,434]){
    box(green,x-15,221,34,44);box(ivory,x-15,231,34,10)
    box(navy,x-17,214,38,9)
  }
  pen(navy,4,702,390,702,269)
  fill('M701 271L646 283L699 293Z',red)
  // Cars wait under the passenger gallery, including a tiny two-tone camper.
  for(const x of [140,257,372,596]){
    poly(x>300?apricot:gold,x,390,x+4,364,x+23,362,x+36,345,x+72,345,x+88,362,x+110,368,x+111,390)
    poly(spruce,x+31,361,x+40,350,x+70,350,x+81,361)
    for(const d of [17,83]){dot(navy,x+d,386,11);dot(mist,x+d,388,4)}
    pen(ivory,2.4,x+5,370,x+93,370)
    pen(navy,3,x+57,350,x+57,360)
  }
  fill('M467 390V353Q467 336 481 335H565Q587 335 587 351V390Z',red)
  box(ivory,470,340,112,44)
  for(let j=0;j<2;j++)box(spruce,476+j*19,348,15,29)
  for(let x=118;x<701;x+=111)box(ivory,x,326,9,65)
  for(let x=83;x<725;x+=8)box(mist,x,395,2,9)
  pen(mist,2,79,403,733,403)
  for(let i=0;i<25;i++)dot('#264659',139+i*21,421,4)
  box(spruce,82,384,654,8)
  pen(red,4,468,384,587,384)
  pen(spruce,1.8,514,344,514,378)
  for(const x of [485,567]){dot(navy,x,386,10);dot(mist,x,386,5)}
  pen(ivory,3,68,378,160,330,638,330,732,376)
  for(const x of [187,631]){
    dot(red,x,307,14);dot(ivory,x,307,7)
    gleam(x-8,298,6)
  }
  // Fir boughs frame the crossing. Two dorsal fins break the water.
  for(const [x,y] of [[6,90],[40,152],[799,105],[766,153]]){
    pen(navy,5,x,y,x,390)
    for(let j=0;j<34;j++){
      const w=j*1.67
      poly(spruce,x-w,y+j*9,x,y+j*8-16,x+w,y+j*9,x,y+j*9-4)
    }
  }
  for(let i=0;i<65;i++)box(mist,r(36,730),r(440,455),r(2,70),r(1,2.5))
  fill('M0 369L42 408L32 419L87 437L76 457L115 467L136 570H0ZM800 402L747 427L765 432L705 477L673 482L650 529L613 570H800Z',navy)
  for(let i=0;i<38;i++){
    const x=r(0,90),y=r(437,583)
    poly(spruce,x,y,x+23,y+37,x-22,y+10)
    poly('#144553',800-x,y+46,800-x-25,y+64,800-x,y+66)
  }
  for(const [x,y,z] of [[268,504,.84],[535,528,.53]]){
    c.save(); c.translate(x,y); c.scale(z,z)
    fill('M-152 23Q-147 -13 -32 -18Q-16 -18 -34 -58Q-33 -79 14 -23Q93 -20 160 34L59 26Q-62 16 -152 23Z',navy)
    fill('M-113 20Q-32 21 -18 7Q30 -5 101 26L76 36Z',mist)
    dot(ivory,-81,-1,21,6,-.35)
    mark('M-164 19Q-55 35 128 28L183 36',mist,6)
    for(let j=0;j<51;j++)dot(mist,r(-149,177),r(19,33),r(2,7),r(1,4))
    c.restore()
  }
  for(let i=0;i<21;i++)box('#196575',r(145,529),r(548,570),r(2,88),r(1,2))
  p.finish()
}
