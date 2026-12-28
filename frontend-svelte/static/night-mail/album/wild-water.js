import { line, oval, path, rect, shape, star, wash } from '../ink.js'
import { block, cream, cut, gold, ink, red, spruce, within } from './wild-block.js'

// Minnesota. Broken reflections under a common loon and its passenger.
export const minnesota = block(508,(c,r)=>{
  const lake='#194d70', black='#091f31', green='#0e5059', light='#5dcbb0', ice='#abefd3'
  rect(c,wash(c,0,270,'#26204f','#275787','#d59192'),0,0,800,570)
  for(let i=0;i<123;i++) {
    const x=r(0,800), y=r(3,184)
    if(i%8)oval(c,ice,x,y,r(.45,1.45))
    else star(c,x,y,r(2,5),cream)
  }
  // Silk-screened pillars of the aurora. A second fan crosses the first.
  for(let j=0;j<2;j++) {
    const glow=wash(c,-155,0,'#9ce8ed00','#48cfc048','#80e5afa9')
    for(let x=-30;x<827;x+=4){
      const y=95+41*Math.cos(x*.011+j*2)+23*Math.sin(x*.023)+31*j
      c.save()
      c.translate(x,y)
      c.transform(1,0,-.34,r(.56,1.29),0,0)
      c.globalAlpha=.45+.18*Math.sin(x*.16)+r(0,.33)
      rect(c,glow,0,-155,4,155)
      c.restore()
    }
  }
  star(c,579,69,28,gold)
  star(c,579,69,16,cream)
  for(let i=0;i<133;i++) {
    const x=i*6.2
    spruce(c,r,x,246,25+Math.abs(x-413)*r(.075,.26),i%4?lake:ink)
  }
  for(const x of [2,43,714,759,794])spruce(c,r,x,259,r(122,238),black)
  rect(c,wash(c,226,550,'#738da2',lake,'#0a3955'),0,225,800,380)
  for(let i=0;i<184;i++) {
    const x=r(0,818), y=r(227,502)
    cut(c,[lake,green,'#4384a1',ice][i%4],x,y,r(16,130),1,r(1,4),1)
  }
  for(let j=0;j<6;j++) {
    oval(c,j%2?lake:light,448,375,450-j*41,109-j*15)
    oval(c,j%2?black:lake,448,369,442-j*41,101-j*15)
  }
  path(c,'M89 389Q303 418 414 390L684 364L610 404L433 409L477 430L255 418L361 436L157 422Z',black)
  for(let j=0;j<19;j++)cut(c,j%3?lake:ice,r(128,535),r(382,444),r(39,129),r(-3,2),r(2,6),-3)
  const bird='M42 184L165 171C200 87 316 112 316 209Q316 265 357 273Q501 211 619 297Q661 326 740 333L691 352L730 361Q540 397 256 379Q160 373 179 294L187 227L163 215Z'
  path(c,bird,black,ice,4)
  path(c,'M183 173Q229 110 290 160Q223 142 183 173M185 214Q256 244 313 190Q320 248 290 258L307 268Q270 282 190 248Z',green)
  path(c,'M191 267Q264 296 307 239L321 255Q293 311 201 286Z M190 290Q225 331 281 324Q399 407 651 367Q467 406 237 371Q166 358 190 290',cream)
  for(let i=0;i<26;i++)cut(c,black,194+4.5*i,255+18*Math.sin(i*.165),8,46-i*.45,3.2)
  path(c,'M50 184L195 200L154 200Z M220 301Q278 346 320 266L336 279Q281 366 220 301',ice)
  path(c,'M308 327Q346 274 497 267L462 285Q555 273 658 344L545 319L612 349L504 326L524 338Z',green)
  for(let j=0;j<5;j++) {
    for(let k=0;k<14+j;k++) {
      const u=k/(13+j), x=357-j*8+u*(184+j*29)
      const y=283+j*15+24*(u-.33)**2+6*Math.cos(u*6)
      const s=7.3-.7*j
      oval(c,(j+k)%6 ? cream : ice,x,y,s,s*.61,.28*u)
    }
  }
  oval(c,red,222,180,14,13)
  oval(c,black,221,180,8)
  oval(c,cream,217,175,3)
  cut(c,ice,198,167,47,-4,2,-5)
  for(let i=0;i<11;i++)cut(c,light,249+i*4,190+i*2,19,-18,1.3,3)
  // Chick nestled backwards on the wing.
  c.save()
  c.translate(12,8)
  path(c,'M393 266Q362 252 339 220L370 224Q389 199 439 211Q450 162 495 181Q507 186 516 202L557 205L514 216Q506 255 471 257Z',black,ice,3)
  path(c,'M365 229Q412 205 430 227L470 193Q488 181 505 203L473 219L483 245L394 257Z','#b07150')
  path(c,'M454 227L477 209L510 210Q496 245 470 246Z',gold)
  for(let j=0;j<9;j++)cut(c,cream,370+8*j,228,-12,10,2,1)
  oval(c,black,490,201,7)
  oval(c,cream,488,199,2)
  for(let j=0;j<11;j++)cut(c,black,363+j*9,245+Math.sin(j)*5,21,10,2.3,-5)
  c.restore()
  path(c,'M350 277Q438 246 506 265Q457 267 361 289Z',black)
  cut(c,ice,347,284,103,-19,2,-7)
  cut(c,cream,118,369,563,-1,8,43)
  for(const [x,y,s] of [[8,460,78],[141,503,99],[311,542,91],[573,496,82],[748,458,92],[744,547,115]]) {
    oval(c,black,x,y+5,s,s*.43)
    oval(c,green,x,y,s,s*.43)
    cut(c,light,x-s*.87,y-8,s*1.45,-14,4,-21)
    shape(c,lake,[x+s*.29,y+3,x+s,y+8,x+s,y+21])
    if(x!==141)for(let i=-3;i<=3;i++)cut(c,ink,x-6,y+1,i*23,-26+Math.abs(i)*5,2.5,5)
  }
  for(const [x,y] of [[584,476],[695,515]]) {
    for(let j=-3;j<=3;j++)oval(c,j%2?cream:'#f5b296',x+j*10,y+Math.abs(j)*3,7,29,j*.43)
    oval(c,gold,x,y+4,14,9)
    for(let i=-4;i<=4;i++)cut(c,i%3?red:gold,x+i*2,y+4,i*3,-16,2,-1)
  }
})

