import { fir, halo, line, oval, paper, path as ink, random, rect, shape, star, TAU, wash } from '../../ink.js'
import { plate } from '../../album/press.js'

const hull='#102535',lemon='#fff4c4',honey='#e8ae58'
export const wing=400,tall=694

function ring(c,x,y,r,tone,w=2){
  c.beginPath();c.arc(x,y,r,0,TAU)
  c.strokeStyle=tone;c.lineWidth=w;c.stroke()
}
function bar(c,x,y,w,h,...colors){
  const metal=c.createLinearGradient(x,y,x+w,y)
  colors.forEach((s,i)=>metal.addColorStop(i/(colors.length-1),s))
  rect(c,metal,x,y,w,h)
}

function cornice(c,y){
  c.save()
  c.translate(0,y)
  rect(c,wash(c,0,38,'#050d19','#59322c','#d6772e','#74352b','#452130'),0,0,400,38)
  for(let i=0;i<10;i++){
    const x=i*40
    shape(c,i%2?'#196070':'#123c53',[x,8,x+40,8,x+20,29])
    shape(c,i%2?'#e19135':'#ffc767',[x+2,8,x+38,8,x+20,13])
    line(c,lemon,1,[x,8,x+20,30,x+40,8])
    oval(c,'#141e33',x,23,8)
    star(c,x,22,6,lemon,.8)
    oval(c,'#ffce7e',x+20,19,2.3)
  }
  for(const yy of [1,29]){
    rect(c,wash(c,yy,yy+8,'#ffeca7','#bf702e','#78382a','#edb154'),0,yy,400,8)
    line(c,'#fee3a1',.9,[0,yy+3,400,yy+3])
  }
  c.restore()
}

function fan(c,piece){
  c.save()
  c.translate(200,215)
  const edge='#271e2c'
  const radius=179
  const {ink:color}=piece.plate
  const sun=piece.lit
  const petals=[color,'#dd8751','#273a59','#258b94','#ffbb63','#2d6870']
  const r=random(piece.plate.number*7)
  for(let i=0;i<24;i++){
    c.save()
    c.rotate(-Math.PI+i*Math.PI/24)
    const a=Math.PI/24
    const x=radius*Math.cos(a),y=radius*Math.sin(a)
    const ray=(d,e)=>[d,0,e,0,Math.cos(a)*e,Math.sin(a)*e,Math.cos(a)*d,Math.sin(a)*d,d,0]
    const tone=petals[i<12?i%6:(23-i)%6]
    const pane=(d,e,pigment)=>{
      const points=ray(d,e)
      shape(c,pigment,points);line(c,edge,3.3,points);line(c,'#ffe783',1.3,points)
    }
    pane(0,144,i%2?'#e5893f':'#fcbb5e')
    pane(i%2?86:108,140,i%2?'#174557':'#3b4562')
    pane(142,radius,tone)
    line(c,'#ffdb8d',1.4,[x*.815,y*.816,x*.89,y*.44,radius*.82,0])
    line(c,'#fff1b2',1.5,[64,1.9,r(81,133),3.6])
    c.rotate(a/2)
    oval(c,'#ffe999',154,0,2.6)
    if(i%2)oval(c,'#fcdd82',110,0,2.5)
    c.restore()
  }
  for(const d of [177,172,140]){
    ring(c,0,0,d,edge,5)
    ring(c,0,0,d,'#ffdd81',2)
  }
  halo(c,0,-13,140,'255,194,47',.81)
  c.restore()
  // The transom sits clear of the painted picture.
  rect(c,hull,17,211,366,13)
  line(c,'#ffce74',2,[20,214,380,214])
  oval(c,edge,200,166,54)
  ring(c,200,166,52,lemon,2.3)
  oval(c,wash(c,0,220,'#1c2749','#102235','#15515c'),200,166,46)
  ring(c,200,166,46,honey,3)
  c.save()
  c.fillStyle=lemon
  c.textAlign='center'
  c.font='bold 42px Georgia,serif'
  c.fillText(piece.ab,200,181,61)
  for(const i of [-1,1])star(c,200+i*34,167,5,lemon)
  c.restore()
  if(sun) {
    halo(c,200,90,135,'48,249,239',.86)
    oval(c,'#072536',200,79,42)
    ring(c,200,79,40,'#fff59b',3)
    star(c,200,79,43,'#2acac5',.7)
    star(c,200,79,37,'#fff8c8')
    for(const x of [144,256])star(c,x,86,14,'#fffce0')
    line(c,'#6af4e2',6,[23,211,377,211])
  }else{
    oval(c,edge,200,85,26)
    oval(c,'#fff5d1',200,85,22)
    oval(c,edge,209,80,20)
  }
}

