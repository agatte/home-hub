import { amber, clamp, halo, line, mod, oval, paper, path, random, rect, smooth, star, wash } from '../ink.js'

// The Starling. The bow lamp is at (327,74), the spindle at (-215,108).
const night = '#0a1325', black = '#060d19', deep = '#0d3441'
const brass = '#a95a2a', gold = '#f1ae51', silk = '#ffedbb', hot = '#fffae3'
const ruby = '#a82420', rust = '#682534', aqua = '#89daca'

function tools(c) {
  const paint = (d,fill,edge=night,w=3) => path(c,d,fill,edge,w)
  const pen = (col,w,...points) => line(c,col,w,points)
  const disk = (x,y,r,col) => oval(c,col,x,y,r)
  const metal = (y,h) => wash(c,y,y+h,hot,gold,brass,'#582831',gold)
  const red = (y,h) => wash(c,y,y+h,'#ff8d52','#d84329',ruby,'#581d31')
  return {paint,pen,disk,metal,red}
}

function clip(c,d) {
  c.save()
  c.clip(new Path2D(d))
}

// The cut of each fin is carried into its inlaid brass edge.
function vanes(c) {
  const {paint,disk,red} = tools(c)
  paint('M102 150C43 125 91 58 16 28C106 9 145 42 222 103L174 150Z',red(25,105),night,6)
  path(c,'M31 29C118 21 152 62 212 101L173 114Q111 35 31 29',silk)
  path(c,'M52 49Q111 48 147 106Q94 79 52 49',ruby,gold,2)
  path(c,'M67 61Q117 75 132 123L88 139Q94 108 67 61',deep,gold,2)
  paint('M112 167Q93 207 44 247Q143 267 237 182L189 145Z',red(163,95),night,6)
  path(c,'M56 244Q105 220 131 173L164 172Q137 224 56 244',silk)
  path(c,'M92 241Q151 211 166 175L215 174Q153 237 92 241',deep,gold,2)
  path(c,'M38 32Q82 50 88 125M102 220Q163 184 168 155',null,gold,1.8)
  star(c,107,101,14,silk)
  for(let i=0;i<3;i++)disk(122+i*21,234-10*i,1.9,silk)
}

