// The first salmon · three blocks for distance, fur, and white water.
import { oval, path, random, rect, shape, star } from '../ink.js'

/** @typedef {CanvasRenderingContext2D} Block */
const blue = '#122839', fir = '#155052', sea = '#398783', mist = '#98bea5'
const sheet = '#ffebbb', sun = '#efac52', umber = '#984634', red = '#dd4d32'

/** A tapered cut, in the direction of the grain.
 * @param {Block} c @param {string} ink @param {number} x @param {number} y
 * @param {number} u @param {number} v @param {number} w @param {number} [curl] */
function cut(c,ink,x,y,u,v,w,curl=0) {
  const k = 1 / Math.hypot(u,v), a = x+u*.46, b = y+v*.46
  c.beginPath()
  c.moveTo(x,y)
  c.quadraticCurveTo(a-v*k*(w+curl),b+u*k*(w+curl),x+u,y+v)
  c.quadraticCurveTo(a+v*k*(w-curl),b-u*k*(w-curl),x,y)
  c.fillStyle = ink
  c.fill()
}

/** @param {Block} c @param {ReturnType<typeof random>} r */
function range(c,r) {
  rect(c,sheet,0,0,800,570)
  oval(c,red,232,167,143)
  for(let i=0;i<22;i++) {
    const y = 31+i*6
    cut(c,i%3 ? sun : sheet,83+r(-25,78),y,220+r(-70,62),r(-3,2),r(.9,3))
  }
  path(c,'M-5 173L40 127L100 150L181 107L260 164L343 121L380 134L432 87L472 112L537 68L615 143L712 48L804 97V304H-5',mist)
  path(c,'M338 202L465 128L509 92L526 87L596 27L610 44L635 55L674 109L720 81L807 138V277H310',sea)
  path(c,'M429 160L504 98L532 87L596 27L610 44L635 55L677 112L638 83L648 112L618 74L611 81L582 55L582 79L557 73L508 124L527 94Z M698 102L721 81L791 127L743 112L717 95L722 111',sheet)
  path(c,'M596 27L635 55L674 109L632 68L614 56L629 83L605 55L596 27L592 47L628 97L605 88L660 147L624 132L642 160L573 104L604 118L576 86L558 99L579 65L582 72L584 52Z M670 113L737 164L698 129L726 141L710 107L781 177L750 210Z',fir)
  for(let j=0;j<29;j++) {
    const x = 423+j*4.8, y = 185-(x-423)*.68+r(-11,7)
    cut(c,sheet,x,y,r(12,46),r(-26,-12),r(1,4),1)
  }
  path(c,'M0 184L161 232L373 148L447 188L592 127L706 178L800 121V272H0',mist)
  for(const side of [-1,1]) {
    for(let j=0;j<53;j++) {
      const u=j/53, x=side<0?331*(1-u):527+u*281
      const h=(34+94*u*u)*r(.48,1.01)
      const ink=j%4 ? sea : fir
      shape(c,ink,[x-10,265,x-6,234-h*.33,x-10,237-h*.33,x,240-h,x+7,237-h*.5,x+4,234-h*.5,x+11,267])
    }
  }
  for(const [x,h] of [[15,225],[47,140],[65,182],[722,137],[752,199],[787,252]]) {
    const y=301-h
    shape(c,fir,[x-6,320,x,y,x+6,320])
    for(let j=1;j<=16;j++) {
      const t=j/17, w=t*h*r(.085,.21)
      for(const d of [-1,1]) {
        const a=y+t*h
        shape(c,fir,[x-d*3,a-22,x+w*d,a+11,x+6*d,a+6,x+w*.55*d,a+14,x,a+9])
      }
    }
  }
  path(c,'M0 271L375 244L589 244L704 230L800 183V420H0',fir)
  for(const [x,y,s] of [[403,53,1],[448,74,.57],[372,79,.48]]) {
    c.save()
    c.translate(x,y)
    c.scale(s,s)
    path(c,'M-24 -7Q-8 -9 0 1Q11 -10 27 -9Q11 -5 0 8Q-11 -3 -24 -7',blue)
    c.restore()
  }
}

