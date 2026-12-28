import { line, oval, path, rect, shape, wash } from '../ink.js'
import { block, cream, cut, gold, ink, red, spruce, within } from './wild-block.js'

// Wyoming. Charcoal rain over the prairie and an unbroken strip of copper light.
export const wyoming = block(195,(c,r) => {
  const cloud='#335067', dusk='#72617b', rust='#a14832', clay='#703635', grass='#405444'
  rect(c,wash(c,0,302,'#eb7946','#f9bc65',cream),0,0,800,570)
  path(c,'M0 187Q135 177 207 110L308 119L388 80L565 79L642 52L800 61V0H0',dusk)
  path(c,'M0 115L129 95L76 77L407 62L327 44L800 47V0H0',cloud)
  for(let j=0;j<58;j++) {
    const x=r(0,510)
    cut(c,j%6?cloud:gold,x,r(18,131),-r(60,140),r(15,51),r(1,5))
  }
  shape(c,cream,[121,13,42,88,74,79,4,169,101,61,68,69])
  // The vertical flutes of Devils Tower.
  path(c,'M466 318L584 257L616 205L628 144L645 123L725 120L731 143L743 218L789 248L800 259V338Z',rust)
  path(c,'M704 126L725 120L744 216L775 246L800 248V314L665 270L688 229Z',clay)
  for(let i=0;i<21;i++) {
    const x=638+i*4
    cut(c,i%3?clay:gold,x,125+r(0,13),.34*(x-680),r(81,123),r(1,4),3)
  }
  path(c,'M0 263L133 244L451 305L595 236L714 261L800 208V570H0',grass)
  path(c,'M0 295L222 328L468 293L627 327L800 268V570H0',gold)
  for(let j=0;j<163;j++) {
    const y=r(300,544)
    cut(c,j%3?rust:cream,r(-90,760),y,r(28,167),-7,r(1,5),4)
  }
  path(c,'M33 475L122 444L526 399L708 457L543 468L571 493L92 514Z',clay)
  // The rear stays short-haired. All the weight falls onto the forequarters.
  path(c,'M400 142Q542 147 577 219Q617 273 562 351L588 414L579 433L526 433L541 415L501 348L517 307Q460 369 393 347L375 353L285 307Z',ink,cream,4)
  path(c,'M477 172Q619 163 601 272Q590 309 625 321L626 358Q594 343 586 305Q613 196 477 190Z',ink)
  path(c,'M331 153C419 134 535 139 568 198Q586 238 534 287L485 368L499 422L489 444L487 468L426 470L434 448L449 440L428 367L445 331L357 338Z',ink,cream,4)
  path(c,'M400 163Q548 132 561 217L535 194L546 246L498 292L504 254L478 277L444 353L442 263L410 252Z',rust)
  for(let j=0;j<16;j++) {
    cut(c,j%3?clay:gold,468+5*j,165+j*1.8,11-j,31+j,3,7)
    cut(c,j%3?ink:clay,525+j*2,200+j*5,-23,39,3.6,-9)
  }
  const wool='M111 196C143 94 252 25 345 55Q421 77 451 182L473 170L454 226L471 219L452 275L467 268L423 352L403 334L394 381L370 361L363 402L347 403L344 439L355 462L347 483L283 482L293 457L300 450L303 399L276 385L268 411L236 386L220 419L210 408L194 439L187 419L174 427L166 415L157 458L139 471L93 468L101 449L112 441L117 397L96 373L80 322L84 212Z'
  path(c,wool,ink,cream,5)
  within(c,wool,()=>{
    path(c,'M102 233L120 101L241 40L381 45L456 166L400 121L422 175L362 139L399 222L322 186L264 97L267 136L210 107L202 180Z',rust)
    path(c,'M242 62Q337 18 422 132L345 80L381 131L310 84L317 104L264 76L213 93Z',gold)
    for(let i=0;i<148;i++) {
      const x=r(240,458), y=r(52,367)
      cut(c,i%3?y>178?clay:ink:rust,x,y,r(-11,39),r(17,52),r(1.3,5),-11)
    }
    for(let j=0;j<12;j++){
      cut(c,j%4?rust:gold,361+j*5,224+j*4,5-j,83-j*2,4,-13)
      cut(c,j%3?clay:rust,284+j*5,329+j*4,-8,50,3.8,-13)
    }
  })
  path(c,'M120 240Q47 240 38 157Q48 135 62 122Q56 179 126 191M273 175Q340 184 348 112Q391 189 307 225Z',cream,ink,6)
  path(c,'M46 145Q31 219 130 222L122 193Q73 222 46 145M354 136Q361 201 289 192L299 213Q366 197 354 136',gold)
  path(c,'M127 244L55 231Q45 260 121 267M276 224Q322 197 356 216Q335 257 279 251',ink)
  path(c,'M88 233L101 170L112 186L121 151L126 164L173 125L174 146L216 119L225 134L258 123L307 171L299 161L316 215L281 274L262 307L237 336L223 365L216 356L186 420L173 383L153 411L141 355L110 307Z',ink)
  for(let j=0;j<40;j++) {
    const x=94+j*5, y=129+(x-206)**2*.004+r(-8,37)
    cut(c,j%4?clay:rust,x,y,r(-20,9),r(28,64),r(2,7),-12)
  }
  path(c,'M114 233L152 249L181 310L150 285M237 228L282 209L254 242L249 267L206 298L225 263L253 234Z',rust)
  for(const x of [136,242]){
    oval(c,gold,x,251,9,7)
    oval(c,ink,x-1,252,6)
    oval(c,cream,x,249,2)
  }
  path(c,'M121 305Q149 282 199 288Q251 290 238 330L218 348L149 350Q113 333 121 305Z',cloud)
  path(c,'M128 312Q140 293 166 323Q139 321 141 332M194 326Q226 292 230 312L219 326M145 341Q180 355 226 335Q187 369 145 341',ink)
  cut(c,gold,148,299,64,-3,4,-6)
  for(let i=0;i<17;i++)cut(c,i%4?clay:rust,142+i*5,349,-7,23+r(-9,21),2.8,-4)
  for(const [x,y] of [[104,452],[294,463],[436,447],[538,415]]) {
    cut(c,y<451 ? rust : clay,x,y,45,-7,6,-7)
    cut(c,gold,x+14,y+7,6,13,2,3)
    for(let j=0;j<5;j++)cut(c,j%3 ? cloud : clay,x+16+j*6,y-57,-3,35,2.6,4)
  }
  for(let j=0;j<9;j++) {
    cut(c,j%3 ? clay : rust,236+j,277+j*5,46,11+j,2.3,7)
    cut(c,j%3 ? clay : rust,109-j*2,281+j*6,18,19,2.3,7)
    cut(c,j%3 ? cloud : rust,137+j*6,352+j*2,13,35,2.2,-4)
  }
  path(c,'M0 429L137 522L354 550L532 515L800 411V570H0',grass)
  for(let j=0;j<141;j++){
    const x=r(-3,828), y=565-97*Math.abs(x/400-1)+r(-12,60)
    cut(c,j%3 ? ink : cream,x,y+41,-r(-4,26),-r(39,118),r(1,6),-8)
    if(!(j%5)){
      line(c,ink,2,[x,y+45,x-11,y-26])
      oval(c,red,x-11,y-26,10,5,.2)
      oval(c,gold,x-12,y-29,4,2)
    }
  }
})

