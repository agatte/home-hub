// The common block holds the registration, the paper tooth and two kinds of gouge.
import { line, oval, path, random, rect, shape, star, wash } from '../ink.js'

/** @typedef {CanvasRenderingContext2D} C */
/** @typedef {ReturnType<typeof random>} Dice */
export const ink = '#11293b', cream = '#ffecbc', gold = '#efae4b', red = '#d84a32'

/** @param {number} seed @param {(c:C,r:Dice)=>void} draw */
export function block(seed, draw) {
  /** @param {C} c */
  return c => {
    c.save()
    c.beginPath()
    c.rect(0,0,800,570)
    c.clip()
    c.lineJoin = c.lineCap = 'round'
    const r = random(seed)
    draw(c,r)
    for(let i=0;i<1850;i++) rect(c,i%2 ? '#fff2c839' : '#081e3020',r(0,800),r(0,570),r(.5,2.8),r(.45,1.6))
    c.restore()
  }
}

/** A tapered graver. Bend measures the bow across the stroke, in paper units.
 * @param {C} c @param {string} color @param {number} x @param {number} y
 * @param {number} u @param {number} v @param {number} w @param {number} [bend] */
export function cut(c,color,x,y,u,v,w,bend=0) {
  const k = 1/Math.hypot(u,v), a=x+u*.47, b=y+v*.47
  c.beginPath()
  c.moveTo(x,y)
  c.quadraticCurveTo(a-v*k*(bend+w),b+u*k*(bend+w),x+u,y+v)
  c.quadraticCurveTo(a-v*k*(bend-w),b+u*k*(bend-w),x,y)
  c.fillStyle = color
  c.fill()
}

/** @param {C} c @param {string} wood @param {()=>void} draw */
export function within(c,wood,draw) {
  c.save()
  c.clip(new Path2D(wood))
  draw()
  c.restore()
}

/** @param {C} c @param {Dice} r @param {number} x @param {number} y @param {number} h @param {string} color */
export function spruce(c,r,x,y,h,color) {
  c.beginPath()
  c.moveTo(x-h*.029,y)
  c.lineTo(x,y-h)
  c.lineTo(x+h*.028,y)
  c.closePath()
  for(let j=1;j<10;j++) {
    const u=j/10, v=y-h*(1-u)
    const left=h*(u+.13)*r(.075,.195), right=h*(u+.13)*r(.075,.195)
    c.moveTo(x,v-h*.12)
    c.lineTo(x+right,v+h*.052)
    c.lineTo(x+right*.47,v+h*.03)
    c.lineTo(x+right*.75,v+h*.08)
    c.lineTo(x,v+h*.04)
    c.lineTo(x-left*.75,v+h*.08)
    c.lineTo(x-left*.47,v+h*.03)
    c.lineTo(x-left,v+h*.052)
    c.closePath()
  }
  c.fillStyle = color
  c.fill()
}

