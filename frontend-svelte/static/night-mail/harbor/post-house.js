import { fir, halo, line, oval, path, random, rect, shape, star, wash } from '../ink.js'

const blues=['#123a54','#15324a','#0b243b']
const dark='#0a1d34', gold='#ffb447', ivory='#ffe9b0'

function pane(c,x,y,w,h,lit,shade) {
  const l=x+w/2, k=y+h*.4
  rect(c,dark,x-3,y-3,w+6,h+6)
  rect(c,lit?wash(c,y,y+h,'#ffefa4','#ff9645'):'#165266',x,y,w,h)
  if(lit){
    shape(c,'#ffffce73',[x,y+h*.7,x,y+h*.48,l+w*.35,y,x+w,y])
    halo(c,l,k,w*1.3,'255,163,51',.17,h/w)
  }
  line(c,dark,2.4,[l,y,l,y+h])
  line(c,dark,2,[x,k,x+w,k])
  line(c,shade,3.4,[x-5,y+h+5,x+w+5,y+h+5])
}

function antenna(c,phase) {
  // The receiver stands on the town side of the sorting house.
  const fill=phase==='night'?'#84afb0':ivory
  for(let d=0;d<2;d++){
    const x=142+d*6
    path(c,'M'+x+' 66 Q118 177 -20 '+(185+27*d),'',dark,2)
    path(c,'M'+x+' 66 Q118 177 -20 '+(181+27*d),'',fill+'aa',1)
  }
  line(c,dark,5,[144,22,144,68])
  line(c,dark,3,[144,24,407,322])
  line(c,'#f5c371',1.1,[147,25,401,309])
  for(let k=0;k<9;k++){
    const y=54+k*24,w=4+4.9*k
    line(c,dark,3.8,[144-w,y,149+w,y+24,139-w,y+24,144+w,y])
    if(k%3===0){
      rect(c,dark,138-w,y,12+w*2,6)
      rect(c,fill,138-w,y,12+w*2,1.6)
    }
  }
  line(c,dark,6,[95,286,141,52,147,52,191,286])
  line(c,fill,2,[150,51,195,282])
  for(let n=0;n<5;n++){
    const u=194+25*n, v=80+(u-194)*1.13
    shape(c,n%2?'#f25a32':ivory,[u,v,u+14,v+16,u-8,v+20])
  }
  oval(c,dark,144,23,6)
  oval(c,'#f15534',144,21,4)
}

function warehouse(c,p,x,y,s,paint,deep,roof,lit,tall=false) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  const box=tall?150:108
  // Gabled front, the long shadow side, and a line of light under the eaves.
  rect(c,deep,-111,-box,68,box)
  for(let k=2;k<box;k+=5)rect(c,'#091c3c48',-108,-k,65,1.3)
  rect(c,dark,-98,-box-58,21,56)
  rect(c,deep,-99,-box-49,20,52)
  rect(c,p.shine,-85,-box-52,7,42)
  rect(c,dark,-102,-box-62,27,6)
  rect(c,roof,-103,-box-61,29,3)
  c.save()
  c.translate(0,-box)
  shape(c,dark,[-127,10,-66,-67,7,-67,-44,11])
  shape(c,roof,[-120,4,-65,-63,5,-63,-48,4])
  for(let i=1;i<11;i++){
    const u=-120+i*6
    line(c,dark+'75',2,[u,2,u+55,-60])
  }
  line(c,p.gold,2,[-67,-67,5,-67])
  shape(c,paint,[-51,3,0,-57,51,3,51,box,-51,box])
  for(let y=-45;y<box-2;y+=5){
    const w=y<0?.88*(55+y):50
    rect(c,dark+'44',-w,y,2*w,1.1)
  }
  shape(c,dark+'66',[-51,3,0,-57,51,3,51,24,-1,-36,-51,26])
  shape(c,dark,[-63,5,1,-67,65,7,55,11,0,-50,-54,12])
  line(c,p.shine,6,[-58,5,0,-61,59,6])
  line(c,roof,3,[-56,10,0,-53,51,7])
  oval(c,dark,0,-18,12)
  oval(c,lit?ivory:'#4896a1',0,-18,8)
  line(c,dark,2,[0,-26,0,-10])
  line(c,dark,2,[-8,-18,8,-18])
  c.restore()
  rect(c,dark,-54,-box+11,6,box-8)
  rect(c,dark,46,-box+11,5,box-8)
  rect(c,p.shine,51,-box+11,3,box-8)
  for(let n=0;n<(tall?3:2);n++){
    for(let j=0;j<2;j++){
      const u=-104+29*j
      pane(c,u,20+44*n-box,14,23,lit&&j!==n,p.shadow)
    }
  }
  if(tall){
    for(let i=-1;i<=1;i++)pane(c,i*29-9,19-box,19,34,lit||i!==0,p.cream)
    rect(c,dark,-48,60-box,95,39)
    rect(c,p.navy,-46,63-box,91,34)
    for(const dx of [-1,1]){
      star(c,dx*32,80-box,6,gold)
      line(c,ivory,1.25,[dx*21,67-box,dx*40,67-box])
      line(c,ivory,1.25,[dx*21,92-box,dx*40,92-box])
    }
    rect(c,ivory,-18,69-box,36,23)
    line(c,'#af463b',2,[-18,69-box,0,82-box,18,69-box])
    oval(c,'#d84626',0,82-box,4.2)
  } else {
    for(let j of [-1,1])pane(c,-10+j*19,12-box,20,28,lit||j===1,p.shine)
  }
  rect(c,dark,-15,-47,30,47)
  rect(c,p.red,-11,-42,22,42)
  rect(c,gold,-8,-38,16,13)
  oval(c,ivory,6,-18,2)
  for(let j of [-1,1])pane(c,-7+j*31,-42,14,24,true,p.shine)
  rect(c,p.cream,-20,-6,40,6)
  line(c,dark,4,[-111,0,52,0])
  c.restore()
}