// Interpolate between the two poles, spending more samples at the round bow.
function envelope(c) {
  const {disk,metal} = tools(c), r=random(413)
  const section = u => [
    91+691*u, 148-26*Math.sin(2.18*u)+2*u,
    110*(u/.653)**.92*((1-u)/.347)**.49
  ]
  const profile = Array.from({length:129},(_,i)=>section(.5-.5*Math.cos(i*Math.PI/128)))
  function curve(v,reverse=false) {
    const pts=profile.map(([x,y,h])=>[x,y+h*v])
    return reverse?pts.reverse():pts
  }
  function band(top,bottom,fill,edge='',width=1) {
    const p = new Path2D()
    p.moveTo(91,148)
    for(const [x,y] of [...curve(top),...curve(bottom,true)])p.lineTo(x,y)
    p.closePath()
    c.fillStyle=fill
    c.fill(p)
    if(edge){
      c.strokeStyle=edge
      c.lineWidth=width
      c.stroke(p)
    }
    return p
  }
  const shell=band(-1,1,wash(c,13,234,'#b6eee1','#54a995','#13857b','#075768','#0c3546','#0e1c30'),night,7)
  c.save()
  c.clip(shell)
  halo(c,442,63,416,'127,255,217',.39,.33)
  halo(c,292,185,310,'1,5,35',.64,.43)
  halo(c,721,144,117,'15,3,28',.62,1.6)
  halo(c,382,236,168,amber,.21,.28)
  band(-.965,-.94,'#e0ffdd79')
  band(-.91,-.865,'#075d66a5')
  for(let i=0;i<10;i++){
    const y=-1+i*.2
    band(y,y+.196,i%2?'#00313c19':'#bfdcbe0f')
    band(y+.186,y+.193,'#acfde638')
  }
  // Silk sewn in curved transverse gores, each with a lit welt and a shaded fold.
  for(let i=1;i<19;i++){
    const f=i/19, u=.5-.5*Math.cos(f*Math.PI)
    const [x,y,h]=section(u)
    const bend=(u-.64)*h*1.03
    const run=(dx,w,col)=>path(c,'M'+(x+dx)+' '+(y-h-1)+'q'+bend+' '+h+' 0 '+(2*h+2),null,col,w)
    run(-4,8,'#082d4436')
    run(0,2.8,'#062e42a1')
    run(2,1.4,'#deface91')
  }
  band(.59,.79,'#082030')
  band(.61,.72,wash(c,144,225,'#ffcd80','#e2442a','#8c1c25'))
  band(.71,.734,silk)
  band(.82,.86,'#e7903b')
  band(.972,1,'#e6af53')
  for(let i=0;i<2750;i++){
    const [x,y,h]=section(r(.04,.99))
    const t=r(-.99,.98)
    rect(c,i%3?'#f2f3ab2b':'#0420404a',x,y+t*h,r(.3,6),r(.45,1.2))
  }
  band(-1,-.979,'#d2fef1')
  // Rolled rope and a burnished cap wrap around the two ends.
  for(const [x,w] of [[172,20],[704,47]]) {
    const bow=x>500
    const arch=bow?68:-58
    const d='M'+x+' 25Q'+(x+arch)+' 135 '+x+' 244L'+(x+arch*2)+' 249V19Z'
    path(c,d,metal(61,125),night,4)
    path(c,'M'+x+' 35Q'+(x+arch+w*.45)+' 137 '+x+' 238',null,gold,3)
    if(bow){
      path(c,'M722 47Q772 117 726 203',null,silk,2.6)
      path(c,'M740 49Q786 127 740 195',null,brass,2)
      for(let i=0;i<9;i++){
        const y=63+16*i
        const a=743-((y-131)/16)**2
        disk(a,y,2.6,rust)
        disk(a,y-1,1.8,silk)
      }
    }
  }
  c.restore()
  disk(782,129,11,night)
  disk(782,129,8,gold)
  disk(784,127,4,hot)
  // The near fin overlaps the tapering stern.
  path(c,'M10 155C63 144 106 115 216 152Q132 197 10 155Z',wash(c,136,181,'#f34c31',ruby,'#742133'),night,5)
  path(c,'M19 155Q106 144 197 151Q124 164 19 155',silk)
  path(c,'M61 166Q155 169 209 151',null,gold,2)
  path(c,'M59 146Q106 127 169 142',null,gold,1.7)
  disk(142,155,9,night)
  disk(142,155,6,gold)
  disk(143,153,3,hot)
}

// The postmark carries a flight of three tapering feathers on each side.
function seal(c) {
  const {paint,pen,disk,metal,red}=tools(c)
  c.save()
  c.translate(492,125)
  for(const dir of [1,-1]){
    c.save()
    c.scale(dir,1)
    paint('M37 -26C123 -13 161 -34 216 -45C189 1 123 -8 100 13L50 25Z',metal(-43,55),deep,4)
    path(c,'M63 -18Q126 -14 203 -39Q169 -16 65 -5',silk)
    path(c,'M76 -19Q134 -19 202 -40',null,hot,1.6)
    paint('M39 -4Q122 -6 164 -9Q143 16 62 21L40 22Z',silk,brass,2)
    paint('M54 15Q101 13 130 14Q113 32 54 37Z',gold,brass,2)
    path(c,'M72 6Q124 1 144 -4M74 25Q103 21 121 17',null,brass,1.8)
    path(c,'M71 -8Q121 -9 174 -23M74 28Q105 24 119 21',null,hot,1.4)
    path(c,'M75 38C145 40 150 3 209 3C227 3 221 23 215 19Q209 19 214 14',null,gold,2.5)
    star(c,176,23,9,silk)
    c.restore()
  }
  for (const y of [-58,58])star(c,0,y,17,gold)
  halo(c,0,4,134,'7,21,41',.8,.53)
  rect(c,night,-74,-44,148,91)
  rect(c,metal(-42,86),-71,-42,142,86)
  rect(c,wash(c,-38,37,hot,'#ffedb5','#e39850'),-66,-38,132,76)
  for(const y of [-36,29])for(let i=0;i<11;i++){
    pen(i%2?deep:rust,3,-62+i*12,y+5,-58+i*12,y)
  }
  pen(hot,2,-65,33,0,-11,65,33)
  pen(brass,2,-66,34,0,-9,66,34)
  paint('M-65 -28H65L0 18Z','#8b341b63',brass,1)
  paint('M-65 -31H65L0 12Z',silk,rust,2.4)
  pen(hot,2,-64,-29,0,9,64,-29)
  disk(0,11,20,rust)
  disk(0,9,18,red(-9,36))
  path(c,'M-17 8Q-14 -10 3 -8',null,'#ffb66d',1.6)
  disk(0,8,14,'#9a1525')
  disk(0,9,13,'#d23322')
  star(c,0,9,12,hot)
  c.restore()
}