// Florida. Light on the scutes of an alligator in the sawgrass.
export const florida = block(517,(c,r)=>{
  const palm='#0d5452', lime='#a3bd5a', bay='#188887', jade='#437c50', coral='#e47157'
  rect(c,wash(c,0,282,coral,'#f8965f','#ffde85'),0,0,800,570)
  oval(c,cream,276,164,123)
  for(let j=0;j<31;j++){
    const x=r(-109,655), y=r(11,221)
    cut(c,j%4?gold:cream,x,y,r(35,209),-3,r(1.7,6))
  }
  for(let j=0;j<45;j++) {
    const x=r(-8,810)
    oval(c,j%4 ? jade : palm,x,r(211,257),r(21,111),r(9,38))
  }
  oval(c,palm,527,212,62,36)
  for(let j=0;j<21;j++)cut(c,palm,455+r(0,37),223,r(-11,8),-r(29,54),r(2,6),-2)
  for(const [x,y,b,h] of [[78,103,5,183],[577,89,680,200],[707,47,795,240]]) {
    path(c,'M'+b+' '+(y+h)+'Q'+b+' '+(y+25)+' '+x+' '+y,null,palm,18)
    for(let j=0;j<12;j++) {
      const a=j*.52, u=Math.cos(a)*r(83,145), v=Math.sin(a)*r(43,112)
      cut(c,palm,x,y,u,v,18,-Math.sign(u)*45)
      for(let f=.24;f<.94;f+=.1) {
        const k=Math.hypot(u,v), t=2*f*(1-f)*Math.sign(u)*45
        cut(c,palm,x+u*f+v*t/k,y+v*f-u*t/k,Math.sign(u)*13,35*(1.1-f),5)
      }
    }
  }
  for(const [x,y,b,h] of [[78,103,5,183],[577,89,680,200],[707,47,795,240]]) {
    for(let i=-2;i<4;i++)cut(c,lime,x,y,18*i,Math.abs(i)*12-37,2,i*4)
    for(let t=.35;t<.78;t+=.065) {
      const x1=x+(b-x)*(2*t-t*t), y1=y+50*t*(1-t)+h*t*t
      cut(c,jade,x1-8,y1,16,-3,2,-2)
    }
  }
  rect(c,bay,0,246,800,324)
  for(let j=0;j<127;j++)cut(c,j%4?'#75c5a0':cream,r(-40,742),r(250,563),r(26,196),r(-4,3),r(1.5,6))
  // Upper jaw and shoulder are one continuous silhouette.
  const beast='M41 293Q39 245 85 249L106 264Q165 264 228 246L251 208L274 212Q303 155 351 211L385 223L403 241L435 233L468 250L493 230L532 252L571 238L603 269L639 250L681 269L713 259L742 282L775 270L806 290V433L350 410Q273 350 265 308L94 308Q47 312 41 293Z'
  path(c,beast,ink,cream,6)
  within(c,beast,()=>{
    path(c,'M49 295L63 251L154 264L242 246L264 214L298 226L319 194L376 237L351 268L406 249L373 271L487 263L547 302L703 285L815 308V403L422 376L303 306L267 289L114 318Z',jade)
    path(c,'M60 307L90 272L138 270L107 286L238 255L183 280L305 263L247 286L276 294L213 304L199 289L101 308L67 290Z M307 194L345 222L303 211L277 226Z',lime)
    for(let i=0;i<8;i++) {
      const x=375+i*56, y=271+i*4
      shape(c,lime,[x,y,x+24,y-24,x+49,y+1,x+26,y-11])
      shape(c,palm,[x-22,y+26,x-8,y+6,x+14,y+3,x+24,y+20,x-2,y+26])
    }
    for(let j=0;j<4;j++)for(let i=0;i<10;i++) {
      const x=352+i*48+22*(j%2)+r(-3,4), y=288+27*j+i*4+r(-3,3)
      shape(c,ink,[x,y,x+29,y-5,x+43,y+9,x+34,y+22,x+8,y+19])
      shape(c,j%2?palm:jade,[x+3,y+4,x+30,y-3,x+36,y+8,x+20,y+15,x+6,y+11])
      cut(c,j%2?lime:gold,x+1,y+5,31,-5,3,-4)
      cut(c,palm,x+3,y+7,31,-5,2,-5)
      oval(c,ink,x+26,y+9,3,2,.24)
    }
    for(let j=0;j<76;j++) {
      const x=r(85,359), y=r(237,310)
      oval(c,j%4?ink:lime,x,y,r(2,7),r(1,3),-.09)
    }
  })
  path(c,'M298 224Q340 190 379 252L339 240L337 259L304 247L274 255Z',ink)
  oval(c,gold,317,227,19,16)
  oval(c,red,317,227,11,14)
  oval(c,ink,317,227,5,15)
  oval(c,cream,311,219,5)
  cut(c,lime,285,217,67,-5,8,-24)
  path(c,'M42 284Q58 242 93 260L117 283L85 273L76 285Z',palm)
  oval(c,ink,69,267,12,6,-.23)
  cut(c,cream,57,262,25,-4,3,-3)
  path(c,'M62 306Q167 327 300 286Q345 345 484 375L443 425L110 420L78 392L287 363L264 327L82 308Z',ink)
  path(c,'M105 382L254 341L275 307L318 366L222 373Z','#923637')
  path(c,'M109 394Q248 316 333 363Q240 405 109 394',coral)
  // Irregular conical teeth interlock without repeating as a comb.
  for(let j=0;j<13;j++){
    const x=67+j*17, y=307+10*Math.sin(j*.36)
    shape(c,cream,[x,y,x+16,y,x+11,y+r(12,26)+(j%5?0:14)])
    const b=382-1.35*j
    shape(c,cream,[x+20,b+4,x+26,b-r(7,27),x+35,b+4])
  }
  path(c,'M75 379Q100 401 282 364L319 343L402 367L435 413L699 416L809 399V438L321 441L169 422Q96 418 75 379Z',lime,ink,5)
  path(c,'M90 393C211 429 260 372 337 372Q279 400 381 420L451 428L296 436Q134 428 90 393',cream)
  for(let j=0;j<24;j++)cut(c,j%4?jade:ink,91+j*12,403+7*Math.cos(j*.2),17,13+j*.5,2.6,-4)
  for(let i=0;i<7;i++) {
    cut(c,jade,339+i*9,363+i*3,42,51-i*6,5,6)
    cut(c,ink,275+i*6,242+i*3,22,9,2,5)
  }
  path(c,'M187 429C343 447 561 438 800 415V456L382 463L511 450Q311 456 187 429',palm)
  for(let i=0;i<21;i++)cut(c,i%3?'#75c5a0':cream,r(205,760),r(427,459),r(31,94),-2,3)
  // A raised forefoot on a drift log.
  path(c,'M0 505L382 468L581 449L800 475V577H0',palm)
  path(c,'M211 516L575 451L754 464L800 493L472 513L643 484Z',jade)
  for(let j=0;j<36;j++)cut(c,j%4 ? lime : ink,r(235,731),r(476,567),r(24,211),-9,r(1.5,5),4)
  path(c,'M632 377Q575 306 516 341L452 416L413 431L356 473L371 476L405 468L387 492L417 484L424 496L472 450L509 445L568 406L660 404Z',ink)
  path(c,'M597 378L528 343L505 364L471 420L421 437L403 462L475 435L460 447L556 391Z',jade)
  for(let i=0;i<5;i++){
    cut(c,lime,473+i*16,423-i*5,32,-49+i*9,7,7)
    cut(c,gold,381+i*20,459+i*3,-21,17,5,4)
  }
  for(let j=0;j<10;j++) cut(c,j%4?palm:lime,516+j*7,358+j*2,34,12,3.2,-4)
  for(let j=0;j<36;j++)cut(c,j%3?ink:lime,r(0,184),590,r(-68,51),-r(66,145),r(3,13),13)
  for(const [x,y] of [[34,432],[145,486],[79,543]]) {
    for(let j=0;j<5;j++) {
      const a=j*1.257
      oval(c,red,x+19*Math.cos(a),y+19*Math.sin(a),25,17,a)
    }
    oval(c,'#923637',x,y,13)
    line(c,gold,3,[x,y,x+24,y-24])
    oval(c,cream,x+23,y-23,5)
    for(let i=0;i<6;i++)cut(c,coral,x-5,y-7+i*3,-27,-13+i*7,2.5)
  }
})

