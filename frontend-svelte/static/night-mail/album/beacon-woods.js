import { line, oval, path, rect, shape } from '../ink.js'
import { block, cut, masked, sky, disk, streak, sheen, sparkle, pine,
  ink, dark, sea, ivory, gold, flame, wine } from './beacon-ink.js'

function ridge(c,r,y,h,col,light) {
  const heights=[0,570]
  let trend=r(-1,1)
  for(let x=-4;x<806;x+=6) {
    trend=trend*.93+r(-.18,.18)
    const b=y+h*(trend+Math.sin(x/83+y)*.68+Math.sin(x/37-y)*.25)
    heights.push(x,b)
  }
  shape(c,col,[...heights,800,570])
  if(light)for(let j=2;j<heights.length-2;j+=2){
    const x=heights[j], b=heights[j+1]
    if(heights[j+3]<b)cut(c,light,x,b,34,r(16,67),r(1,8),6)
  }
}

function rosebay(c,x,y,s) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  for(let i=0;i<5;i++) {
    c.rotate(2*Math.PI/5)
    path(c,'M0 4C-18 0 -31 -37 -18 -41Q-7 -46 -1 -38Q13 -52 23 -39Q28 -8 0 4','#fd9b89',wine,2)
    cut(c,ivory,-4,-4,-10,-33,6,-4)
    cut(c,'#de4457',5,0,12,-33,12,7)
    line(c,wine,1.5,[0,2,4,-21])
    oval(c,gold,4,-21,3)
  }
  oval(c,wine,0,0,7)
  oval(c,ivory,0,0,4)
  c.restore()
}