function motor(c) {
  const {paint,pen,disk,metal,red}=tools(c)
  pen(night,15,185,328,259,328)
  pen(gold,5,185,326,242,326)
  paint('M203 312L229 302H258V352H226L203 344Z',metal(305,48))
  for(let x=213;x<234;x+=6)rect(c,night,x,310,3,36)
  rect(c,red(305,39),241,304,11,47)
  disk(259,316,7,gold)
}

function cabin(c) {
  const {paint,pen,disk,metal,red}=tools(c)
  const r=random(28)
  // Curved front windows are four panes of the same skylit saloon.
  paint('M246 300Q387 246 539 294L556 354H288L247 333Z',red(263,88))
  paint('M254 288Q378 255 536 287L537 357H281L258 333Z',wash(c,266,370,'#0c192f','#105556','#081f33'))
  for(let i=0;i<5;i++){
    c.save()
    c.translate(265+53*i,291+1.7*(i-2)**2)
    const arch='M0 49V11C0 -5 40 -5 40 11V49Z'
    paint(arch,wash(c,-4,46,'#f56624','#ffbf4d','#fff39b','#ff911e'),brass,4)
    pen(rust,2,20,0,20,53)
    pen(brass,3,0,14,40,14)
    if(i===2||i===3){
      pen(rust,3,0,32,40,32)
      for(let j=0;j<3;j++)rect(c,'#883428',2+12*j,22,10,9)
    }
    if(i===0 || i===4){
      path(c,'M2 4Q11 -2 17 0Q11 14 7 18Q12 30 10 45H2Z',ruby)
      pen(gold,1,3,18,8,19)
    }
    if(i===2)for(const x of [3,24]){
      rect(c,silk,x,23,12,6)
      pen(ruby,1,x,23,x+6,26,x+12,23)
    }
    pen('#fffddd9f',2,6,25,15,7)
    path(c,'M2 22Q0 -5 24 1',null,gold,1.6)
    halo(c,17,23,45,amber,.43)
    c.restore()
  }
  paint('M234 291Q380 232 553 283L548 293Q383 260 242 302Z',red(262,39))
  path(c,'M241 291Q390 245 550 284',null,silk,2.4)
  path(c,'M243 299Q385 256 547 290',null,gold,3.6)
  for(let i=0;i<5;i++){
    const x=287+53*i
    disk(x,275+(i-2)**2*1.8,2.3,brass)
    disk(x,274+(i-2)**2*1.8,1.4,silk)
  }
  for(let i=0;i<170;i++)rect(c,i%2?'#6932216c':'#ffc29459',r(278,526),r(302,344),r(1,6),.6)
  // Rolled mail bags secured abaft the cabin.
  for(let i=0;i<2;i++){
    c.save();c.translate(230+21*i,302-7*i)
    paint('M-12 19Q-21 1 -8 -10L-9 -16H6L3 -10Q20 6 11 18Z',metal(-12,32),night,2)
    pen(ruby,3,-8,-10,5,-10)
    c.restore()
  }
  motor(c)
}

function keel(c) {
  const {paint,disk,metal,red}=tools(c), r=random(227)
  const rim='M219 318C304 351 534 362 731 303C709 378 626 416 457 416C346 416 265 385 219 318Z'
  paint(rim,wash(c,314,417,'#b96032','#873328','#4f2030','#1c182e'),night,7)
  clip(c,rim)
  for(let i=0;i<5;i++){
    const y=344+11*i
    path(c,'M228 '+(y-14)+'Q460 '+(y+76)+' 718 '+(y-10),null,'#f6a45483',2)
  }
  path(c,'M240 345C372 391 652 365 742 320L706 433H267Z',wash(c,338,417,'#208581','#0e6360','#0a2a34'),gold,4)
  path(c,'M246 367C400 423 582 383 708 350L709 441H245Z',red(360,63),gold,3)
  path(c,'M325 393Q448 429 625 383',null,silk,2.5)
  for(let i=0;i<980;i++){
    rect(c,i%2?'#fff1a035':'#100b2761',r(228,723),r(335,416),r(.8,8),r(.45,1.23))
  }
  c.restore()
  // Brass strake curls into the lamp post and the wave at the transom.
  path(c,'M229 331C328 380 572 364 706 319L731 303C511 363 325 351 219 318Z',metal(314,52),night,2)
  path(c,'M219 318C304 351 534 362 731 303',null,silk,4)
  for(let i=0;i<5;i++){
    const x=347+i*55,y=380-4*(i-2)-1.3*(i-2)**2
    disk(x,y,11,night)
    disk(x,y,9,gold)
    disk(x,y,6,'#302134')
    disk(x-1,y-1,4,i===1||i===3?'#ef8042':silk)
  }
  for(const [x,y,dir] of [[637,349,1],[314,355,-1]]){
    c.save();c.translate(x,y);c.scale(dir,1)
    path(c,'M-21 16Q42 22 56 -23Q26 -1 1 3Q-19 8 -8 14Q-2 15 -1 10',null,gold,2)
    star(c,16,6,8,silk);c.restore()
  }
}

