// The night librarian. Both wings bend at the wrist, with the tips
// trailing the downstroke. The head keeps its gaze on the captain.
import { amber, clamp, halo, line, mod, oval, paper, path, random, rect, smooth, star, TAU, wash } from '../ink.js'

const plum='#291932', indigo='#3b315e', gold='#f8b765', tea='#995139'
const pearl='#fff3ce', cream='#ffffe7', umber='#773420', ink='#100d27'
const set=(c,d,colour,w=2.2)=>path(c,d,colour,plum,w)
const pin=(c,d,colour,width=1.7)=>path(c,d,null,colour,width)

function plume(c,x,y,angle,width,length,n) {
  c.save()
  c.translate(x,y)
  c.rotate(angle)
  c.scale(length/100,width/20)
  const d='M0 0Q24 -12 55 -10L74 -9L69 -6L77 -8Q94 -6 101 -3Q89 9 62 11L64 8L59 11Q18 12 0 0Z'
  set(c,d,wash(c,-12,12,'#c28268',cream,'#ffc77d'),1.1)
  c.clip(new Path2D(d))
  for(let i=0;i<4;i++) {
    c.save()
    c.translate(31+i*17+2*Math.sin(i*n),0)
    path(c,'M-4 -12Q-6 -4 4 0Q8 4 1 12H8Q12 4 7 0Q-2 -5 4 -12Z',i<2?'#b579668a':'#764259a8')
    c.restore()
  }
  path(c,'M89 -16L107 -8V10L81 17Q100 0 89 -16',indigo)
  line(c,'#b56a50',.75,[8,1,56,0,98,-3])
  line(c,cream,.66,[31,2,77,-.67])
  c.restore()
}

function wingtip(){
  const c=paper(307,211,1.35)
  c.translate(32,58)
  for(let i=0;i<10;i++) {
    const u=i/9
    plume(c,0,9+i*3,-.154+u*.97,32-i*.71,247-108*u*u-16*(1-u)**6,i+13)
  }
  set(c,'M-22 -3C19 -38 101 -46 172 -25Q161 -10 148 -6Q157 3 142 8Q148 20 126 22Q125 38 102 39Q98 54 73 52Q70 70 43 66Q19 86 -11 57Z',wash(c,-43,76,plum,'#8a4651','#f19d58','#fdd789'))
  pin(c,'M-23 -5 Q42 -52 163 -28',gold,3.3)
  for(let i=0;i<9;i++){
    const x=10+i*15,y=51-58*(i/9)**1.4
    c.save()
    c.translate(x,y)
    c.rotate(.67-i*.098)
    path(c,'M-41 -14Q7 -15 12 -4Q6 9 -42 -2',i%2?'#ffe2a9':'#fff6ce')
    pin(c,'M-32 -7Q-6 -10 7 -4','#784247',1.23)
    c.restore()
  }
  for(let i=0;i<13;i++) {
    const u=i/12
    oval(c,cream,9+u*124,10-u*26,2.5,1.6,-.1)
  }
  return c.canvas
}

function shoulder(){
  const c=paper(274,210,1.35),r=random(1302)
  c.translate(32,85)
  for(let i=0;i<12;i++){
    const j=11-i
    plume(c,9+j*13,-9-j*3,1.54-.056*j,28,91+33*Math.sin(j*.206),i+5)
  }
  set(c,'M-21 -12Q48 -43 85 -66Q148 -87 197 -52Q192 -42 211 -32L182 -8Q199 7 173 11Q171 29 144 23Q127 40 108 37Q93 54 66 48Q39 71 3 59L-20 55Z',
    wash(c,-89,67,plum,'#844747',gold,'#ffe5aa'))
  pin(c,'M-8 -15Q55 -51 95 -67Q148 -83 192 -54','#f8c070',3)
  c.save()
  c.clip(new Path2D('M-15 -10Q55 -48 92 -65Q150 -83 191 -51L210 -20L173 18L72 69H0Z'))
  for(let j=0;j<3;j++){
    for(let i=0;i<11;i++) {
      const x=11+i*15+j*2,y=-.38*x+43-j*19
      c.save()
      c.translate(x,y)
      c.rotate(.21)
      path(c,'M-14 -18Q-20 9 3 13Q12 4 10 -17',
        [pearl,'#ffc981','#c66b45'][j])
      pin(c,'M-3 -3Q2 4 4 4',j===0?'#af6054':'#67344e',r(1,3.4))
      c.restore()
    }
  }
  c.restore()
  const string=[7,2,40,-24,86,-25,132,-54,172,-34]
  line(c,'#ffe294',1.1,string)
  for(let i=0;i<string.length;i+=2){
    const x=string[i],y=string[i+1]
    halo(c,x,y,18,amber,.64)
    star(c,x,y,i===4?12:7,cream)
  }
  return c.canvas
}

