// The skyline is a piece of the quilt. Each site has its own pattern and
// the opposite panel turns the pattern to leave room for Fig at the fold.
import { halo, line, oval, path, random, rect, shape, star, wash } from '../ink.js'

const night = {
  haze:'#ad6680', ridge:'#794c76', lilac:'#966585', far:'#624871',
  wall:'#433764', shade:'#2a2850', hem:'#101631', trim:'#62507f',
  roof:'#b04956', warm:'#dc745c', white:'#ffcf91', glass:'#ffe393',
  blue:'#49739a', water:'#294373', light:'#88a4b8', thread:'#f4936d'
}
const noon = {
  haze:'#92b8bd', ridge:'#6698ac', lilac:'#96a7b4', far:'#477891',
  wall:'#326184', shade:'#264865', hem:'#133356', trim:'#43828a',
  roof:'#c34737', warm:'#e47849', white:'#fff0b5', glass:'#bee2da',
  blue:'#58aeb1', water:'#247b9c', light:'#addecc', thread:'#ffbf70'
}

function at(c,x,y,s) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
}

// A short running stitch, used sparely along hems and rooflines.
function sew(c,ink,points,w=1) {
  c.save()
  c.setLineDash([2.6*w,3.4*w])
  line(c,ink,w,points)
  c.restore()
}

function fir(c,p,x,y,h,col) {
  at(c,x,y,h/50)
  rect(c,col,-1.3,-19,2.6,19)
  shape(c,col,[0,-50,-7,-32,-4,-33,-10,-21,-5,-23,-13,-8,-6,-10,-15,-4,14,-4,7,-10,12,-9,5,-23,10,-22,4,-33,7,-32])
  if(h>30)line(c,p.trim,1,[0,-45,-4,-34,0,-36,-7,-24])
  c.restore()
}

function cottage(c,p,r,x,y,s,red=false) {
  at(c,x,y,s)
  const roof=red?p.roof:p.shade, wall=red?p.white:p.wall
  rect(c,p.hem,8,-27,4,18)
  rect(c,p.warm,7,-28,6,3)
  rect(c,red?p.warm:p.shade,0,-16,21,17)
  shape(c,wall,[-15,0,-15,-16,-5,-27,6,-16,6,0])
  shape(c,roof,[-20,-15,-5,-31,10,-31,24,-15,5,-15,-5,-25,-15,-15])
  line(c,p.hem,2,[-18,-15,-5,-29,9,-15])
  line(c,p.thread,1,[-17,-15,-5,-28,8,-15])
  rect(c,p.hem,-6,-9,4,10)
  for(const a of [-13,1,10,16]) {
    rect(c,p.hem,a-1,-13,5,8)
    rect(c,red||r()<.71?p.glass:p.trim,a,-12,3,5)
  }
  oval(c,p.hem,-5,-17,3)
  oval(c,p.glass,-5,-17,1.8)
  line(c,p.roof,.8,[-13,-6,-9,-6, -9,-8])
  if(s>1.15)sew(c,p.thread,[-1,-29,10,-17],.7)
  c.restore()
}

function hills(c,p,r) {
  let base=[-5,165]
  for(let x=-5;x<=515;x+=20) {
    const y=r(70,85)+8*Math.sin(x*.047)
    base.push(x,x<475?y:81)
  }
  shape(c,p.haze,[...base,515,165])
  base=[-4,158]
  for(let x=-4;x<=521;x+=15) {
    const y=r(83,97)+9*Math.cos(x*.028)
    base.push(x,x<476?y:93)
  }
  shape(c,p.ridge,[...base,520,154])
}