// Fig leans over the wheel, one paw on the gunwale.
function captain(c) {
  const {paint,disk,pen,metal,red}=tools(c)
  const r=random(651)
  c.save()
  c.translate(615,289)
  paint('M-64 55Q-66 19 -21 11L21 7Q46 23 44 47L-3 70Z',wash(c,8,57,'#887e7c','#483c46',black))
  const head='M-43 -17L-52 -48Q-33 -46 -20 -28Q-8 -35 18 -28Q30 -48 42 -52L41 -16Q53 1 43 14L49 13Q38 30 9 33Q-25 36 -46 15L-52 14L-48 7Q-53 -5 -43 -17Z'
  paint(head,wash(c,-52,34,'#cebbb1','#837980','#6f6264','#57494f','#c6b69b'),black,4)
  clip(c,head)
  for(let i=0;i<260;i++){
    const x=r(-48,46), y=r(-34,33)
    pen(i%3?'#7c9bb53a':'#06101e80',.95,x,y,x+r(.04,.2)*x,y+r(2,8))
  }
  halo(c,4,0,80,'2,4,15',.26,.46)
  paint('M-39 -13L-25 -7L-48 -8M-52 -3L-22 3L-49 3M-47 6L-24 11L-46 11M34 2L46 -8L48 -1M34 7L51 3L45 9M-12 -24L-5 -19L-2 -23L1 -15L8 -23L10 -18L18 -24L11 -10L5 -15L1 -9L-5 -14Z','#332c36')
  paint('M-29 10L2 9L19 8L38 4Q31 17 20 19L25 20L11 31L-9 28L-6 26L-18 20L-17 17Z','#dad0b8')
  c.restore()
  path(c,'M-43 -18L-52 -48Q-36 -44 -23 -31M20 -29Q29 -46 42 -52L42 -34',null,'#bde3e0',2)
  paint('M-39 -20L-46 -40Q-36 -37 -29 -24Z',red(-43,27),night,1.2)
  paint('M26 -24L38 -44L37 -17Z',red(-48,34),night,1.2)
  for(const x of [-15,24]){
    const a=x<0?13.5:11.8
    oval(c,black,x,-4,a+2.5,16)
    oval(c,wash(c,-19,9,'#887746','#dfd380','#f5f9ad'),x,-4,a,14)
    for(let i=0;i<21;i++){
      const b=i*.29
      pen('#67562a94',.85,x+.75*a*Math.cos(b),-4+10*Math.sin(b),x+.98*a*Math.cos(b),-4+13*Math.sin(b))
    }
    oval(c,black,x+3,-4,a*.69,13)
    disk(x+6,-10,3.7,hot)
    disk(x+1,1,1.5,hot)
    pen(aqua,1,x-8,-19,x+1,-21,x+8,-18)
  }
  // Wind goggles rest above Fig's brow.
  path(c,'M-43 -16Q-6 -40 40 -20',null,black,9)
  path(c,'M-43 -16Q-6 -40 40 -20',null,rust,6)
  path(c,'M-41 -17Q-6 -41 39 -22',null,'#ed9558',1.3)
  for(const x of [-15,12]){
    c.save();c.translate(x,-31);c.rotate(x<0?-.27:.13)
    oval(c,black,0,0,14,10)
    oval(c,metal(-8,16),0,0,13,8.5)
    oval(c,wash(c,-7,6,'#08223c','#2e99bd'),0,0,10,6.5)
    pen(silk,1.6,-6,2,-3,-3)
    c.restore()
  }
  oval(c,'#fff4d5',0,13,12,7)
  oval(c,'#eee0ba',16,13,9,7)
  paint('M2 8Q8 5 15 8L9 14Z','#ba6b59',night,1.6)
  path(c,'M-4 16Q5 22 9 13Q14 21 23 15',null,black,1.8)
  path(c,'M3 21Q9 25 15 21',null,'#af7874',1.25)
  for(const sign of [-1,1]){
    for(let i=0;i<3;i++){
      const x=8+sign*16,y=11+i*3
      pen('#ffdeb397',1,x,y,x+sign*24,y-2+i*3,x+sign*(sign>0?30:43),y-8+i*7)
    }
  }
  paint('M-42 16Q-16 36 28 28L33 41Q-3 54 -48 32Z',red(17,22),rust,2)
  path(c,'M-40 23Q-15 44 25 35',null,gold,2.6)
  path(c,'M-42 26Q-16 47 29 39',null,'#fc4220',2.3)
  disk(-39,31,10,rust)
  disk(-39,29,8,'#ed5731')
  // The pilot's wheel has eight turned handles.
  c.translate(65,37);c.rotate(.04);c.scale(.68,1)
  for(let i=0;i<8;i++){
    c.rotate(Math.PI/4)
    pen(brass,4,0,0,0,30)
    disk(0,30,3.6,gold)
  }
  c.strokeStyle=night;c.lineWidth=9;c.beginPath();c.arc(0,0,22,0,Math.PI*2);c.stroke()
  c.lineWidth=4;c.strokeStyle=metal(-22,44);c.stroke()
  disk(0,0,7,brass);disk(-1,-1,5,silk)
  c.restore()
}