function gorge(c,r) {
  const shadow='#0b303b', forest='#225c51', moss='#6d974e', pear='#c2c75f'
  sky(c,r,226,'#e86457','#ffac68','#ffe389')
  disk(c,550,111,94,'#ffefb1','#ffc761')
  streak(c,-52,51,409,'#ffdf8e')
  streak(c,579,101,258,'#f6875b')
  path(c,'M102 48L126 48L105 39L148 45L176 62L193 59L189 66L214 61L253 70L237 72L246 77L214 73L194 78L163 72L151 81L141 71L159 64L139 56Z',dark)
  cut(c,ivory,121,47,48,20,3,-7)
  cut(c,ivory,185,70,48,0,2,-10)
  ridge(c,r,132,34,'#d5725b',null)
  ridge(c,r,177,43,'#8d6e66','#c88364')
  ridge(c,r,212,40,'#547879','#a3956d')
  ridge(c,r,253,38,'#2b6d67','#679584')
  // The New River braids around a bend, emerging under the long span.
  const river='M393 263C287 316 560 284 397 357Q263 403 318 430Q464 454 428 494L261 575H689Q724 466 488 418Q359 389 519 335Q565 293 417 282Q358 278 393 263Z'
  path(c,river,'#92d0a0')
  masked(c,river,()=>{
    path(c,'M399 287Q550 317 402 369Q276 415 426 452Q521 485 354 570H628Q680 480 460 430Q306 401 495 332Q537 300 399 287Z',sea)
    for(let i=0;i<96;i++) {
      const t=r(),x=456+87*Math.sin(t*7+2.49), y=306+t*239
      cut(c,i%3?'#d9e29a':forest,x+r(-61,25),y,r(12,87)*t,-4,r(1,5),-3)
    }
  })
  for(const [x,y,w] of [[488,529,56],[443,462,21],[551,510,39],[380,403,14],[404,397,18],[446,343,13]]) {
    oval(c,ivory,x,y,w,3)
    shape(c,shadow,[x-w*.6,y,x-w*.12,y-w*.3,x+w*.53,y-w*.1,x+w*.7,y+1])
    cut(c,ivory,x-w,y+5,w*1.7,1,2,-5)
  }
  // Both banks of the gorge. Bands of stone show below the tree line.
  for(let i=0;i<2;i++){
    c.save()
    if(i){ c.translate(800,0); c.scale(-1,1) }
    const crag=i?'M-30 185L102 207L126 257L285 295L326 323L299 336L355 364L315 411L174 506L161 570H-30Z':'M0 165L111 198L150 245L247 278L352 307L319 333L367 339L251 396L351 449L364 511L213 570H-5Z'
    path(c,crag,shadow)
    masked(c,crag,()=>{
      path(c,'M0 162L48 361L53 263L142 354L128 312L220 431L210 376L364 462L339 381L368 311L346 125Z',forest)
      path(c,'M-8 174L63 284L72 266L117 321L103 272L160 326L154 296L224 355L314 320L348 351L386 323L310 163Z',moss)
      path(c,'M29 245L147 302L168 360L159 349L179 424L131 383L128 351L94 335L99 350L62 315Z M196 337L299 377L283 421L235 385L222 402Z','#577863')
      for(let j=0;j<102;j++){
        const x=r(0,330),y=r(236,410)
        cut(c,j%4?shadow:'#9d994c',x,y,r(-4,28),r(9,68),r(1.6,5.5))
      }
    })
    for(let j=0;j<91;j++){
      const x=r(0,268),y=183+(i?22:2)+.44*x+r(-8,40),z=r(4,19)
      oval(c,j%5?forest:moss,x,y,z,z*.74)
      cut(c,j%5?moss:pear,x-z,y,1.6*z,-z*.34,4,-5)
    }
    for(let j=0;j<9;j++)pine(c,r,r(-12,177),r(255,351),r(40,134),shadow,forest)
    c.restore()
  }
  // A steel lattice arch over the pines.
  const top=x=>179+.00215*(400-x)**2
  for(let i=0;i<=24;i++){
    const x=100+25*i,y=top(x),z=top(x+25)
    if(i%2===0) {
      line(c,shadow,7,[x,155,x,y])
      line(c,'#b95237',2,[x-2,155,x-2,y])
    }
    if(i===24)break
    line(c,dark,5,[x,y,x+25,z,x,z-y>0?y+31:y+26,x+25,z+26])
    line(c,dark,3,[x,y,x+25,z+26])
    line(c,'#f37143',2.5,[x,y-2,x+25,z-2])
    line(c,'#ba4434',2.7,[x,y+27,x+25,z+27])
  }
  for(let x=0;x<802;x+=12)rect(c,shadow,x,131,2,10)
  rect(c,shadow,0,130,800,3)
  rect(c,shadow,0,139,800,16)
  rect(c,'#e55a39',0,139,800,6)
  for(let x=0;x<802;x+=16)line(c,'#995035',2,[x,154,x+8,146,x+16,154])
  for(const x of [428,544,687]) {
    const color=x===544?wine:shadow
    rect(c,color,x,121,28,11)
    rect(c,color,x+28,125,10,7)
    rect(c,ivory,x+29,125,5,3)
    for(const k of [5,19,32])oval(c,dark,x+k,133,3)
  }
  for(const [x,y] of [[196,296],[237,321]]){
    oval(c,gold,x-4,y,5,10,-.7)
    oval(c,flame,x+4,y-2,5,11,.2)
    cut(c,dark,x,y-3,3,12,3)
  }
  // Warm sandstone ledge and blooming rosebay in the foreground.
  path(c,'M0 312L80 351L161 365L230 420L202 503L345 569H0Z M793 296L743 359L683 410L596 535L568 570H808Z',shadow)
  path(c,'M-8 346L53 338L155 351L221 395L176 401L147 386L64 387L-2 374Z','#e98a4f')
  path(c,'M0 331L51 313L144 311L172 348L225 380L129 372L105 352L28 356Z','#f9c25f')
  for(let j=0;j<7;j++)cut(c,'#a3533e',28,359+j*3,140+j*6,9+j*2,2,-4)
  for(let j=0;j<16;j++)cut(c,j%2?moss:forest,r(5,143),r(404,442),r(49,104),r(23,62),r(3,8))
  for(const [x,y,z] of [[8,437,308],[43,352,163],[764,539,265],[709,516,167],[212,510,108]])pine(c,r,x,y,z,shadow,moss)
  for(const [x,y,a] of [[86,572,1],[721,564,-1]]){
    for(let j=0;j<32;j++){
      const u=r(-96,186)*a,v=r(-139,22)
      cut(c,[shadow,forest,moss][j%3],x,y,u,v,r(17,43),16*a)
      cut(c,j%3?pear:forest,x,y,u,v,2,16*a)
    }
  }
  for(const [x,y,s] of [[57,471,1.13],[122,510,.78],[672,513,.93],[749,451,1.36],[789,523,.92]])rosebay(c,x,y,s)
}

