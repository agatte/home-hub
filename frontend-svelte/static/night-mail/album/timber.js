import { line, oval, path, random, rect, shape, star, wash, TAU } from '../ink.js'

const dark='#121d32', gold='#ffad42', light='#ffecac', blue='#143747', pink='#ef4632', sun='#fff4bd'

function butte(c,x,y,z,w) {
  c.save()
  c.translate(x,y)
  c.scale(w,z)
  shape(c,'#a2393e',[-154,0,-122,-22,-100,-34,-67,-79,-57,-79,-48,-117,-49,-127,-45,-133,
    -46,-146,-40,-146,-39,-162,-30,-161,-25,-172,31,-174,35,-181,46,-182,45,-148,53,-141,
    51,-65,63,-52,70,-48,72,-40,86,-26,123,0])
  shape(c,'#f56a34',[-104,-31,-68,-78,-57,-79,-48,-125,-46,-146,-40,-146,-38,-160,-30,-160,
    -25,-171,30,-174,30,-148,18,-140,16,-66,2,-57,-12,-39,-5,-57,-26,-59,-57,-37,-29,-63,-45,-64])
  shape(c,'#5c2d47',[-8,-163,29,-172,35,-181,46,-182,45,-148,52,-141,51,-65,63,-52,70,-48,72,-40,86,-26,123,0,31,-20,-19,-20,18,-38,23,-70,24,-144,13,-156])
  shape(c,'#ffc04c',[-49,-131,-39,-161,-30,-161,-25,-172,31,-174,-30,-165,-34,-145,-36,-99,-49,-93,-48,-109])
  for(let i=0;i<10;i++){
    const a=(i*29%93)-42
    line(c,i%3?'#7b303575':gold,1.7,[a,-141,a-2,-81+i*2])
  }
  for(let i=0;i<13;i++)line(c,'#411d36a0',2,[-92+i*7,-28+(i*17)%32,-55+i*9,-28+(i*17)%32])
  c.restore()
}

function cactus(c,x,y,z,flower=false) {
  c.save()
  c.translate(x,y)
  c.scale(z,z)
  c.lineCap='round'
  const base=[[0,10,0,-427],[-70,-337,-70,-237,-66,-224,-52,-213,0,-213],[1,-133,64,-133,82,-143,87,-158,87,-252]]
  for(const [i,pts] of base.entries()){
    const w=i===0?60:i===1?38:31
    line(c,pink,w+6,pts)
    line(c,dark,w,pts)
    const left=pts.map((n,j)=>j%2?n-4:n-6)
    line(c,'#144d50',w*.62,left)
    line(c,'#328576',w*.15,pts.map((n,j)=>j%2?n-9:n-w*.32))
    line(c,'#d9a447',2.3,pts.map((n,j)=>j%2?n-10:n-w*.43))
  }
  for(const [px,a,b] of [[-24,-416,-6],[-87,-325,-233],[74,-242,-162]]){
    for(let i=0;i<5;i++){
      const x=px+5+3.8*i
      line(c,i%2?'#44765a':'#092a3b',1.9,[x,a+4*i,x,b])
      for(let y=a;y<b-10;y+=32)line(c,i%2?'#157375':'#f1aa47',1.6,[x,y+3*i,x-4,y-6+3*i])
    }
    for(let y=a;y<b-18;y+=11)line(c,'#101f30',1.9,[px,y,px-10,y-5])
  }
  if(flower){
    for(const [u,v] of [[-69,-357],[8,-451],[88,-269],[-15,-448]]){
      for(let i=-2;i<3;i++)oval(c,i===-2||i===2?pink:'#ff993e',u+5*i,v-9,5,11,i*.3)
      oval(c,light,u,v-11,7,4)
    }
  }
  c.restore()
}

