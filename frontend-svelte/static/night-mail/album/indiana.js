import { TAU, halo, line, oval, path, random, rect, shape, star, wash } from '../ink.js'

const coal='#0a1627', blue='#16354b', rust='#773036', poppy='#d43b26'
const chrome='#6ca3a6', sun='#ffb448', cream='#fff1b6'

function poster(c){
  const pen=(col,w,...points)=>line(c,col,w,points)
  const cut=(d,col,edge=coal,w=3)=>path(c,d,col,edge,w)
  const glint=(d,col=cream,w=2)=>path(c,d,null,col,w)
  const metal=(y,h)=>wash(c,y,y+h,cream,'#da944f','#814431',blue,chrome,cream)
  return {pen,cut,glint,metal}
}

function evening(c){
  const {pen}=poster(c)
  const r=random(612)
  rect(c,wash(c,0,296,'#0a2343','#117484','#ed7755','#ffc666',poppy),0,0,800,570)
  halo(c,415,174,297,'255,149,47',.94)
  for(let i=0;i<27;i++){
    const a=-Math.PI+i*Math.PI/25
    const x=b=>431+Math.cos(b)*490,y=b=>191+Math.sin(b)*490
    shape(c,'#ffd88715',[431,200,x(a),y(a),x(a+.04),y(a+.04)])
  }
  oval(c,wash(c,62,215,'#fff9c4','#ffdb73',sun),431,186,121)
  for(let i=0;i<6;i++)line(c,'#ffe99680',1.5,[316,123+5*i,556,114+5*i])
  for(let i=0;i<70;i++)oval(c,'#ffedbdab',r(0,800),r(0,85),r(.4,1.45))
  for(let i=0;i<40;i++){
    const x=r(-140,790),y=r(57,210),w=r(60,291)
    shape(c,i%3?'#f7774566':'#ffd27eaa',[x,y,x+w,y-13,x+w*.57,y-5,x+w*.45,y-3])
  }
  for(const x of [290,451,571])star(c,x,r(16,48),r(4,11),cream)

  // A stepped city skyline, and the cantilevered tiers beside the track.
  for(let x=0;x<810;){
    const w=r(11,42),y=r(142,214)
    rect(c,'#874350',x,y,w,110)
    rect(c,'#e67843',x,y,4,90)
    for(let j=y+5;j<225;j+=8)for(let k=x+7;k<x+w;k+=6)
      if(r()<.55)rect(c,sun,k,j,2,4)
    x+=w+1
  }
  path(c,'M494 218V132H500V122H511L514 92L517 122H536L540 91L542 122H552V132H559V218Z','#633946')
  for(let i=0;i<9;i++)pen('#ff9c55',1.7,501+i*6,132,501+i*6,206)
  pen(coal,3,684,9,684,253)
  pen(cream,1.2,684,18,641,71,728,71,684,18)
  path(c,'M685 12L728 23L684 30Z',poppy)
  pen(sun,1.4,685,12,721,21)
  rect(c,blue,659,68,54,175)
  for(let i=0;i<8;i++){
    const w=35+7*i,y=48+18*i
    shape(c,blue,[684-w,y,684+w,y,677+w,y+5,692-w,y+5])
    pen(sun,2,684-w,y,684+w,y)
    rect(c,coal,692-w,y+5,2*w-15,13)
    for(let x=696-w;x<677+w;x+=10)rect(c,i%2?chrome:'#ef9751',x,y+8,7,7)
  }
  halo(c,523,202,250,'255,134,51',.48,.28)
  path(c,'M0 148L337 239L800 151V300H0Z',blue)
  for(let i=0;i<1410;i++){
    const x=r(0,800),y=239-Math.abs(362-x)*.186+r(0,33)
    rect(c,[cream,sun,poppy,chrome,coal][i%5],x,y,3.5,r(3,7))
  }
  pen(coal,13,0,188,334,268,800,198)
  pen(sun,4,0,182,334,262,800,192)
  pen(cream,11,0,208,334,279,800,210)
  pen(poppy,10,0,220,334,291,800,221)
}

