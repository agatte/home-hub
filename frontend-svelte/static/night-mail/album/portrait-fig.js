// The same broken whisker, peach nose and little cream moustache as the stamp mascot.
import { line, oval, path, random, rect, star, TAU, wash } from '../ink.js'
import { ink, cream, gold, copper, ember, mint, teal, cut, within } from './portrait-sky.js'

/** @typedef {CanvasRenderingContext2D} Press */
const black='#050f21', midnight='#122740', fur='#234459', storm='#387184', rust='#823033'
const head='M177 327Q141 259 144 166Q146 150 164 158Q225 171 301 227Q410 189 512 212Q560 157 617 131Q635 118 639 138Q658 225 625 293Q669 342 662 391L679 383L666 432L685 425Q675 464 644 495L663 488Q625 560 537 578L546 584Q444 617 321 584L331 594Q256 583 213 548L234 547Q159 522 137 469L158 477L126 419L143 426Q136 380 177 327Z'

/** @param {Press} c */
function coat(c) {
  const r=random(854)
  path(c,head,black,cream,8)
  within(c,head,()=>{
    path(c,'M178 333Q136 169 158 146L288 180L487 161L644 98L625 308L652 343L610 327Q645 352 650 394L625 379L657 436L590 414L569 493L533 473L488 525L450 465L388 472L365 429L284 481L263 454L176 487L212 423L155 438L194 377L141 406Z',midnight)
    path(c,'M166 362L217 272L303 264L328 358L282 357L290 371L218 409L234 380L187 408L212 358ZM531 257L626 223L614 284L651 345L603 316L618 353L548 328Z',fur)
    path(c,'M144 229L162 174L200 208L180 201L212 299L188 269L187 311M628 135L611 247L579 273L611 207L583 215Z',storm)
    path(c,'M160 165C213 181 260 211 286 245L219 277L201 266L185 280Q166 213 160 165M529 226Q587 152 625 139L613 235L593 251L566 242L559 253Z',rust,ink,6)
    path(c,'M166 172Q221 203 241 231L225 224L241 247L219 236L224 253L203 237L201 255Q181 215 166 172M555 222L619 148L604 227L593 207L585 237L579 214L565 241Z',ember)
    path(c,'M166 174Q219 190 262 233L192 195L211 231L172 187M612 153L598 207L592 193L558 218Z',gold)
    path(c,'M177 318Q137 412 218 506L165 472L213 533L266 540L210 488L236 494L227 465L212 451L222 421L179 447L194 412L168 425L201 365L177 382Z',fur)
    path(c,'M466 353L419 369L393 324L405 421L384 465L439 439L457 461L460 421L485 398Z',fur)
    path(c,'M424 362L435 377L448 351L461 370L448 399L453 430L464 449L421 473L431 425Z',midnight)
    for(const d of [-1,1]){
      for(let j=0;j<98;j++){
        const f=r(), y=321+218*f
        const x=(d<0?253:568)+d*r(0,76)
        const color=j%4 ? (j%2?black:fur) : (j%9 ? storm : gold)
        cut(c,color,x,y,d*r(23,59),-23+f*55,r(.8,3.3),-d*r(3,10))
      }
    }
    for(let i=0;i<17;i++){
      cut(c,i%4?storm:cream,181+i*1.5,218+i*3,8,-28,1.8,3)
      cut(c,i%4?storm:cream,614-i*2,211+i*2,-1,-36,1.8,-2)
    }
    // Comb a second, finer pass of copper and blue light around each cheek.
    for(let i=0;i<12;i++) {
      cut(c,i%4 ? fur : storm,281+i*3,555-i*3,-60, -14+i*.6,2.4,-11)
      cut(c,i%3 ? fur : storm,494+i*7,436-i*4,-31,-7-i*3,2.1,-6)
      cut(c,i%4 ? storm : gold,582+i*5,502-i*6,37,-19,1.8,3)
    }
    path(c,'M165 358L149 414L167 403L151 438L173 429L167 458L191 490L151 477L175 511L121 467Z M649 336L639 348L661 376L649 365L663 408L675 373Z',gold)
  })
  path(c,head,null,ink,4)
}

