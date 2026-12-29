// Portrait coordinates follow the eye line. Warm light on the right,
// cool daylight on the left. Paint the long guard hairs only at setup.
import { clamp, halo, line, oval, path, random, smooth, wash } from '../ink.js'
import { glaze, plate, clip, stroke, fur } from './brush.js'

const soot = '#191820', smoke = '#393337', flax = '#f4e4c7'
const sides = [-1, 1]

function ear(c, side) {
  const r = random(side < 0 ? 3 : 51)
  const edge = side < 0 ? '#b5d7e9' : '#ffce80'
  const d = 'M-39 -5Q-27 -48 18 -83Q26 -88 26 -76C27 -60 27 -22 16 5L-5 28L-34 13Z'
  path(c, d, glaze(c,-24,-40,26,-26,smoke,'#71615a','#9d8875','#433638',soot),soot,2.6)
  clip(c,d)
  path(c,'M-30 -16C-10 -48 11 -69 20 -75Q24 -31 7 -4L-24 11Z',
    wash(c,-76,5,'#dfb37d','#c58b72','#7d4948','#442d37','#31282d'),soot,1.5)
  path(c,'M-18 -24Q-5 -52 18 -70Q3 -47 0 -25L-7 -20L-3 -34Z','#f6bb7a58')
  path(c,'M-17 -4Q2 -29 16 -35L8 -22L12 -24L-2 2Z','#412431')
  for (let j=0;j<140;j++) {
    const y=r(-73,-5), x=18-.49*(y+74)
    stroke(c,x,y,r(-8,4),r(7,30),r(.35,1.3),2,j%2?'#fff3cb39':'#512a3739')
    stroke(c,23-(y+73)*.11,y,-r(7,25),r(-12,5),r(.27,1.28),2,
      j%4?'#ffe5b8a6':'#653c3d71')
  }
  c.restore()
  path(c,'M-33 -22Q-13 -57 19 -83Q26 -87 26 -71Q27 -38 18 -3',null,edge,1.4)
  for(let j=0;j<34;j++) {
    const y=r(-74,-7)
    stroke(c,25-(y+58)*.15,y,r(1,6),-r(3,13),r(.22,.82),1,edge+'a1')
  }
  path(c,'M16 -69Q24 -85 24 -94M22 -72Q27 -78 30 -88M20 -74Q22 -87 20 -90',null,edge,.6)
}

// The blaze is split above the nose. Dark strokes part around the
// pale brows and reunite as two smaller bands on each cheek.
function stripes(c) {
  path(c,'M2 -80Q9 -66 2 -38L0 -30Q-7 -47 -4 -52L-8 -64L-8 -76Z','#28242a')
  for (const s of sides) {
    c.save()
    c.scale(s,1)
    path(c,'M8 -76L13 -53L9 -37L6 -49L3 -42L3 -60Z M20 -64Q30 -48 21 -34L16 -22L19 -42Z','#cdba976c')
    path(c,'M12 -79C15 -56 23 -60 15 -27L13 -16Q15 -27 9 -34L3 -29L1 -34L11 -47L8 -57Z M31 -69Q43 -49 31 -34L18 -12Q21 -25 25 -32Q29 -38 26 -51Z','#211f26')
    path(c,'M65 -50Q38 -52 25 -20Q46 -41 67 -36L54 -41Z M93 -30Q61 -34 52 -15Q62 -20 71 -16L64 -11L91 -17Z',smoke)
    path(c,'M37 -41Q16 -28 19 -4L26 7L33 -10L51 -24L43 -23L53 -29Q38 -28 27 -18Z M23 11Q39 27 65 5Q62 18 54 19L60 20Q38 29 26 19Z','#e6c493')
    path(c,'M17 11Q18 -22 39 -24L34 -21Q52 -24 62 -9L77 -6L63 -3L65 4Q50 5 42 17L33 16L19 11L13 17L17 7Z','#211c23')
    // The tear line runs up to the brow. Across the cheek the fur
    // grows outward in broad fans.
    path(c,'M37 19Q59 18 67 6Q76 8 92 2Q84 16 66 17L75 20L49 24Z M42 34Q64 33 83 26L106 16Q99 32 80 35L86 37Q66 42 54 39L63 44Z M53 50Q76 50 96 38L76 57L75 54L61 58Z','#2e272ccf')
    path(c,'M40 42Q61 38 85 43Q66 44 50 50L71 52L43 57L58 60L25 79L17 57Z','#c3b0979e')
    path(c,'M30 62Q62 57 81 46L71 57L82 52Q68 72 45 73L53 74L29 83L8 82Z','#dfc7a8aa')
    c.restore()
  }
}