function runner(c) {
  c.save()
  c.translate(310,418)
  c.scale(.94,.94)
  // Toe and shin catch two stripes of sun.
  line(c,dark,10,[-35,22,-42,60,-99,73,-113,87])
  line(c,dark,9,[-4,18,1,43,52,78,89,77])
  line(c,'#f76527',4,[-43,56,-103,69,-116,83])
  line(c,gold,3,[9,44,52,75,91,73])
  line(c,dark,4,[59,78,83,89])
  path(c,'M-60 9L-226 -97 Q-250 -112 -224 -111L-105 -71L-155 -101L-112 -85L-119 -92L-47 -47Z',dark)
  for(let j=0;j<4;j++)line(c,j%2?gold:'#65928d',3,[-63,-29-j*5,-214+j*28,-95-j*2])
  line(c,light,8,[-222,-105,-204,-99])
  path(c,'M-124 -82 Q-72 -59 -27 -60 Q0 -61 28 -53 L58 -63 L41 -64 L76 -89 L83 -99 L58 -97 L84 -111 L61 -110 L91 -124 L69 -129 Q96 -135 127 -120 Q162 -119 172 -87 L218 -72 L170 -67 Q153 -65 136 -77 Q89 -40 71 5 Q34 46 -29 34 Q-44 31 -67 1 L-47 4 L-75 -18 L-62 -17Z',blue,dark,7)
  path(c,'M-42 4Q24 32 71 -22Q105 -67 128 -82 L125 -68 L146 -73 Q93 -28 69 3Q24 48 -30 30Z',light)
  path(c,'M97 -88 Q114 -91 130 -86 Q108 -67 91 -65Z',pink)
  path(c,'M157 -90 L220 -71 L160 -82Z',gold,dark,2)
  line(c,dark,4,[166,-75,217,-72])
  oval(c,'#f9bc55',142,-93,13,11)
  oval(c,dark,145,-94,7)
  oval(c,sun,143,-97,2.4)
  line(c,light,4,[98,-109,133,-110,157,-106])
  line(c,'#398189',4,[122,-103,74,-83,100,-97])
  path(c,'M13 -50 Q-18 -74 -108 -51 Q-80 -34 -103 -42 L-63 -9 L-59 -17 Q-25 25 33 -23Z',dark)
  for(let i=0;i<8;i++){
    const x=-100+i*18,y=-53+Math.sin(i*.69)*5
    const col=i<3?'#4f9e9a':i<6?'#e2693f':light
    path(c,'M'+x+' '+y+'q31 1 36 9q-29 -2 -36 -9',col)
    line(c,i%3?light:'#54a9a3',3,[x+32,y+15,x+48,y+20])
  }
  for(let i=0;i<8;i++)line(c,'#ca7438',3,[29+i*11,16-i*11,33+i*10,2-i*10])
  for(let i=0;i<5;i++)line(c,'#458181',3,[134-i*9,-117,109-i*7,-126+i])
  c.restore()
}

export function arizona(c) {
  const r=random(15549)
  rect(c,wash(c,0,343,'#1d4156','#20747b','#ff9963','#ffbe54'),0,0,800,570)
  for(let i=0;i<295;i++)rect(c,i%3?'#07335124':'#ffde9e35',r(0,800),r(0,315),r(4,91),r(.7,2.6))
  const x=325,y=194
  for(let i=0;i<46;i++){
    const a=i*.1388
    line(c,'#ccd58985',i%3?1:4,[x+118*Math.cos(a),y+118*Math.sin(a),x+289*Math.cos(a),y+289*Math.sin(a)])
  }
  oval(c,sun,x,y,120)
  for(let i=1;i<8;i++){
    const k=27+i*11,w=Math.sqrt(120**2-k**2)
    rect(c,i%2?'#ffa444':'#ffbd69',x-w,y+k,w*2,i*.9)
  }
  shape(c,'#ffe4a2',[0,119,132,119,201,127,76,127,61,132,114,134,130,142,0,132])
  shape(c,'#ffb969',[297,174,533,146,493,156,596,157,631,164,468,174,420,171])
  for(const [a,b] of [[106,63],[200,82],[516,50],[448,116],[708,37]])star(c,a,b,8,sun)
  shape(c,'#cf5b41',[0,318,104,197,123,203,218,287,281,265,327,273,379,238,394,247,512,261,600,201,700,100,800,260,800,421,0,421])
  butte(c,490,327,1.19,1.1)
  butte(c,709,312,1.08,-.66)
  butte(c,85,331,.95,.97)
  shape(c,'#8a3245',[0,269,113,317,263,321,316,306,381,315,461,309,513,324,674,280,800,267,800,410,0,410])
  shape(c,'#f44e2a',[0,328,276,322,557,335,435,340,800,312,800,527,0,514])
  for(let i=0;i<260;i++)rect(c,i%3?'#b7333b':gold,r(-20,820),r(335,477),r(3,116),r(.9,4))
  for(let i=0;i<14;i++)cactus(c,r(24,794),r(341,399),r(.044,.17))
  cactus(c,637,499,.963,true)
  cactus(c,813,506,.51)
  cactus(c,39,472,.516)
  shape(c,'#ff9341',[0,439,153,475,462,467,587,471,800,392,800,570,0,570])
  for(let i=0;i<108;i++)rect(c,i%2?'#bd4335':gold,r(-20,820),r(478,550),r(16,168),r(.9,3.9))
  shape(c,dark,[0,432,56,453,72,477,163,500,190,525,410,538,512,518,573,483,684,442,800,416,800,570,0,570])
  for(let i=0;i<48;i++){
    const q=r(-2,780),h=552-.00064*(q-345)**2
    line(c,i%2?blue:'#2b5f62',r(2,5),[q,h+10,q+r(-23,2),h-8,q+r(-22,24),h-29])
    if(i%4===0)oval(c,i%3?pink:gold,q-4,h-17,6,8)
  }
  runner(c)
}