function summit(c,p,x,s) {
  at(c,x,109,s)
  shape(c,p.far,[-164,0,-84,-42,-59,-47,-26,-72,-12,-74,-6,-80,10,-79,33,-64,59,-49,70,-45,112,-15,158,0])
  shape(c,p.light,[-95,-33,-59,-47,-26,-72,-13,-74,-6,-80,11,-79,35,-63,73,-42,28,-54,40,-45,2,-66,17,-42,-13,-56,-44,-29,-30,-50,-56,-36,-45,-49])
  shape(c,p.white,[-61,-46,-26,-72,-13,-74,-6,-80,11,-79,35,-63,4,-73,-4,-66,-8,-69,-27,-57,-21,-64])
  for(let j=0;j<3;j++) {
    const k=j*9
    line(c,p.ridge,2,[12+k,-51+k,51+k,-25+k,43+k,-34+k,74+k,-16+k])
  }
  sew(c,p.ridge,[-118,-16,-59,-39,-68,-29,-33,-38])
  c.restore()
}

function blocks(c,p,r,x,y,n,s) {
  at(c,x,y,s)
  for(let j=0;j<n;j++) {
    const w=Math.floor(r(10,25)),h=Math.min((y-5)/s-14,Math.floor(r(18,57))+12*Math.sin(j*.82))
    const col=j%3?p.wall:p.far
    rect(c,col,0,-h,w,h+2)
    rect(c,p.shade,w*.67,-h,w*.33,h+1)
    if(j%3===1) {
      rect(c,col,3,-h-5,w-6,6)
      rect(c,col,w*.45,-h-13,1.7,9)
    } else rect(c,p.lilac,0,-h,w,1.5)
    for(let k=4;k<h-4;k+=5.8)for(let i=2;i<w-3;i+=4.8) {
      const u=r()
      if(u>.28)rect(c,u>.86?p.glass:u>.66?p.light:p.trim,i,1+k-h,2.2,2.7)
    }
    c.translate(w-1,0)
  }
  c.restore()
}

function inlet(c,p,r) {
  rect(c,wash(c,104,170,p.blue,p.water,p.shade),0,104,500,66)
  for(let j=0;j<102;j++) {
    const x=r(43,427),y=r(106,167),w=r(2,19)
    line(c,j%3?p.water:p.blue,r(.7,1.7),[x,y,x+w,y])
  }
  for(const x of [97,120,175,195,210,344,391])for(let j=0;j<10;j++) {
    const y=106+j*5.2
    if(r()<.7)line(c,j%3?p.thread:p.glass,r(.75,1.5),[x-r(0,7),y,x+r(0,6),y])
  }
}

function needle(c,p) {
  at(c,108,116,1)
  path(c,'M-102 -7L-53 -4L-32 -5L-27 -9H35L42 -4L63 -2L71 4L37 6L-64 8Z',p.shade)
  rect(c,p.hem,-30,-5,66,10)
  sew(c,p.thread,[-28,0,34,0],1.3)
  line(c,p.trim,2,[-40,-7,38,-7])
  rect(c,p.hem,-1.45,-110,2.9,34)
  oval(c,p.roof,0,-110,2.2)
  line(c,p.hem,4,[0,-76,0,0])
  for(const d of [-1,1]) {
    c.save()
    c.scale(d,1)
    path(c,'M6 -77Q0 -54 19 0H26Q6 -42 13 -77Z',p.shade,p.hem,2)
    path(c,'M11 -71Q6 -45 22 0',null,p.thread,1.1)
    rect(c,p.glass,1,-67,2,48)
    c.restore()
  }
  shape(c,p.hem,[-36,-79,-31,-83,-18,-86,-16,-90,16,-90,18,-86,31,-83,36,-79,23,-74,13,-69,-14,-69,-24,-74])
  rect(c,p.warm,-15,-90,30,2.4)
  rect(c,p.glass,-30,-82,60,4)
  line(c,p.white,1,[-16,-87,16,-87])
  for(let j=-30;j<=31;j+=5)line(c,p.shade,1.3,[j,-78,j*.9,-82])
  line(c,p.trim,1.4,[-35,-76,35,-76])
  rect(c,p.roof,-13,-71,26,2)
  rect(c,p.hem,-9,-59,18,4)
  rect(c,p.thread,-10,-59,20,1.2)
  c.restore()
}