function paws(c) {
  for(const [x,y] of [[589,337],[658,317]]){
    path(c,'M'+(x-13)+' '+y+'q-2 -15 10 -15q13 0 15 12q-3 12 -25 3',wash(c,y-15,y+5,'#c4ac90','#746365'),night,2)
    for(const a of [-4,2])line(c,brass,1,[x+a,y+1,x+a-1,y-4])
  }
}

function rig(c,t,wind) {
  const {pen,disk}=tools(c)
  for(const [x,y,u,v] of [[187,147,268,295],[298,174,306,290],[421,168,315,289],[364,184,445,281],[527,196,500,299],[572,190,524,292],[709,157,688,327],[750,141,708,318]]){
    const a=(x+u)/2-4+wind*1.2*Math.sin(t*3+x)
    c.beginPath()
    c.moveTo(x,y)
    c.quadraticCurveTo(a,(y+v)/2,u,v)
    c.lineWidth=4.6;c.strokeStyle=night;c.stroke()
    c.lineWidth=1.6;c.strokeStyle=gold;c.stroke()
  }
  pen(night,6,281,285,281,235)
  pen(gold,2,281,284,281,235)
  disk(281,234,4.5,gold)
  ribbon(c,281,239,74,t,wind,false)
}

function ribbon(c,x,y,length,t,wind,scarf) {
  const points=[], width=[]
  for(let i=0;i<=16;i++){
    const u=i/16, a=t*5-u*6.3
    const wave=wind*(Math.sin(a)*7+2*Math.sin(2*a-1))
    const bend=scarf?-16*u+9*u*u:10*u*u
    points.push([x-length*u,y+bend+u*wave])
    width.push(scarf?(6+3*u):(.6+8*(1-u)))
  }
  c.beginPath()
  for(let i=0;i<17;i++)c.lineTo(points[i][0],points[i][1]-width[i])
  if(scarf)c.lineTo(x-length+9,points[16][1])
  for(let i=16;i>=0;i--)c.lineTo(points[i][0],points[i][1]+width[i])
  c.closePath()
  c.lineWidth=3;c.strokeStyle=scarf?night:rust;c.stroke()
  c.fillStyle=scarf?'#d83322':'#c13522';c.fill()
  const edge=points.flatMap(([u,v],i)=>[u,v-width[i]+1.6])
  line(c,gold,1.6,edge)
  star(c,points[4][0],points[4][1],4,silk)
  if(scarf){
    oval(c,rust,x+1,y,10,10)
    oval(c,'#db432a',x+1,y-2,8,7)
    line(c,gold,2,[x-4,y-5,x+1,y-7,x+4,y-7])
  }
}