function pier(c,p,r) {
  shape(c,dark,[0,295,136,306,215,337,293,354,320,390,424,396,456,415,0,415])
  for(let i=0;i<33;i++){
    const x=r(0,324),y=r(382,419)
    const a=r(6,48)
    shape(c,i%3?p.navy:p.shadow,[x-a,y,x,y-a*.38,x+a*.8,y-3,x+a,y])
  }
  for(let j=0;j<6;j++){
    const x=124+j*62
    rect(c,dark,x,350,18,67)
    rect(c,p.red,x+10,352,5,38)
    rect(c,p.shine,x+15,350,2,55)
    if(j){
      line(c,dark,8,[x-45,404,x,355])
      line(c,p.cream,2,[x-44,407,x+1,357])
      line(c,dark,9,[x-44,357,x-2,405])
    }
  }
  rect(c,dark,0,338,467,24)
  rect(c,p.gold,0,338,466,3)
  rect(c,p.shadow,0,345,467,7)
  for(let i=0;i<8;i++)oval(c,p.shine,22+i*62,349,2)
  path(c,'M332 317Q363 343 402 317Q430 343 456 317','',dark,2.8)
  for(let x of [332,402,456]){
    rect(c,dark,x-4,299,9,42)
    rect(c,p.gold,x+1,299,3,33)
    oval(c,p.shine,x,299,7,3)
    for(let j=0;j<3;j++)line(c,p.cream,1,[x-5,313+j*3,x+5,315+j*3])
  }
  rect(c,dark,376,248,6,92)
  rect(c,dark,367,242,23,3)
  rect(c,gold,372,220,14,22)
  shape(c,dark,[362,220,379,204,396,220])
  oval(c,dark,379,207,4)
  halo(c,379,231,52,'255,164,53',.69)
  oval(c,'#fff6c5',379,231,4,8)
  for(let i=0;i<13;i++){
    const x=r(0,483)
    shape(c,i%3?'#ffd485':'#61a598',[x,413,x+r(4,65),411,x+r(33,86),413,x+15,415])
  }
}

export function postHouse(c,phase) {
  c.save()
  c.lineCap=c.lineJoin='round'
  const r=random(931)
  const i=phase==='night'?2:phase==='dusk'?1:0
  const p={
    navy:blues[i],shadow:['#266878','#35445e','#1f5065'][i],
    red:['#bc422d','#9b3230','#742939'][i], gold:['#ffc055','#fa8241','#d3773b'][i],
    shine:['#ffefac','#ffd791','#92b7b1'][i], cream:['#f2db95','#edb172','#538085'][i]
  }
  shape(c,p.navy,[0,153,123,232,232,336,288,411,0,411])
  for(let n=0;n<27;n++){
    const x=n*6
    fir(c,r,x,320,r(91,264)-x*.65,p.shadow,p.shine+'c0')
  }
  antenna(c,phase)
  warehouse(c,p,153,307,.69,p.cream,p.shadow,p.red,true)
  for(let n=0;n<10;n++)fir(c,r,324+n*5,336,r(35,126),dark,p.gold)
  warehouse(c,p,70,337,1.11,p.red,p.navy,p.shadow,i!==0)
  warehouse(c,p,274,338,1.15,p.cream,p.navy,p.red,true,true)
  warehouse(c,p,116,346,.67,p.shadow,dark,p.red,true)
  pier(c,p,r)
  // The front of the pier is below the last floor of the houses.
  for(let i=0;i<9;i++){
    fir(c,r,i*11,399,r(53,148),dark,p.gold)
  }
  c.restore()
}