function face(c) {
  const r=random(391)
  const d='M-84 -39Q-58 -75 -12 -72Q20 -79 56 -61Q76 -55 85 -27L87 -9L93 -15L92 -2L99 -6L94 11L103 6L98 24L105 19Q101 41 85 51L93 49Q82 65 56 72L62 74Q29 86 13 88L-9 88Q-37 83 -57 76L-51 71Q-77 66 -91 53L-84 52Q-99 42 -103 27L-98 30L-105 14L-98 16L-98 -2L-93 1L-93 -17L-88 -10Z'
  path(c,d,glaze(c,-97,-5,94,-15,'#86939c','#5d5c61','#383034','#584c48','#423738','#5a4b44','#a8835a'),soot,2.1)
  clip(c,d)
  halo(c,-12,-62,130,'187,194,206',.4,.47)
  halo(c,3,45,96,'31,26,28',.65,.53)
  halo(c,7,74,69,'234,192,151',.52,.45)
  halo(c,78,5,51,'255,176,93',.26,1.4)
  c.save()
  c.globalAlpha*=.72
  stripes(c)
  c.restore()
  path(c,'M-15 -28Q-18 -3 -20 11Q-17 31 -28 53L0 65L26 53Q14 31 20 6L10 -24L0 -4Z',
    glaze(c,-25,27,25,27,'#302932','#6b5e53','#7d6e60','#423739','#2f2a2e'))
  path(c,'M-18 -11L-15 20L-25 45L-21 43Q-14 27 -11 6L-7 11L-9 -6Z M20 10Q13 25 25 47L17 40L11 20Z','#b9aa9754')
  // Lay short hairs on the bridge, longer ones on the cheeks and crown.
  for(let i=0;i<5300;i++) {
    const x=r(-103,103),y=r(-77,80)
    const cheek=y>0 && Math.abs(x)>18
    const angle=(cheek?Math.atan2(y*.65,Math.abs(x)):-1.57+Math.abs(x)*.011)+r(-.32,.32)
    const len=r(3,cheek?21:16)*(Math.abs(x)<16?.6:1)
    const tone=i%4===0?'#1517215b':i%2?'#fff0d235':'#251c244e'
    stroke(c,x,y,Math.sign(x)*Math.cos(angle)*len,Math.sin(angle)*len,r(.19,1.04),len*.074,tone)
  }
  c.restore()
  for(const s of sides) {
    const rim=s<0?'#c6e0e5':'#ffce88'
    for(let i=0;i<170;i++){
      const a=r(-.23,1.45),x=92*Math.cos(a),y=78*Math.sin(a)+5
      stroke(c,s*x,y,s*r(4,16),r(-6,8)+y*.088,r(.22,1.25),1.8,
        i%6===0?rim+'c0':i%3?'#9e8f797d':'#493c3cb3')
    }
    for(let i=0;i<112;i++){
      const x=r(0,74),y=-69+.005*x*x
      stroke(c,x*s,y,s*r(-5,9),-r(4,13),r(.3,1.33),.9,i%3?smoke+'b3':rim+'8c')
    }
  }
  for(const s of sides){
    for(let i=0;i<53;i++){
      const x=r(26,81), y=69-(x-32)*.32
      stroke(c,x*s,y,s*r(3,21),r(2,16),r(.35,1.6),-s*1.1,
        i%3===0?'#393235d4':i%2?'#d5ba968a':'#a9947c9e')
    }
  }
  path(c,'M-93 0Q-90 -59 -42 -65Q-25 -72 -13 -72',null,'#c7dfe998',1.7)
  path(c,'M59 -60Q82 -46 88 -11M98 6L97 23L102 20Q100 35 85 48M89 50Q78 65 59 70',null,'#ffd290ca',1.5)
}

function muzzle(c) {
  const r=random(32)
  path(c,'M-30 69Q-26 91 -9 89L-8 93L3 90L10 92Q22 88 33 70L18 57Z',
    wash(c,67,91,'#59423d','#cfbca2','#f0e2ca','#8a7564'))
  const patch='M-49 57Q-41 56 -39 49L-33 51L-29 42L-27 46Q-19 33 -4 41L4 41Q18 36 27 44L30 40L34 51L41 49L48 62L53 61L39 74L42 77Q18 79 1 73Q-19 80 -42 74L-38 71Z'
  path(c,patch,wash(c,39,79,'#877361','#d7c4ad','#f5e7ce','#dfcfb6','#988374'))
  for(const s of sides){
    for(let i=0;i<245;i++){
      const x=r(4,39),y=r(52,74)
      stroke(c,s*x,y,s*r(2,17),r(-4,9),r(.25,1.11),1.2,i%3?'#fffbec65':'#58484240')
    }
    for(const [x,y] of [[13,56],[24,57],[32,61],[19,62],[28,66],[14,66]])oval(c,'#473439ca',s*x,y,1.15,.78)
  }
  for(let i=0;i<135;i++){
    const x=r(-27,27)
    stroke(c,x,75-Math.abs(x)*.1,x*r(.05,.5),r(6,19),r(.31,1.52),1,i%3?'#fff2d979':'#8470594c')
  }
  path(c,'M-26 71Q-12 75 0 66Q11 75 25 71Q13 78 0 71Q-17 78 -26 71Z','#503d36')
  path(c,'M0 55V68',null,'#463335',1.7)
  path(c,'M-17 42Q-19 36 -12 38Q0 41 12 38Q20 37 17 43Q15 48 9 49L3 57Q0 60 -4 56L-9 50Q-17 47 -17 42Z',
    wash(c,39,57,'#523334','#ab6654','#c48770','#633533'),soot,1.8)
  path(c,'M-17 41Q-11 41 -8 45L-5 52Q-10 47 -14 47Z M17 41Q9 41 7 47L5 53Q11 47 14 47Z',soot)
  path(c,'M-7 43Q-1 41 8 43',null,'#f3c2a291',1.5)
}