const hide = 'M57 161Q79 126 129 131Q161 133 207 103Q294 42 354 116L391 134L417 171L402 259L364 295L316 314L306 371L322 403L252 404L214 318L170 308L133 300L116 340L142 377Q119 391 79 379L68 312Q28 251 41 191L36 194Z'

/** @param {Block} c @param {ReturnType<typeof random>} r */
function grizzly(c,r) {
  // Far legs, then the hunched shoulder and shorter hindquarters.
  path(c,'M388 193Q378 313 443 341Q480 346 465 381Q450 395 406 374Q336 351 308 254M133 257L211 277Q206 308 187 346Q208 344 211 376H147L127 311',blue,sheet,4)
  path(c,'M365 284L385 303Q403 337 439 342L421 345L448 357Q382 346 365 284',umber)
  path(c,'M425 368Q432 369 431 395Q444 378 436 370M440 373Q449 378 446 398Q460 380 451 369M455 370Q465 376 459 392Q478 373 464 364',sheet,blue,2.2)
  path(c,'M177 313Q173 342 189 351L162 348L166 359L147 346Z',fir)
  path(c,hide,blue,sheet,5)
  c.save()
  c.clip(new Path2D(hide))
  path(c,'M32 249Q42 175 107 151L71 191L106 168L75 234Q119 152 196 168L159 176L188 180L153 221L187 198L197 260L219 213L224 299L239 271L252 327L262 302L290 367L277 282L305 316L289 244L317 286L330 248L362 261L354 209L393 160L353 70L155 71L34 126Z',umber)
  path(c,'M28 236Q59 110 181 140L149 157Q214 113 285 111L249 135Q269 128 285 137Q234 146 196 210Q219 149 232 147L179 167L203 143L147 159L175 138L104 145Q65 153 28 236M272 108Q332 84 358 139Q296 109 272 108',sun)
  path(c,'M315 145Q251 121 212 254Q233 210 258 187L239 244L266 216Q239 277 286 333L278 243L304 286L301 225L338 252L307 182L326 202Z',blue)
  // Groups of tapered cuts turn with the shoulder, flank and foreleg.
  for(let j=0;j<330;j++) {
    const x=r(46,350), y=r(84,359), u=x<190 ? 117-x : 269-x
    const v=Math.max(0,(188-y)/106)
    const dx=u*.28-8+11*Math.sin(y*.041)
    const tone=y<147 ? (j%3 ? sun : sheet) : y>265 ? (j%3 ? fir : umber) : j%4 ? blue : sun
    cut(c,tone,x,y,dx-v*23,r(8,32),r(1,4.5),-r(.7,4))
  }
  for(let i=0;i<14;i++) {
    cut(c,i%3?sun:sheet,290+i*3,133+i*1.55,-39+i*1.8,26+i*4,2.7,-5)
    cut(c,i%3?umber:sun,121+i*3,156+i*1.1,-21+i,28+i*.7,2.7,-5)
  }
  for(let j=0;j<11;j++) {
    cut(c,j%4 ? fir : sea,121+j*6,194+j*4,-28,36,2.7,-10)
    cut(c,j%3 ? umber : sun,236+j*4,299+j*2,19,42,2.5,6)
    cut(c,j%4 ? umber : sun,194+j*3,132+j*2,-25,36,2.2,-7)
  }
  c.restore()
  // The high forehead, small round ears, dished nose and open lower jaw.
  path(c,'M355 125Q378 80 400 125L388 151',blue,sheet,4)
  path(c,'M313 149Q289 111 311 99Q337 84 350 118Q417 112 441 164Q454 192 474 195L517 214L506 251L458 231L438 240L480 284Q464 312 424 299L391 277L391 289L370 270L368 280L330 245L335 257L306 213',blue)
  path(c,'M319 143Q300 114 320 108Q341 105 345 130Q407 114 440 171L410 158L416 169Q357 132 322 204L340 155Z',umber)
  path(c,'M350 122Q404 110 443 173L413 152L417 163L397 145L404 158L372 136L379 148Z',sun)
  path(c,'M413 187Q436 198 476 198L506 217L494 244Q449 226 425 229L391 244L417 213Z',sun)
  path(c,'M494 209Q516 209 522 218L515 237L505 244L485 228L485 219Z',blue)
  cut(c,sheet,493,217,21,2,4,-1)
  path(c,'M393 251L425 249L454 276L479 282Q448 310 393 251',umber)
  path(c,'M456 271L460 257L470 276',sheet)
  path(c,'M316 133Q306 105 327 113L337 130Q319 120 316 133',blue)
  path(c,'M389 188Q402 164 429 179L418 195L431 202L404 193L405 217Z',blue)
  path(c,'M399 170L424 176L410 168M413 184L423 181L416 190L408 190',sheet)
  oval(c,sun,414,186,4.9)
  oval(c,blue,416,187,2.6)
  for(let i=0;i<16;i++) {
    const y=158+i*4.5
    cut(c,i%3 ? umber : sun,377+2*i,y,-26-r(2,15),r(9,32),r(1.5,4),-6)
    if(i<8)cut(c,sheet,446+5*i,204+2.4*i,-13,4,2)
  }
  for(let i=0;i<13;i++)oval(c,blue,r(456,486),r(215,226),r(.9,2))
}

