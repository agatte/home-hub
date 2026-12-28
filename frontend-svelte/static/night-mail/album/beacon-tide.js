import { line, oval, path, rect, shape, star } from '../ink.js'
import { block, cut, masked, sky, disk, streak, gull, water, sheen, sparkle, pine,
  ink, dark, jade, sea, ivory, gold, flame, wine } from './beacon-ink.js'

function headland(c,r) {
  sky(c,r,331,'#102444','#185072','#428f91','#ff9b6e')
  for(let i=0;i<66;i++) {
    const x=r(0,800), y=r(0,180)
    if(i%12)oval(c,'#ffefae',x,y,r(.5,1.8))
    else star(c,x,y,7,ivory)
  }
  disk(c,177,186,108,'#ffd27a','#ed824d')
  streak(c,-36,183,245,'#f89962')
  streak(c,96,241,387,'#ffc488')
  streak(c,528,156,364,'#74b1a3')
  shape(c,'#ffeda24a',[511,105,0,15,0,167])
  shape(c,'#ffefa952',[511,105,0,60,0,144])
  for(let i=0;i<15;i++)cut(c,'#fff5ba96',509,105,-510,r(-89,58),1.2)
  for(const [x,y,z,a] of [[91,224,52,.19],[260,175,63,-.21],[308,157,31,.1],[329,200,40,-.26]])gull(c,x,y,z,dark,a)
  path(c,'M0 323L0 276L57 281L104 304L190 289L253 308L298 299L339 316L402 302L514 330',ink)
  water(c,r,319,sea,jade,'#9ad0b4')
  sheen(c,r,145,320,255,104,'#ffda8a')
  for(const [x,y,h] of [[789,330,225],[753,316,172],[727,322,146],[696,321,131],[406,318,89],[362,339,75]])pine(c,r,x,y,h,dark,sea)
  // Keeper's cottage. The light under the eaves is the hidden lookout.
  path(c,'M555 233L608 197L685 206L750 264V329H551Z',ivory,dark,6)
  path(c,'M547 233H625L686 202H595Z M559 236H619V308H559Z','#d18256')
  path(c,'M535 251L585 199H692L624 254Z',wine,dark,5)
  path(c,'M581 196H696L762 258L747 260L687 212L633 258H619L680 204H575Z',flame,dark,4)
  for(let j=0;j<7;j++)line(c,'#ffc672',1.6,[646-j*8,208,605-j*7,246])
  for(let j=0;j<8;j++)line(c,'#cc7d49',1.6,[628,263+6*j,741,263+6*j])
  rect(c,dark,650,246,72,65)
  rect(c,gold,656,251,60,52)
  rect(c,ivory,658,252,55,48)
  rect(c,flame,646,302,80,7)
  rect(c,ink,581,257,22,51)
  for(let i=0;i<2;i++)rect(c,ivory,584+9*i,264,6,18)
  // Granite taper, striped navigation band and Fresnel lantern.
  const stone='M479 138H550L590 315H435Z'
  path(c,stone,ivory,dark,6)
  masked(c,stone,()=>{
    path(c,'M493 134Q482 241 469 319H512L525 135H553L596 326H410L480 137Z','#d3aa79')
    path(c,'M514 136L524 316H601V128Z','#537984')
    path(c,'M533 128L558 316H596V131Z',ink)
    path(c,'M457 182Q512 192 567 182L580 230Q510 246 435 227Z',flame)
    path(c,'M516 187L573 179L585 234L518 238Z',wine)
    for(let j=0;j<116;j++) {
      const x=r(449,573), y=r(161,310)
      cut(c,x<510?'#94443871':'#071f38a3',x,y,r(4,22),1,1.75)
    }
    for(let i=0;i<6;i++)line(c,'#09253b90',1.5,[526+i*3,158,542+i*4,315])
  })
  for(const [x,y] of [[489,162],[483,200],[476,253]]){
    rect(c,dark,x,y,14,23)
    rect(c,gold,x+4,y+3,6,15)
  }
  path(c,'M463 136H566L551 158H477Z M479 123V83L515 53L550 82V123Z',dark)
  path(c,'M471 82Q476 63 515 53Q551 64 557 82Z',flame,dark,5)
  path(c,'M477 78Q485 65 514 58L496 78Z',gold)
  rect(c,dark,511,31,6,26)
  oval(c,gold,514,32,5)
  rect(c,'#fa8a37',486,87,56,33)
  for(let x=487;x<543;x+=10)rect(c,'#ffd952',x,87,6,33)
  rect(c,ivory,502,87,23,33)
  for(const x of [462,473,485,497,530,542,553,565])line(c,dark,3,[x,116,x,134])
  rect(c,dark,458,114,113,4)
  rect(c,dark,454,131,120,8)
  rect(c,gold,454,132,63,2)
  star(c,513,103,34,'#fffdcd',1.45)
  // Basalt shelves angle down into the swell.
  const reef='M220 445L315 392L337 343L427 304L505 298L526 315L644 319L739 302L811 267V580H353Z'
  path(c,reef,dark)
  masked(c,reef,()=>{
    path(c,'M226 452L393 362L428 351L399 401L491 364L508 338L561 316L501 315L521 284L281 372Z M438 533L518 449L669 416L627 429L690 381L606 415L688 322L573 356L484 491Z M661 514L800 432V353L721 413L759 405Z',jade)
    path(c,'M244 405L403 363L369 363L434 332L416 346L460 333L501 298L435 297L345 323Z M512 315L622 314L605 323L560 332L569 322L511 350Z M672 332L804 260L769 305L720 325L727 314Z',gold)
    for(let i=0;i<131;i++)cut(c,i%4?ink:'#4a8887',r(310,817),r(310,571),-r(8,87),r(8,60),r(1.4,4))
  })
  // A crossing breaker and its wind-blown spray.
  path(c,'M0 409Q81 457 159 408Q216 355 308 399Q264 420 348 453Q438 515 554 464C649 431 693 461 787 496Q700 467 589 559L525 570H0Z',ivory)
  path(c,'M0 434Q70 473 160 420Q222 364 286 400Q223 417 353 476Q452 529 581 468L557 489Q608 459 713 483C591 478 582 566 388 579H-5Z',sea)
  path(c,'M0 444Q69 503 150 442Q123 486 47 496C185 511 207 396 240 430Q250 506 405 520L371 537L538 514Q439 553 360 545L444 570H0Z',ink)
  path(c,'M0 496Q199 555 223 450Q240 515 364 527Q263 529 218 489Q179 543 0 514 M615 508Q693 458 800 504V533Q747 478 615 508',jade)
  for(let i=0;i<17;i++){
    cut(c,i%3 ? ivory:sea,248,391+i*4,95+i*5,32+i*6,r(1,4),26)
    cut(c,i%3 ? sea:gold,0,447+i*7,188+r(7,96),-25,r(1,4),48)
  }
  for(let i=0;i<42;i++){
    const x=r(230,364), y=366+.006*(x-263)**2
    oval(c,ivory,x,y-r(1,37),r(1,4),r(2,8),.83)
  }
  for(let i=0;i<13;i++)cut(c,i%3?sea:ivory,410+i*12,565,161,-73+i*4,3,-38)
}