function ferry(c,p,r) {
  at(c,253,144,1)
  rect(c,p.hem,-21,-21,32,8)
  rect(c,p.roof,-13,-25,17,4)
  shape(c,p.warm,[2,-32,-11,-30,2,-28])
  line(c,p.hem,1.8,[2,-22,2,-32])
  line(c,p.hem,1,[2,-28,22,-15])
  rect(c,p.white,-33,-16,65,14)
  rect(c,p.light,-17,-20,6,3)
  rect(c,p.light,-9,-20,6,3)
  rect(c,p.hem,-34,-17,68,3)
  rect(c,p.trim,-33,-8,65,3)
  for(let j=-28;j<30;j+=6)rect(c,p.shade,j,-13,4,4)
  shape(c,p.hem,[-43,-6,44,-6,35,3,-34,3])
  line(c,p.thread,1.3,[-39,-4,40,-4])
  for(let j=0;j<10;j++) {
    const x=r(-103,-19),y=r(-1,9)
    line(c,p.light,1,[x,y,x+r(14,49),y])
  }
  for(let j=0;j<7;j++) {
    const x=r(-33,18)
    rect(c,j%2?p.thread:p.blue,x,6+2*j,r(11,29),1.3)
  }
  c.restore()
}

function beacon(c,p,r,day) {
  at(c,116,111,1)
  if(!day) {
    path(c,'M7 -76L150 -93L154 -63Z','#ffe09d33')
    line(c,'#ffdd9633',1,[9,-75,148,-89])
  }
  shape(c,p.white,[-17,0,-9,-65,9,-65,17,0])
  shape(c,p.lilac,[-17,0,-9,-65,-3,-65,-6,0])
  line(c,p.hem,2,[-17,0,-9,-65,9,-65,17,0])
  shape(c,p.roof,[-18,0,-17,-9,16,-9,17,0])
  for(let j=0;j<3;j++)rect(c,p.shade,2,-54+j*17,4,7)
  shape(c,p.hem,[-17,-68,17,-68,10,-61,-10,-61])
  rect(c,p.shade,-10,-83,20,16)
  rect(c,p.glass,-7,-81,14,12)
  line(c,p.hem,1.2,[-14,-68,-14,-74,14,-74,14,-68])
  for(let j=-12;j<14;j+=4)rect(c,p.hem,j,-74,1.2,5)
  shape(c,p.roof,[-14,-83,0,-94,14,-83])
  rect(c,p.hem,-1,-99,2,8)
  oval(c,p.thread,0,-100,2)
  if(!day)halo(c,0,-76,29,'255,198,92',.74)
  star(c,0,-76,8,'#fff8ce')
  c.restore()
  cottage(c,p,r,67,108,1.24,true)
  cottage(c,p,r,155,112,1.22,true)
  path(c,'M0 94L46 100L59 105L114 103L184 110L197 123L219 131L140 132L0 125Z',p.shade)
  shape(c,p.ridge,[12,99,107,103,82,109,169,107,192,114,136,116,168,124,93,116])
  line(c,p.light,1.3,[125,132,224,132])
  sew(c,p.thread,[88,105,129,107,180,111,201,126],.9)
  line(c,p.lilac,1.1,[111,116,136,117,169,123])
  shape(c,p.hem,[56,113,115,117,99,120,169,127,123,131,54,124])
}

function sloop(c,p,x=286,s=1) {
  at(c,x,140,s)
  line(c,p.hem,1.7,[0,-55,0,-4])
  shape(c,p.white,[2,-50,21,-10,2,-10])
  shape(c,p.warm,[-3,-42,-29,-10,-3,-10])
  shape(c,p.hem,[-32,-7,27,-7,20,1,-20,1])
  line(c,p.thread,1,[-23,0,20,0])
  sew(c,p.hem,[-6,-36,-24,-12],.64)
  shape(c,p.roof,[0,-56,15,-51,0,-48])
  line(c,p.light,1,[-32,3,27,3])
  for(let i=0;i<5;i++)rect(c,i%2?p.warm:p.blue,-19+i*2,7+i*2,22,1)
  c.restore()
}


