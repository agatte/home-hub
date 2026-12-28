// Interior of Gannet Light. The cap rail, brasswork and the lamplight
// stay still. Only the steam, the shadow and the paper seal change.
import { amber, clamp, halo, honey, line, oval, paper, path, random, rect, shape, star, TAU, wash } from '../ink.js'
import { grain } from '../sky.js'

const shell='#fff3cc', dark='#171326'

function screw(c,x,y,size) {
  oval(c,'#ffd495',x,y+size*.21,size)
  oval(c,dark,x,y,size)
  oval(c,wash(c,y-size,y+size,'#fff6cf','#f1ab59','#953128'),x,y,size*.83)
  line(c,'#461b19',size*.3,[x-size*.46,y+size*.39,x+size*.46,y-size*.39])
}

function starburst(c,x,y,radius) {
  c.save()
  c.translate(x,y)
  for(let i=0;i<16;i++) {
    c.rotate(TAU/16)
    const length=radius*(i%2?.56:1)
    line(c,i%2?'#e68c47':'#ffcd77',1.3,[0,-radius*.22,0,-length])
    if(i%2===0)oval(c,honey,0,-radius*1.12,1.85)
  }
  screw(c,0,0,.25*radius)
  c.restore()
}

function windowFrame(c,plan,r) {
  const {w,narrow,sill}=plan
  const q=Math.min(w/960,1)
  const inside=Math.max(14,39*q)
  const big=Math.min(337,w*.38), high=Math.min(305,w*.35)
  // Lamplight caught by the top-left curve of the pane.
  rect(c,wash(c,0,high,'#0b0c2299','#040b2000'),0,0,w,high)
  shape(c,'#9bceff0c',[w*.225,0,w*.33,0,w*.07,sill,-w*.03,sill])
  shape(c,'#f6edea0b',[w*.35,0,w*.36,0,w*.099,sill,w*.09,sill])
  shape(c,'#e9b79809',[w*.83,0,w,0,w,sill,w*.62,sill])
  for(const side of [-1,1]) {
    c.save()
    if(side===1){c.translate(w,0);c.scale(-1,1)}
    const arch=new Path2D()
    arch.moveTo(inside,sill+5)
    arch.lineTo(inside,high)
    arch.bezierCurveTo(inside,high*.42,big*.42,10,big,10)
    arch.lineTo(w*.5+3,10)
    arch.lineTo(w*.5+3,-30)
    arch.lineTo(-30,-30)
    arch.lineTo(-30,sill+5)
    c.fillStyle=wash(c,0,sill,'#130f1d','#302231','#301420','#171122')
    c.fill(arch)
    const brass=wash(c,0,sill,'#a54c29','#f5c890','#984130','#ffb653','#4b292c')
    for(const [d,tone] of [[24,'#101225'],[20,'#52292c'],[13,brass],[10,'#51252a'],[5,'#a95a39'],[2,'#f7b675']]){
      c.strokeStyle=tone
      c.lineWidth=d*q
      c.stroke(arch)
    }
    const axis=inside*.43
    const shine=c.createLinearGradient(0,0,inside,0)
    shine.addColorStop(0,'#231123')
    shine.addColorStop(.5,'#712f2c')
    shine.addColorStop(.66,'#ac4a28')
    shine.addColorStop(1,'#341524')
    rect(c,shine,0,0,inside*.58,sill)
    line(c,'#ea984e',1.5*q,[axis,0,axis,sill])
    for(let i=0;i<49;i++) {
      const x=r(0,inside*.48),y=r(0,sill)
      rect(c,'#ffc98a17',x,y,1,r(1,80))
    }
    for(let i=0;i<4;i++)screw(c,axis,sill-38-141*i,5.3*q)
    if(!narrow)starburst(c,64,51,26*q)
    // Triangular brass latch at each sill end.
    c.save()
    c.translate(inside,sill)
    c.scale(q,q)
    path(c,'M-4 0V-82L13 -71Q21 -16 88 -11L94 0Z',dark,'#b86945',2)
    path(c,'M0 -63Q14 -14 76 -7L0 -7Z','#85392c','#e7964c',2)
    screw(c,12,-16,6)
    c.restore()
    c.restore()
  }
  c.save()
  c.translate(w/2,7)
  c.scale(q,q)
  rect(c,dark,-24,-14,48,29)
  rect(c,wash(c,-5,14,'#f6bd73','#7f3c30','#431e29','#e79e51'),-20,-14,40,27)
  screw(c,0,3,6)
  c.restore()
}