function eye(c, side, open, gaze) {
  c.save()
  c.translate(38*side,0)
  c.scale(side,1)
  const lift = open*23
  const upper='M-19 9C-15 '+(15-lift*1.32)+' -6 '+(13-lift*1.39)+' 4 '+(10-lift*1.17)+'Q16 '+(6-lift*.93)+' 20 -5'
  const shape=upper+'Q19 '+(8+open*4)+' 6 '+(10+open*6)+'Q-9 '+(14+open*4)+' -19 9Z'
  if(open<1){
    c.save()
    c.globalAlpha*=(1-open)*.88
    path(c,'M-21 9Q-18-16-2-20Q12-21 24-5L21 0Q2 16-21 9Z',
      wash(c,-23,14,'#493e3a','#897365','#6e5e52','#473934'))
    const r=random(214)
    fur(c,r,56,'#d4b99565',-13,-14,28,16,-.68)
    fur(c,r,45,'#27192460',-17,-7,30,12,-.53)
    c.restore()
  }
  if(open>.05){
    path(c,shape,soot,soot,3.6)
    clip(c,shape)
    const u=side*gaze*6-.45
    const g=c.createRadialGradient(u,0,4,u,0,20)
    const iris=['#756639','#bcb96d','#dbd58d','#eadf98','#747747','#413d29']
    iris.forEach((col,i)=>g.addColorStop(i/5,col))
    oval(c,g,u,0,21,21)
    for(let j=0;j<39;j++){
      const a=j*6.283/39,dx=Math.cos(a),dy=Math.sin(a)
      line(c,j%3?'#796b304c':'#fff7b693',.7,[u+dx*10,dy*10,u+dx*18,dy*18])
    }
    oval(c,'#22232a',u,-1,9,13.8)
    oval(c,'#0a0d16',u,-.6,8.6,13.2)
    path(c,shape,wash(c,-14,15,'#131a25c8','#402e1708','#fff0ab11'))
    oval(c,'#c5e3f032',u,-7,6.5,3.1,-side*.24)
    oval(c,'#fffae9',u+side*3.35,-6.5,2.5,2.7)
    oval(c,flax,u+side*6.2,-2.5,1.1)
    path(c,'M3 14Q15 11 17 3',null,'#fffdd5c9',1.4)
    c.restore()
  }
  path(c,upper,null,'#151419',3.15+.67*(1-open))
  if(open<.6) {
    c.globalAlpha*=smooth(1-open/.6)
    path(c,'M-14 14Q6 20 18 5',null,'#d6b890',1.7)
  }
  c.restore()
}

function whiskers(c, sway) {
  for(const s of sides) {
    for(let i=0;i<7;i++){
      const x=s*(21+2*i),y=53+2.7*i
      const w=s*(131+8*Math.sin(i*2+s)-Math.abs(i-1)*6)
      const bend=3*sway+2*Math.sin(4*i+s)
      stroke(c,x,y,w,i*16-23+bend,i%2?.55:.82,-s*(9+i*2),i%2?'#e5e7dca1':'#ffefdcd9')
    }
    for(let i=0;i<3;i++)stroke(c,s*(35+i*4),-26,s*(15+17*i),-55+i*5,.52,s*8,'#fff5db91')
  }
}

// The still portraits on the press use the full resolution of the print.
// The animated ones cache their fur once, with separate ears and eyelids.
function layers(density) {
  const paint = (x,y,w,h,draw) => density ? plate(density,x,y,w,h,draw) : draw
  const ears = sides.map(s=>paint(-45,-98,88,135,c=>ear(c,s)))
  const mask = paint(-116,-94,232,197,face)
  const nose = paint(-64,26,128,76,muzzle)
  return (c,{open=1,gaze=0,flick=0,sway=0}={})=>{
    const look=clamp(gaze,-1,1)
    c.save()
    c.lineCap=c.lineJoin='round'
    for(const [i,s] of sides.entries()){
      c.save()
      c.translate(67*s,-39)
      c.scale(s,1)
      c.rotate((s<0?.057:.062)+flick*(s<0?.29:.065))
      ears[i](c)
      c.restore()
    }
    mask(c)
    c.translate(look*3,0)
    for(const s of sides)eye(c,s,clamp(open),look)
    c.translate(look*3,0)
    nose(c)
    whiskers(c,sway)
    c.restore()
  }
}

export const printHead = layers(0)

export function tabbyHead(density=1) {
  return layers(clamp(density,.5,4))
}