function speedway(c){
  const r=random(55)
  shape(c,wash(c,234,575,'#fca054','#c7573c','#24596a',blue,coal),
    [0,240,338,311,800,241,800,573,0,573])
  line(c,sun,2.5,[0,240,338,311,800,241])
  for(let i=0;i<210;i++){
    const x=r(-530,730),y=r(275,568),w=r(25,490)
    line(c,i%2?'#ffdc8a50':'#0c142e69',r(.3,4),[x,y,x+w,y+w*(y-232)/1210])
  }
  shape(c,cream,[0,408,800,558,800,581,0,419])
  shape(c,'#d13c2b',[0,422,800,588,800,603,0,448])
  shape(c,sun,[0,453,565,570,458,570,0,460])
  // One yard of glowing brick under the finish.
  shape(c,rust,[759,247,800,241,599,570,476,570])
  for(let i=0;i<25;i++){
    const t=(i/25)**1.7,y=247+t*323,w=41+t*82
    const x=759-t*283
    for(let j=0;j<3;j++){
      const u=x+j*w/3
      shape(c,j===1?'#cc5130':'#f58644',[u,y,u+w*.31,y,u+w*.31-17*t,y+21*t,u-17*t,y+21*t])
    }
  }
  oval(c,'#070f20ca',393,433,381,46,.133)
  oval(c,'#061428',408,437,296,33,.15)
}

// Fold a single sheet through both colours of the chequer.
function flag(c) {
  c.save();c.translate(0,10)
  const {pen}=poster(c)
  pen(coal,9,3,274,91,33)
  pen(sun,3,0,274,88,33)
  oval(c,coal,92,31,10)
  oval(c,sun,90,29,7)
  const p=(i,j)=>{
    const u=i/8,v=j/4
    return [90+i*27+9*Math.sin(u*7)-42*v+8*Math.sin(u*6)*v,
      47+j*(29-u*4)+19*Math.sin(u*7-1)-28*u+13*v*Math.cos(u*6-.5)]
  }
  const cols=[['#112234','#1a3b51','#081527','#172638','#315464',coal],
    ['#ffca74','#fff2bc','#c17e50','#ffbd5d','#fffad8','#db9864']]
  const silks=cols.map(stops=>{
    const cloth=c.createLinearGradient(83,23,286,102)
    stops.forEach((v,i)=>cloth.addColorStop(i/5,v))
    return cloth
  })
  for(let i=0;i<8;i++)for(let j=0;j<4;j++){
    const pts=[]
    for(let n=0;n<=8;n++)pts.push(...p(i+n/8,j))
    for(let n=8;n>=0;n--)pts.push(...p(i+n/8,j+1))
    const col=silks[(i+j)%2]
    shape(c,col,pts);line(c,col,.9,pts)
  }
  for(let i=0;i<3;i++)pen(sun,3,...p(0,i+1),...p(.3,i+1))
  for(const j of [0,4]){
    const pts=[]
    for(let n=0;n<=64;n++)pts.push(...p(n/8,j))
    line(c,coal,3.8,pts);line(c,sun,1.4,pts)
  }
  c.restore()
}

// An oblique rim, with the axle coming forward from its spokes.
function wheel(c,x,y,r,near=true){
  c.save();c.translate(x,y);c.scale(r/100,r/100)
  const {pen,glint,metal}=poster(c)
  oval(c,'#050c1ce8',1,96,99,11,.085)
  const rubber=wash(c,-100,103,'#fff0a3','#98534a','#304156',blue,coal,'#060c1b')
  for(let k=-16;k<=17;k+=3)oval(c,rubber,k,0,62,100,.044)
  for(let i=-1;i<2;i++){
    c.save();c.translate(i*8,0)
    glint('M-5 -99C52 -103 91 -3 40 81','#111222a8',1.8)
    c.restore()
  }
  for(let i=0;i<28;i++){
    const a=-1.46+i*.1,v=Math.cos(a),h=Math.sin(a)
    pen(i%3?'#09182780':'#f1ce9d70',1.2,65*v-13,99*h,65*v+12,98*h+2)
  }
  if(!near){
    oval(c,coal,-17,0,61,99)
    oval(c,blue,-19,0,46,79)
    oval(c,coal,-22,0,42,74)
    oval(c,metal(-24,40),-8,4,19,22)
    oval(c,rust,-12,2,11,12)
    glint('M-21 -97Q25 -98 43 -28',sun,3)
  }else{
    c.translate(-15,0)
    oval(c,wash(c,-98,95,'#844c3e',blue,coal,'#090f1d'),0,0,65,99)
    glint('M-64 3C-68 -39 -39 -109 6 -97Q32 -94 49 -62',sun,2.2)
    glint('M-61 -19Q-55 -66 -26 -83',cream,3)
    oval(c,coal,0,0,57,86)
    oval(c,metal(-75,149),0,0,53,77)
    oval(c,rust,0,0,49,72)
    oval(c,coal,-2,0,44,67)
    for(let i=0;i<26;i++){
      const a=i*TAU/26,x=Math.cos(a),y=Math.sin(a)
      pen(i%3?'#c46c3b':cream,1.9,43*x,66*y,-4+11*y,12*x)
      pen('#a2cbcbaf',1.2,43*x,66*y,-12-8*y,-8*x)
    }
    glint('M-51 1C-52 -55 -16 -84 15 -70',cream,2.3)
    glint('M-29 61Q-6 86 26 63',sun,2.2)
    oval(c,metal(-23,45),-7,0,19,25)
    oval(c,coal,-14,0,15,20)
    oval(c,sun,-15,0,11,15)
    pen(cream,5,-29,11,-15,0,-1,-9)
    oval(c,blue,-16,0,7,9)
    star(c,-16,-3,7,cream)
    glint('M-56 -1Q-55 -53 -30 -72M54 12Q48 60 25 76','#feac5e',1.5)
    glint('M-45 -23Q-40 -49 -23 -56M42 13Q41 33 32 43','#fff7bf95',3)
  }
  c.restore()
}