function mask(){
  const c=paper(213,188,1.5),r=random(8431)
  c.translate(106,95)
  set(c,'M-90 -12C-94 -68 -56 -87 0 -84C58 -88 96 -67 90 -10C86 31 55 61 0 78C-55 61 -85 31 -90 -12Z',wash(c,-87,74,'#5b2c3e','#d37636','#fff296'),4)
  for(let j=0;j<243;j++){
    const a=r(0,TAU),x=r(.88,1)
    oval(c,j%2?'#ffca7299':'#63335090',84*x*Math.cos(a),75*x*Math.sin(a)-6,2,r(1,9),a+1.57)
  }
  for(const d of [-1,1]){
    c.save()
    c.scale(d,1)
    const cheek='M-2 -33C32 -87 84 -61 75 -11C70 34 28 53 -1 70'
    path(c,cheek,wash(c,-66,76,cream,pearl,'#ffd598'),umber,3.2)
    pin(c,'M3 26Q15 -39 59 -26Q14 -19 11 37','#c6854a',2.4)
    for(let j=0;j<22;j++){
      c.save()
      c.translate(37,-4)
      c.rotate(j*.148-1.34)
      line(c,'#cc764d70',1.4,[27,-3,r(30,37),-9])
      c.restore()
    }
    for(let i=0;i<8;i++)oval(c,tea,17+i*4,22+Math.sin(i*.43)*4,1,2,-.3)
    // The glints stay put as both eyes blink together.
    oval(c,'#ac714d',35,-4,24,25)
    oval(c,ink,35,-6,23,24)
    oval(c,'#863c24',34,-5,18.6,18.6)
    oval(c,'#ffbf54',34,-3,17,18.6)
    oval(c,ink,32,-7,16,18)
    oval(c,cream,26,-16,6,6)
    oval(c,'#9fe6fd',42,-1,2.8)
    pin(c,'M9 -9Q25 -39 54 -25L64 -31Q62 -20 55 -18',plum,4.8)
    pin(c,'M8 -15Q24 -45 53 -32',cream,4.5)
    c.restore()
  }
  path(c,'M0 -29Q7 -17 6 26L0 55L-6 26Q-7 -17 0 -29',cream)
  set(c,'M-10 19Q0 10 10 19L0 47Q-11 31 -10 19Z','#fdac42')
  path(c,'M-9 21L0 17V40Z',umber)
  star(c,0,-52,16,pearl)
  oval(c,cream,0,-52,3)
  return c.canvas
}

function breast(){
  const c=paper(278,290,1.4),r=random(627)
  c.translate(139,89)
  for(let j=-4;j<=4;j++)plume(c,j*8,55,1.57-.085*j,31,124-Math.abs(j)*2.6,4+j)
  set(c,'M-77 -30Q-108 18 -57 102Q-21 145 0 141Q54 133 81 45Q101 -38 58 -57Q0 -102 -77 -30Z',wash(c,11,141,'#713940','#c6603b','#ffd588',pearl),3)
  for(let j=0;j<118;j++) {
    const y=r(24,117)
    const x=r(-1,1)*(71-(y-37)*.33)
    oval(c,j%3?'#ffda9960':'#75364896',x,y,1.63,4.1,-x*.008)
  }
  for(const d of [-1,1]){
    c.save()
    c.scale(d,1)
    path(c,'M80 17Q63 81 0 101L0 84Q57 66 80 6',indigo)
    pin(c,'M78 20Q62 79 0 96',gold,3)
    pin(c,'M76 8Q57 67 0 85','#fff6cf',1.4)
    for(let i=0;i<3;i++) {
      const x=27+9*i,y=121-i*2
      oval(c,plum,x,y,6,10)
      oval(c,gold,x,y-3,4.2,9)
    }
    c.restore()
  }
  oval(c,plum,0,95,21)
  oval(c,gold,0,95,18)
  oval(c,indigo,0,95,15)
  oval(c,pearl,0,95,10)
  oval(c,indigo,5,92,9)
  star(c,7,94,5,cream)
  return c.canvas
}

export function nightOwl(){
  const outer=wingtip(),inner=shoulder(),body=breast(),face=mask()
  return (c,t)=>{
    const phase=t*2.12, flap=Math.sin(phase), roll=Math.cos(phase)
    c.save()
    c.translate(0,-8+7*roll)
    c.rotate(.044*Math.sin(t*.76))
    for(const s of [-1,1]){
      c.save()
      c.scale(s,1)
      c.translate(44,-5)
      c.rotate(.29*flap)
      c.save()
      c.translate(156,-35)
      c.rotate(.18*Math.sin(phase-1.38))
      c.drawImage(outer,-32,-58,307,211)
      c.restore()
      c.drawImage(inner,-32,-85,274,210)
      c.restore()
    }
    c.drawImage(body,-139,-89,278,290)
    c.translate(0,-3-2*roll)
    c.rotate(.065*Math.cos(t*1.1))
    c.drawImage(face,-106,-95,213,188)
    const blink=smooth(1-clamp(Math.abs(mod(t,5.84)-4.3)*5.2))
    if(blink>0)for(const s of [-1,1]){
      const x=s*35
      c.save()
      c.beginPath()
      c.ellipse(x,-6,24,25,0,0,TAU)
      c.clip()
      rect(c,pearl,x-26,-32,52,blink*54)
      const y=-30+blink*24
      line(c,plum,3,[x-17,y-3,x,y+3,x+17,y-3])
      c.restore()
    }
    c.restore()
  }
}