export const maine = c => block(c,2015,headland)
export function lantern(c,t) {
  sparkle(c,513,104,t)
  sparkle(c,123,350,t,2.1)
  sparkle(c,208,366,t,4)
}

function cutter(c,x,y,s,color) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  path(c,'M-86 -3L84 -11L54 10H-44Z',dark)
  path(c,'M-64 -12L-23 -145L-9 -19Z',ivory)
  path(c,'M-18 -147Q47 -104 74 -17L-6 -23Q22 -66 -18 -147',color)
  line(c,dark,2,[-22,-151,-8,-7])
  shape(c,flame,[-22,-151,-51,-146,-21,-142])
  line(c,ivory,3,[-102,9,85,3])
  for(let i=0;i<5;i++)cut(c,color,-26+i*4,13+i*7,51-i*5,0,4)
  c.restore()
}

function narrows(c,r) {
  sky(c,r,304,'#208799','#82c5bb','#ffebbb')
  path(c,'M0 202Q45 168 81 177Q111 135 155 156Q170 115 217 132Q258 140 267 164L309 171H0M0 114Q40 102 70 117L46 122L210 130H0M532 132Q569 120 626 122Q649 72 696 96Q773 33 824 61V136',ivory)
  streak(c,12,209,455,'#ffdeb3')
  streak(c,550,163,270,'#ffefa6')
  for(const [x,y,z,a] of [[108,64,56,.03],[58,42,31,-.4],[748,157,49,.2]])gull(c,x,y,z,dark,a)
  // Fine cable lines and granite towers of the passage.
  for(const x of [77,232]){
    rect(c,ink,x,220,8,82)
    path(c,'M'+x+' 221q70 82 159 0',null,ink,2.7)
    for(let j=1;j<14;j++){
      const u=j/14
      line(c,ink,1.1,[x+159*u,223+164*u*(1-u),x+159*u,267])
    }
  }
  line(c,ink,3,[0,258,77,221])
  rect(c,ink,0,267,392,6)
  path(c,'M0 297L71 280L105 287L155 282L198 292L263 282L310 299L747 298L800 275V315H0',jade)
  water(c,r,301,'#168c95','#145f78','#87d5b7')
  cutter(c,747,321,.72,'#ef603e')
  cutter(c,146,352,1.06,gold)
  cutter(c,37,316,.45,flame)
  for(let i=0;i<35;i++)cut(c,i%4?ink:ivory,r(-80,750),r(383,569),r(70,224),r(-8,0),r(3,11),11)
  // The windward face of the mainsail.
  const main='M376 43L438 328L162 370Q308 240 376 43Z'
  path(c,main,ivory,ink,4)
  masked(c,main,()=>{
    path(c,'M174 359Q330 217 378 38Q346 234 252 334L381 310L207 372Z','#efa952')
    path(c,'M140 304L446 248V269L140 334Z M209 176L402 140L406 169L216 212Z',flame)
    path(c,'M178 313L444 265V277L165 333Z M251 210L410 175V185L240 224Z',ink)
    for(let j=0;j<12;j++){
      const y=68+j*24
      cut(c,'#853b324f',154,y+20,287,-43,1.5,15)
    }
    for(let j=0;j<8;j++)cut(c,'#68565380',409+j*4,340,-58+j*2,-272,2,8)
    path(c,'M342 232L351 205L362 221L386 216L367 234L372 247L352 238L335 249Z',ink)
  })
  // The balloon sail is divided into long, curved gores.
  const kite='M391 46C570 28 683 171 727 372Q609 305 457 325C528 245 470 117 391 46Z'
  path(c,kite,flame,dark,5)
  masked(c,kite,()=>{
    path(c,'M388 42C593 42 682 186 706 365L646 350C637 172 558 64 388 42Z',gold)
    path(c,'M389 44C579 76 586 246 561 334H520C571 207 505 89 389 44Z',ivory)
    path(c,'M390 45C503 78 556 202 505 319L445 339L412 181Z',wine)
    path(c,'M459 240Q623 175 744 274L754 321Q618 228 460 293Z',dark)
    path(c,'M459 223Q623 158 744 256L744 271Q608 174 459 235Z',ivory)
    for(let i=0;i<7;i++) {
      const d='M390 44Q'+(560+i*21)+' '+(90-i*12)+' '+(478+i*43)+' 380'
      path(c,d,null,'#81253666',2)
    }
    for(let j=0;j<12;j++)cut(c,ivory,721,366,-23-j*8,-41+j*2,1.7,-6)
    for(let j=0;j<11;j++)cut(c,'#8d23356e',440,104+j*21,263,26,1.5,-63)
  })
  line(c,dark,7,[370,20,452,396])
  line(c,ivory,2,[371,22,453,388])
  shape(c,flame,[369,19,267,38,305,49,375,36])
  line(c,dark,3,[378,47,734,383])
  line(c,ink,3,[162,362,235,413,373,37])
  line(c,dark,6,[162,371,437,329])
  path(c,'M381 408L421 365L532 343L596 398Z',ivory,dark,5)
  path(c,'M416 375L458 367L465 386L392 397Z M466 366L495 359L502 379L473 385Z',ink)
  path(c,'M531 341L615 384L561 392Z',gold)
  path(c,'M171 409Q459 424 749 352L665 448Q493 480 244 454Z',dark,ivory,5)
  path(c,'M191 421Q498 446 731 369L694 404Q459 458 215 438Z',flame)
  cut(c,gold,235,448,441,-26,6,39)
  for(let j=0;j<7;j++)oval(c,ivory,307+j*39,430-j*j*.27,4.5,3)
  // A tiny opening above the coaming and the flying spray at the bow.
  path(c,'M492 393V349H548L565 388Z',ivory)
  cut(c,ink,497,395,72,-9,4)
  path(c,'M0 437Q170 456 241 449Q488 482 626 445Q720 418 742 383L727 411L762 392L739 423L788 409Q755 418 704 466Q591 507 375 484Q202 458 0 462Z',ivory)
  path(c,'M0 501Q207 451 396 483L256 478Q523 563 804 413Q603 537 385 538Q132 530 0 571',jade)
  for(let j=0;j<29;j++) {
    const a=r(0,796)
    cut(c,j%4 ? '#64c5ac':ivory,a,r(497,571),r(65,245),-r(10,46),r(1.8,8),15)
  }
  for(let j=0;j<26;j++)oval(c,ivory,r(682,786),r(396,445),r(.7,3.8),r(1,6),.66)
}