function timber(c,plan,r) {
  const { w,sill:y,narrow }=plan
  const n=900
  // Back moulding and the broad writing surface.
  rect(c,wash(c,y-11,y+18,'#f2b76b','#804438','#351823','#140f1e','#713831'),0,y-11,w,29)
  rect(c,'#ffe1a475',0,y-7,w,1.6)
  rect(c,wash(c,y+17,n,'#662931','#a35837','#873729','#4b2030','#181227'),0,y+17,w,n-y)
  halo(c,plan.dial.x-32,y+88,w*.5,amber,.72,Math.min(.49,194/w))
  halo(c,w*.27,y+132,w*.46,'255,183,139',.41,Math.min(.45,232/w))
  const end=narrow?853:840
  c.save()
  c.beginPath()
  c.rect(0,y+17,w,end-y-17)
  c.clip()
  for(let j=0;j<22;j++){
    const a=r(0,w),b=r(y+24,end),size=r(33,288)
    const n=r(3,9)
    for(let i=0;i<n;i++) {
      c.strokeStyle=i%2?'#461c2d29':'#fac78326'
      c.lineWidth=r(.5,1.15)
      c.beginPath()
      c.ellipse(a,b,size*i/n+1,1+i*.79,r(-.003,.003),0,TAU)
      c.stroke()
    }
  }
  for(let j=0;j<w*1.72;j++){
    const a=r(-180,w),b=r(y+17,end)
    rect(c,j%3?'#39192932':'#ffcd7a35',a,b,r(2,170),r(.26,1.28))
  }
  for (let j=1;j<=3;j++) {
    const b=y+16+(end-y-17)*j*(.174+.022*j)
    rect(c,'#311523c9',0,b,w,1.6+.3*j)
    rect(c,'#ffb46c9c',0,b+2+.3*j,w,1.1)
  }
  c.restore()
  rect(c,wash(c,end,900,'#d98344','#642826','#371722','#2f1827','#0f1021'),0,end,w,900-end)
  for(const d of [2,13,38]){
    rect(c,'#44192a',0,end+d,w,3)
    rect(c,d===2?'#e79c51':'#bf722a92',0,end+d+3,w,1)
  }
  for(let j=0;j<2;j++)screw(c,j?w-29:29,end+25,6)
  // Soft cast shadows and firm contact shadows keep the clock on its feet.
  c.save()
  for(const {x,y,w:size} of [plan.dial,plan.fig]){
    halo(c,x-size*.11,y,size*.94,'24,6,25',.76,.095)
    oval(c,'#290e2191',x-size*.07,y,size*.46,Math.min(13,size*.03))
    oval(c,'#260e2181',x-size*.23,y+5,size*.46,Math.min(14,size*.034))
  }
  const d=plan.dial
  for(let i of [-1,1]){
    const x=d.x+i*d.w*.286
    oval(c,'#1a0c1ad9',x,d.y,d.w*.073,d.w*.0068)
    halo(c,x,d.y+7,d.w*.14,amber,.51,.17)
  }
  c.restore()
}

function wax(c,x,y,w) {
  c.save()
  c.translate(x,y)
  c.scale(w/46,w/46)
  oval(c,'#3e112b7d',1,4,24,22)
  const r=random(14)
  for(let i=0;i<22;i++){
    const a=TAU*i/22
    oval(c,'#85212b',Math.cos(a)*17,Math.sin(a)*17,r(4,8),r(6,9),a)
  }
  oval(c,wash(c,-21,21,'#fa693d','#ae2326','#6a1128'),0,-1,21)
  oval(c,'#f0854c',0,0,17)
  oval(c,'#811428',0,-1.3,17)
  oval(c,'#b72627',0,1,15)
  star(c,0,0,12,'#ffc375')
  star(c,0,-2,10,'#e26d4a')
  c.restore()
}