function blades(c) {
  const {paint,pen}=tools(c)
  c.translate(68,68)
  for(let i=0;i<3;i++){
    c.rotate(2*Math.PI/3)
    paint('M-6 4C-11 14 -29 46 -9 60C3 69 21 60 20 50Q16 25 6 2Z',wash(c,9,59,'#8d3d25','#c66933','#ffc570'),night,4)
    pen(silk,4,-11,49,15,49)
    pen(ruby,5,-10,42,13,42)
  }
}

function screw(c,drive,rotor) {
  const {disk}=tools(c)
  c.save();c.translate(185,328)
  c.transform(.37,0,-.1,1,0,0)
  c.rotate(9.5*drive-.3)
  c.drawImage(rotor,-68,-68,136,136)
  c.restore()
  disk(185,328,13,night);disk(185,328,10,gold)
  disk(185,328,6,brass);disk(182,325,3,silk)
}

function beam(c,t,lamp) {
  if(lamp<=0)return
  c.save()
  c.globalAlpha*=lamp*(.87+.06*Math.sin(2*t)+.055*Math.cos(3.2*t))
  const g=c.createLinearGradient(727,294,963,331)
  g.addColorStop(0,'#ffe5a473')
  g.addColorStop(.55,'#ffce8435')
  g.addColorStop(1,'#ffa75500')
  path(c,'M727 286L976 278V405L727 303Z',g)
  halo(c,727,294,100,amber,.67)
  c.restore()
}

function lantern(c,lamp) {
  const {disk,paint,pen,metal}=tools(c)
  pen(night,8,716,316,735,316,745,300)
  pen(gold,3,715,314,734,314,743,300)
  paint('M711 281L725 264L743 281Z',metal(265,17))
  const globe='M712 280H741L738 308H717Z'
  paint(globe,deep,night,3.5)
  disk(725,265,4,gold)
  pen(silk,1.75,714,278,739,278)
  rect(c,metal(307,7),712,307,31,7)
  c.save();c.globalAlpha*=lamp
  path(c,globe,'#e27b30')
  halo(c,727,294,56,amber,.9)
  oval(c,silk,727,294,10,13)
  oval(c,hot,727,294,6,9)
  c.restore()
  pen(silk,1.4,716,283,718,298)
  pen(gold,1.3,738,284,736,302)
}

/**
 * Create once per desired cache density. Place (0,0) at the aircraft center.
 * The 800 by 440 silhouette faces right. The light can spill past the bow.
 * All times are in seconds. Hold drive steady to stop the propeller.
 * lamp and wind are gains in [0,1]. Freeze time as well for a still.
 */
export function airship(density=1, crewed=true) {
  const z=clamp(density,.5,2)
  const p=paper(800,440,z)
  const rotor=paper(136,136,z)
  blades(rotor)
  vanes(p)
  envelope(p)
  seal(p)
  cabin(p)
  // At Gannet Harbour the pilot has gone down to the mail launch.
  if(crewed)captain(p)
  keel(p)
  if(crewed)paws(p)
  return (c,time=0,{drive=time,lamp=1,wind=1}={})=>{
    lamp=clamp(lamp)
    wind=clamp(wind)
    c.save()
    c.translate(-400,-220)
    c.lineJoin=c.lineCap='round'
    beam(c,time,lamp)
    rig(c,time,wind)
    c.drawImage(p.canvas,0,0,800,440)
    screw(c,drive,rotor.canvas)
    if(crewed)ribbon(c,576,319,90,time,wind,true)
    const blink=1-smooth(Math.abs(mod(time,7.6)-5.9)*6)
    if(crewed && blink>0)for(const x of [600,639]){
      c.save()
      c.translate(x,285)
      c.beginPath()
      c.ellipse(0,0,x===600?15:13,15,0,0,Math.PI*2)
      c.clip()
      const a=blink*22-18, b=16-blink*15
      path(c,'M-17 -19H17V'+a+'q-16 5 -34 0Z',night)
      path(c,'M-17 18H17V'+b+'q-16 6 -34 0Z',night)
      path(c,'M-17 '+a+'q17 5 34 0',null,'#516077',1.5)
      c.restore()
    }
    halo(c,388,318,105,amber,.09+.032*Math.sin(2.5*time),.4)
    lantern(c,lamp)
    c.restore()
  }
}