// Maryland. Spreading paddles, jointed legs and blue claws frame a little skipjack.
export const maryland = block(348,(c,r)=>{
  const bay='#198b93', foam='#85d5b7', cobalt='#15629b', weed='#12575a', ochre='#be7030'
  rect(c,wash(c,0,195,'#86c6c5',cream,'#ffbc71'),0,0,800,570)
  for(let j=0;j<13;j++)cut(c,cream,r(-120,711),r(8,97),r(56,226),-3,r(1,5))
  for(const [x,y,s] of [[112,36,1],[170,60,.62],[302,77,.49],[536,35,.66],[673,48,.92]]) {
    c.save()
    c.translate(x,y)
    c.scale(s,s)
    path(c,'M-34 -4Q-18 -10 0 1Q12 -11 31 -9Q9 -4 1 9Q-14 -2 -34 -4',ink)
    c.restore()
  }
  path(c,'M0 160L89 137L97 144L118 133L143 138L215 127L362 174L524 158L614 124L736 138L800 122V212H0',weed)
  rect(c,wash(c,164,570,foam,bay,cobalt),0,164,800,406)
  for(let j=0;j<116;j++)cut(c,j%3?foam:cream,r(-48,790),r(175,551),r(27,149),2,r(1,6),4)
  path(c,'M293 173L522 162L493 184L335 192L317 185Z',ink)
  cut(c,red,314,182,191,-11,7,3)
  line(c,ink,4,[421,175,401,19])
  path(c,'M401 20L447 32L404 40Z',red)
  path(c,'M400 42Q320 126 301 164L414 157ZM419 75L444 153L505 152Z',cream,ink,3.5)
  path(c,'M395 62Q361 99 363 147L344 154L392 147Q382 104 395 62',gold)
  for(let i=0;i<6;i++)cut(c,ochre,392+i*3,71+13*i,-i*7,6,1.6)
  line(c,ink,2,[401,24,302,168,256,175,526,161])
  for(let j=0;j<8;j++)cut(c,ink,r(275,406),r(191,227),r(41,129),1,2)
  for(let i=0;i<15;i++)cut(c,i%3?weed:foam,r(70,227),r(426,552),r(181,527),r(-5,3),r(2,11),r(7,27))
  for(const side of [-1,1]){
    c.save()
    c.translate(400,339)
    c.scale(side,1)
    // Three walking legs. The last pair are oars.
    for(let i=0;i<3;i++){
      c.save()
      c.rotate(-.18+i*.31)
      const leg='M110 -42L214 -62L296 -34L359 -53L386 -50L308 1L217 -17L122 14Z'
      path(c,leg,cobalt,ink,7)
      path(c,'M134 -36L212 -56L293 -30L211 -39L209 -23L155 -5M237 -26L290 -19L303 -4M299 -31L362 -48L341 -31L311 -14Z',foam)
      path(c,'M346 -48L387 -53L325 -12Q348 -27 346 -48',red,ink,3)
      for(let j=0;j<6;j++)cut(c,ink,200+j*4,-49,4,24,3,4)
      for(let j=0;j<7;j++)cut(c,ink,230+j*7,-38+j*1.7,16,9,1.7,2)
      oval(c,gold,217,-49,4)
      c.restore()
    }
    path(c,'M81 62L133 96L151 132C220 163 200 223 170 206C101 181 110 150 106 134L65 108Z',cobalt,ink,6)
    path(c,'M119 119Q140 142 149 163Q136 169 176 196L144 184L111 148Z',foam)
    for(let i=0;i<8;i++)cut(c,ink,140+i*4,145,12,41,2,-3)
    // Long blue arm, ivory cutter and scarlet tip.
    if(side<0)c.rotate(-.082)
    path(c,'M97 -39L178 -145L257 -162L311 -116L302 -89L207 -83L154 -6Z',cobalt,ink,7)
    oval(c,ink,283,-118,29,22)
    oval(c,foam,284,-121,19,14)
    path(c,'M160 -51L198 -131L282 -135L298 -103L244 -122L204 -112Z',foam)
    for(let j=0;j<9;j++)cut(c,bay,189+j*6,-126,27,-14,3)
    const claw='M301 -106Q368 -151 297 -243L240 -287L252 -243L283 -205L272 -206L279 -186L263 -195L261 -174Q243 -187 227 -212L215 -206L207 -226L198 -222Q190 -261 164 -268Q174 -221 187 -173Q216 -131 254 -128Z'
    path(c,claw,cream,ink,7)
    path(c,'M225 -149Q271 -148 284 -213L308 -197L282 -233L310 -217Q349 -149 291 -116L255 -129Z',cobalt)
    path(c,'M243 -281L298 -243L296 -223L277 -227L274 -213L253 -243ZM165 -266Q197 -245 203 -213L187 -192Z',red,ink,3)
    path(c,'M216 -163Q261 -128 287 -203L281 -168L313 -196L304 -170L322 -173Q311 -128 289 -128Z',bay)
    for(let j=0;j<11;j++)cut(c,foam,221+j*9,-156,21,-20,2.7,j-6)
    for(let j=0;j<16;j++)oval(c,ink,r(271,299),r(-154,-131),r(.7,2.4))
    c.restore()
  }
  // Swimming crab shield with nine lateral teeth on each side.
  for(const side of [-1,1]) {
    c.save()
    c.translate(400,339)
    c.scale(side,1)
    const shell='M-3 -115L20 -105L32 -113L49 -102L76 -106L79 -95L96 -99L102 -84L119 -88L123 -71L147 -71L149 -56L174 -53L173 -38L197 -34L195 -18L213 -16L211 0L267 9L215 31L192 33L123 102L72 116H-3Z'
    path(c,shell,ink)
    path(c,'M-3 -98L42 -91L64 -96L79 -81L104 -81L119 -64L140 -63L149 -46L162 -44L165 -29L185 -24L183 -8L201 3L238 12L193 23L109 99L55 108L-3 109Z',weed)
    path(c,'M-3 -92L71 -79L89 -54L61 -65L135 -49L160 -22L128 -30L162 8L135 -3L123 23L109 -2L72 8L74 -16L36 -26L12 -52L-3 -49Z',bay)
    path(c,'M-3 -95L59 -85L96 -65L70 -61L98 -55L62 -52L42 -76L-3 -71Z M93 40L188 5L173 18L207 13L161 38L83 78L111 48Z',foam)
    path(c,'M35 30L81 14L105 27L77 34L60 65L-3 101L-3 85L38 54Z',ink)
    for(let j=0;j<27;j++){
      const x=r(53,140), y=r(-67+x*.21,19)
      oval(c,j%4 ? ink : gold,x,y,r(1,5),r(1,4))
    }
    for(let j=0;j<10;j++)cut(c,j%3?bay:gold,10+j*9,107-j,36, -25,3,4)
    for(let j=0;j<12;j++){
      cut(c,j%3 ? weed : ink,19+j*4,-69+j,15+j,-18,2,-2)
      cut(c,bay,37+j*5,26-j,-8,18,2.7,3)
      cut(c,ink,110+j*6,29-j,7,-7,1.8,-1)
    }
    path(c,'M43 -95L56 -125L69 -122L65 -89',ink)
    oval(c,ink,60,-121,16)
    oval(c,gold,60,-121,10)
    oval(c,ink,61,-123,7)
    oval(c,cream,64,-125,3)
    c.restore()
  }
  path(c,'M372 293Q400 263 428 293L400 328Z',bay)
  path(c,'M397 229L404 229L415 247L385 247Z',ink)
  for(let j=0;j<2;j++) {
    c.save()
    c.translate(j?800:0,570)
    c.scale(j?-1:1,1)
    for(let i=0;i<24;i++)cut(c,i%3?ink:weed,r(-9,124),8,r(-46,64),-r(21,151),r(4,13),22)
    c.restore()
  }
})