// Kentucky. The crossed far legs read as a second, shorter stride.
export const kentucky = block(131,(c,r) => {
  const moss='#215650', silk='#087873', clay='#a13c2b', bay='#6f3029'
  rect(c,wash(c,0,239,'#5db1ac','#ffe6a5',cream),0,0,800,570)
  for(let i=0;i<28;i++) cut(c,cream,r(-100,810),r(6,170),r(46,220),-6,r(1,5))
  for(const x of [116,208]) {
    rect(c,cream,x-25,109,50,81)
    rect(c,moss,x-20,117,39,49)
    shape(c,ink,[x-34,114,x-11,95,x,25,x+13,95,x+34,114])
    shape(c,cream,[x,38,x+3,95,x+22,109,x+9,95])
    shape(c,red,[x,35,x+1,53,x-40,44])
    line(c,ink,2,[x,23,x,50])
  }
  path(c,'M0 175L216 131L354 209L685 205L800 155V398H0',moss)
  for(let j=0;j<12;j++){
    const x=j*21, y=188-j*3
    rect(c,ink,x,y,11,32)
    rect(c,cream,x,y,2,25)
  }
  for(let i=0;i<450;i++) {
    const x=r(0,800), y=r(226,340)-x*.048
    oval(c,[cream,red,gold,ink,silk][i%5],x,y,r(2,6),r(2,5))
  }
  path(c,'M0 335L800 271V570H0',gold)
  for(let i=0;i<75;i++) cut(c,i%3?clay:cream,r(-90,721),r(325,556),r(25,200),-10,r(.6,3))
  for(let j=0;j<11;j++) shape(c,cream,[j*82,311-5*j,j*82+8,309-5*j,j*82+24,357-5*j,j*82+17,359-5*j])
  path(c,'M0 312L800 256V270L0 327Z',cream,ink,3)
  path(c,'M20 476L510 423L767 432L379 471L443 477L51 503L240 467Z',clay)
  cut(c,ink,96,475,592,-44,14)
  path(c,'M222 227C132 147 82 252 0 176Q18 210 79 220L43 225Q68 241 126 227Q64 259 3 226Q62 289 163 228L196 224Z',ink,cream,4)
  for(let j=0;j<9;j++) cut(c,j%3?bay:gold,184,203+j*2,-116,12+j*1.9,2,-25+j*6)
  path(c,'M230 263L288 280L255 321L214 351L273 407L294 414L309 440L281 440L267 422L179 354L177 337Z M426 250L497 257L540 308L591 345Q598 355 581 366L489 405L470 426L441 418L466 392L552 348L465 328Z',ink,cream,5)
  const racer='M451 177Q502 157 559 134L579 118L577 96L604 113L625 91L623 123Q650 132 666 164L715 211Q722 235 694 242L654 226Q609 218 588 192Q546 211 527 267Q525 282 504 298L577 336L599 354L709 383L729 398L744 428L705 419L696 398L585 380L511 350Q459 350 428 328Q357 355 291 306L212 332L175 343L85 400L66 425L32 429L48 397L78 382L152 322Q174 272 177 232Q191 169 271 180Q363 201 451 177Z'
  path(c,racer,ink,cream,6)
  within(c,racer,()=>{
    path(c,'M42 407L174 318Q186 276 178 206L240 162L338 185L448 167L615 101L667 162L708 218L692 223L625 190L584 182Q551 207 503 224Q508 264 473 284L493 308L588 354L712 390L562 367L484 332L439 303L472 296Q443 285 439 242L415 249Q398 314 305 292L269 266Q246 304 181 323Z',clay)
    path(c,'M183 310Q235 276 230 227Q247 219 275 237Q256 283 183 310M424 241Q466 185 553 165L464 213L425 279M323 284Q410 277 414 221L373 247Z',bay)
    path(c,'M190 259Q190 192 262 191L211 204Q196 233 190 259M444 223Q477 180 575 141L523 169L506 183M544 200L587 141L562 187M640 145L694 196L644 165',gold)
    path(c,'M617 129Q655 144 668 169L704 209L693 213L660 182L645 153L627 158M79 377L102 384L85 409L65 398M655 379L687 380L699 400L673 403',cream)
    for(let i=0;i<11;i++){
      cut(c,i%3 ? gold : red,194+i*4,232+i*2,9+i, -22,2,1)
      cut(c,i%3 ? bay : gold,455+i*3,244+i*3,17,-40,2,4)
    }
  })
  path(c,'M602 116C566 111 532 157 446 150L476 160L422 173Q516 172 545 145Z M612 144L635 157L645 145L627 144M683 214Q701 195 711 217L696 237L658 218',ink)
  oval(c,cream,636,149,6,4,-.24)
  oval(c,ink,638,148,3.5)
  oval(c,gold,702,217,5,3)
  path(c,'M659 215Q679 222 706 230M607 151L624 167L615 170',null,bay,3)
  path(c,'M588 106L599 132L551 157L577 149L505 187L562 144L519 164Z',ink)
  for(let j=0;j<7;j++){
    cut(c,j%3?bay:gold,579+j*3,127+j,-55,24,2,-6)
    cut(c,gold,607+j*2,169+j*2,20,6,1.8,2)
    cut(c,ink,188+j*3,279+j*1.6,32,-20,1.8,-5)
  }
  cut(c,gold,500,336,70,22,4,-7)
  cut(c,cream,102,376,72,-46,2,5)
  line(c,ink,7,[610,121,589,179,607,207,673,221,694,196])
  line(c,cream,2,[609,124,591,179,608,205,674,219,693,197])
  oval(c,gold,676,219,7)
  path(c,'M678 219Q584 251 465 155',null,ink,5)
  path(c,'M678 219Q595 259 454 157',null,cream,2)
  // Blank silk square on the near saddlecloth.
  path(c,'M256 183L401 182L384 266L251 278Z',red,cream,4)
  path(c,'M254 265L378 254M268 193L261 268',null,gold,4)
  path(c,'M281 179Q331 198 385 165L402 193L343 219L272 191',ink)
  path(c,'M309 121Q275 135 295 161L356 195L324 248L349 259L380 247L366 237L396 183L344 153Z',cream,ink,6)
  path(c,'M344 208L381 206L362 237L390 254L363 260L320 246Z',ink)
  line(c,gold,3,[324,196,342,256,386,262,388,251])
  path(c,'M299 129Q339 75 408 94L442 115L400 164L361 135L340 160Z',silk,ink,5)
  shape(c,cream,[337,104,367,107,361,135,333,130])
  path(c,'M398 103L344 128L376 172L460 155L457 139L393 146L383 130L417 121Z',cream,ink,5)
  shape(c,red,[360,145,377,133,391,147,375,160])
  path(c,'M416 82L449 69L467 106L455 121L428 114Z',ink)
  path(c,'M435 99L459 92L466 107L456 116L448 113Z',gold)
  path(c,'M402 94Q406 44 447 55L465 78L487 83L408 99Z',red,ink,5)
  cut(c,cream,414,77,25,-18,6,-5)
  line(c,cream,4,[427,98,462,88])
  oval(c,ink,453,96,7,5,-.36)
  oval(c,cream,454,94,3,1.4,-.35)
  path(c,'M451 110L462 108L459 112M436 100L448 114L432 110Z',ink)
  line(c,ink,2.4,[438,99,441,114])
  shape(c,gold,[306,139,334,158,320,167])
  for(let i=0;i<6;i++)cut(c,i%3?silk:cream,301+i*5,125+i*3,24,-22,2)
  oval(c,ink,460,148,15,9)
  // Two banks of roses.
  path(c,'M0 454L160 536L366 548L617 523L800 427V570H0',moss)
  for(let i=0;i<42;i++) {
    const x=r(-6,817), y=578-132*Math.abs(x/400-1)**2+r(-21,33)
    oval(c,ink,x,y+15,38,14,r(-1,1))
    if(i%3)continue
    oval(c,red,x,y,25,21)
    oval(c,clay,x-3,y+1,15,12)
    cut(c,gold,x-17,y+11,30,-7,6,-13)
    cut(c,red,x-9,y+2,17,-2,6,9)
    cut(c,gold,x-21,y-6,30,-8,5,-10)
    cut(c,bay,x+11,y+15,11,-22,5,10)
  }
  for(let i=0;i<80;i++){
    const side=i%2, x=side ? r(624,800) : r(0,154)
    cut(c,i%3 ? silk : gold,x,580,(side?-1:1)*r(-5,34),-r(18,55),r(1,5),6)
  }
})