// Balance a small engraving across up to three lines. Hyphens and
// slashes in long names remain attached to their left-hand word.
function typeName(c,name) {
  const words = name.match(/[^ \/-]+(?:[ \/-]+|$)|[ \/-]+/g) || [name]
  const family='px Georgia,serif'
  c.font='bold 40'+family
  let lines=[name],best=0,chosen=40
  function score(parts) {
    const sizes=parts.map(line=>c.measureText(line).width)
    const font=Math.min([0,46,39,29][parts.length],11520/Math.max(...sizes))
    const rank=font - (Math.max(...sizes)-Math.min(...sizes))*.018
    if(rank>best) {lines=parts;best=rank;chosen=Math.max(22,font)}
  }
  score(lines)
  if(chosen<39)for(let i=1;i<words.length;i++){
    const first=words.slice(0,i).join('').trimEnd()
    score([first,words.slice(i).join('')])
    for(let j=i+1;j<words.length;j++){
      score([first,words.slice(i,j).join('').trimEnd(),words.slice(j).join('')])
    }
  }
  c.font='bold '+chosen+family
  lines.forEach((x,i)=>c.fillText(x,200,524+(i-(lines.length-1)/2)*(lines.length===3?29:39),287))
}

function inscription(c,piece){
  const color=piece.plate.ink
  rect(c,wash(c,461,656,'#102331',color,'#172339'),21,461,358,197)
  for(const i of [-1,1]){
    c.save()
    c.translate(200,450);c.scale(i,1)
    shape(c,'#17364b',[.5,160,169,105,169,204,.5,204])
    for(let j=0;j<8;j++){
      const x=j*22
      const y=168-.29*x
      const d='M'+x+' 204 Q'+(x-8)+' '+y+' '+(x+4)+' '+(y-7)+' Q'+(x+18)+' '+y+' '+(x+17)+' 204Z'
      ink(c,d,j%2?'#cc6734':'#247279',honey,1.7)
    }
    ink(c,'M0 196 Q60 168 147 158 L178 177 V206 H0Z',hull,lemon,2)
    ink(c,'M0 201 Q60 175 145 165 L172 184',null,honey,2)
    star(c,135,185,11,honey)
    star(c,94,193,7,lemon)
    star(c,158,193,6,lemon)
    c.restore()
  }
  ink(c,'M31 475 L46 460 H354 L369 475 V563 L347 586 L200 626 L53 586 L31 563Z',hull,honey,2)
  ink(c,'M40 482 L53 469 H347 L360 482 V559 L344 577 L200 616 L56 577 L40 559Z','#ffedbb',lemon,1)
  ink(c,'M45 484 L55 474 H345 L355 484 V557 L342 572 L200 611 L58 572 L45 557Z',null,'#b57332',1.8)
  c.save()
  c.textAlign='center';c.textBaseline='middle'
  c.fillStyle='#172336'
  typeName(c,piece.title)
  if(piece.region){
    c.fillStyle='#783624'
    c.font='bold 20px sans-serif'
    c.fillText('S T A T E',200,581)
  }else for(let j=0;j<6;j++){
    const x=135+26*j
    oval(c,j===piece.slot?'#a6371e':'#9c753e',x,579,j===piece.slot?8:3.3)
    if(j===piece.slot)star(c,x,579,6,lemon)
  }
  star(c,200,599,5,'#813820')
  c.restore()
}

function rails(c){
  cornice(c,0);cornice(c,656)
  for(const x of [0,382]){
    bar(c,x,37,18,620,'#1b2335','#643321','#f0b53e','#feeb9a','#c37428','#563228','#382031')
    for(const y of [42,192,219,446,470,629]){
      rect(c,wash(c,y,y+23,'#ecc074','#86362a','#f5a546','#2c2030'),x-1,y,20,23)
      line(c,lemon,1,[x,y+4,x+17,y+4])
      oval(c,hull,x+9,y+12,4)
      oval(c,lemon,x+8,y+11,1.7)
    }
  }
  for(const x of [20,378])line(c,'#ffd771',2,[x,37,x,656])
}

