import { line, mod, oval, path, random, rect, shape, star, TAU, wash } from '../ink.js'

const ink='#091932', deep='#17385a', orange='#fd6134', ice='#89e5cf', paper='#ffffdb'

function kingpost(c,x,y,w,n) {
  c.save()
  c.translate(x,y)
  const h=w*.8
  rect(c,ink,0,0,w,n*h)
  for(let j=0;j<n;j++){
    const k=j*h
    rect(c,j%3?'#265172':'#177382',4,k+7,w-8,h-18)
    line(c,'#d75936',w*.096,[0,k,j%2?w:0,k,w,k+h,0,k+h,w,k])
    line(c,orange,w*.064,[w,k,w,k+h])
    rect(c,'#ffb653',-5,k-1,w+11,4)
    for(let i=0;i<4;i++)rect(c,ink,i*w*.28,k-14,2,14)
    rect(c,ink,-5,k-10,w+12,3)
  }
  for(let j=0;j<20;j++)rect(c,'#d95938',w*.16,9+j*(n*h-23)/20,8,2)
  line(c,orange,3,[w*.5,0,w*.5,-66])
  oval(c,paper,w*.5,-66,3)
  c.restore()
}

function vapor(c,x,y,r,dark) {
  c.save()
  c.translate(x,y)
  c.scale(r/58,r/58)
  const low=dark?'#1f476a':'#e24d2c', mid=dark?'#338993':'#ff972b', rim=dark?'#b1d2ad':'#ffed99'
  oval(c,low,1,13,66,61)
  path(c,'M-58 0Q-40 -60 11 -52T62 -21Q63 -6 41 9L57 -6Q53 27 34 34L41 16Q22 43 -9 37L7 33Q-36 32 -58 0Z',mid)
  path(c,'M-56 -6Q-31 -74 27 -49T50 -18Q43 -33 29 -32L37 -24Q9 -38 9 -31L17 -25Q-9 -26 -21 -7L-15 -25Z',rim)
  path(c,'M-20 -36Q15 -59 44 -36Q17 -43 -20 -36',paper)
  c.restore()
}

function rocket(c) {
  c.save()
  c.translate(356,92)
  path(c,'M-15 21L-15 -10L14 -10L14 22L39 85V269L-42 269V85Z',paper,ink,5)
  path(c,'M-34 85L-5 26L-13 83V264H-36Z',ice)
  path(c,'M5 15L16 29L35 83V258L3 268L18 249L20 97Z',deep)
  shape(c,ink,[7,22,15,33,39,92,37,248,21,265,29,74])
  rect(c,paper,-7,-30,13,21)
  line(c,paper,2,[0,-61,0,-29])
  line(c,orange,3,[-15,9,0,-46,15,9,-8,-6,8,-6,-15,9])
  rect(c,ink,-36,75,74,9)
  line(c,ink,3,[-37,144,36,144])
  for(let i=0;i<5;i++){
    rect(c,i%2?deep:ink,-39+i*15,98,13,24)
    rect(c,i%2?ink:deep,-39+i*15,227,13,33)
    rect(c,i%2?deep:ink,-39+i*15,153,13,4)
  }
  for(let i=0;i<3;i++)rect(c,orange,-18,161+i*19,13,12)
  for(let i=0;i<13;i++)rect(c,i%2?ink:deep,-40+i*6,196,2,22)
  shape(c,'#ed7a34',[-38,205,-43,258,-80,291,-38,285])
  shape(c,orange,[32,213,51,258,82,278,39,270])
  rect(c,ink,-42,262,83,10)
  for(let i=0;i<3;i++){
    const u=(i-1)*28
    shape(c,deep,[u-8,272,u+8,272,u+15,287,u-15,287])
    rect(c,paper,u-11,283,23,4)
  }
  c.restore()
}

export function alabama(c) {
  const r=random(4051)
  rect(c,wash(c,0,528,ink,'#205071','#568d99','#fc9739'),0,0,800,570)
  for(let i=0;i<162;i++){
    const a=r(0,800),b=r(0,320)
    if(i%5)oval(c,'#f4f5e1',a,b,r(.65,2.1))
    else star(c,a,b,r(2,8),ice)
  }
  oval(c,paper,162,152,99)
  oval(c,'#1c4565',193,126,84)
  for(let i=0;i<14;i++){
    const x=r(-14,807)
    line(c,i%3?ice:paper,1.6,[x,278-i*12,x+r(69,199),223-i*10])
  }
  for(let x of [64,731,251,694]){
    line(c,ink,5,[x,560,x,278])
    line(c,orange,2,[x,374,x,259])
    star(c,x,259,7,paper)
  }
  kingpost(c,516,87,98,7)
  // The launch tower lifts the viewer up into the picture.
  for(let y of [84,174,276]){
    line(c,'#e75c36',13,[520,y,477,y,442,y-28])
    line(c,'#ffb848',3,[520,y-5,480,y-5,443,y-33])
    line(c,ink,8,[504,y+53,448,y+17,433,y-27])
    rect(c,paper,466,y-19,10,9)
  }
  rect(c,ink,509,342,107,73)
  rect(c,'#ce5631',513,347,98,59)
  rect(c,'#ffd76a',538,352,53,52)
  line(c,ink,7,[506,406,620,406])
  for(let i=0;i<5;i++)rect(c,ink,520,354+i*10,10,6)
  for(let i=0;i<11;i++)vapor(c,r(0,780),r(449,514),r(27,84),true)
  shape(c,'#ed4830',[89,570,318,370,395,370,671,570])
  shape(c,'#ffbd37',[197,570,320,371,389,371,602,570])
  for(let i=0;i<16;i++){
    const a=r(259,463)
    shape(c,i%2?orange:'#fff19a',[a,538,353,372,a+r(1,17),539])
  }
  path(c,'M322 369L388 369Q384 468 457 518Q378 491 339 559L346 484L268 532Z',paper)
  for(let j of [-1,1])for(let i=0;i<5;i++)vapor(c,358+j*(93+69*i),535-i*5,r(50,76),i>1)
  for(let j of [-1,1])vapor(c,363+j*193,603,115,true)
  rocket(c)
}