/** @param {Press} c @param {number} x @param {number} y @param {number} s */
function eye(c,x,y,s) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  c.rotate(-.09)
  path(c,'M-92 -49Q-37 -89 11 -76Q78 -71 78 -2Q71 76 11 76Q-66 82 -76 -3L-67 7Z',black)
  oval(c,wash(c,-67,68,'#903126','#f69525','#ffc23b','#ffdf74'),0,0,62,66)
  for(let i=0;i<47;i++){
    const a=TAU*i/47,u=Math.cos(a),v=Math.sin(a)
    cut(c,i%4?'#9e482b94':cream,u*59,v*63,-u*19,-v*17,.9+i%3,.9)
  }
  oval(c,black,10,-5,38,58)
  path(c,'M-12 -50Q28 -76 44 -26Q28 -44 -12 -25Z',fur)
  path(c,'M-47 13Q-43 39 -22 45L-21 52Q-49 46 -47 13',cream)
  oval(c,cream,26,-34,11.5)
  oval(c,mint,6,-19,4.5)
  star(c,28,-32,18,'#fff8d6')
  cut(c,storm,-61,53,102,11,4,20)
  cut(c,black,-85,-31,135,-36,10,-37)
  cut(c,storm,-74,-54,83,-22,3,-11)
  c.restore()
}

/** @param {Press} c */
function muzzle(c) {
  path(c,'M324 540L396 470L487 459L550 513L498 546Q484 587 444 581Q407 579 381 556Z',ink)
  path(c,'M392 533L507 520Q502 553 470 561L461 566L454 560Q408 561 392 533Z','#d99a62')
  path(c,'M408 529L494 519Q488 542 469 548L447 552L453 547Q426 548 408 529',cream)
  path(c,'M437 456C388 441 313 493 346 533Q378 573 453 525C494 552 549 533 548 499Q544 449 476 449L459 420Z',cream,black,5)
  path(c,'M344 501Q365 468 423 468L396 472L419 476L376 488L371 484L354 504M460 447L506 459L527 479L500 467L514 486L483 462Z','#fffbd4')
  path(c,'M350 521Q386 558 445 514L451 526Q384 570 350 521M461 513Q514 538 541 500Q534 551 461 524Z','#e2a069')
  path(c,'M423 467Q424 452 452 456Q488 447 487 466L459 491Q451 496 443 487Z',black)
  path(c,'M428 464Q453 454 481 460Q480 472 455 485Q439 479 428 464Z','#f47752')
  cut(c,cream,435,464,22,-3,4,-2)
  path(c,'M454 487L454 506Q428 540 401 536M454 506Q479 530 499 525',null,ink,5)
  for(const [x,y] of [[373,506],[387,494],[394,512],[511,489],[523,501],[502,501]])oval(c,copper,x,y,3)
  // A little kink splits the lowest left whisker.
  path(c,'M370 495Q224 464 58 460M367 510Q225 493 85 535M532 474Q645 419 756 392M539 492Q636 456 692 445M533 507Q600 499 705 525',null,ink,5.8)
  path(c,'M370 494Q223 463 58 459M367 509Q224 492 85 534M532 473Q645 418 756 391M539 491Q636 455 692 444M533 506Q600 498 705 524M365 525Q292 531 237 555L224 571M217 573L198 585',null,cream,3.3)
}