/** @param {Block} c @param {ReturnType<typeof random>} r */
function rapids(c,r) {
  path(c,'M0 302L256 277L486 282L551 267L737 264L800 254V570H0',sea)
  path(c,'M345 325Q451 290 555 315T800 294V350C671 292 522 374 439 333Z',mist)
  path(c,'M463 298Q670 349 800 298L800 317Q617 367 463 298M512 286L717 292L662 281',sheet)
  for(let i=0;i<56;i++)cut(c,i%4 ? mist : sheet,r(372,772),r(279,343),r(12,110),1,r(1.2,4))
  // Rushing current and the broad spiral of the standing wave.
  path(c,'M0 374Q283 302 539 394Q719 449 800 314V570H0',fir)
  path(c,'M0 355Q286 320 530 381Q680 423 800 326Q724 458 481 405Q250 357 0 381',sheet)
  path(c,'M800 369C765 449 573 378 572 489Q570 547 697 520C625 545 602 573 435 516L0 418V570H800Z',sea)
  for(let i=0;i<12;i++)cut(c,i%3 ? sea : mist,345,388+i*13,184+r(-20,60),26+i*6,r(2,6),-21)
  path(c,'M800 372Q780 419 689 412Q557 410 579 490Q618 549 740 485C706 512 558 568 541 488Q526 440 575 418L510 409Q570 402 612 409Q777 417 800 372',sheet)
  path(c,'M800 413Q776 437 743 437Q776 442 800 429M500 552Q689 581 800 471V504Q748 566 500 552',mist)
  // Leave the heart of the eddy at (668,468) plain for a hidden 42-unit head.
  for(let i=0;i<27;i++) {
    const x=r(345,574), y=r(419,539)
    cut(c,i%3 ? sea : sheet,x,y,r(15,81),r(7,26),r(1.2,4),r(-9,-1))
  }
}

/** @param {Block} c @param {ReturnType<typeof random>} r */
function ledge(c,r) {
  path(c,'M0 345L46 338L83 374L167 363L223 385L277 394L321 391L375 416L338 464L389 480L424 548L0 570Z',blue)
  path(c,'M0 345L50 338L86 374L159 367L196 389L145 384L118 400L69 380L16 416L39 377L0 385M225 387L312 389L369 415L291 415L246 470L251 426L169 447Z',fir)
  path(c,'M0 348L46 337L76 363L45 359L41 351M123 375L162 361L233 385L192 380L228 389L169 381L156 371M241 403L316 389L366 413L315 402L306 408',sun)
  path(c,'M247 376Q272 367 291 386L327 383Q344 387 345 400L314 401L258 391Z M78 354Q103 349 137 368L142 378H77',blue)
  for(let i=0;i<4;i++) {
    cut(c,sun,294+i*11,382,6,13,2.8,-4)
    cut(c,sun,89+i*11,357,8,14,2.5,-4)
  }
  for(let i=0;i<50;i++)cut(c,i%5?fir:mist,r(27,309),r(401,486),-r(22,75),r(9,24),r(1,4))
  path(c,'M0 507Q104 540 187 502Q321 472 362 495Q334 456 403 425L450 418L420 443Q465 406 527 413Q470 423 440 454Q542 408 549 462Q524 444 482 478Q442 517 533 550L478 548L562 570H0',sheet)
  path(c,'M0 522Q143 545 222 505Q297 484 343 505Q257 495 232 539Q323 485 389 510Q364 494 396 465Q370 529 447 510L427 493Q453 536 501 570H0',sea)
  for(let i=0;i<15;i++)cut(c,i%3?fir:sheet,r(0,383),r(530,565),r(55,115),r(-9,8),r(1.5,5),-12)
  for(let i=0;i<8;i++) {
    const n=i*3.3
    cut(c,sea,403+n,447+n,75,2,2,-32+n)
    cut(c,i%4?mist:sheet,347+n,486-1.1*n,80,53,2.7,52-n)
    cut(c,i%3?fir:sheet,603+n,450+n,57,49-n,2.2,34)
    cut(c,i%3?fir:sheet,733+n,450,55,-16-n,2.9,17)
  }
}