export const arch = c => block(c,1977,gorge)

function winter(c,r) {
  const chalk='#fff7db', snow='#dae9e8', blue='#39668c', fog='#87b7c5', ice='#6298b2', berry='#ad3240'
  sky(c,r,258,'#325e8b','#6ba7be','#ffcd96','#ffebc4')
  streak(c,11,134,448,'#ffe6bf')
  streak(c,403,98,324,'#8dc3cf')
  streak(c,226,81,221,'#a5cfda')
  ridge(c,r,193,52,ice,snow)
  ridge(c,r,252,39,blue,fog)
  for(let i=0;i<31;i++){
    const x=r(0,812)
    pine(c,r,x,r(262,327),r(74,183),x<137||x>656?ink:blue,fog)
  }
  path(c,'M0 263L99 261L229 338L427 284L800 310V570H0Z',snow)
  path(c,'M0 312L168 291L136 290L346 287L524 326L450 390L0 457Z',fog)
  // Winding stream below the stone foundations.
  const stream='M191 310Q268 336 230 356C183 377 59 402 144 445Q248 474 336 465Q463 472 289 572H680Q608 452 353 427Q232 421 299 380Q413 343 252 300Z'
  path(c,stream,blue)
  masked(c,stream,()=>{
    path(c,'M164 342Q234 359 150 402T332 459Q439 460 443 499Q457 527 350 577H528Q735 511 326 443Q181 424 241 389Q393 336 252 278Z',ice)
    for(let i=0;i<151;i++){
      const x=r(105,562),y=r(310,566)
      cut(c,i%4?ink:chalk,x,y,r(17,102),r(-12,14),r(1,5),2)
    }
    for(let j=0;j<14;j++)cut(c,j%3?'#a17972':'#e27857',159+(j%4)*20,328+4*j,r(18,92),-3,r(2,5),1)
  })
  path(c,'M0 479Q74 398 218 465Q92 450 86 477Q240 464 302 537L261 528L311 570H0Z',chalk)
  path(c,'M333 419L498 358H691L800 330V570H697Q759 543 661 503Q570 470 402 444L587 458Z',chalk)
  path(c,'M404 434Q502 389 799 375L719 402L766 396L577 440L656 415Z M566 454L803 426L680 475L777 454L713 484Z',fog)
  for(const [x,y,w,h] of [[181,294,69,58],[447,325,119,88]]){
    rect(c,dark,x-w,y,w,h)
    for(let i=0;i<4;i++)for(let j=0;j<4;j++){
      rect(c,(j+i)%3?blue:ice,x-w+j*w/4+1,y+i*h/4,w/4-3,h/4-3)
    }
    shape(c,dark,[x-w,y+2,x-w+31,y+8,x-w+19,y+h,x-w-16,y+h+4])
  }
  // A scarlet bridge with a scalloped portal and light at its far end.
  path(c,'M96 225L223 178L624 98L604 398L104 315Z',berry,dark,6)
  path(c,'M103 234L550 184L551 251L451 240L146 257Z',wine)
  for(let i=0;i<39;i++){
    const t=i/39,x=111+398*t**1.5
    line(c,i%5?flame:wine,i%5?3:4,[x,231-.112*(x-98),x,302+.16*(x-94)])
  }
  path(c,'M94 297L527 353V389L92 312Z',dark)
  cut(c,flame,89,299,449,62,7)
  for(let i=0;i<8;i++)cut(c,ink,128+i*46,310+i*6,48,10,4)
  for(const [x,y,w,h] of [[141,258,48,32],[221,248,66,49],[322,237,71,66],[425,229,74,74]]){
    rect(c,dark,x-4,y-4,w+8,h+8)
    rect(c,ink,x,y,w,h)
    rect(c,'#ffbe65',x+3,y+4,w-6,h-8)
    rect(c,chalk,x-8,y+h-2,w+16,6)
    if(x!==322){
      line(c,berry,6,[x+1,y+h-4,x+w-4,y+4])
      line(c,berry,6,[x+1,y+4,x+w-4,y+h-4])
    }
  }
  path(c,'M517 204L620 103L747 218L733 378L515 389Z',flame,dark,6)
  path(c,'M512 209L618 101L750 214L740 240L623 148L523 239Z',berry)
  for(let i=0;i<15;i++){
    const x=512+i*15
    line(c,berry,2,[x,112+Math.abs(622-x)*.98,x,378])
  }
  path(c,'M544 385V262L566 235H675L702 260V380Z',dark,ivory,7)
  path(c,'M698 377L677 280L572 265L548 382Z',ink)
  path(c,'M553 365V300L571 281L621 283L630 298V364Z','#ffc87c')
  path(c,'M549 341L578 326L604 338L632 325V369H548Z',ice)
  path(c,'M548 359L631 344V363L703 379L546 386Z',snow)
  for(let i=0;i<5;i++)line(c,blue,3,[648+i*8,282-i*2,646+i*9,357+i*3])
  oval(c,berry,619,196,21)
  oval(c,dark,619,196,16)
  line(c,'#ffe8bc',4,[619,181,619,211])
  line(c,'#ffe8bc',4,[604,196,634,196])
  // Layers of snow and blue light on the shingles.
  path(c,'M67 247L176 181L615 96L510 211Z',ink)
  path(c,'M54 233L165 174L615 90L506 196Z',chalk)
  path(c,'M60 236L266 201L455 151L438 164L550 148L501 201Z',snow)
  for(let i=0;i<14;i++){
    const x=85+i*26
    cut(c,i%3?fog:chalk,x,225-i*2.6,85,-44-i*3,2)
  }
  path(c,'M480 206L614 86L776 224L746 236L616 127L500 225Z',ink)
  path(c,'M468 201L575 98Q612 65 654 107L777 210Q787 224 764 227L620 113L503 208Z',chalk)
  // Tufts of ice on the stream and overlapping banks of snow.
  for(const [x,y,w] of [[137,435,41],[205,455,29],[453,509,73],[597,549,42],[274,416,20],[105,481,69]]){
    oval(c,ink,x,y,w,w*.38)
    oval(c,ice,x-4,y-7,w*.89,w*.35)
    oval(c,chalk,x-3,y-12,w*.8,w*.28)
    cut(c,chalk,x-w,y+w*.37,w*2.4,0,5,3)
  }
  for (const [x,y,s] of [[39,453,377],[92,391,132],[785,440,395],[731,540,146]])pine(c,r,x,y,s,dark,chalk)
  path(c,'M-5 572V539Q92 504 180 553Q241 512 353 572Z M609 555Q667 512 707 522Q735 475 804 492V572H618Z',chalk)
  for(const [x,y] of [[82,556],[722,515]]){
    for(let j=0;j<7;j++)cut(c,blue,x,y,-39+j*12,-(11+(7*j)%24),3,6)
  }
  for(let j=0;j<18;j++) {
    cut(c,fog,r(0,186),r(498,575),r(44,146),r(-14,21),r(2,5))
    cut(c,fog,r(582,810),r(501,571),r(56,190),r(-25,8),r(2,7))
  }
  path(c,'M-8 56L182 8L292 21L393 0L327 24L379 40L263 23L180 23L83 52L158 70L201 59L171 78L239 102L57 65L-6 88Z',ink)
  cut(c,chalk,0,50,174,-36,9)
  for(const [x,y] of [[125,59],[265,16],[309,29],[226,93]]) {
    line(c,ink,3,[x,y,x+34,y+20,x+66,y+21])
    line(c,ink,2,[x+49,y+20,x+63,y+12])
    for(let j=0;j<5;j++)oval(c,j%3?flame:berry,x+48+j*3,y+21+(j*7)%17,4)
  }
  for(let i=0;i<164;i++)oval(c,'#ffffedb5',r(0,800),r(0,570),r(.7,2.9))
}

