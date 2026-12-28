import { plate, navy, gold, ivory, red } from './transit-print.js'

// The first cab through after the cloudburst.
export function taxi(c){
  const p=plate(c,881,'#132550','#65568a','#fa7471','#ffc470')
  const {r,tone,box,dot,poly,fill,mark,pen,glow,gleam,clip}=p
  const plum='#322440', shine='#80cfe6'
  glow(270,210,254,.66,'255,97,88')
  for(let i=0;i<38;i++){
    const x=r(0,800),y=r(35,190)
    poly('#ffa67e85',x,y,x+270,y-30,x+63,y-3)
  }
  function tower(x,y,w,col){
    box(col,x,y,w,348-y)
    box('#10152d9e',x,y,w*.3,348-y)
    for(let k=y+9;k<318;k+=13)for(let j=x+7;j<x+w-5;j+=10){
      if(r()<.7)box(r()<.37?shine:'#ffd888c9',j,k,4,r(3,9))
    }
    pen('#ffbf72',1.7,x+w,y,x+w,299)
  }
  for(let j=0;j<22;j++)tower(j*41,r(123,213),r(32,86),'#584368')
  // Lit crown and needle of the Empire State Building.
  tower(176,137,118,plum)
  tower(192,94,86,plum)
  tower(205,73,60,plum)
  for(let j=0;j<7;j++){
    const x=211+j*8
    pen(gold,2.4,x,73,x,186)
  }
  box('#ff8069',205,70,60,6)
  fill('M217 70L222 53L229 48V36H241V48L248 53L253 70Z',ivory,plum,2)
  pen(ivory,3,235,10,235,57)
  gleam(235,14,9)
  for(const [x,y,w] of [[-17,34,79],[65,101,84],[329,138,67],[397,79,115],[530,128,90],[622,37,79],[711,-9,95]]){
    tower(x,y,w,navy)
    box(plum,x-5,y,w+10,6)
    pen(shine,2,x,y+10,x+w,y+10)
  }
  for(const x of [352,577]){
    pen(navy,4,x-19,142,x+17,80,x-17,80,x+18,141)
    box(plum,x-22,79,44,36)
    poly(navy,x-30,80,x,60,x+30,80)
    for(let i=-2;i<=2;i++)pen('#ba6355',2,x+i*8,81,x+i*8,111)
  }
  /** @type {[number, string][]} */
  const neon=[[132,'#ff525b'],[416,shine],[624,'#ff714c'],[701,shine]]
  for(const [x,col] of neon){
    glow(x,184,84,.75,col===shine?'39,214,250':'255,65,66')
    box(col,x,102,13,150);box(ivory,x+3,102,2,150)
  }
  pen(navy,6,43,333,43,141,55,125,119,125)
  fill('M95 140Q112 108 130 140Z',navy)
  dot(ivory,112,141,14,6);glow(112,144,76,.97)
  box(tone(321,572,plum,'#165283',navy),0,320,800,250)
  for(let j=0;j<950;j++){
    const y=r(333,570),x=r(-65,800)
    box(['#187aa6','#ef815d99','#9ad1bc74',navy,'#182b57'][j%5],x,y,r(5,100),r(.5,3))
  }
  for(const [x,col] of [[86,gold],[386,ivory],[520,shine],[686,'#fa5451']]){
    for(let i=0;i<64;i++)box(col,x+r(-65,10),r(417,575),r(8,85),r(.9,4))
  }
  for(let i=0;i<135;i++){
    const x=r(0,800),y=r(0,287)
    pen('#ffedd280',1.3,x,y,x-15,y+30)
  }
  for(const x of [44,681,763]){
    pen(navy,5,x,354,x,236)
    fill('M'+(x-55)+' 253q59 -72 108 0q-23 -8 -38 3q-18 -12 -36 0q-22 -10 -34 -3',red,navy)
    mark('M'+(x-53)+' 251q54 -63 101 -4','#ff9b6f',3)
    dot(navy,x,269,15);dot(navy,x,305,22,35)
    pen('#903156',5,x-7,281,x+15,278)
    for(const dx of [-9,9])pen(navy,9,x+dx,334,x+dx*1.7,371)
  }
  // The yellow saloon.
  dot('#050b1a',412,448,351,31)
  const taxiPaint=tone(209,445,ivory,gold,'#ffdf47','#ffaa15','#b74022')
  const enamel='M74 396Q50 321 119 315L247 296L312 230Q338 204 494 213Q551 213 620 289Q749 298 748 361V416L672 441H119Z'
  fill(enamel,taxiPaint,navy,6)
  mark('M81 343Q88 317 128 316L250 300L316 232Q346 204 503 217Q552 222 617 290L721 311',ivory,5)
  fill('M276 294L326 239L424 235L421 296Z',tone(234,298,'#244866','#42728a'),navy,6)
  poly(shine,300,287,331,241,360,240)
  fill('M366 294L385 277L373 272L380 253L400 249L401 276L418 285L420 294Z',navy)
  fill('M366 260L374 251Q388 235 405 247L400 256Z',navy)
  pen(gold,2,378,255,401,251)
  mark('M341 294Q331 272 359 291L379 291',navy,5)
  fill('M442 235H505Q546 235 596 296H441Z',tone(231,298,'#434575','#ffd177'),navy,6)
  pen(ivory,3,457,247,474,238,454,263)
  fill('M388 211L394 189Q433 182 464 190L472 212Z',gold,navy,4)
  box(ivory,398,193,62,11);glow(428,198,53,.67)
  box(navy,256,310,377,19)
  for(let x=258;x<632;x+=18){
    box(ivory,x,311,9,9);box(ivory,x+9,319,9,9)
  }
  for(const x of [283,432,565]){
    pen('#9b4921',2,x,329,x,417)
    box(navy,x-33,338,26,7);box(ivory,x-31,338,21,3)
  }
  fill('M88 391Q172 298 255 350L303 421H532Q611 287 726 393V442H89Z',tone(350,443,'#fff386','#fda900','#df5b1f'),navy,4)
  mark('M98 390Q189 302 250 352L301 425H536Q620 288 723 396',ivory,4)
  box(navy,252,428,337,13);box(shine,252,429,320,4)
  pen(navy,15,722,404,758,404)
  pen(ivory,4,722,400,758,400)
  dot(navy,733,357,18,22);dot('#ff4c2e',735,357,13,18)
  dot(ivory,739,352,5,6);glow(732,363,74,.85,'255,65,40')
  for(const x of [198,633]){
    dot(navy,x,427,62);dot('#ffecb2',x,427,46);dot(navy,x,427,37)
    dot(tone(394,459,ivory,shine,navy,'#cc7d48'),x,427,31)
    dot(ivory,x,427,11)
    mark('M'+(x-34)+' 456q25 28 60 6',shine,2)
    gleam(x-13,410,11)
  }
  box(navy,62,349,44,72)
  for(let x=67;x<106;x+=8)pen(shine,3,x,350,x,416)
  pen(navy,17,139,422,56,422,52,409)
  pen(ivory,6,139,417,60,417)
  dot(navy,118,359,32);dot(ivory,118,358,23)
  poly('#ffdd7c8c',118,333,118,380,0,435,0,342)
  glow(111,362,108,.97);gleam(113,357,28)
  clip(enamel,()=>{for(let i=0;i<52;i++)box('#ffedd67a',r(68,725),r(286,431),r(10,55),1)})
  p.finish()
}