export const regatta = c => block(c,1636,narrows)
export function spray(c,t) {
  for(let i=0;i<10;i++){
    const u=(i*.713+t*.52)%1
    oval(c,ivory,680+i*7+u*33,437-12*u-176*u*(1-u),1.2,3.8,.82)
  }
}

function mystic(c,r) {
  const tar='#192538', pine='#29384a', brick='#aa3d33', rust='#e56035', paper='#ffdd93'
  sky(c,r,366,'#7c3750','#ea6943','#ffbf5c','#ffdf94')
  disk(c,284,216,157,ivory,'#ffc765')
  for (let i=0;i<43;i++)cut(c,i%2?'#bf493961':'#ffe38888',r(-50,780),r(5,317),r(70,305),r(-6,3),r(1.2,3.6))
  streak(c,-34,183,363,'#f79247')
  streak(c,579,83,248,'#ffb85b')
  for (let i=0;i<4;i++) gull(c,50+i*35,117-i*17+i%2*26,32+i%3*10,tar,-.13)
  // Warehouses, chimneys, and the dawn tide.
  for (let j=0;j<17;j++){
    const x=j*50-16,h=r(268,349)
    rect(c,brick,x,h,53,369-h)
    shape(c,wine,[x-4,h,x+21,h-22,x+53,h])
    for(let i=0;i<5;i++)rect(c,paper,x+5+8*i,h+7,4,11)
  }
  path(c,'M0 363V263L52 213L104 263V359H122V310H168V356H704V305L744 279L800 312V374H0',tar)
  rect(c,tar,22,196,15,65)
  rect(c,tar,110,268,8,90)
  for(let i=0;i<3;i++)for(let j=0;j<4;j++)rect(c,r()>.5?gold:rust,9+j*23,272+24*i,10,14)
  water(c,r,359,rust,'#ffb852',wine)
  sheen(c,r,231,362,198,185,ivory)
  // Spars and stays cross the sun.
  const masts=[[307,117,82],[467,43,105],[609,126,71]]
  for (const [x,y,w] of masts) {
    line(c,tar,5,[x,y-18,x,391])
    line(c,tar,2,[119,324,x,y,x+118,387])
    line(c,tar,2,[x-104,368,x,y+44,x+121,363])
    shape(c,flame,[x,y-14,x+75,y-4,x+40,y+1,x+63,y+7,x,y])
    for(let k=-3;k<=3;k++)line(c,tar,1.5,[x+k*4,y+73,x+k*18,374])
    for (let k=0;k<22;k++){
      const t=k/22,a=x-11-40*t,b=y+74+(289-y)*t
      line(c,tar,1.2,[a,b,x+11+40*t,b])
    }
    const courses=x===467?4:3
    let a=y+20
    for(let j=0;j<courses;j++){
      const v=(j+1)/courses, left=x-w*(.26+.53*v), right=x+w*(.33+.62*v)
      const h=(329-y)*(j===0?.19:.23)
      line(c,tar,5,[left-11,a+6,right+11,a-7])
      const d='M'+left+' '+(a+5)+'L'+right+' '+(a-6)+'q-21 '+h*.39+' 2 '+h+'Q'+(x+2)+' '+(a+h-25)+' '+(left-8)+' '+(a+h+9)+'q-26 -25 8 '+(-h-4)
      path(c,d,x===609?'#f6ae50':paper,tar,3.2)
      masked(c,d,()=>{
        path(c,'M'+(left-9)+' '+(a+4)+'Q'+(x-20)+' '+(a+h+11)+' '+right+' '+(a+12)+'V'+(a+h+15)+'H'+(left-33)+'Z','#bd5a37')
        for(let i=0;i<10;i++){
          const sx=left+(right-left)*i/10
          cut(c,i%3?'#71363892':ivory,sx,a-4,-13,h+12,i%3?1.4:4,11)
        }
      })
      a+=h+7
    }
    rect(c,tar,x-15,y+70,32,6)
    line(c,tar,2,[x-12,y+70,x-14,y+59,x+14,y+59,x+13,y+70])
  }
  path(c,'M129 320L292 157L251 320Z M199 317L299 189L268 308Z',ivory,tar,3)
  path(c,'M129 320L292 157L217 290Z',rust)
  for(let i=0;i<6;i++)cut(c,brick,149+i*13,312,138-i*12,-146+i*5,1.4,-6)
  path(c,'M610 178L744 315L659 322L643 294L657 293Q661 244 610 178Z',paper,tar,4)
  path(c,'M644 223L737 312L691 296Z',rust)
  line(c,tar,6,[96,319,284,379,683,355])
  path(c,'M162 341Q352 381 555 350L701 325L677 400L570 425L298 422Q223 416 162 341',tar)
  path(c,'M171 350Q348 392 699 338L695 347Q421 409 180 360Z',gold)
  path(c,'M254 404Q467 434 681 388L669 411L579 427H290Z',brick)
  cut(c,ivory,234,389,441,-13,4,38)
  for(let i=0;i<16;i++){
    const x=263+i*26,y=395-.0004*(x-391)**2
    rect(c,i%4?gold:rust,x,y-5,13,7)
    line(c,tar,2,[x-3,y-24,x-3,y-48])
  }
  for(let j=0;j<49;j++)cut(c,j%5?pine:brick,r(210,664),r(426,493),r(16,123),r(-3,1),r(2,7))
  // Dock in the near corner. A big coil of hemp with the sea behind it.
  shape(c,tar,[0,395,349,509,705,570,0,570])
  for(let j=0;j<6;j++)cut(c,j%3?brick:gold,0,419+j*25,526-j*78,134-j*8,7)
  for(const [x,y,z] of [[727,458,.95],[795,439,1.2],[57,422,1.03],[252,481,.86]]){
    rect(c,tar,x-24*z,y,48*z,570-y)
    oval(c,brick,x,y,24*z,10*z)
    oval(c,gold,x,y-2,19*z,6*z)
    for(let j=0;j<5;j++)cut(c,j%3?pine:brick,x-18*z+j*4,y+10,1,119,3)
    for(let j=0;j<3;j++)cut(c,j===1?gold:rust,x-29*z,y+12+j*6,58*z,2,8,8)
  }
  path(c,'M-12 502Q82 582 160 489Q244 386 322 450Q268 559 145 539',null,tar,13)
  path(c,'M-12 502Q82 582 160 489Q244 386 322 450Q268 559 145 539',null,gold,5)
  oval(c,tar,144,453,70,69)
  for(let j=0;j<4;j++){
    const radius=63-j*8
    oval(c,j%2?rust:gold,144,453,radius)
    oval(c,tar,144,453,radius-5.8)
    for(let i=0;i<28;i++){
      const a=i*Math.PI/14+j*.18,x=144+radius*Math.cos(a),y=453+radius*Math.sin(a)
      line(c,tar,1.7,[x,y,x-Math.cos(a+.68)*8,y-Math.sin(a+.68)*8])
    }
  }
  oval(c,paper,144,453,32)
}

export const packet = c => block(c,1841,mystic)