// A piece with fewer than six stops gets moonlit windows between
// the visits. They are pictures, never extra towns or dates.
function nightWindow(c,slot) {
  const r=random(741+slot)
  const lake=369
  const inkBlue='#0a2136'
  c.save()
  c.beginPath()
  c.rect(18,37,364,620)
  c.clip()
  rect(c,wash(c,25,lake,'#09182f','#143661','#219198','#ffc375'),0,30,400,400)
  const x=[199,130,231,193,144,235][slot],y=218-45*Math.sin(slot*1.25)
  for(let i=0;i<227;i++){
    const d=r(1,4)
    star(c,r(15,385),r(35,326),d,d>3.6?lemon:'#ace2d8')
  }
  for(let i=0;i<5;i++){
    const a=r(60,330),b=r(58,161)
    halo(c,a,b,26,'255,195,58',.57)
    star(c,a,b,r(5,12),lemon)
  }
  halo(c,x,y,182,'255,209,99',.75)
  oval(c,lemon,x,y,83)
  ring(c,x,y,91,lemon,1.5)
  for(let i=0;i<57;i++) {
    const a=r(-75,75),b=r(-74,74)
    if(a*a+b*b<4500)oval(c,'#e6aa5a55',x+a,y+b,r(1,8),r(1,4))
  }
  if(slot!==3){
    c.save()
    c.beginPath();c.arc(x,y,83,0,TAU);c.clip()
    oval(c,wash(c,y-85,y+82,'#10305d','#25657c'),x+([0,-1,-1,0,1,1][slot])*(slot===1||slot===5?43:94),y,82)
    c.restore()
  }
  for(let i=0;i<23;i++)oval(c,'#fff2bd72',r(-25,425),r(204,320),r(23,121),r(.6,2.8))
  for(let i=0;i<5;i++) {
    c.save()
    c.translate(x+r(-75,75),y+r(-37,37));c.rotate(r(-.32,.08))
    const z=r(.45,.97);c.scale(z,z)
    ink(c,'M-26 -8 Q-9 -10 0 -2 Q9 -12 26 -12 Q9 -8 0 4 Q-9 -5 -26 -8Z',inkBlue)
    c.restore()
  }
  for(let j=0;j<3;j++){
    const ridge=[-12,lake]
    for(let x=-12;x<=423;x+=16)
      ridge.push(x,303+j*22+19*Math.sin(x*.02+j)-Math.abs(x-220)*.14+r(-16,8))
    ridge.push(423,lake)
    shape(c,['#43767c','#164657',inkBlue][j],ridge)
    line(c,'#fff4b177',2,ridge)
  }
  for(let i=0;i<23;i++){
    const x=i*19,y=r(338,364)
    rect(c,inkBlue,x,y,23,380-y)
    shape(c,inkBlue,[x-4,y,x+9,y-10,x+20,y])
    for(let w=0;w<2;w++)rect(c,w?'#ffc263':lemon,x+4+8*w,y+4,4,7)
  }
  rect(c,wash(c,lake,580,'#439ea0','#0a5169','#0c263d'),0,lake,400,270)
  for(let i=0;i<400;i++){
    const v=r(370,545),d=(v-lake)*.24
    const glint=i%3===0
    rect(c,glint?(i%2?'#ffe899':'#e9833e'):'#9efce232',
      glint?x-16+r(-33-d,33+d):r(-5,405),v,r(2,41),r(.8,3))
  }
  for(const side of [-1,1]){
    for(let i=0;i<5;i++)fir(c,r,200+side*r(129,184),607,r(113,266),inkBlue,'#608f85')
  }
  // Fig looks out over the water from the roof.
  shape(c,inkBlue,[-20,560,198,491,410,574,410,660,-20,660])
  line(c,honey,3,[-20,560,198,491,410,574])
  for(let i=0;i<6;i++){
    const w=46+i*58
    rect(c,'#386880',w,601,27,53)
    for(const v of [5,16])for(const y of [605,623])
      rect(c,r()>.34?'#ffc260':'#e67139',w+v,y,8,16)
  }
  c.translate(216,501)
  if(slot===2||slot===5){
    c.translate(-36,3)
    c.scale(-1,1)
  }
  ink(c,'M0 0 Q-31 6 -27 -21 Q-26 -35 -15 -48 Q-31 -58 -24 -82 L-12 -73 Q-2 -76 11 -73 L23 -85 Q32 -57 16 -47 Q47 1 0 0Z',inkBlue,honey,1.45)
  const tail='M12 -9 Q28 1 65 24 T70 58 Q76 39 47 28 L6 4Z'
  ink(c,tail,inkBlue,honey,1.5)
  ink(c,'M-19 -76L-9 -67L-18 -69M22 -79L12 -66L20 -69M-17 -61Q0 -52 21 -62L16 -56Q-1 -48 -17 -56M-14 -39Q0 -26 17 -39L22 -30Q3 -20 -20 -33M-22 -26Q1 -14 24 -25L25 -19Q0 -6 -23 -20','#6e656e')
  c.save()
  c.clip(new Path2D(tail))
  ink(c,'M27-4L17 11M46 7L35 24M64 17L53 36M83 32L65 44',null,'#746a70',6)
  c.restore()
  ink(c,'M-19 -49 L18 -49 L17 -42 H-19Z','#3bbae0')
  c.restore()
}

export function windowFace(piece,density){
  const c=paper(wing,tall,density)
  const r=random(5710+piece.slot)
  rect(c,wash(c,32,664,'#172437','#305161','#43253a','#163a4e'),0,0,wing,tall)
  for(let i=0;i<114;i++)star(c,r(20,380),r(38,215),r(1.2,4),'#ffeead')
  if(piece.plate){
    fan(c,piece)
    const stamp=plate(piece.plate,.6*density)
    c.drawImage(stamp,stamp.width/18,stamp.height*50/780,stamp.width*8/9,stamp.height*570/780,27,222,346,246)
    for(const [x,y,w,h] of [[27,222,346,246],[22,217,356,255]]){
      c.lineWidth=3;c.strokeStyle=hull;c.strokeRect(x,y,w,h)
      c.lineWidth=1;c.strokeStyle=lemon;c.strokeRect(x,y,w,h)
    }
    inscription(c,piece)
  }else nightWindow(c,piece.slot)
  rails(c)
  return c.canvas
}