// Shape sets are folk motifs, not street maps. Only the sample pair gets
// bespoke landmark arrangements. Vary the placement within each fabric.
function span(c,p,r) {
  const pier=109+r(-8,8),end=pier+224
  for(const x of [pier,end]) {
    for(const d of [-11,11]) {
      rect(c,p.shade,x+d-4,46,9,82)
      rect(c,p.roof,x+d-2,46,4,79)
      rect(c,p.hem,x+d-5,42,11,7)
      rect(c,p.white,x+d-3,45,7,2)
    }
    shape(c,p.shade,[x-16,52,x+16,52,x+16,71,x,62,x-16,71])
    rect(c,p.shade,x-18,103,36,27)
    rect(c,p.light,x-24,130,49,1.4)
  }
  for(const [x,u,peak] of [[-115,pier,92],[pier,end,95],[end,end+204,95]]) {
    const cord=[]
    for(let i=0;i<=24;i++) {
      const a=i/24,v=x+a*(u-x),h=46+4*a*(1-a)*(peak-46)
      if(v>456)continue
      cord.push(v,h)
      line(c,p.shade,1.3,[v,h,v,101])
    }
    line(c,p.hem,3,cord)
    sew(c,p.thread,cord,1.15)
  }
  rect(c,p.hem,-3,100,507,10)
  line(c,p.roof,1.8,[0,102,500,102])
  sew(c,p.glass,[0,106,500,106],1.4)
}

function paddler(c,p) {
  at(c,250,144,1)
  for(const x of [-22,-4]) {
    rect(c,p.hem,x,-60,7,47)
    rect(c,p.roof,x-2,-62,11,7)
    oval(c,p.white,x+3.5,-61,5,1.2)
  }
  for(let i=0;i<3;i++) {
    const x=i*10-58,y=-23-i*12
    rect(c,p.white,x,y,116-20*i,13)
    rect(c,p.roof,x-3,y,122-20*i,3)
    for(let j=0;j<13-i*2;j++)rect(c,p.shade,x+2+8.5*j,y+4,5,8)
    sew(c,p.warm,[x,y+11,-x,y+11],1)
  }
  shape(c,p.hem,[-77,-11,65,-11,59,2,-59,2])
  oval(c,p.roof,39,-15,18)
  oval(c,p.hem,39,-15,14)
  for(let j=0;j<12;j++) {
    const a=j*Math.PI/6
    line(c,p.warm,2,[39,-15,39+14*Math.cos(a),-15+14*Math.sin(a)])
  }
  oval(c,p.white,39,-15,4)
  line(c,p.thread,1.3,[-62,4,78,4])
  for(let i=0;i<6;i++)rect(c,i%2?p.warm:p.blue,-25+i*7,8+i*2,42,1.1)
  c.restore()
}

function broadleaf(c,p,x,y,s,liveOak) {
  at(c,x,y,s)
  const shade=liveOak?p.shade:p.roof
  shape(c,p.hem,[-8,0,-3,-26,-20,-45,0,-32,21,-46,5,-24,8,0])
  for(let j=-2;j<=2;j++) {
    const h=-51+4*j*j
    oval(c,shade,j*14,h,18,liveOak?12:18)
    if(liveOak) {
      for(let k=-2;k<3;k++) {
        const a=j*14+k*5, b=h+14+(7*k+j+15)%16
        line(c,shade,1.8,[a,h,a,b])
        if(k%2)line(c,p.far,1,[a+1,h+10,a+1,b])
      }
      sew(c,p.trim,[j*14-9,h-6,j*14-2,h-9,j*14+8,h-6],1.1)
      line(c,p.hem,1.5,[0,-31,j*12,h+2])
    }
    else line(c,p.warm,2.4,[j*14-12,h-9,j*14-6,h-14,j*14,h-14])
  }
  c.restore()
}