// Oregon. A white bark seam and the tooth both catch the same light.
export const oregon = block(933,(c,r) => {
  const fir='#114653', lake='#28777b', haze='#66b29d', copper='#ae4e32', bark='#702f30'
  rect(c,wash(c,0,300,ink,'#27577a',haze),0,0,800,570)
  for(let j=0;j<90;j++) {
    const x=r(0,800), y=r(0,211)
    if(j%7) oval(c,cream,x,y,r(.5,1.75))
    else star(c,x,y,r(2,7),cream)
  }
  oval(c,cream,192,125,82)
  for(let j=0;j<10;j++)cut(c,j%3?haze:cream,132+j*7,117+j*6,r(85,205),-3,r(1,5))
  path(c,'M144 273L381 151L411 166L461 113L500 112L554 53L584 84L604 89L693 174L799 143V310Z',fir)
  path(c,'M328 181L468 108L488 114L554 53L584 84L611 95L660 164L567 88L585 117L560 103L551 81L537 104L508 141L515 114L472 164L488 129L440 146L455 125Z',haze)
  path(c,'M554 53L584 84L605 90L610 103L575 88L561 75L567 98L553 81L534 109L544 83L483 137Z',cream)
  for(let j=0;j<9;j++){
    cut(c,haze,539+j*6,99+j*2,-24-j*2,28-j,1.6,-3)
    cut(c,fir,242+j*7,154,-114,1,1.2,1)
  }
  for(let j=0;j<51;j++) {
    const x=r(-5,810)
    spruce(c,r,x,286,68+r(0,150)*Math.abs(x-326)/430,j%3?lake:ink)
  }
  for(const x of [34,79,712,758,805])spruce(c,r,x,312,r(197,330),ink)
  rect(c,lake,0,277,800,303)
  for(let i=0;i<120;i++) {
    const x=r(-10,820), y=r(277,489)
    cut(c,Math.abs(x-165)<76 ? cream : i%3?fir:haze,x,y,r(-28,103),1,r(1.4,6))
  }
  for(let i=0;i<19;i++) {
    const x=599+i*11, h=r(18,53)
    shape(c,fir,[x-8,274,x+6,274,x-3,275+h])
    cut(c,lake,x-20,274+h*.44,33,0,3)
    cut(c,haze,x-9,274+h*.86,28,0,1.5)
  }
  // Timber and the still water under the stems.
  path(c,'M0 405L155 431L245 400L507 425L800 480V570H0',ink)
  for(let j=0;j<42;j++) {
    const x=r(-26,800), y=r(462,586)
    cut(c,j%5?fir:haze,x,y,r(35,164),r(-22,34),r(2,8),-4)
  }
  const tail='M439 330Q548 367 657 363C781 360 799 451 712 476Q568 488 452 411Z'
  path(c,tail,ink,haze,4)
  within(c,tail,()=>{
    for(let i=0;i<18;i++) {
      cut(c,lake,463+i*17,344,101,166,3,15)
      cut(c,haze,532+i*19,337,-70,144,2,19)
    }
    for(let j=0;j<60;j++)oval(c,ink,r(560,767),r(376,475),r(3,11),1.5,.37)
    cut(c,gold,571,377,168,11,4,-17)
  })
  const pelt='M171 304Q184 276 206 274Q239 214 323 221Q435 142 515 210Q591 256 586 356Q574 439 453 448Q381 455 328 418L280 409Q203 376 195 345Z'
  path(c,pelt,bark,cream,5)
  within(c,pelt,()=>{
    path(c,'M189 290Q224 251 242 212L441 156L535 182L572 314L548 286L561 347L456 228L479 256L398 242L331 264L389 255L368 282L326 305L349 326L265 292L186 319Z',copper)
    path(c,'M239 244Q328 187 441 185Q386 186 357 215L413 197L343 249L386 231L352 261L329 249L300 264L311 243L261 259Z',gold)
    path(c,'M215 365Q345 378 359 292L381 334L401 316Q440 250 507 290L486 307L527 287Q577 338 550 355L593 330L546 438L310 483Z',ink)
    path(c,'M371 413Q432 309 505 309L465 323Q527 304 539 363L497 338L534 389L425 396Z',bark)
    for(let i=0;i<176;i++){
      const x=r(244,565), y=r(177,409)
      const u=x>452?16:-23, v=(y-195)*.18
      cut(c,i%5?y<226?gold:ink:copper,x,y,u+r(-5,14),v+11,r(1,4),-6)
    }
    for(let j=0;j<13;j++)cut(c,j%4?gold:cream,514+j*2.4,235+j*6,-36,-23,2.4,6)
  })
  for(let j=0;j<12;j++) {
    cut(c,j%3?bark:copper,394+j*6,322+j*3,-66,70,3.4,19)
    cut(c,j%3?gold:cream,294+j*2,262+j*2,19,8,1.8,4)
  }
  oval(c,ink,317,235,25,27)
  oval(c,copper,320,235,18,21)
  oval(c,ink,316,238,12,14)
  path(c,'M177 314Q211 270 256 311Q294 337 239 356L201 341Z',gold)
  path(c,'M179 318Q246 363 285 318Q275 354 216 358L198 329Z',ink)
  path(c,'M203 328L231 340L220 365L198 345Z',cream,ink,3)
  oval(c,ink,184,302,19,14,-.33)
  cut(c,cream,173,300,16,-7,3,-2)
  path(c,'M233 277Q262 255 277 272L248 295Z',ink)
  oval(c,gold,254,274,10)
  oval(c,ink,253,274,8)
  oval(c,cream,250,271,3.6)
  for(let j=0;j<6;j++)cut(c,cream,223+j*3,315+j*3,-64,6+j*6,1.6,8)
  // A cut branch, leaves still attached.
  path(c,'M325 396L92 295L74 245',null,ink,13)
  path(c,'M325 393L94 293L72 247M141 315L77 320',null,gold,6)
  for(const [x,y,a] of [[70,224,1.2],[49,252,.54],[105,242,-.72],[59,335,-.51],[59,299,.34],[112,284,-.68]]) {
    oval(c,gold,x,y,34,12,a)
    line(c,copper,2,[x-24*Math.cos(a),y-24*Math.sin(a),x+25*Math.cos(a),y+25*Math.sin(a)])
  }
  path(c,'M192 328L222 338L214 362L200 353Z',cream,ink,3)
  line(c,bark,1.8,[205,334,211,358])
  path(c,'M339 331Q304 354 283 365Q251 389 294 398L335 380L373 350M433 379Q390 418 340 420L336 439Q430 453 491 407Z',ink)
  for(let i=0;i<4;i++) {
    cut(c,cream,295+i*6,375+i*3,-15,12,3,5)
    cut(c,haze,366+i*5,424+i*3,-18,-3,3,5)
  }
  for(const [x,y,u,v] of [[-38,536,332,-63],[195,564,278,-130],[339,475,358,56],[601,588,238,-129],[34,404,100,81]]) {
    line(c,ink,37,[x,y,x+u,y+v])
    line(c,copper,27,[x,y,x+u,y+v])
    cut(c,gold,x,y-7,u,v,5,3)
    cut(c,bark,x,y+6,u,v,6,-1)
    oval(c,gold,x+u,y+v,11,15,.25)
    oval(c,bark,x+u,y+v,6,9,.25)
    oval(c,gold,x+u,y+v,3,6,.25)
    cut(c,ink,x+u*.62,y+v*.62,33,-24,8,-3)
    for(let i=0;i<12;i++) {
      const s=r(.1,.8)
      cut(c,i%3?bark:ink,x+s*u,y+s*v+r(-8,8),u*.15,v*.15,2,i%3-1)
    }
  }
  for(let i=0;i<19;i++) {
    const x=r(9,165)
    cut(c,i%4?fir:haze,x,578,r(12,75),r(-66,-31),5,-8)
  }
})