// Montana. The head is framed by negative space between two branching beams.
export const montana = block(270,(c,r) => {
  const high='#91c2c1', pine='#13525a', lake='#258581', rust='#a74c29', shadow='#713334'
  rect(c,wash(c,0,216,'#9fd6d1',cream,'#fcecc1'),0,0,800,570)
  for(let j=0;j<40;j++)cut(c,cream,r(0,761),r(0,152),r(43,193),2,r(1.5,4))
  path(c,'M171 271L395 178L518 214L712 58L733 73L754 71L800 127V346H32',high)
  path(c,'M337 321L502 244L632 143L666 130L712 58L752 122L772 108L800 131V390H320',pine)
  path(c,'M555 205L643 131L669 122L712 58L728 72L753 70L794 119L750 94L753 112L719 79L739 124L712 99L691 153L687 112L668 162L657 143L643 183L642 153L621 178L627 163Z',cream)
  for(let j=0;j<32;j++) {
    const x=r(559,809)
    cut(c,j%4?lake:high,x,119+.56*Math.abs(x-709)+r(-3,41),r(-56,-16),r(24,64),r(2,8))
  }
  path(c,'M281 317L512 218L617 256L736 197L800 211V336H269',lake)
  for(let i=0;i<56;i++)spruce(c,r,320+i*9,318,r(14,64),pine)
  rect(c,'#479e98',300,317,500,243)
  for(let i=0;i<72;i++)cut(c,i%4 ? high : cream,r(325,793),r(317,510),r(15,162),0,r(1.3,4))
  path(c,'M250 516L471 425L596 466L697 399L800 306V578H30',pine)
  for(const [x,y,h] of [[454,449,104],[514,438,154],[562,459,115],[724,443,232],[787,395,256]]) {
    spruce(c,r,x,y,h,rust)
    spruce(c,r,x-5,y-9,h,gold)
    line(c,ink,3,[x,y+12,x-8,y-h*.76])
    for(let j=0;j<15;j++){
      const w=.0085*h*j
      cut(c,j%4?red:cream,x-5,y-h+h*j/17,-w*1.6,11,5)
    }
  }
  // Two different antlers in perspective, each carved into a single silhouette.
  path(c,'M336 192C311 110 265 76 149 66L97 30Q148 53 171 51Q146 15 110 10Q162 8 197 54L260 67L224 18Q246 25 285 80L321 112Q306 57 327 24Q320 88 347 122L373 158L388 84L400 49Q394 119 407 132L448 66Q447 96 406 157L362 185Z',rust)
  path(c,'M360 200Q343 144 347 79L365 19Q343 69 332 120L302 85L277 32Q277 78 313 125L222 90L163 26Q181 68 197 82Q132 71 77 25Q89 52 151 88Q91 87 46 58Q73 100 184 104Q230 104 254 124Q120 130 70 106Q112 145 226 145L291 152Q319 161 333 204Z',ink)
  path(c,'M315 147Q291 114 184 98Q279 103 315 147M342 128L344 91L331 128L352 189Z',gold)
  for(let i=0;i<10;i++)cut(c,rust,143+i*12,132,46,5,2,4)
  // Neck and shoulder.
  path(c,'M-6 364Q93 294 214 310Q285 250 306 220L378 262Q358 387 258 473L273 570H-6',gold,ink,6)
  path(c,'M-7 484Q113 370 159 385L79 421L179 407L42 508L111 469L90 515L132 485L151 570H-7',rust)
  path(c,'M-5 541Q111 486 121 429Q95 527 247 497L194 513L244 518L280 503L280 571H-5',shadow)
  for(let j=0;j<16;j++)cut(c,j%3 ? rust : gold,34+j*8,569,63-j, -42,4,17)
  for(let i=0;i<86;i++)cut(c,i%4?rust:cream,r(-10,170),r(365,458),r(6,43),-r(22,43),r(1,5),4)
  const mane='M325 195Q270 268 154 300L194 310L129 337L182 332L119 370L184 354L154 386L206 367L170 412L214 394L183 453L221 426L213 485L244 461L267 537L277 502L298 528L304 492L340 503L334 477L375 486L372 440L401 469L389 387L412 402L399 304L421 236Z'
  path(c,mane,ink)
  within(c,mane,()=>{
    for(let j=0;j<199;j++){
      const x=r(161,416), y=r(230,460)
      cut(c,j%5?shadow:rust,x,y,(x-317)*.34, r(17,72),r(1,5),12)
    }
    for(let i=0;i<17;i++)cut(c,i%3?gold:cream,298+5*i,281+i*3,-49+r(-5,4),r(61,113),r(1.3,3),19)
  })
  path(c,'M342 218Q253 148 211 180Q255 246 341 230Z',gold,ink,6)
  path(c,'M223 184Q263 177 320 222Q255 214 223 184',shadow)
  const head='M301 202Q306 168 364 163Q380 135 423 139L490 103Q525 92 529 125L520 140L473 168L507 164L531 159Q542 179 489 196L437 214Q393 291 344 274Q282 253 301 202Z'
  path(c,head,ink)
  path(c,'M311 196Q320 170 369 171Q387 139 426 145L487 111L506 134L434 172L383 224L418 215Q362 276 317 245L340 224L316 230Z',rust)
  path(c,'M375 166L392 146L425 145L481 112L433 154L454 152L402 180L438 151Z M437 207L508 178L527 166L502 187Z M314 199L330 178L356 175L333 187L347 194Z',gold)
  path(c,'M339 211Q353 174 400 182L375 189L383 205L359 200Z M458 165L484 155L507 155L478 171L461 180Z',ink)
  oval(c,cream,368,190,9,6,-.45)
  oval(c,ink,370,189,5.7)
  oval(c,cream,371,187,2)
  path(c,'M460 137Q482 129 491 141L509 134L502 120L486 118L475 129Z',shadow)
  oval(c,ink,498,126,9,4,.35)
  cut(c,cream,503,111,20,11,5,-3)
  cut(c,gold,353,177,37,-9,3,-4)
  for(let i=0;i<6;i++)cut(c,ink,382+i*6,195+i*2,-22,19,2,7)
  cut(c,red,471,175,36,-18,5,-4)
  for(let j=0;j<11;j++)cut(c,j%4?shadow:gold,359+j*5,218+j,-29,14,2,5)
  for(let j=0;j<3;j++)cut(c,j===1 ? cream : high,541+j*9,128+j*11,70+j*8,-38+j*7,3+j,-12)
  for(let i=0;i<125;i++) {
    const x=r(362,803)
    cut(c,i%4?ink:gold,x,r(542,609),r(-39,30),-r(42,91),r(2,9),9)
    if(!(i%7)){
      line(c,ink,2,[x,571,x-3,530])
      oval(c,red,x-3,530,11,6,.4)
      oval(c,gold,x-6,527,4,2)
    }
  }
})