export const bridge = c => block(c,1840,winter)
export function flakes(c,t) {
  for(let i=0;i<30;i++){
    const y=(i*173+t*(13+i%3*5))%590-10
    const x=14+(197*i)%776+10*Math.sin(i+t)
    if(x>3&&x<797&&y>3&&y<567&&(x<326||x>389||y<238||y>306))oval(c,'#fffbe3cd',x,y,1.5+i%3*.6)
  }
}

function maple(c,x,y,w,a,color) {
  c.save()
  c.translate(x,y)
  c.rotate(a)
  c.scale(w/50,w/50)
  path(c,'M-1 37L-3 16L-26 21L-23 14L-45 -3L-37 -4L-39 -19L-25 -16L-24 -25L-10 -8L-18 -39L-8 -34L0 -55L9 -35L18 -40L12 -10L26 -23L26 -16L39 -19L37 -5L45 -4L23 13L26 21L2 16L1 37Z',color)
  for(const [u,v] of [[0,-53],[29,-14],[-29,-15],[21,12],[-22,12]])cut(c,'#761b3ba6',0,9,u,v,2.3)
  c.restore()
}

function still(c,r) {
  const plum='#442745', lake='#257382', iris='#675780', shadow='#15334a', apricot='#ffbd6d'
  sky(c,r,241,'#44969f','#bce3be','#ffdea1')
  disk(c,542,126,85,'#fff6ce','#ffdfa4')
  streak(c,375,81,208,'#ffe9ac')
  streak(c,528,142,311,'#ffd678')
  // The first light reaches the crests and catches their reflection.
  const whiteMtn='M-5 209L89 176L158 185L257 141L296 141L336 116L366 122L434 77L524 139L578 128L650 165L701 135L820 184V259H-5Z'
  for(const image of [1,-1]) {
    c.save()
    if(image===-1){
      c.beginPath()
      c.rect(0,245,800,189)
      c.clip()
      c.translate(0,489)
      c.scale(1,-1)
    }
    path(c,whiteMtn,iris)
    path(c,'M181 204L337 113L313 151L378 114L358 144L434 77L383 165L420 141L339 228L300 214L325 182L265 192L274 172Z M452 154L538 136L569 129L538 153L518 150L449 185Z',plum)
    path(c,'M440 140L434 77L524 139L481 130L510 154L477 146L422 210L469 128L449 107Z M257 139L295 139L266 154L245 171Z M576 127L650 165L578 151L553 175Z',apricot)
    for(let j=0;j<14;j++)cut(c,j%3?iris:'#eda667',432+j*3,82+j*2,4+j*2,28+j*2,2,3)
    path(c,'M0 105Q77 111 180 191L232 176L324 205L369 192L463 224L547 198L622 216L761 167L804 152V252H0Z',shadow)
    for(let j=0;j<158;j++){
      const x=r(0,812),y=190+38*Math.sin(x*.005)-((x-395)/68)**2
      const col=[wine,plum,'#d84536','#d85733','#e67b27',gold][j%6]
      oval(c,col,x,y+10,r(9,29),r(8,27))
      cut(c,j%3?gold:flame,x-12,y+12,23,-10,4,-6)
    }
    path(c,'M0 224L153 237L290 229L375 239L494 228L571 204L664 180L800 171V249H0Z',shadow)
    for(let j=0;j<34;j++){
      const x=r(0,800),y=216+12*Math.cos(x*.016)
      shape(c,shadow,[x-12,y+30,x,y-r(3,31),x+12,y+30])
    }
    c.restore()
  }
  rect(c,'#185b78a8',0,244,800,330)
  rect(c,lake,0,412,800,164)
  for(let j=0;j<251;j++){
    const x=r(-66,800),y=r(245,574)
    cut(c,j%4?lake:'#79af99',x,y,r(5,124),r(-1,2),r(.8,4))
  }
  // A distant promontory and a lane of sunlight on the lake.
  sheen(c,r,529,247,177,157,'#ffcf69')
  path(c,'M514 251Q641 233 777 197L812 181V253Z',shadow)
  for(let j=0;j<24;j++){
    const x=r(569,820)
    pine(c,r,x,249,r(21,50)+(x-570)*.44,shadow,iris)
    cut(c,shadow,x-8,245,r(4,19),r(17,78),r(5,14))
  }
  for(let i=0;i<14;i++)cut(c,lake,r(492,680),r(260,321),r(80,266),-2,4)
  for(const [x,y,z] of [[187,316,1],[272,298,.62]]){
    c.save()
    c.translate(x,y)
    c.scale(z,z)
    path(c,'M-32 2Q-11 -13 8 -5L11 -18Q12 -29 21 -26L25 -21L40 -18L23 -16L24 1Z',dark)
    cut(c,ivory,-26,1,67,1,3,2)
    cut(c,ivory,10,-11,11,-1,3)
    oval(c,flame,18,-21,2)
    for(let j=0;j<5;j++)oval(c,ivory,-15+j*4,-3-j%2*2,1)
    c.restore()
  }
  // A wood-and-canvas canoe, brass fastenings and a single maple paddle.
  for(let j=0;j<6;j++)cut(c,j%2?'#daa564':'#e9c275',484+j*5,348+j*6,78+j*4,-1,5,1)
  for(let j=0;j<43;j++)cut(c,j%3?shadow:wine,r(130,606),r(482,570),r(37,174),1,r(3,10))
  const hull='M91 372Q181 436 380 414Q597 411 732 338Q697 387 685 439Q651 496 452 506Q245 520 151 460Q135 420 91 372Z'
  path(c,hull,wine,dark,7)
  masked(c,hull,()=>{
    path(c,'M107 381Q322 498 745 333Q671 399 645 450Q427 508 214 475Q163 440 107 381Z',flame)
    path(c,'M153 410C217 483 579 453 721 369Q561 479 279 468Q222 467 203 452Z','#ff9160')
    for(let j=0;j<8;j++)cut(c,j%3?wine:gold,81,404+j*7,667,-50,2,168)
    for(let j=0;j<19;j++){
      const x=169+j*28
      oval(c,ivory,x,447-((x-330)/47)**2,2.4)
    }
  })
  const rim='M91 372Q148 425 369 421Q605 414 732 338Q571 382 355 381Q181 393 91 372Z'
  path(c,rim,dark,ivory,5)
  masked(c,rim,()=>{
    for(let j=0;j<18;j++)cut(c,'#ac653b',151+28*j,372,-37,69,8,-8)
    path(c,'M162 355H209L273 434H252Z M617 346L658 360L599 400H558Z',apricot)
    path(c,'M521 361H594L558 411H483Z',gold)
  })
  path(c,'M432 338L454 358L442 365L434 358L268 498Q246 534 190 550L174 533Q204 491 259 488L424 350L420 344Z','#edab42',dark,4)
  cut(c,ivory,191,531,113,-65,4)
  cut(c,wine,191,538,70,-45,7,3)
  for(let j=0;j<18;j++)cut(c,j%3?'#b0cdaa':ivory,r(62,716),r(508,570),r(47,142),-2,3)
  // A maple canopy frames the White Mountains.
  path(c,'M-9 -1H108L98 51L151 40L253 21L285 3L326 5L275 33L336 43L365 72L322 54L243 49L172 74L258 100L211 108L133 86L84 115L63 228L90 385L116 577H-8Z',plum)
  path(c,'M0 91L31 167L25 94L61 132L49 222L55 354L173 189L89 375L119 541L69 556L49 366L29 461L33 207Z',dark)
  for(let j=0;j<10;j++)cut(c,j%3?'#af4f3a':gold,22+j*3,155,19+j*5,r(177,419),3,27)
  for(let i=0;i<118;i++){
    const x=r(0,387),y=152-.45*x+r(-139,36)
    maple(c,x,y,r(19,59),r(-2,2),[wine,flame,'#db3d29','#f98828',gold][i%5])
  }
  for (const [x,y,w,a,color] of [[156,123,67,2.58,flame],[301,78,52,2.93,gold],[99,196,47,-2.42,gold],[222,170,31,1.36,flame],[619,500,24,.84,'#ffb33b'],[729,474,19,-.83,flame]])maple(c,x,y,w,a,color)
  for(let j=0;j<32;j++){
    const x=j%2?r(-3,102):r(767,813)
    cut(c,j%4?dark:gold,x,577,r(-42,56),-r(37,153),r(3,18),13)
  }
}

export const canoe = c => block(c,1901,still)
export function ripples(c,t) {
  for(let i=0;i<7;i++)sparkle(c,520+47*Math.sin(i*4),271+i*13,t,i*3.1)
}