export function arizonaLife(c,t) {
  for(let i=0;i<3;i++){
    const x=176-(t*50+i*39)%154,y=448+i*18
    line(c,'#ffe599',2,[x,y,x+31,y])
  }
}

// A camper barely reaches halfway up the old roots.
function trunk(c,r,x,w,y,near) {
  c.save()
  c.translate(x,y)
  c.scale(w/100,1)
  const ink=near?'#112636':'#28404a', burnt=near?'#9f4037':'#bd5a38'
  shape(c,ink,[-103,0,-75,-26,-54,-120,-48,-360,-53,-589,46,-589,41,-360,51,-112,66,-48,108,-8,68,-25,88,9,25,-5,-14,2,-38,-25,-73,0,-66,-13])
  const dir=x>410?-1:1
  c.scale(dir,1)
  shape(c,burnt,[21,-594,47,-592,45,-330,58,-90,78,-31,62,-45,45,-88,45,-63,60,-16,39,-39,21,-112,27,-243,13,-293])
  for(let i=0;i<24;i++){
    const x=r(-46,38), k=r(-575,-337),h=r(75,342)
    line(c,x>=20?'#f39650':i%3?'#743139':'#45283a',r(1.3,5),[x,k,x+3,k+h*.5,x-1,k+h])
  }
  for(let i=0;i<19;i++){
    const a=r(-45,39)
    line(c,a>30?'#ffbb58':i%2?'#ad4d39':'#552638',r(1.5,5),[a,-r(132,258),a+1,-84,a*1.44,-r(21,52)])
  }
  for(let i=0;i<3;i++){
    const x=r(-19,19),y=r(-415,-100)
    oval(c,burnt,x,y,7,15)
    oval(c,ink,x,y+3,6,13)
  }
  line(c,'#faa756',3,[44,-536,41,-334,49,-231,55,-106,67,-48])
  c.restore()
}

function van(c) {
  c.save()
  c.translate(238,296)
  const foam='#ffedb7'
  oval(c,'#59283e',166,182,227,20)
  for(const x of [58,276]){
    oval(c,dark,x,163,35)
    oval(c,foam,x,163,24)
    oval(c,'#278786',x,163,19)
    oval(c,dark,x,163,12)
    oval(c,foam,x-3,158,6)
    for(let j=0;j<9;j++)oval(c,dark,x+16*Math.cos(j*.698),163+16*Math.sin(j*.698),1.8)
  }
  path(c,'M-6 155 L1 54 Q2 4 34 0 H259 Q287 1 301 28 L325 68 L335 73 L351 106 V157 L316 158 C301 104 245 101 233 158 L97 159 C81 108 31 104 17 157Z',foam,dark,7)
  path(c,'M-1 83 L331 78 L349 108 L350 152 L315 155 C306 107 246 91 232 156 H99 C89 106 26 106 17 154 L-5 151Z','#12938b')
  rect(c,'#63c1a0',-1,84,331,8)
  rect(c,blue,13,14,215,58)
  // Parted red gingham curtains.
  for(const [x,d] of [[30,1],[122,-1],[142,1],[227,-1]]){
    shape(c,pink,[x-13*d,15,x+18*d,15,x+3*d,57,x+11*d,70,x-13*d,70])
    for(let j=0;j<6;j++)line(c,foam,1.8,[x-11*d,19+j*9,x+(15-2*j)*d,19+j*9])
    line(c,foam,1.5,[x+d,16,x-3*d,57,x+2*d,69])
  }
  rect(c,foam,125,12,8,62)
  rect(c,'#3a625b',40,59,68,11)
  shape(c,blue,[238,14,270,14,304,69,237,69])
  shape(c,'#83cead',[244,18,264,18,276,40,244,60])
  shape(c,'#de6631',[279,18,290,29,316,69,312,69])
  for(let i=0;i<7;i++)line(c,dark,2,[14+i*6,96,13+i*6,114])
  for(let i=0;i<3;i++)rect(c,foam,113,107+i*12,113-i*26,3)
  for(let x of [130,235])line(c,blue,2,[x,84,x,146])
  for(let x of [146,248])line(c,foam,4,[x,98,x+15,98])
  rect(c,dark,0,111,11,35)
  rect(c,pink,1,115,7,23)
  oval(c,dark,338,114,11,16)
  oval(c,sun,341,114,7,11)
  for(let x of [0,321])rect(c,dark,x-13,145,43,12)
  for(let x of [40,200])rect(c,dark,x,-16,10,21)
  path(c,'M-39 -44 C26 -29 161 -32 297 -48 L249 -15 Q157 -8 23 -13Z',pink,dark,5)
  line(c,'#ffdf80',5,[10,-30,130,-26,261,-37])
  for(let x of [61,189])line(c,dark,7,[x,-38,x-5,-6])
  c.restore()
}