// A Loop train, from below the rivets.
export function elevated(c){
  const p=plate(c,138,'#0c6286','#42b8bd','#ffeba7','#ffe29d')
  const {r,box,dot,tone,pen,poly,fill,mark,gleam,bird}=p
  const teal='#164459',brick='#bb3e28', silver='#84b6be'
  for(const [x,y,w] of [[119,119,70],[354,91,57],[801,44,55]]){
    for(let i=0;i<10;i++)dot(ivory,r(x-95,x+110),y,r(w/2,w),r(3,31))
    poly(ivory,x-280,y+25,x,y-5,x+264,y+4)
  }
  for(let i=0;i<18;i++){
    const x=r(0,787),y=r(116,319)
    box(i%2?'#456a76':'#457e84',x,y,52,430-y)
    for(let j=0;j<17;j++)box('#9bd0bb',x+3,y+10*j,35,3)
  }
  // Black bundles of the tower, lit from the lake side.
  for(const [x,y] of [[86,185],[116,114],[146,66],[176,66],[206,140],[236,192]]){
    box(navy,x,y,32,304-y)
    for(let i=0;i<4;i++)pen(teal,3,x+i*7,y,x+i*7,299)
    pen(silver,2.5,x+27,y,x+27,273)
    box(navy,x,y+34,29,6)
    if(y===66)pen(navy,3,x+13,69,x+13,12)
  }
  bird(281,63,41);bird(313,50,23);bird(318,76,20)
  box(teal,754,172,46,191)
  for(let i=0;i<5;i++)pen(silver,3,757+9*i,181,757+9*i,332)
  pen(navy,3,760,114,760,177,788,177,788,114)
  box('#228798',0,407,800,164)
  for(let j=0;j<240;j++)box(j%2?'#9de5d0':'#124459',r(0,749),r(413,570),r(10,139),r(1,4))
  for(const [x,y] of [[218,509],[297,521],[391,527]]){
    poly(navy,x-40,y,x+38,y,x+23,y+9,x-27,y+9)
    poly(ivory,x-3,y-4,x-30,y-4,x-3,y-78)
    poly(x===218?gold:ivory,x,y-4,x,y-65,x+26,y-4)
  }

  // Exposed cross-braces and the underside of the platform.
  poly(navy,0,313,800,332,800,500,0,385)
  for(const x of [32,455,711]){
    poly(navy,x-99,353,x+112,353,x+32,506,x+35,575,x-35,575,x-31,482)
    pen(brick,8,x-19,441,x-17,570)
    pen('#ff8050',2,x-13,442,x-10,570)
    pen(teal,6,x+57,419,x,526,x-54,425)
  }
  for(let i=0;i<11;i++){
    const x=i*81
    pen(teal,6,x,355+x*.06,x+66,407+x*.10)
  }
  poly(brick,0,313,800,357,800,445,0,364)
  poly(navy,0,326,800,377,800,427,0,354)
  for(let x=0;x<801;x+=80){
    pen('#db5931',8,x,356+x*.09,x+40,324+x*.063,x+79,360+x*.09)
    dot(gold,x+40,324+x*.063,3)
  }
  pen('#ffbc67',4,0,363,800,443)
  for(let x=0;x<800;x+=17)dot('#6b2a27',x,357+x*.1,2)
  pen(navy,16,0,314,800,352)
  poly(navy,488,283,716,300,710,359,485,342)
  pen(ivory,4,0,306,800,343)

  // Sides recede to one vanishing point, including every window and stripe.
  const y=(x,h)=>301+(x+64)/562*(h-301)
  const strip=(x,w,top,bottom,col)=>poly(col,x,y(x,top),x+w,y(x+w,top),x+w,y(x+w,bottom),x,y(x,bottom))
  for(const [x,w] of [[-32,115],[87,160],[253,250]]){
    strip(x,w,112,339,navy)
    strip(x,w,84,300,silver)
    strip(x,w,84,103,navy)
    strip(x,w,104,117,ivory)
    strip(x,w,212,246,brick)
    for(let i=0;i<7;i++){
      const a=x+(i+.08)*w/7,b=w/9
      strip(a,b,130,201,navy)
      strip(a+b*.1,b*.77,137,180,i%3?ivory:gold)
      if(i===0||i===5){
        strip(a,2,117,294,navy);strip(a+b,2,117,294,navy)
      }
    }
    for(let k=251;k<295;k+=8)strip(x,w,k,k+3,teal)
    for(const a of [.2,.85]){
      const u=x+w*a,d=30*(u+64)/562
      dot(navy,u,y(u,312),d*.7,d)
      dot(teal,u,y(u,312),d*.4,d*.6)
    }
  }
  // Fluted stainless-steel end with amber carriage lights.
  const shell='M486 306L479 109Q482 68 526 64L670 50Q716 49 725 87L737 291L709 321H502Z'
  fill(shell,tone(54,327,ivory,silver,'#cee4dc',silver,teal),navy,6)
  fill('M480 107Q482 52 528 51L673 38Q717 33 725 84L713 75L503 97Z',teal,navy,4)
  mark('M489 86Q495 59 531 58L683 44',ivory,4)
  pen(navy,13,509,112,702,93)
  pen(ivory,5,569,106,652,98)
  for(const x of [499,641]) {
    const v=x===499?122:108
    box(navy,x,v,70,99)
    box(tone(v,v+88,'#ec8346',ivory),x+6,v+8,57,83)
    pen('#fffde586',6,x+13,v+50,x+45,v+14)
  }
  poly(navy,488,230,732,215,733,256,488,266)
  poly(brick,488,231,734,216,735,249,489,259)
  for(let j=0;j<5;j++)pen(navy,2.5,491,274+j*8,730,264+j*8)
  fill('M572 121L633 115L642 297L577 300Z',silver,navy,4)
  fill('M582 132L624 127L627 213L585 215Z',teal,navy)
  pen(ivory,3,588,159,613,132)
  pen(navy,4,584,230,584,278)
  for(const s of [235,248,261,274])pen(teal,2,592,s,630,s-2)
  mark('M590 133L589 209L621 207',silver,1.6)
  for(const h of [149,158])pen('#fff9dd98',2,671,h,696,h-28)
  dot(teal,528,190,14,15);dot(teal,527,215,26,10)
  fill('M515 184L512 173L541 170L543 182L549 184Z',teal)
  pen(gold,2.6,516,179,540,177)
  for(const x of [270,341,449]){
    dot(navy,x,y(x,166),7,9)
    dot(navy,x,y(x,184),12,8)
  }
  dot(navy,548,106,3);dot(navy,657,94,3)
  pen(ivory,2,497,225,565,221)
  mark('M650 274Q672 315 702 267',navy,5)
  mark('M650 274Q672 315 702 267',silver,1.7)
  for(let i=0;i<9;i++)dot(navy,481,120+i*18,1.7)
  pen(navy,20,506,316,717,309)
  pen(teal,14,549,330,690,323)
  box(navy,590,307,57,27)
  box('#537381',594,313,49,9)
  pen(ivory,2,506,311,715,303)
  for(const x of [520,686]){
    const v=x===520?245:235
    dot(navy,x,v,22);dot(gold,x,v,16);dot(ivory,x,v,11)
    gleam(x,v,17)
    dot(navy,x,v-144,10);dot(red,x,v-144,6)
  }
  gleam(492,89,13)
  gleam(193,208,7)
  mark('M247 217L246 304M252 215L252 298',navy,2.8)
  for(let i=0;i<11;i++){
    const x=331+i*41
    pen('#fff2c163',2,x,356+x*.1,x+24,356+x*.1+2.4)
  }
  p.finish()
}