function radiator(c){
  const {cut,pen,glint,metal}=poster(c)
  cut('M556 295Q577 242 641 267C702 291 685 417 628 421Q572 422 548 383Z',
      metal(260,161),coal,4)
  const mouth='M562 307C590 215 704 292 657 384Q632 431 561 391Z'
  cut(mouth,coal,cream,3)
  c.save(); c.clip(new Path2D(mouth))
  for(let i=0;i<19;i++){
    const x=554+i*6.1
    pen(i%2?'#8c654a':chrome,1.7,x,264,x-6,414)
  }
  for(let y=291;y<412;y+=10)pen('#20293fb8',1.5,555,y,673,y+5)
  c.restore()
  glint('M607 260L604 397',sun,2)
  glint('M559 296Q571 259 611 262',cream,4)
  cut('M582 289L609 288L618 283L626 290L653 294L628 298L617 307L606 295Z',sun,coal,2)
  oval(c,rust,617,293,9)
  star(c,617,293,8,cream)
  glint('M516 382L644 399L712 364',coal,13)
  glint('M517 379L644 396L712 361',metal(371,29),7)
  oval(c,coal,712,363,9);oval(c,sun,712,362,6)
  glint('M515 341L624 380M649 387L703 338',coal,7)
  glint('M515 338L624 377M649 384L703 335',sun,2)
  for(const x of [617,646])oval(c,cream,x,394,4)
}

function driver(c){
  const {pen,cut,glint,metal}=poster(c)
  cut('M272 218C219 204 164 183 75 197Q147 215 193 215T270 246Z',poppy)
  glint('M85 199Q142 192 223 210',cream,2)
  glint('M133 202Q172 215 203 214L234 217',sun,2)
  cut('M239 243Q267 208 300 226L327 250L351 235L356 264L263 273Z',blue)
  glint('M245 241Q262 222 295 231L327 258L345 243',chrome,6)
  cut('M251 205C253 147 344 160 328 205L337 216L327 219L326 235Q291 258 251 205',rust)
  path(c,'M289 191L323 196L334 214L322 216L309 221Z','#e08b58')
  cut('M302 197L331 193L325 210L300 211Z',coal)
  glint('M312 225Q316 229 325 224',sun,2)
  glint('M288 235L296 210',coal,3)
  glint('M301 208L317 198L310 210',chrome,2)
  pen(cream,2.5,303,206,309,198)
  pen(sun,2,322,196,327,196)
  cut('M249 213C230 141 318 133 332 182L300 190L284 233L264 231Z',
    wash(c,157,232,cream,'#f5c16f','#c96b39'))
  path(c,'M257 218Q253 171 294 154H307Q273 177 275 224Z',poppy)
  glint('M249 182Q262 139 307 157',cream,4)
  glint('M249 207L297 197L331 193',coal,10)
  glint('M247 202L293 194',sun,2)
  for(let i=0;i<5;i++)oval(c,rust,283+i*4,181-i*1.8,1.5)
  oval(c,coal,281,208,11)
  oval(c,metal(198,20),281,208,7)
  glint('M276 205Q277 202 283 202',cream,1.8)
  glint('M263 187Q267 166 292 156',cream,1.7)
  cut('M356 259L340 207L352 201L385 244Z','#639eabbd')
  pen(cream,2,358,236,345,209,350,207)
  cut('M237 235Q278 280 356 249L366 270Q273 299 237 235Z',poppy)
  glint('M240 237Q283 279 361 250',cream,3)
  // Someone has been following us. Fig, reflected in the wing mirror.
  pen(coal,9,381,252,405,213)
  pen(cream,3,380,250,402,212)
  c.save(); c.translate(407,208)
  oval(c,coal,0,0,31);oval(c,metal(-29,57),0,0,28)
  oval(c,wash(c,-26,24,chrome,cream,sun),0,0,25)
  c.scale(1.08,1.08)
  path(c,'M-18 0L-16 -16L-7 -9Q0 -12 7 -9L19 -16L18 0C27 26 -25 28 -18 0',coal)
  for(const s of [-1,1]){
    oval(c,sun,s*8,3,5,6);oval(c,coal,s*8+1,3,2.6,4)
    oval(c,cream,s*8+2,.8,1.5)
    pen(cream,1,s*10,11,s*18,9)
  }
  shape(c,'#ff9167',[-3,9,3,9,0,12])
  c.restore()
}