function palm(c,p,x,y,s) {
  at(c,x,y,s)
  path(c,'M-5 0Q4 -50 -5 -74H0Q11 -44 3 0Z',p.hem)
  sew(c,p.thread,[0,-65,4,-30,1,-6],1.3)
  for(const d of [-1,1])for(let j=0;j<5;j++) {
    c.save()
    c.translate(0,-72)
    c.scale(d,1)
    c.rotate(j*.58-.29)
    path(c,'M0 0Q4 -28 31 -26L22 -19L23 -23L16 -15L16 -19L11 -12Z',j%2?p.shade:p.hem)
    line(c,p.trim,1,[2,-5,9,-16,19,-22])
    c.restore()
  }
  c.restore()
}

function mesa(c,p,x,s) {
  at(c,x,110,s)
  shape(c,p.roof,[-83,0,-35,-34,-26,-37,-20,-78,-14,-78,-10,-88,17,-87,19,-64,26,-62,32,-25,67,0])
  shape(c,p.far,[-73,0,-19,-35,-2,-40,4,-59,0,-86,17,-86,19,-64,26,-62,32,-25,67,0])
  shape(c,p.warm,[-26,-37,-20,-78,-14,-78,-10,-88,17,-87,-6,-80,-12,-49])
  sew(c,p.lilac,[13,-83,14,-58,21,-54,22,-28])
  for(let j=0;j<6;j++)line(c,j%2?p.ridge:p.hem,1,[j*4,-61,j*5,-26+j*2])
  c.restore()
}

function cactus(c,p,x,y,s) {
  at(c,x,y,s)
  line(c,p.hem,10,[0,0,0,-73])
  line(c,p.hem,7,[-19,-59,-19,-37,-13,-32,15,-32,21,-39,21,-49])
  line(c,p.trim,2,[-2,-4,-2,-72])
  sew(c,p.thread,[2,-54,2,-13],.82)
  oval(c,p.warm,-19,-62,4,3)
  c.restore()
}

function mill(c,p,r) {
  const x=r(88,128)
  at(c,x,124,1)
  for(const d of [-1,1]) {
    line(c,p.shade,5,[0,-77,d*15,8])
    line(c,p.shade,2,[d*6,-53,-d*10,-21,d*14,4])
  }
  rect(c,p.hem,-15,-49,30,4)
  shape(c,p.shade,[0,-76,39,-81,62,-89,57,-62,35,-68])
  line(c,p.thread,1.5,[45,-78,50,-78])
  c.translate(0,-76)
  for(let i=0;i<14;i++) {
    shape(c,p.shade,[-.8,-4,-7,-37,4,-38,4,-19])
    line(c,p.roof,2,[2,-22,2,-36])
    c.rotate(Math.PI/7)
  }
  oval(c,p.hem,0,0,7)
  oval(c,p.white,0,0,3)
  c.restore()
}

function reservoir(c,p,r) {
  at(c,r(92,139),123,1)
  for(const d of [-1,1]) {
    line(c,p.hem,4,[d*12,-69,d*23,0])
    line(c,p.shade,2,[d*13,-66,-d*17,-34,d*23,0])
  }
  rect(c,p.shade,-24,-93,48,38)
  rect(c,p.roof,-20,-93,38,34)
  shape(c,p.hem,[-30,-92,0,-109,30,-92])
  rect(c,p.hem,-28,-59,56,5)
  for(const y of [-85,-63])sew(c,p.white,[-19,y,20,y])
  path(c,'M0 -66Q-15 -76 -8 -80Q-4 -82 0 -78Q4 -82 8 -80Q15 -76 0 -66Z',p.white)
  c.restore()
}