// Streetcar serenade. Live oak, wrought iron, and one cornet after dark.
export function streetcar(c){
  const p=plate(c,294,'#20173e','#593686','#d84e69','#f39260')
  const {r,tone,box,pen,dot,mark,fill,poly,glow,gleam}=p
  const grape='#371d44', leaf='#176057', mint='#7acc8c', rose='#fe4b68'
  for(let i=0;i<116;i++)dot(ivory,r(0,800),r(0,178),r(.5,2))
  glow(521,94,111,.52)
  dot(ivory,521,94,51)
  for(const y of [93,107,112,136])pen('#ed8266a0',2.4,403,y,639,y+1)
  for(const x of [0,565]){
    box(grape,x,140,235,240)
    for(let j=0;j<18;j++)box(rose,x+11*j,189,5,44)
    for(let j=0;j<4;j++)box(navy,x+61*j,257,33,124)
  }
  for(const s of [-1,1]){
    c.save()
    if(s===1){c.translate(800,0);c.scale(-1,1)}
    fill('M0 0L212 145V417H0Z',s===1?'#79344f':'#344368')
    for(const x of [13,85,159]){
      const y=72+x*.45
      box(navy,x,y,66,176)
      box(tone(y,253,'#dd4e44',gold,ivory),x+6,y+8,55,141)
      pen(grape,5,x,y+50,x+64,y+50)
      box(navy,x,309,57,102)
      pen(rose,2,x+68,y+6,x+68,244)
    }
    poly(navy,0,264,225,286,225,304,0,296)
    pen(gold,2,0,294,225,302)
    for(const x of [16,219]){
      pen(navy,12,x,257,x,431)
      pen('#d66852',2,x-4,286,x-4,422)
    }
    for(let i=0;i<11;i++){
      const x=i*21,y=228+x*.12
      pen(navy,4,x,y,x,y+39)
      for(const a of [6,14]){
        dot(navy,x+a,y+16,6,10)
        dot('#a34e52',x+a,y+16,3,6)
      }
      if(i%4===1){
        box(grape,x,y+25,39,13)
        for(let k=0;k<24;k++)dot([rose,'#164550',red,mint][k%4],x+r(-3,42),y+r(1,28),r(2,6))
      }
    }
    pen(navy,6,0,228,231,256)
    pen('#ff9c6c',2,0,225,231,253)
    c.restore()
  }
  // The hanging garden and the trolley wire.
  mark('M0 31Q206 96 381 87Q550 86 800 5',navy,2.4)
  pen(navy,4,381,87,441,176)
  for(const s of [-1,1]){
    c.save()
    if(s===1){c.translate(800,0);c.scale(-1,1)}
    fill('M-8 233Q23 82 128 75Q287 41 375 -38H-9Z',navy)
    for(let i=0;i<64;i++){
      const x=r(-10,357),y=107-.34*x
      dot(i%2?navy:'#103140',x,y,r(19,51),r(17,38))
      if(x<205||s===-1){
        const h=r(10,67)
        for(let k=0;k<6;k++)pen(i%2?leaf:'#266b66',r(.8,3),x+k*2,y+9,x+k*2-4,y+h+r(5,31))
      }
    }
    c.restore()
  }
  for(let i=0;i<96;i++){
    const x=r(0,791),y=123-.33*Math.min(x,800-x)
    dot(i%4?'#0b2637':'#359777',x,y+r(-21,18),r(2,5),r(2,11),r(-1,1))
  }
  box(tone(389,570,'#844261','#312040',navy),0,390,800,180)
  for(let j=0;j<230;j++)box(j%3?'#9c557697':'#d7765780',r(-125,771),r(411,570),r(3,148),r(1,4))
  for(const s of [-1,1]){
    pen(navy,18,400+102*s,391,400+260*s,575)
    pen(gold,4,400+96*s,391,400+251*s,573)
    pen(rose,3,400+102*s,391,400+261*s,570)
  }
  for(const [x,y] of [[75,310],[627,309],[753,290]]){
    pen(navy,9,x,y,x,y+145)
    box(navy,x-18,y,36,49)
    box(ivory,x-13,y+5,26,36)
    poly(navy,x-25,y+1,x,y-17,x+25,y+1)
    pen('#e87143',3,x,y,x,y+42)
    glow(x,y+20,92,.95)
  }
  for(const x of [199,579]){
    glow(x,363,99,.73,'255,93,47')
    pen(gold,2,x+15,350,x+19,392)
    dot(navy,x,356,17)
    dot(navy,x,408,21,41)
    for(const s of [-1,1])pen(navy,11,x+s*9,424,x+s*12,466)
    pen(navy,6,x-21,349,x+20,349)
  }
  fill('M164 432L178 377L203 372L222 436L196 445Z',navy)
  mark('M176 384Q199 408 192 424L205 387','#5f4761',2.5)
  pen(rose,3,190,380,211,375)
  pen(ivory,3,189,344,210,344)
  fill('M541 440L567 372H587L613 446Z',grape,navy)
  mark('M558 380Q570 387 593 380L604 418',rose,5)
  fill('M545 345Q571 306 612 345Z',rose,grape)
  dot(rose,604,338,10)
  pen(gold,2,550,340,598,340)
  // A brass horn just outside the pool of light.
  box(navy,188,332,22,15)
  pen(gold,5,185,363,153,358,138,366,142,371,166,375)
  poly(gold,155,357,119,342,115,369)
  dot('#cc5b37',117,355,5,12,.18)
  mark('M178 373L165 358L149 379',navy,9)
  mark('M205 392L159 377L156 364',navy,11)
  for(let j=0;j<3;j++)pen(ivory,2,165+j*5,352,165+j*5,364)
  gleam(128,349,8)

  dot('#0b1024',400,456,181,34)
  fill('M253 222Q248 149 318 143H476Q550 144 544 232V389L526 446H271L254 407Z',
    tone(147,440,'#44967b',leaf,'#12514c','#122b39'),navy,6)
  fill('M240 205Q240 170 276 166H522Q557 169 558 205Z',grape,navy,5)
  mark('M247 192Q256 170 290 171H518Q541 173 548 192',gold,3)
  for(let i=0;i<26;i++)dot(gold,272+10*i,186,1.8)
  fill('M351 187Q378 186 386 182L399 172L412 182Q420 186 447 187Q415 188 411 190L399 199L386 190Z',gold,grape,2)
  dot(leaf,399,186,9);gleam(399,186,9)
  box('#bf452b',245,201,310,13);pen(ivory,3,246,201,554,201)
  for(let i=0;i<5;i++){
    const x=265+i*55
    box(navy,x,219,50,112)
    box(tone(223,321,'#f68040',ivory),x+5,225,40,98)
    pen(grape,5,x+5,244,x+45,244)
    if(i!==1){
      dot(grape,x+25,295,11,14)
      dot(grape,x+24,321,17,15)
      if(i===2){
        fill('M385 287L382 274L418 274L413 288Z',grape)
        pen(grape,5,x+8,288,x+43,288)
        pen(gold,2,x+13,282,x+36,282)
      }else if(i===3)dot(grape,x+31,282,8)
      else if(i===4)mark('M498 306L528 303',red,4)
      else dot(grape,x+16,291,9)
    }
    pen(mint,2,x-3,218,x-3,328)
  }
  for(let i=0;i<5;i++)pen(i%2?mint:'#142d3a',2,269,351+i*13,531,351+i*13)
  for(const x of [342,451])mark('M'+x+' 277l23 -25M'+x+' 287l19 -22','#fffeed99',2.8)
  box('#ac3728',258,329,280,16)
  for(const y of [332,346,412])pen(gold,2,261,y,538,y)
  for(const x of [280,518]){
    dot(navy,x,374,14);dot(rose,x,374,8);glow(x,374,33)
    pen(navy,14,x+7,435,x+7,462)
  }
  box(navy,246,423,307,23)
  box(red,248,425,303,9)
  pen(ivory,2,249,425,552,425)
  dot(navy,400,372,40);dot(gold,400,372,34);dot(ivory,400,372,26)
  poly('#ffbd4640',379,377,421,377,590,570,211,570)
  for(let i=0;i<62;i++)box('#ffbc4699',r(271,447),r(451,575),r(8,75),r(1,5))
  glow(400,373,151,.98);gleam(400,373,40)
  for(let i=0;i<22;i++){
    const x=r(120,702), y=r(65,245)
    if(x<242||x>560)gleam(x,y,r(1,6))
  }
  p.finish()
}
