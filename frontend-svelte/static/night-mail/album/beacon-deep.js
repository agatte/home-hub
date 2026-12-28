import { line, oval, path, rect, shape, star, wash } from '../ink.js'
import { block, cut, masked, sky, disk, streak, gull, water, sheen, sparkle, rays,
  ink, dark, jade, sea, ivory, gold, flame, wine } from './beacon-ink.js'

function cape(c,r) {
  const pearl='#fbf3c8', mist='#99d6c4', blue='#164369', surf='#237b93', navy='#101f3e'
  sky(c,r,361,'#ffc758','#ffeb90','#fead63')
  rays(c,569,205,170,'#fff2b775',52)
  disk(c,569,205,177,'#f35533','#f48c3d')
  streak(c,3,91,315,pearl)
  streak(c,625,224,315,'#ffaf49')
  streak(c,477,261,397,'#ffbe50')
  for (const [x,y,w,a] of [[70,102,61,-.2],[151,63,42,.27],[743,55,27,.1],[692,42,35,-.16]])gull(c,x,y,w,navy,a)
  path(c,'M584 364Q640 334 692 357Q733 318 800 340V378H584',surf)
  water(c,r,361,blue,surf,mist)
  sheen(c,r,621,364,190,135,'#fd8f47')
  // A rising humpback, with barnacled jaw and a pleated throat.
  const body='M36 445Q67 410 100 302Q139 197 294 133Q332 113 374 116Q449 79 542 66Q646 52 664 84Q681 100 675 118C672 160 587 295 419 358Q337 392 313 473L181 505Z'
  path(c,body,navy,navy,6)
  masked(c,body,()=>{
    path(c,'M80 385Q135 220 323 170Q585 29 730 135L690 8L12 119Z',blue)
    path(c,'M68 420L100 341Q142 225 268 188Q186 236 149 304Q227 223 360 193Q221 260 237 363L119 480Z',blue)
    cut(c,surf,123,291,216,-155,16,-68)
    cut(c,mist,308,133,311,-66,6,-29)
    for(let i=0;i<21;i++){
      const y=62+i*6
      cut(c,i%3?'#48a5b47a':mist,201+i*2,208+i*4,414,-219+y*.69,i%3?2.2:1.6,-59)
    }
    for(let i=0;i<14;i++)cut(c,surf,65+i*5,412+i*5,78+i*4,-186,3,-40)
    path(c,'M293 423C305 311 462 243 513 224Q633 167 677 90Q672 199 560 327L337 478Z',mist)
    path(c,'M332 415Q458 277 578 208Q646 165 688 92V358Z',pearl)
    for(let i=0;i<17;i++){
      const x=297+i*14
      const d='M'+x+' 426Q'+(x+8)+' '+(313+i*3)+' '+(476+i*11)+' '+(244-i*7)+'Q'+(603+i*5)+' '+(167-i*2)+' 679 97'
      path(c,d,null,i%3?blue:navy,2.7)
    }
    path(c,'M466 232Q612 188 677 94',null,navy,10)
    cut(c,pearl,494,221,175,-126,4,33)
    for(let i=0;i<105;i++){
      const x=r(294,679),y=128-.176*(x-300)+r(0,68)
      oval(c,i%4?surf:mist,x,y,r(.9,3.9),r(.6,2.9),-.5)
    }
    for(const [x,y] of [[426,103],[474,92],[554,76],[578,75],[609,79],[637,85],[655,94],[479,202],[528,184]]){
      oval(c,navy,x,y,10,6,-.36)
      cut(c,mist,x-7,y,11,-4,3,-3)
    }
    cut(c,blue,371,228,129,-27,22,-19)
    path(c,'M393 227Q437 201 467 217Q440 245 393 227Z',mist)
    oval(c,navy,437,222,16,13)
    oval(c,'#ffb340',437,223,10,8)
    oval(c,navy,437,223,6)
    oval(c,pearl,440,219,2.8)
    cut(c,pearl,414,240,45,-9,2.4,8)
  })
  // Long, white-edged flipper crossing the shadow of the swell.
  const wing='M277 327Q284 268 359 270C442 274 458 362 678 406Q714 417 666 427Q610 438 548 411Q522 421 487 401Q450 405 414 376Q367 374 338 338Q318 349 277 327Z'
  path(c,wing,pearl,navy,7)
  masked(c,wing,()=>{
    path(c,'M263 350Q324 292 397 340Q490 406 654 411Q487 364 399 268L275 237Z',surf)
    path(c,'M263 335Q300 275 365 303Q467 377 575 389L342 252L249 277Z',blue)
    for(let i=0;i<9;i++)cut(c,i%2?blue:mist,324,298+i*4,260-i*16,89-i*7,2.5,20)
    for(let j=0;j<46;j++)oval(c,j%2?surf:navy,r(310,679),r(328,427),r(1,5),1.8,.4)
  })
  // White water thrown off the back.
  path(c,'M0 299Q52 324 92 402L75 342Q118 391 135 428Q160 419 159 361Q197 374 186 427Q212 368 242 341L223 394L282 354L254 413Q312 367 337 369L302 421Q362 394 375 360L385 431Q427 403 464 381Q442 430 404 467L102 509L0 429Z',pearl)
  for(let i=0;i<160;i++){
    const x=r(6,453), y=r(302,411)-Math.sin(x/53)*24
    oval(c,i%5?pearl:mist,x,y,r(.7,4),r(1,10),x/145-.6)
  }
  path(c,'M-2 387Q30 357 72 381Q226 496 411 430Q528 391 643 453Q737 494 807 419V578H-4Z',mist)
  path(c,'M0 407Q72 372 111 410C279 520 454 380 594 440Q704 519 803 428V576H0Z',surf)
  path(c,'M0 475C160 366 194 574 372 501Q526 421 619 479Q685 522 801 462V575H0Z',navy)
  for(let i=0;i<10;i++){
    cut(c,i%3?mist:pearl,61+i*26,399+i*3,76+i*5,34,5,30)
  }
  for(let i=0;i<15;i++) {
    cut(c,i%4?surf:pearl,-12,420+i*11,285+i*9,70-i*3,4,-80+i*9)
    cut(c,i%3?blue:mist,431+i*5,477+i*6,406-i*4,-7+i*5,4,84-i*3)
  }
  path(c,'M94 568C326 617 382 350 588 460Q506 437 481 469C549 427 588 474 582 523Q549 499 506 526Q440 500 395 570Z',pearl)
  path(c,'M207 572Q413 491 453 471Q399 522 352 578Z',mist)
  cut(c,mist,431,509,128,0,4,-41)
  for(let i=0;i<6;i++)cut(c,blue,201+i*20,576,128,-45-i*10,3,23)
}