function envelope(c,letter){
  const {x,y,w}=letter
  c.save()
  c.translate(x,y)
  c.scale(w/240,w/240)
  c.transform(1,.043,-.32,.58,0,0)
  rect(c,'#2d112690',-128,-37,242,123)
  const sheet=wash(c,-60,75,'#dfaa71','#ffdda4','#edb97c')
  rect(c,'#522031',-122,-55,244,127)
  rect(c,sheet,-121,-60,242,128)
  line(c,'#a16545',2,[-119,67,0,-12,119,67])
  shape(c,'#c97d51',[-121,-57,0,33,120,-51,120,-59])
  shape(c,wash(c,-61,31,'#fff1c4','#fbcf99','#edbb74'),[-120,-61,0,26,120,-61])
  line(c,'#fff6ca',2,[-120,-61,0,26,120,-61])
  for(const side of [-1,1])for(let i=0;i<15;i++) {
    const a=16*i-116,y=side<0?-56:63
    shape(c,i%2?'#24527b':'#b83c30',[a,y-3,a+7,y-3,a+3,y+3,a-4,y+3])
  }
  wax(c,0,12,48)
  c.restore()
}

function tea(c) {
  // Speckled enamel cup, ship painted round the bowl.
  oval(c,'#29101cbe',-18,2,75,13)
  path(c,'M44 -92C126 -118 114 -17 46 -25',null,'#14182b',19)
  path(c,'M44 -97C118 -124 111 -29 49 -28',null,'#cb7140',7)
  path(c,'M-62 -105Q-58 -3 -49 -2Q0 14 49 -2Q59 -8 62 -105Z',wash(c,-112,7,'#11213b','#254264','#152849','#061427'),'#281328',3)
  const skin=c.createLinearGradient(-65,0,62,0)
  for(const [x,col] of [[0,'#fbb26971'],[.18,'#fff3cc5a'],[.54,'#eec7a200'],[.88,'#0610238f'],[1,'#d67234']])skin.addColorStop(x,col)
  path(c,'M-61 -103Q-57 -9 -49 -4Q0 9 48 -3Q59 -9 61 -103Z',skin)
  oval(c,'#ffdb84',0,-105,63,14.6)
  oval(c,'#864023',0,-105,59,12)
  oval(c,'#331525',1,-102,53,8.6)
  line(c,'#db8d4c',1,[-48,-102,-28,-97,19,-96])
  path(c,'M-51 -26Q1 -13 51 -26',null,honey,1.4)
  shape(c,'#ffd38b',[-25,-42,21,-42,14,-34,-18,-34])
  shape(c,shell,[1,-76,-22,-46,2,-45])
  shape(c,'#f09155',[5,-65,17,-47,5,-45])
  star(c,21,-69,5,honey)
  const r=random(266)
  for(let i=0;i<95;i++)oval(c,'#ffd98c55',r(-47,47),r(-83,-26),r(.2,.91))
}

export function furnishings(plan,ratio) {
  const {w,narrow,sill,letter}=plan
  const c=paper(w,900,ratio)
  windowFrame(c,plan,random(630))
  timber(c,plan,random(391))
  const cup= !narrow && w>1060 ? {x:Math.min(w*.53,w/2+92),y:sill+66,q:clamp(w/1510,.73,1.05)} : null
  if(cup){
    c.save()
    c.translate(cup.x,cup.y)
    c.scale(cup.q,cup.q)
    tea(c)
    c.restore()
  }
  envelope(c,letter)
  // Keep the transparent area of the glass clear.
  c.globalCompositeOperation='source-atop'
  rect(c,c.createPattern(grain(),'repeat'),0,0,w,900)
  return function(surface,t,glow) {
    surface.drawImage(c.canvas,0,0,w,900)
    surface.save()
    if(cup){
      surface.translate(cup.x,cup.y-cup.q*110)
      surface.scale(cup.q,cup.q)
      for(let j=0;j<3;j++) {
        const p=[]
        for(let i=0;i<=26;i++) {
          const a=i/26,b=t*.84-a*5.66+j*1.97
          p.push(Math.sin(b)*9+(j-1)*14+a*19,-96*a+2*Math.cos(b))
        }
        line(surface,wash(surface,0,-94,'#fff3d248','#fff8e32a','#fff4db00'),1.6+j,p)
      }
    }
    surface.restore()
    halo(surface,letter.x,letter.y+letter.w*.032,letter.w*.26,amber,.24+glow*.41,.64)
    const d=.5+.5*Math.sin(t*1.26)
    star(surface,letter.x-1,letter.y+letter.w*.023,letter.w*(.023+.018*d),'#fff6a1')
  }
}