// South Dakota. Each growth ring runs between two independent curves of horn.
export const dakota = block(452,(c,r)=>{
  const mesa='#a74c36', shale='#553454', hide='#793335', pale='#f6c36c', sky='#58a3b2'
  rect(c,wash(c,0,262,sky,'#9fc9bc',cream),0,0,800,570)
  for(let i=0;i<38;i++)cut(c,cream,r(-80,659),r(9,188),r(50,223),1,r(1,6))
  path(c,'M0 145L30 98L61 94L88 167L128 176L151 151L164 104L181 101L193 139L222 152L237 120L302 118L315 174L800 214V570H0',pale)
  path(c,'M0 143L26 99L51 94L24 143L10 317L68 311L81 237L140 242L169 118L192 139L216 227L232 256L302 188V501H0',mesa)
  path(c,'M0 238L46 209L109 224L150 209L177 178L199 231L232 251L251 199L277 226L370 299V570H0',shale)
  for(const [x,y,w] of [[24,113,23],[155,159,26],[200,248,16],[277,150,23]]) {
    for(let j=0;j<9;j++)cut(c,j%3?red:cream,x+j*4,y+j*4,r(-w,-5),73-j*4,r(2,5))
  }
  path(c,'M0 304L53 314L83 294L144 296L190 271L342 307L460 570H0',red)
  path(c,'M0 326L136 306L169 310L234 278L350 441L340 515H0',pale)
  path(c,'M0 357L61 334L157 330L55 364L189 350L304 307L278 432L0 503',mesa)
  for(let j=0;j<45;j++)cut(c,j%3?shale:cream,r(-80,248),r(347,436),r(42,158),-18,r(1,5),1)
  // A glimpse of the far horn above the brow.
  path(c,'M385 218C385 74 197 72 243 241C205 172 216 80 312 62Q395 40 460 156Z',hide,ink,5)
  for(let i=0;i<12;i++)cut(c,i%3?gold:pale,231+i*8,130-i*4,20,-36+i*3,4,8)
  path(c,'M310 98Q378 79 419 170L397 158Q367 107 310 98Z',gold)
  path(c,'M326 247Q347 152 455 141Q622 116 802 278V574H448L423 416Q356 459 293 418Q240 409 224 362L254 313Z',ink)
  path(c,'M368 222L421 156L550 172L736 241L800 323V570H475L447 481L478 489L430 380L403 404L398 380L361 405Q310 420 264 371L249 350L331 254Z',mesa)
  path(c,'M245 320L342 237L361 182L405 168L387 192L428 181L431 217L368 302L378 276L327 320L329 301L288 333Z',gold)
  path(c,'M397 261Q337 338 287 353L258 349L244 374L287 401L358 392L309 419L401 381L415 395L458 345L457 311Z',hide)
  path(c,'M243 327Q267 297 304 321Q353 330 388 291L370 330Q429 289 435 262L426 309Q381 368 330 363Q297 357 295 392L336 404L355 415L316 428Q253 421 229 378Z',cream)
  path(c,'M219 343L251 319Q289 314 292 349L268 369L244 358L248 373Q279 397 344 381Q297 411 267 401L239 386L224 379Z',ink)
  path(c,'M236 333L251 331L271 345L258 349M266 380Q290 376 305 384L268 385',mesa)
  cut(c,cream,227,346,25,-13,3,-4)
  path(c,'M337 254Q365 216 433 221Q399 234 393 260L377 269L358 262L341 269Z',ink)
  oval(c,gold,376,247,16,11,-.23)
  oval(c,ink,374,247,12,5,-.2)
  oval(c,cream,367,244,3.5)
  cut(c,cream,334,233,81,-23,6,-8)
  for(let j=0;j<34;j++)cut(c,j%3?mesa:gold,283+j*4,311+r(9,25),17,-16,1.9,4)
  for(let j=0;j<187;j++){
    const x=r(477,799), y=r(331,580)
    cut(c,j%5?j%2?hide:ink:gold,x,y,r(11,39),r(9,68),r(1.5,8),r(2,11))
  }
  path(c,'M435 190L537 146L641 206L663 332L517 383L440 247L490 214Z',hide)
  path(c,'M480 282C542 330 611 278 644 205L654 298L591 361L521 342Z',ink)
  for(let j=0;j<10;j++) {
    cut(c,j%3?mesa:gold,504+j*9,278+Math.sin(j*.45)*26,23,19,2,5)
    cut(c,ink,401+j*3,385,11,43,2.2,-8)
  }
  path(c,'M262 519L413 462L462 570H244L110 519Z',shale)
  for(let j=0;j<11;j++)cut(c,mesa,285+j,520+j*4,143-j*5,-21,3)
  for(let i=0;i<14;i++)oval(c,hide,r(295,338),r(342,364),r(.7,1.9))
  // Outer and inner edges share a tip. Sampling both also gives the rib angles.
  const outer = [[377,186,364,23,655,-28,732,135],[732,135,808,300,678,456,530,411],[530,411,441,385,405,281,479,232]]
  const inner = [[491,212,511,140,602,139,629,211],[629,211,671,307,571,360,503,317],[503,317,479,303,462,265,479,232]]
  const horn='M377 186C364 23 655 -28 732 135C808 300 678 456 530 411C441 385 405 281 479 232C462 265 479 303 503 317C571 360 671 307 629 211C602 139 511 140 491 212Z'
  path(c,horn,wash(c,30,404,cream,pale,'#bb632d',gold),ink,7)
  path(c,'M383 178Q412 39 603 55Q448 32 383 178M433 200Q516 60 624 192Q539 105 491 212Z M721 199Q733 356 549 391Q746 365 721 199',mesa)
  /** @param {number[]} p @param {number} t */
  function point(p,t) {
    const v = 1-t
    return [0,1].map(i=>v*v*v*p[i]+3*v*v*t*p[i+2]+3*v*t*t*p[i+4]+t*t*t*p[i+6])
  }
  for(let b=0;b<3;b++) {
    const n=[21,20,12][b]
    for(let i=0;i<n;i++) {
      const t=(i+r(.19,.82))/n
      const [x,y]=point(outer[b],t), [u,v]=point(inner[b],t)
      cut(c,i%3?hide:ink,x,y,u-x,v-y,r(2.5,8),10-5*b)
      cut(c,cream,x+3,y+1,(u-x)*.6,(v-y)*.6,2.8,4-2*b)
    }
  }
  path(c,'M501 218Q545 158 645 198Q596 233 566 220Q536 209 501 218',gold,ink,5)
  path(c,'M532 208Q566 179 633 198Q592 201 569 217Q562 204 532 208',hide)
  for(let j=0;j<8;j++)cut(c,j%3?ink:cream,549+j*7,202,21,-7,2,4)
  path(c,'M0 437Q200 469 267 570H0',ink)
  for(let i=0;i<48;i++)cut(c,i%3?shale:gold,r(-20,246),r(544,590),r(-59,29),r(-103,-41),r(2,9),9)
  for(const [x,y] of [[28,489],[112,425],[175,502],[236,449]]) {
    line(c,ink,6,[x+28,570,x,y])
    for(let i=0;i<11;i++) {
      const a=i*.57
      oval(c,gold,x+20*Math.cos(a),y+18*Math.sin(a),19,7,a)
    }
    oval(c,hide,x,y,16,14)
    oval(c,ink,x,y+2,11)
  }
})