export function exhaust(c,t){
  for(let i=0;i<46;i++){
    const u=mod(t*.51+i*.243,1)
    const x=355+(i%2?-1:1)*u*(48+i%13*9)
    star(c,x,381+192*u,Math.sin(Math.PI*u)*6.8,'#fffbc1')
  }
}

function quartz(c,x,y,angle,h,b) {
  c.save()
  c.translate(x,y)
  c.rotate(angle)
  c.scale(h/196,h/196)
  const a=b?'#62ccdc':'#89fee7',mid=b?'#3479c9':'#069c9c',edge=b?'#45327a':'#095681'
  shape(c,edge,[-31,0,-32,-135,-15,-155,11,-194,35,-137,31,-4])
  shape(c,a,[-30,-97,-30,-136,11,-194,-4,-132])
  shape(c,mid,[-31,0,-31,-135,-4,-132,4,0])
  shape(c,ice,[11,-194,35,-137,21,-117,-4,-132])
  shape(c,mid,[11,-194,35,-137,21,-117])
  shape(c,a,[-4,-132,21,-117,20,-98,-1,-40])
  line(c,paper,2.2,[11,-194,-4,-132,20,-117])
  line(c,a,1,[-31,-134,-31,-31])
  for(let i=0;i<7;i++)line(c,b?'#73c7cf':'#063658',1.4,[-30,-78+i*7,-7,-88+i*6])
  c.restore()
}

function stormLight(c) {
  c.save()
  c.translate(411,361)
  oval(c,ink,3,106,138,21)
  line(c,ink,17,[-88,83,-91,-44,-70,-121,71,-121,92,-44,86,83])
  line(c,'#bc4f30',13,[-84,85,-84,-39,-64,-112,63,-112,82,-41,82,88])
  path(c,'M-63 -120Q-111 -251 0 -258 Q113 -254 60 -120',null,ink,12)
  path(c,'M-60 -123Q-105 -250 0 -254 Q103 -248 55 -126',null,orange,4)
  path(c,'M-54 -91L51 -91Q51 -28 65 -3Q92 63 33 70H-35Q-85 66 -74 12Q-48 -33 -54 -91Z',
    wash(c,-91,73,'#bb342e','#f1842a','#ffd447','#ffe890','#ee6232'),ink,7)
  line(c,'#ffe584',5,[-43,-73,-42,-24,-62,16,-61,32,-49,48])
  oval(c,paper,-7,39,31,18)
  path(c,'M-12 32Q-29 0 -6 -20L3 -12Q13 -44 -3 -62Q44 -27 21 11L11 39Z',paper)
  for(const s of [-1,1])line(c,ink,5,[s*56,-77,0,-24,-s*61,14,-s*58,46,0,64])
  path(c,'M-104 102L-93 77L-58 68L-41 53L44 53L64 68L95 79L107 102Z','#d64624',ink,6)
  line(c,'#ffbc47',7,[-84,80,-29,73,58,77])
  rect(c,ink,-68,-115,136,29)
  path(c,'M-81 -93L-67 -109L-45 -117L-37 -155H36L47 -119L71 -109L78 -90Z','#d74926',ink,5)
  rect(c,'#fa8b27',-35,-150,50,38)
  for(let j=0;j<5;j++)rect(c,ink,-27+j*13,-144,6,15)
  rect(c,ink,-51,-163,100,9)
  line(c,'#ffd453',4,[-72,-99,-19,-104,59,-98])
  c.restore()
}
export function arkansas(c) {
  const r=random(72)
  rect(c,wash(c,0,537,'#091d3a','#2c2460','#995c89','#ffb05e',deep),0,0,800,570)
  for(let i=0;i<55;i++){
    const x=r(-30,836),k=r(3,61)
    shape(c,i%3?'#0e1535':'#15194c',[x,-12,x+r(2,50),r(48,173),x+k,-4])
  }
  for(let i=0;i<61;i++){
    const q=i%2?1:-1,x=400+q*r(113,403)
    quartz(c,x,r(328,490),r(.1,.8)*q,r(96,324),i%2)
  }
  shape(c,deep,[-3,457,130,409,216,400,283,433,489,425,679,386,803,436,830,594,-20,579])
  shape(c,'#db744a',[109,457,166,404,231,396,290,413,647,408,584,463,405,477])
  for(let i=0;i<68;i++){
    const x=r(178,666),y=r(406,490)
    line(c,i%3?'#5c2850':'#ffd584',r(1,4),[x,y,x+r(4,59),y-6])
  }
  for(let i=0;i<5;i++)quartz(c,200+i*31,401,r(-.6,-.1),r(58,87),i%2)
  stormLight(c)
  for(let i=0;i<22;i++)quartz(c,r(0,800),624,r(-.74,.71),r(76,143),i%2)
  for(const d of [-1,1])for(let i=0;i<7;i++)quartz(c,409+d*r(268,418),r(490,624),-d*r(.16,.76),r(117,233),d>0)
  for(let i=0;i<22;i++)star(c,r(12,770),r(52,559),r(3,13),paper)
}
export function glints(c,t) {
  for(let i=0;i<22;i++)star(c,i%2?566+i*8:75+i*8,13+421*mod(i*.787,1),Math.max(0,12*Math.sin(i+t*2)),paper)
}