export const whale = c => block(c,1620,cape)

const violet='#261942', ruby='#c52f57', lilac='#634475', ice='#6bdbcf'

function bulbs(c,x,y,bx,by,sag,n,size,col=ivory) {
  for(let i=0;i<=n;i++) {
    const t=i/n
    oval(c,col,x+t*(bx-x),y+t*(by-y)+4*t*(1-t)*sag,size)
  }
}

function midway(c,r) {
  sky(c,r,368,'#181944','#643570','#d94f6c','#ff9760','#ffc759')
  for(let i=0;i<96;i++) {
    const x=r(0,800),y=r(0,214)
    if(i%10)oval(c,ivory,x,y,r(.6,1.6))
    else star(c,x,y,r(4,11),ivory)
  }
  path(c,'M126 63A48 48 0 1 0 187 119A45 45 0 0 1 126 63',ivory)
  streak(c,-6,161,242,'#c94678')
  streak(c,528,143,369,'#c94371')
  streak(c,62,241,403,'#ffaf4e')
  water(c,r,369,'#244879','#187e8e',lilac)
  sheen(c,r,705,373,190,110,'#ff8a46')
  // The old timber coaster recedes behind the midway.
  let a=0,b=284
  for(let i=0;i<86;i++) {
    const x=i*10, y=308+32*Math.sin(i*.21)-108*Math.exp(-((i-26)**2)/37)
    line(c,violet,2.4,[x,y,x,392])
    line(c,violet,1.9,[x,y+10,x-20,y+70,x,396])
    line(c,lilac,7,[a,b,x,y])
    line(c,violet,4,[a,b+8,x,y+8])
    if(i%2)oval(c,ivory,x,y,2.4)
    a=x
    b=y
  }
  rect(c,violet,0,365,800,14)
  // Four rings, radial braces, and twelve lit cars.
  c.save()
  c.translate(505,231)
  for(const radius of [191,171,97,72]){
    c.beginPath()
    c.arc(0,0,radius,0,Math.PI*2)
    c.strokeStyle=violet
    c.lineWidth=10
    c.stroke()
    c.strokeStyle=radius>150?gold:ice
    c.lineWidth=3.8
    c.stroke()
  }
  for(let i=0;i<24;i++){
    c.rotate(Math.PI/12)
    line(c,violet,4,[0,0,0,-192])
    line(c,i%2?flame:ivory,1.8,[0,0,0,-190])
    line(c,violet,2.4,[0,-169,-25,-94,0,-185,-19,-71,0,0])
    for(let j=0;j<6;j++){
      c.rotate(Math.PI/72)
      oval(c,ivory,0,-191,2.4)
      if(j%2)oval(c,ice,0,-97,2.8)
    }
    c.rotate(-Math.PI/12)
  }
  c.restore()
  for(const x of [373,630]){
    shape(c,violet,[x-22,480,504,211,x+23,480])
    line(c,ruby,11,[505,231,x,480])
    bulbs(c,505,231,x,480,0,26,2.8)
  }
  for(const [size,col] of [[64,violet],[54,ruby],[43,gold],[35,violet]])oval(c,col,505,231,size)
  star(c,505,231,41,ivory,1.1)
  star(c,505,231,24,flame,1)
  for(let i=0;i<12;i++){
    c.save()
    const u=i*Math.PI/6
    c.translate(505+191*Math.sin(u),231-191*Math.cos(u))
    const col=[ice,flame,gold][i%3]
    path(c,'M-35 10L-24 -3H24L35 10Z M-29 11V54L-20 65H20L29 54V11Z',col,violet,4)
    rect(c,violet,-30,11,61,43)
    rect(c,i===2?ivory:i%2?'#ffb441':'#ffda76',-24,12,48,41)
    if(i!==2){
      line(c,violet,3,[0,12,0,54])
      cut(c,ivory,-23,48,18,-30,4)
      cut(c,ivory,2,48,18,-30,4)
    }
    oval(c,violet,0,0,5)
    oval(c,ivory,0,0,3)
    bulbs(c,-25,8,25,8,0,5,1.8)
    c.restore()
  }
  // Side-by-side planks meet the distant pier.
  path(c,'M0 387L378 417L490 431L841 488V570H0Z',violet)
  shape(c,'#a34560',[-55,572,352,411,405,411,863,572])
  for(let i=-6;i<=9;i++) {
    const x=350+i*67,bx=360+i*5
    shape(c,i%4?'#cf5862':'#ea765d',[x,570,bx,420,bx+3,420,x+57,570])
    cut(c,'#ffab51',x+10,570,bx-x,-152,4)
  }
  for (const y of [424,432,445,463,488,525,565])line(c,violet,3,[0,y,800,y])
  // Striped saltwater taffy pavilion and festoons, no labels.
  path(c,'M0 224Q107 234 152 173Q183 255 299 299V452L0 521Z',violet)
  const awning='M0 299V224Q101 241 151 173Q185 259 311 294Z'
  path(c,awning,flame,violet,6)
  for(let i=0;i<5;i++) {
    const x=i*63-15
    masked(c,awning,()=>shape(c,i%2?'#ffe393':'#ffb34b',[151,186,x,299,x+35,299]))
    oval(c,violet,x+24,302,32,24)
    oval(c,i%2?gold:ruby,x+24,299,29,18)
    for(let j=0;j<6;j++)oval(c,ivory,x+j*9,305+10*Math.sin(j*.65),2.6)
  }
  rect(c,violet,148,131,5,59)
  shape(c,flame,[149,132,70,136,90,149,62,159,149,154])
  oval(c,ivory,151,132,5)
  for(let i=0;i<5;i++) {
    const x=i*62-8
    rect(c,ruby,x,329,45,104)
    rect(c,gold,x+5,335,37,88)
    rect(c,ivory,x+11,340,23,61)
    for(let j=0;j<4;j++)oval(c,j%2?ruby:lilac,x+12+j*7,398-j%3*12,7,16)
  }
  path(c,'M0 413L293 404V451L0 517Z',ruby,violet,5)
  line(c,flame,10,[0,411,301,403])
  bulbs(c,0,436,289,419,0,22,4)
  for(let i=0;i<9;i++)cut(c,violet,10+i*31,446-i*2,2,52-i*4,10)
  for(let j=0;j<7;j++){
    const t=j/6,x=446+t*t*364,y=428-t*11
    rect(c,violet,x,y,8+t*t*19,20+t*t*130)
    oval(c,flame,x+8,y,4+10*t,4)
  }
  line(c,violet,12,[444,420,810,408])
  line(c,lilac,4,[444,415,810,403])
  line(c,violet,6,[452,437,804,485])
  path(c,'M-6 32Q113 184 326 74M664 102Q758 148 805 78',null,violet,3.5)
  for(let i=0;i<21;i++){
    const t=i/20
    oval(c,[gold,ice,ivory,flame][i%4],-6+238*t+94*t*t,37+304*t-262*t*t,5)
    if(i%2===0)oval(c,ivory,664+188*t-47*t*t,107+92*t-116*t*t,4)
  }
}