function highrise(c,p) {
  at(c,139,105,1)
  shape(c,p.shade,[-32,0,-32,-46,-23,-46,-23,-64,-16,-64,-16,-72,-9,-72,-9,-83,9,-83,9,-72,16,-72,16,-64,23,-64,23,-46,32,-46,32,0])
  rect(c,p.hem,-2,-96,4,21)
  rect(c,p.thread,-7,-82,14,4)
  rect(c,p.wall,-10,-69,20,70)
  for(let i=-4;i<=4;i++) {
    const x=i*6
    sew(c,i%3?p.light:p.glass,[x,-4,x,-70+7*Math.abs(i)],1.3)
  }
  line(c,p.lilac,2,[-17,-4,-17,-61,-12,-61,-12,-69])
  oval(c,p.warm,0,-96,2)
  c.restore()
}

function harvest(c,p,r) {
  path(c,'M-2 93Q287 145 502 74V172H-2',p.far)
  path(c,'M0 98Q249 80 512 111V171H0',p.ridge)
  for(let k=-7;k<7;k++) {
    const a=242+k*12,z=251+k*53
    shape(c,k%2?p.wall:p.shade,[a,94+Math.abs(k),z,170,z+22,170])
  }
  at(c,r(278,325),110,.93)
  rect(c,p.shade,24,-66,23,67)
  oval(c,p.wall,35,-68,12,12)
  rect(c,p.trim,24,-67,16,66)
  sew(c,p.light,[27,-64,27,-16],1.4)
  shape(c,p.roof,[-39,0,-39,-30,-29,-47,-13,-56,8,-55,29,-35,29,0])
  shape(c,p.shade,[8,-55,34,-51,52,-34,52,0,12,0,12,-27,-13,-56])
  line(c,p.hem,6,[-44,-24,-30,-48,-14,-58,3,-48,16,-24,55,-24,45,-44,34,-54,-14,-58])
  line(c,p.white,2,[-42,-24,-30,-46,-14,-55,0,-46,12,-24])
  rect(c,p.shade,-27,-25,24,25)
  line(c,p.white,2,[-26,-24,-4,-1,-26,-1,-4,-24,-26,-24,-26,-1])
  star(c,-14,-37,7,p.glass,1)
  for(let j=0;j<3;j++)rect(c,p.glass,18+j*11,-18,6,9)
  c.restore()
  if(r()<.5)mill(c,p,r)
  else reservoir(c,p,r)
}

function village(c,p,r) {
  path(c,'M0 68Q170 108 246 86Q430 64 500 83V170H0',p.far)
  for(let i=0;i<13;i++) {
    const x=i*35+21
    cottage(c,p,r,x,r(91,107),r(.74,1.05),r()<.31)
  }
  path(c,'M0 104Q209 84 500 116V170H0',p.shade)
  at(c,r(99,130),118,1)
  rect(c,p.white,-19,-54,38,54)
  rect(c,p.wall,9,-54,10,54)
  rect(c,p.roof,-21,-60,44,7)
  rect(c,p.white,-13,-72,26,13)
  shape(c,p.hem,[-19,-72,0,-106,19,-72])
  shape(c,p.roof,[-16,-73,0,-103,0,-73])
  oval(c,p.hem,0,-106,2.7)
  oval(c,p.hem,-4,-37,12)
  if(r()<.56) {
    oval(c,p.glass,-4,-37,9)
    line(c,p.shade,1.7,[-4,-44,-4,-37,2,-34])
  } else {
    star(c,-4,-37,10,p.warm,1)
    star(c,-4,-37,6,p.glass,1)
  }
  for(let j=-1;j<2;j++)rect(c,p.hem,j*7-2,-69,4,8)
  rect(c,p.shade,-11,-15,13,15)
  c.restore()
  const grove={...p,roof:r()<.55?p.roof:p.trim}
  for(const x of [48,183,326,394,456])broadleaf(c,grove,x,126,r(.54,1.04),false)
  cottage(c,p,r,241,134,1.4,true)
  cottage(c,p,r,285,134,1.52,false)
  path(c,'M163 173Q208 136 329 133Q242 141 220 173Z',p.far)
  sew(c,p.lilac,[181,169,226,148,283,139],1.2)
}