/** @param {Block} c @param {ReturnType<typeof random>} r */
function run(c,r) {
  // Sockeye bowing away from the white water. The hooked upper lip rests in the jaw.
  path(c,'M485 240Q540 207 578 230L613 225L604 249Q654 283 656 345L695 362L731 414L667 394L618 432L630 371Q576 348 552 313Q499 300 475 260',blue,sheet,5)
  path(c,'M486 247Q545 204 607 260Q648 294 647 367L637 376Q600 353 561 304L515 291L482 266Z',red)
  path(c,'M486 262C511 285 533 280 562 300Q609 354 640 366L630 371Q594 355 553 314Q504 305 486 262',sheet)
  path(c,'M513 239Q532 260 501 277L480 265L465 251L484 255L468 242L506 236Z M529 257L578 277L573 268L599 268L559 244ZM545 289L592 310L560 310M659 364L688 371L711 403L666 385L630 415L640 381',fir)
  path(c,'M512 239Q541 260 506 278Q533 258 512 239M537 233Q581 227 603 259Q556 242 537 233M648 366L683 379L707 401L672 384Z',sun)
  oval(c,sheet,498,251,7.3)
  oval(c,blue,497,251,4.3)
  for(let i=0;i<41;i++){
    const x=r(529,638), y=235+.006*(x-534)**2+r(1,18)
    oval(c,i%5 ? blue : sheet,x,y,r(1.5,3.7),r(1,2),.65)
  }
  for(let i=0;i<7;i++)cut(c,sun,532+i*4,270+i,18,15,1.7)
  path(c,'M471 227L505 234L492 237L476 230L467 239L454 226Z',blue)
  path(c,'M460 229Q462 241 468 248L474 232',sheet)
  path(c,'M601 420Q583 381 537 380Q580 395 581 412L551 397Q595 443 629 436L645 428L624 429L602 398Z M682 428Q745 421 780 375Q757 397 739 396L749 344Q732 408 682 428',sheet)
  for(const [x,y,u,v] of [[551,377,-24,-18],[565,404,-37,-15],[652,420,25,-10],[715,366,30,-54],[751,376,25,-26],[595,399,-18,-37]])cut(c,sheet,x,y,u,v,8,6)
}

/** Full bleed at 800 × 570. Cache once per size.
 * @param {Block} c */
export function alaska(c) {
  const r = random(207)
  c.save()
  c.beginPath()
  c.rect(0,0,800,570)
  c.clip()
  c.lineJoin = 'round'
  range(c,r)
  rapids(c,r)
  grizzly(c,r)
  ledge(c,r)
  run(c,r)
  for(let i=0;i<1690;i++)rect(c,i%2 ? '#ffe7a536' : '#0b283923',r(0,800),r(0,570),r(.4,2.8),r(.4,1.7))
  c.restore()
}

/** Seconds. Only three little arcs of spray over the still print.
 * @param {Block} c @param {number} t */
export function alaskaLife(c,t) {
  c.save()
  for(let j=0;j<9;j++) {
    const u = ((t*.57+j*.413)%1+1)%1, d = j%3 ? 1 : -1
    const x = (d>0?694:596)+d*(28+j*5)*u, y = 411-4*u*(1-u)*(44+j*7)
    oval(c,sheet,x,y,2+1.7*Math.sin(j),5*Math.sin(u*Math.PI),d*u)
  }
  for(const [x,y] of [[434,444],[740,474],[361,534]])star(c,x,y,5+4*Math.sin(t*3+x),sheet)
  c.restore()
}