export const carnival = c => block(c,1870,midway)
export function lights(c,t) {
  for(let i=0;i<12;i++){
    const a=(i+.5)*Math.PI/6
    if(i!==2)sparkle(c,505+191*Math.sin(a),231-191*Math.cos(a),t,-a)
  }
}

function shell(c,x,y,z,peach) {
  c.save()
  c.translate(x,y)
  c.scale(z,z)
  path(c,'M-18 3Q-49 -1 -54 -26Q-59 -42 -45 -43Q-43 -58 -28 -55Q-16 -70 -2 -63Q14 -71 24 -58Q41 -60 42 -44Q66 -40 48 -22Q41 -5 17 2L27 9H-24Z',peach,ink,4)
  for(let i=0;i<9;i++){
    const a=i*.33-1.31
    cut(c,i%2?wine:ivory,0,4,53*Math.sin(a),-25-34*Math.cos(a),i%2?3:7,7*Math.sin(a))
  }
  c.restore()
}

function strand(c,r) {
  const milk='#fff3d3', foam='#88d6bc', cocoa='#553646', rose='#bc6751', coral='#fa5933'
  sky(c,r,192,'#4baba8','#b7e8c7','#ffecae')
  path(c,'M0 82Q34 37 97 58Q130 37 167 65L211 73H0M439 118Q465 91 529 98Q542 72 577 72Q611 28 658 58Q714 2 803 17V111',milk)
  streak(c,524,136,304,ivory)
  streak(c,-40,108,192,'#bdf7de')
  for(const [x,y,z] of [[516,54,35],[554,36,33],[601,52,18],[735,145,37],[771,127,21]])gull(c,x,y,z,ink,-.27)
  path(c,'M0 156Q50 125 111 144T185 158L238 195H0Z M488 195Q584 164 655 175Q750 137 803 154V199Z','#408783')
  for(let i=0;i<43;i++){
    const x=r(0,162),y=144+x*x*.00085
    cut(c,jade,x,y,-r(1,14),-r(3,23),3.8,3)
  }
  water(c,r,179,wash(c,179,540,sea,foam,'#95c9b1','#efb86f'),jade,'#e7f6c6')
  path(c,'M-5 390Q114 359 274 406Q432 478 568 434Q740 352 805 389V574H-5',milk)
  path(c,'M-5 397Q108 370 264 413Q447 505 593 432Q779 350 805 407V574H-5','#f0b962')
  path(c,'M0 421Q117 373 235 435Q454 534 631 443Q746 385 818 423V580H0',ivory)
  for(let i=0;i<126;i++)cut(c,i%3?gold:rose,r(-40,800),r(448,570),r(6,44),r(-3,3),r(.8,2))
  for(let i=0;i<64;i++)oval(c,milk,r(0,197),r(346,382),r(1.4,6),r(.6,2))
  // Feet in a few inches of water, one leg tucked mid-stride.
  oval(c,jade,426,410,169,12)
  oval(c,foam,421,408,124,7)
  for(let i=0;i<6;i++)cut(c,sea,288-i*3,415+i*5,r(152,276),2,3,-2)
  path(c,'M424 301L428 353L389 397L350 401L382 387L410 349L402 300Z',rose,dark,4)
  path(c,'M466 304L462 347L479 402L493 409L447 411L431 409L459 399L443 355L440 284Z',coral,dark,4)
  cut(c,gold,448,323,22,79,4,6)
  cut(c,gold,417,361,-27,27,3)
  line(c,cocoa,4,[389,395,372,407,357,406])
  // The black hood, red eye ring and chisel bill of an oystercatcher.
  const body='M205 142C206 75 277 62 321 88Q354 108 374 160Q439 138 503 170Q614 226 655 248L740 290L678 304L615 288Q529 328 429 325Q361 342 309 305Q238 274 229 178Q204 167 205 142Z'
  path(c,body,milk,dark,5)
  masked(c,body,()=>{
    path(c,'M172 122L218 259Q278 293 308 226Q341 194 408 196L432 73L154 48Z',dark)
    path(c,'M200 132Q234 69 326 102Q262 42 192 89Z',ink)
    path(c,'M262 311Q341 307 410 293Q432 337 615 277L583 344L308 348Z','#dfb684')
    path(c,'M315 244Q335 142 429 144Q498 128 581 184L678 241L749 288L678 307L561 278Q515 303 449 270L389 273Q335 275 315 244',cocoa)
    path(c,'M328 212C412 150 521 225 566 243Q516 203 485 201Q548 204 598 232L539 147Q362 141 328 212Z','#8b4947')
    path(c,'M319 240Q405 261 509 243L595 250Q493 268 542 276Q451 243 388 278L324 277Z',ivory)
    path(c,'M394 221Q469 269 630 265L749 272V310L610 289L482 256Z',dark)
    for(let i=0;i<12;i++){
      const x=346+i*11,y=205-i*3
      cut(c,i%3?rose:gold,x,y,77+i*3,26+i*3,r(1.3,4),-10)
      cut(c,i%3?ink:rose,455+13*i,242-i,109,34,3,14)
    }
    for(let i=0;i<9;i++)cut(c,i%2?ink:jade,239+i*5,167+i*3,41,75-i*5,2.1,12)
    for(let i=0;i<8;i++)cut(c,i%3?gold:rose,257,258+i*5,112,53,2,10)
    for(let i=0;i<15;i++)cut(c,i%3?wine:ink,538+i*6,253+i*2,103,20-i*.4,2,6)
  })
  path(c,'M238 142Q217 160 208 170L56 189L48 181L209 140L224 131Z',coral,dark,3)
  cut(c,gold,51,183,165,-43,6,-1)
  cut(c,wine,53,185,170,-30,2)
  oval(c,wine,198,150,7,1.8,-.25)
  cut(c,jade,247,111,57,2,7,-17)
  oval(c,coral,269,129,20,17,-.2)
  oval(c,gold,269,129,14,13)
  oval(c,dark,268,128,9)
  oval(c,milk,265,125,3)
  for(let i=0;i<20;i++)cut(c,i%4?ink:jade,276+i*2,144+i*.9,36,46-i,2.7,7)
  // Two fans of dune grass, shells and the pale strip between.
  for(const [x,a] of [[794,1],[13,-1]]){
    shape(c,jade,[x-180*a,570,x-70*a,506,x+21*a,478,x+26*a,570])
    for(let i=0;i<32;i++){
      const dx=r(-40,177)*a,h=r(33,206)
      cut(c,[jade,sea,ink,ink,gold][i%5],x-r(-18,82)*a,577,-dx,-h,r(7,22),r(8,51)*a)
    }
    for(let i=0;i<4;i++){
      const ux=x-(28+22*i)*a,h=344+i*23
      cut(c,ink,x,579,ux-x,h-570,4,30*a)
      oval(c,ink,ux,h,7,31,-.21*a)
      oval(c,gold,ux-3,h-5,3,22,-.21*a)
    }
  }
  for(const [x,y,z,color] of [[311,545,.93,coral],[381,554,.42,rose],[605,505,.5,ivory],[174,486,.43,ivory],[570,518,.32,coral]])shell(c,x,y,z,color)
  for(let j=0;j<4;j++){
    const x=485+j*23,y=474+j*15
    line(c,rose,3,[x-11,y-1,x,y,x-5,y-9])
    line(c,rose,3,[x,y,x-10,y+6])
  }
}

export const shorebird = c => block(c,1787,strand)