export function california(c) {
  const r=random(191)
  rect(c,wash(c,0,516,'#13434f','#42a594','#ffe486','#ffa235','#f45b37'),0,0,800,570)
  for(let j=0;j<62;j++){
    const x=r(-30,860), y=r(242,436)
    rect(c,j%3?'#305b601e':'#19374355',x,-4,r(5,15),y)
  }
  oval(c,sun,478,164,70)
  for(let i=0;i<15;i++){
    const d=i%2, x=d?r(511,814):r(68,405)
    rect(c,'#265d56',x,0,r(8,26),384)
    for(let j=0;j<5;j++){
      const y=r(-20,201)
      const w=r(15,82)
      shape(c,j%2?'#23625c':'#2d7365',[x-w,y,x-6,y-45,x+w,y-14,x+22,y+4,x+14,y-1,x-10,y+8])
    }
  }
  for(let i=0;i<13;i++){
    const u=r(-60,553)
    shape(c,i%4?'#fff1a937':'#ffec995e',[502,115,553,119,u,486,u-77,486])
  }
  shape(c,'#d27a3c',[0,327,287,393,440,378,800,327,800,570,0,570])
  for(const [x,w,y] of [[259,48,388],[613,67,395],[131,72,394]])trunk(c,r,x,w,y,false)
  shape(c,'#ffa44f',[0,450,420,373,637,401,800,452,800,570,0,570])
  for(let j=0;j<82;j++){
    const x=r(0,800),y=r(402,553)
    line(c,j%2?'#752a3288':light,r(.7,4),[x-22,y+7,x+r(12,89),y])
  }
  for(const [x,w,y] of [[181,99,437],[583,62,421],[696,145,479],[14,142,507],[819,99,511]])trunk(c,r,x,w,y,true)
  for(const [x,y,w] of [[103,35,222],[643,24,122],[344,2,211],[720,132,102]]){
    for(let i=0;i<17;i++){
      const u=x+r(-w,w),h=y+r(-35,44)
      path(c,'M'+(u-58)+' '+h+'q58 -80 139 -24l-54 7l22 9l-48 3l4 8l-31 -10Z',i%3?'#103945':'#15494b')
    }
  }
  van(c)
  for(const x of [0,800]){
    c.save()
    c.translate(x,567)
    if(x)c.scale(-1,1)
    for(let h=0;h<3;h++){
      const base=r(26,107)
      for(let j=0;j<20;j++){
        const u=r(34,275), v=r(-180,0)
        const col=j%3?blue:'#1b6658'
        line(c,col,4,[base,18,u,v])
        for(let k=0;k<7;k++){
          const t=k/8, a=u+(base-u)*t,b=v+(18-v)*t
          oval(c,col,a,b,7,19,j%2?.71:1.13)
        }
      }
    }
    shape(c,dark,[-7,-109,129,-16,203,-2,395,8,-23,18])
    c.restore()
  }
}

export function sunbeams(c,t) {
  for(let j=0;j<17;j++){
    const x=248+(j*71)%281+15*Math.sin(j*16+t)
    const y=172+(j*29)%93+20*Math.cos(j*5+t*.57)
    star(c,x,y,2.5+1.85*Math.sin(t*1.7+j),sun)
  }
}