function racer(c){
  const {pen,cut,glint,metal}=poster(c)
  wheel(c,723,361,85,false)
  wheel(c,202,335,66,false)
  // A boat-tail with a lacquered red cowl and a rolled sill.
  const shell='M29 271Q93 228 209 229Q238 228 249 252Q290 288 359 248C385 225 559 231 629 256Q693 274 685 351Q681 444 590 429L166 352Q104 341 29 271Z'
  cut(shell,wash(c,227,402,'#ffda68','#f5451f',poppy,'#a12225',rust,'#281932'),coal,5)
  c.save(); c.clip(new Path2D(shell))
  for(let i=0;i<65;i++){
    const x=19+i*10
    pen('#24042452',1.4,x,421,x+50,337)
  }
  halo(c,455,240,206,'255,244,186',.65,.15)
  c.restore()
  glint('M33 271Q100 227 213 232Q238 233 248 254Q293 287 360 251C402 217 598 240 646 266',cream,4)
  path(c,'M47 269Q178 251 262 286L237 302Z',cream)
  path(c,'M167 277Q338 291 515 277L533 289Q414 291 211 304Z',cream)
  glint('M211 236Q240 270 240 296M495 254Q541 251 566 275','#a52b21',2.4)
  glint('M510 259L554 268M498 248Q551 243 576 265',sun,2)
  glint('M181 275Q326 287 515 273',sun,2)
  glint('M167 327L457 380','#ff8251',3)
  glint('M245 354L575 414',coal,8)
  // The long side pipe and its four swept branches.
  for(let i=0;i<4;i++){
    c.save(); c.translate(i*32,i*2)
    oval(c,rust,332,297,12,11)
    const d='M334 297Q338 317 317 320L292 323'
    glint(d,coal,17); glint(d,metal(297,36),12)
    glint('M330 298Q332 315 315 316',cream,2)
    c.restore()
  }
  cut('M110 300L417 325L409 341L120 318Z',metal(309,31))
  glint('M214 311L407 328',cream,2)
  for(const x of [231,269,388])pen(rust,4,x,291+x*.081,x-3,307+x*.081)
  for(let i=0;i<8;i++){
    const x=382+i*14
    pen(cream,6,x-3,256,x+1,272)
    pen(rust,6,x,256,x+4,272)
  }
  for(let i=0;i<15;i++)oval(c,sun,204+16*i,339+i*2.95,1.8)
  glint('M361 278Q367 282 379 279M270 297L323 294',sun,1.6)
  radiator(c)
  driver(c)
  wheel(c,146,353,85)
  wheel(c,490,408,109)
}

// Flecks in the ink, track light and flares on the polished rims.
function finish(c){
  const r=random(937)
  for(let i=0;i<30;i++){
    const x=r(-298,-21), y=r(263,362), w=r(190,390)
    shape(c,i%2?'#ffca63ae':'#ffd68970',[x,y,x+w,y+w*.083,x,y+2.2])
  }
  for(const [x,y,s] of [[116,276,13],[260,165,9],[405,181,8],[447,341,15],[570,282,22],[713,361,8]]){
    halo(c,x,y,s*3.2,'255,168,48',.72)
    halo(c,x,y,s*4,'255,246,166',.8,.06)
    star(c,x,y,s,'#fff8d7')
  }
  for(let i=0;i<11900;i++){
    rect(c,i%2?'#fff1ac2b':'#1809252e',r(0,800),r(0,570),r(.4,2.5),r(.3,1.2))
  }
}

/** @param {CanvasRenderingContext2D} c */
export function indiana(c){
  c.save()
  c.beginPath(); c.rect(0,0,800,570); c.clip()
  c.lineJoin=c.lineCap='round'
  evening(c)
  speedway(c)
  flag(c)
  racer(c)
  finish(c)
  c.restore()
}