/** @param {Press} c @param {number} x @param {number} y @param {number} s @param {number} side */
function lens(c,x,y,s,side) {
  c.save()
  c.translate(x,y)
  c.rotate(-.13)
  c.scale(s,s*.94)
  oval(c,black,0,3,90,90)
  oval(c,'#70332a',0,0,85)
  oval(c,wash(c,-80,81,'#d57835','#7b362f','#4e2630','#231b2c'),0,0,81)
  oval(c,black,0,-3,76)
  oval(c,wash(c,-76,70,'#fff5bc',gold,copper,'#86432a',gold),0,-3,72)
  oval(c,cream,0,-4,64)
  oval(c,ink,0,-3,61)
  c.save()
  oval(c,wash(c,-56,54,'#112940','#157185','#3eaaae','#a7e2bd'),0,-3,54)
  c.clip()
  if(side>0) oval(c,cream,26+side*9,16,25)
  else star(c,19,-7,9,cream)
  path(c,'M-70 23L-17 2L-2 16L12 9L30 23L67 8V69H-65',teal)
  path(c,'M-69 10L-26 30L-3 19L27 34L65 9V61H-69',ink)
  path(c,'M-48 -16L-16 -49L0 -52L-42 -4M-35 1L11 -54L20 -54L-32 13','#a9faf1a8')
  if(side<0) {
    path(c,'M-13 5L-1 -3L4 2L12 -9L15 -1L26 -13L19 6L5 11L-4 9Z',cream)
    cut(c,mint,-24,13,53,-4,3,-3)
  }
  cut(c,cream,-7,-22,53,-4,3,2)
  cut(c,mint,-34,36,71,-1,2.6,3)
  c.restore()
  for(let i=0;i<12;i++){
    const a=TAU*i/12
    oval(c,ink,68*Math.cos(a),68*Math.sin(a)-3,2.7)
    oval(c,cream,68*Math.cos(a),68*Math.sin(a)-4,1.3)
  }
  star(c,45,-55,12,'#fffae0')
  c.restore()
}

/** @param {Press} c @param {number} count */
function goggles(c,count) {
  c.save()
  c.translate(414,242)
  c.rotate(-.114)
  path(c,'M-250 -20Q-44 -45 200 -14L210 35L-250 37Z','#762e28',black,9)
  path(c,'M-248 -7L202 -5M-243 26L204 22',null,gold,3)
  for(let i=0;i<42;i++)line(c,copper,2,[-237+i*10,6,-232+i*10,6])
  for(const x of [-221,184]) {
    rect(c,ink,x-5,-22,23,58)
    rect(c,gold,x,-17,13,48)
    oval(c,ink,x+6,7,4)
  }
  path(c,'M-35 6C-33 -39 37 -40 38 7L21 15Q-1 -10 -20 16Z',gold,ink,5)
  path(c,'M-18 -10Q-1 -25 18 -11',null,cream,3)
  c.restore()
  lens(c,321,253,1,-1)
  lens(c,507,232,.94,1)
  if(count>=36) {
    // The enamel envelope carries exactly the three feather silhouette of the Starling.
    c.save()
    c.translate(415,282)
    c.rotate(-.105)
    for(const d of [-1,1]){
      c.save()
      c.scale(d,1)
      path(c,'M19 -12Q59 -9 102 -31L89 -7L70 -3L75 2L50 13L49 19L19 20Z',gold,ink,3.5)
      path(c,'M27 -3L89 -20M34 7L68 -3M30 16L48 11',null,copper,3)
      cut(c,cream,33,-5,58,-18,4,4)
      star(c,72,-9,9,cream)
      c.restore()
    }
    path(c,'M-31 -19H31V21H-31Z',gold,ink,5)
    path(c,'M-27 -15H27V15H-27Z',cream)
    line(c,copper,3,[-25,-11,0,5,25,-11])
    oval(c,ember,0,6,9)
    star(c,0,5,6,cream)
    c.restore()
  }
}

/** @param {Press} c @param {number} count */
export function mascot(c,count) {
  coat(c)
  eye(c,329,405,1)
  eye(c,535,388,.92)
  muzzle(c)
  goggles(c,count)
}