function trestle(c,p,r) {
  summit(c,p,r(285,371),r(.79,1.17))
  summit(c,p,r(66,145),r(.86,1.17))
  for(let x=6;x<518;x+=15)fir(c,p,x,136,r(32,63),p.shade)
  rect(c,p.shade,0,133,500,38)
  for(let i=0;i<10;i++) {
    const x=i*52
    line(c,p.hem,5,[x,159,x,108,x+52,154])
    line(c,p.hem,3,[x,157,x+52,109])
  }
  rect(c,p.hem,0,105,500,7)
  sew(c,p.thread,[0,107,500,107],1)
  at(c,r(171,234),102,.87)
  for(let i=0;i<4;i++) {
    const x=-i*65-72
    rect(c,p.roof,x,-24,60,23)
    rect(c,p.hem,x-2,-27,64,5)
    for(let j=0;j<7;j++)rect(c,p.glass,x+4+j*8,-20,5,11)
    for(const u of [10,50])oval(c,p.hem,x+u,-1,5)
  }
  path(c,'M-7 0V-33H19V-21H45V-34H54V-20L61 -16V-5L76 3Z',p.hem)
  rect(c,p.roof,-10,-35,33,5)
  rect(c,p.white,-3,-26,15,13)
  for(const x of [5,27,51]) {
    oval(c,p.hem,x,-2,8)
    oval(c,p.thread,x,-2,4)
  }
  for(let j=0;j<8;j++)oval(c,p.light,48-j*13,-43-j*5,6+j*1.1,5+j*.84)
  sew(c,p.white,[46,-46,23,-53,-1,-61,-19,-72,-41,-72])
  star(c,63,-15,7,p.glass)
  c.restore()
}

function shore(c,p,r,port) {
  const rise=r(4,19),s=r(0,18)
  shape(c,p.hem,[-3,110+rise,39,131,133,131+rise,198,166,275,169,343,156,419,133-s,501,109,501,172,-3,172])
  for(const x of [0,23,405,469,496])fir(c,p,x,x>420?125:139,x<28?r(41,80):x>467?r(13,32):r(28,47),p.hem)
  if(!port)cottage(c,p,r,45,143,r(.91,1.17),false)
  cottage(c,p,r,87+s,151,r(.8,1.15),r()>.57)
  cottage(c,p,r,391,149-s*.6,1.22,r()>.4)
  cottage(c,p,r,441,131,1.07,r()>.61)
  if(s>9)fir(c,p,422,143,r(20,31),p.hem)
  path(c,'M0 134L37 138L83 143L133 154L219 167L296 166L352 158L444 130L500 124V173H0',p.hem)
  sew(c,p.trim,[0,139,45,143,80,149,126,158,161,166],1.3)
  sew(c,p.trim,[348,164,443,137,500,130],1.3)
  for(const x of [28,126,388,474]) {
    const y=x===28?149:x===126?163:x===388?161:146
    line(c,p.trim,1.4,[x-5,y+2,x+3,y-6])
    line(c,p.trim,1.4,[x-5,y-6,x+3,y+2])
    oval(c,p.thread,x-1,y-2,1.35)
  }
  for(let j=0;j<42;j++) {
    const x=r(0,141),y=r(151+x*.11,173),a=j%2?500-x:x
    line(c,j%2?p.wall:p.trim,1.3,[a,y,a-2,y-6])
    if(j%3===0)oval(c,j%2?p.thread:p.warm,a-2,y-6,1.5)
  }
}

function motif(place) {
  const ab=place.state.ab
  if(ab==='WA'&&place.name==='Seattle')return 'sound'
  if(ab==='ME'&&place.name==='Portland')return 'head'
  if(['New York, NY','Chicago, IL','Philadelphia, PA','Minneapolis, MN','Detroit, MI',
    'Los Angeles, CA','Atlanta, GA','Milwaukee, WI','Indianapolis, IN','Houston, TX'].includes(place.label))return 'city'
  if(['San Francisco, CA','Oakland, CA','Boston, MA','Pittsburgh, PA','Cincinnati, OH','Washington, DC',
    'St. Louis, MO','Baltimore, MD','Louisville, KY','Nashville, TN','Portland, OR'].includes(place.label))return 'span'

  const key=Math.imul(place.site,2654435761)>>>16
  if(['Denver, CO','Boulder, CO','Anchorage, AK'].includes(place.label))return 'train'
  if(['New Orleans, LA','Savannah, GA','Memphis, TN'].includes(place.label))return 'delta'
  if(['AZ','NM','NV','UT'].includes(ab)||ab==='TX'&&place.lon< -100)return 'mesa'
  if(['HI','FL'].includes(ab)||ab==='CA'&&place.lat<36)return 'palms'
  if(['ME','RI','MA','CT','DE','MI'].includes(ab))return key%3?'light':'town'
  if(['WA','OR','CO','ID','AK','MT','WY','WV'].includes(ab))return key%5?'train':'town'
  if(['ND','SD','NE','KS','IA','OK','IL','IN','TX'].includes(ab))return key%3?'farm':'town'
  if(['MS','LA','AL','AR','GA','SC'].includes(ab))return key%4?'delta':'town'
  if(['VT','NH','NY','PA','MD','VA','NJ','DC'].includes(ab))return key%4?'town':'train'
  if(ab==='MN'||ab==='WI')return key%3?'farm':'light'
  return ['train','town','delta','town','farm'][key%5]
}

export function hem(c,place,side,day) {
  const r=random(Math.imul(place.site,15485863)),p=day?noon:night
  const type=motif(place)
  if(side) {
    c.translate(500,0)
    c.scale(-1,1)
  }
  c.lineCap=c.lineJoin='round'
  hills(c,p,r)
  if(type==='farm')harvest(c,p,r)
  else if(type==='town')village(c,p,r)
  else if(type==='train')trestle(c,p,r)
  else if(type==='mesa') {
    mesa(c,p,101,1.06)
    mesa(c,p,307,.81)
    blocks(c,p,r,8,128,37,.67)
    path(c,'M0 122Q182 98 500 125V173H0',p.far)
    path(c,'M0 128Q312 98 500 151V176H0',p.wall)
    sew(c,p.lilac,[95,138,202,129,319,127,395,142],1.4)
    cactus(c,p,r(133,173),138,1.12)
    cactus(c,p,r(296,345),145,.88)
    cottage(c,p,r,254,132,1.15,true)
    cottage(c,p,r,214,139,.93,false)
  } else {
    if(type==='sound')summit(c,p,345,1)
    if(type==='span')blocks(c,p,r,15,107,21,1.35)
    else if(type==='city') {
      blocks(c,p,r,-2,107,22,1.15)
      highrise(c,p)
    }
    else if(type==='sound')blocks(c,p,r,147,105,10,1)
    else if(type==='head')blocks(c,p,r,295,106,10,.65)
    for(let x=0;x<530;x+=11)fir(c,p,x,109,r(10,28),p.shade)
    inlet(c,p,r)
    if(type==='city')ferry(c,p,r)
    else if(type==='sound') {
      needle(c,p)
      ferry(c,p,r)
    } else if(type==='head') {
      beacon(c,p,r,day)
      sloop(c,p,r(261,299),1.06)
      sloop(c,p,347,.5)
    } else if(type==='light') {
      at(c,r(313,345),36,.71)
      beacon(c,p,r,day)
      c.restore()
      sloop(c,p,r(165,250),1.18)
    } else if(type==='span')span(c,p,r)
    else if(type==='palms') {
      sloop(c,p,176,.6)
      sloop(c,p,r(244,307),1.52)
      palm(c,p,81,132,1.15)
      palm(c,p,387,145,.96)
    } else {
      broadleaf(c,p,r(90,109),142,1.65,true)
      broadleaf(c,p,378,140,1.03,true)
      paddler(c,p)
    }
  }
  shore(c,p,r,type==='head')
}
