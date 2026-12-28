// Two edges of an imaginary inlet, cut out like the leaves of a card.
// The near bank and the windows are redrawn in the reflected water.
import { amber, fir, halo, honey, ink, lamp, line, oval, random, rect, shape, TAU, wash } from '../ink.js'

const night = '#081325', slate = '#15243a', copper = '#cd7142'
const plaster = '#efac71', butter = '#fff2ba'

function sash(c, x, y, w, h, lit = true) {
  if (lit) halo(c, x + w/2, y + h/2, h * 1.62, amber, .58)
  rect(c, night, x - 2.3, y - 2.3, w + 4.6, h + 4.6)
  rect(c, lit ? wash(c, y, y+h, '#ffbc62', '#fff9ca', '#ffa64f') : '#495074', x, y, w, h)
  const frame = lit ? '#73382c' : ink
  rect(c, frame, x + w/2 - .72, y, 1.44, h)
  rect(c, frame, x, y + .38*h, w, 1.35)
  rect(c, '#dc8667', x - 3.8, y + h + 2, w + 7.6, 1.9)
}

function house(c, x, y, s, june, r) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  const paint = june ? '#873634' : '#245060'
  const dark = june ? '#411e32' : '#132939'
  rect(c, night,-74,-9,151,13)
  // Brick chimney behind the roof.
  rect(c, '#763531',22,-128,21,48)
  rect(c, '#461f30',35,-128,9,48)
  rect(c, dark,19,-134,28,7)
  line(c, plaster, 1.9, [21,-134,47,-134])
  shape(c, wash(c,-126,-1,paint,dark), [-71,0,-71,-67,-24,-125,24,-67,24,0])
  rect(c, wash(c,-78,0,dark,paint,dark),24,-78,44,78)
  for (let i = 0; i < 15; i++) {
    line(c, '#160f2637', 1.6, [-70,-i*4.5-1,67,-i*4.5-1])
    line(c, '#f89c553b', .7, [-70,-i*4.5-2,23,-i*4.5-2])
  }
  rect(c, '#ffc97d9e',-71,-70,3,69)
  rect(c, plaster,22,-70,2,68)
  // Two wet slate planes, a gable, eaves and fascia.
  shape(c, wash(c,-124,-63,'#884844','#282335','#15172a'), [-24,-126,31,-124,81,-66,20,-61])
  for (let i = 0; i < 11; i++) {
    const dx = 4.2*i
    line(c,'#efa77551',1.2,[-25+dx,-124+5.6*i,30+dx,-124+5.3*i])
  }
  line(c, night, 8,[-82,-59,-24,-129,29,-61,78,-65])
  line(c, june ? '#d36d43' : '#c8986c',4,[-80,-61,-24,-129,28,-61])
  line(c, '#ffdf91',1.6,[-82,-62,-24,-131,31,-127])
  sash(c,-34,-88,20,25)
  sash(c,-61,-43,18,24)
  sash(c,-7,-43,18,24)
  sash(c,37,-42,16,21,!june)
  rect(c, night,-36,-48,22,48)
  rect(c, june?'#652a36':'#195363',-34,-44,18,44)
  rect(c, butter,-31,-41,12,13)
  oval(c,honey,-19,-17,1.4)
  line(c, night, 3, [-76,0,75,0])
  // Porch awning, handrail and plants.
  shape(c, ink, [-78,-53,29,-53,34,-47,-82,-47])
  line(c, copper, 1.8, [-77,-53,29,-53])
  for (const X of [-74,18]) {
    rect(c, dark,X,-47,5,47)
    rect(c, plaster,X,-47,1.1,45)
    shape(c, copper,[X,-48,X+(X<0?10:-10),-48,X,-37])
  }
  for (let X=-72;X<22;X+=7) if(X < -38 || X > -12) rect(c,dark,X,-17,3,17)
  for (const [a,b] of [[-75,-38],[-10,22]]) {
    line(c,night,4,[a,-17,b,-17])
    line(c,plaster,1,[a,-18,b,-18])
  }
  for(let i=0;i<14;i++) {
    const cx=r(49,82), cy=r(-9,1)
    oval(c, i%3 ? night : slate, cx, cy, r(3,10),r(3,11))
  }
  lamp(c,-13,-35,2.4)
  c.restore()
}

function tree(c,x,y,h,r) {
  const a=x+r(-.1,.1)*h
  line(c,night,4.6,[x,y,a,y-h*.8])
  for(let i=0;i<13;i++) {
    const u=(i-6)/6
    const v=a+u*r(.13,.33)*h
    const b=y-h*(.7+r(-.046,.09)+.18*(1-u*u))
    line(c,ink,1.7,[x,y-h*.21,v,b])
    const size=r(.09,.17)*h
    for(let j=0;j<9;j++){
      const px=v+r(-size,size),py=b+r(-size,size)
      oval(c, j<2?'#86503f':j<5?'#492f3a':'#231f34',px,py,r(.26,.77)*size,r(.22,.64)*size)
    }
  }
}

function frameOfMill(c) {
  for (const d of [-1,1]) {
    line(c,night,4,[d*5,-169,d*23,0])
    line(c,'#cd7b59',1,[d*6,-169,d*24,0])
    for(let j=0;j<5;j++)line(c,slate,1.9,[d*(6+3*j),-153+30*j,-d*(9+3*j),-123+30*j])
  }
  rect(c,night,-19,-151,38,5)
  line(c,copper,1.7,[-19,-151,18,-151])
  rect(c,night,-2,-190,4,39)
}

function wheel(c, t) {
  c.save()
  c.translate(0,-189)
  c.rotate(t*.16)
  for (let i=0;i<14;i++){
    c.rotate(TAU/14)
    line(c,night,1.7,[0,0,-4,-38])
    shape(c,'#4e2d3c',[-1,-17,-8,-41,5,-43,3,-18])
    shape(c,'#8c5244',[-1,-17,-8,-41,-5,-42])
    line(c,'#efa864',1.35,[-8,-41,5,-43])
  }
  oval(c,ink,0,0,6)
  oval(c,copper,0,0,3)
  c.restore()
}

function jetty(c,x,y,span) {
  for(let i=0;i<span;i+=18) {
    rect(c,night,x+i,y-4,4,-y+4)
    rect(c,'#e5a263',x+i,y-4,3,1.6)
  }
  for(let i=0;i<38;i+=15)line(c,'#965443',2.2,[x+i,y+6,x+i+18,y])
  rect(c,night,x-1,y,span,6)
  rect(c,copper,x,y,span,1.6)
  const cx=x+span-11
  rect(c,night,cx-1.8,y-42,3.6,44)
  shape(c,ink,[cx-8,y-43,cx,y-50,cx+8,y-43,cx+5,y-30,cx-5,y-30])
  rect(c,butter,cx-3,y-42,6,9)
  lamp(c,cx,y-37,3.7)
}

function garden(c,r,w,june) {
  const dx = june ? 1 : -1
  c.save()
  c.scale(dx,1)
  const edge=Math.max(297,w)
  // Ragged headland with a lower spit for the dock.
  shape(c,night,[-edge,2,-edge,-95,-161,-62,-121,-44,-14,-39,82,-23,104,-15,118,-12,122,2])
  for (let i=0;i<95;i++) {
    const x=r(-edge,100)
    const y=(x-99)*.17-14+r(-4,6)
    oval(c,i%4===0?'#102034':'#14192c',x,y, r(6,21),r(3,14))
  }
  if(june) {
    tree(c,-175,-42,137,r)
    tree(c,92,-23,68,r)
    c.save()
    c.translate(-113,-38)
    frameOfMill(c)
    c.restore()
    // Ears of wheat on the bluff.
    for (let i=0;i<175;i++) {
      const x=r(-190,-42), y=-46+r(-27,0), v=r(-8,3)
      const col=i%7===0?'#fdc07c':i%3?'#442a2c':'#9c623e'
      line(c,col,1,[x,-24,x+v,y])
      oval(c,col,x+v,y,1.6,r(2,6),v*.03)
    }
  } else {
    for (let i=0;i<33;i++){
      const x=r(-246,-28)
      const h=r(85,237)*(1-Math.max(0,x+146)/182)
      fir(c,r,x,-31,h,i<9?'#243043':'#0a182a','#89444a')
    }
    fir(c,r,80,-18,111,slate,'#88514c')
    fir(c,r,115,-3,67,night,'#577573')
  }
  for(let j=0;j<48;j++){
    const x=r(-167,121),y=r(-12,3)
    const w=r(4,18)
    shape(c,j%4?'#192334':'#3b3744',[x-w,y,x-w*.7,y-6,x+3,y-7,x+w,y-3,x+w,y+5,x-w,y+3])
    line(c,'#ffcea152',1.35,[x-w*.7,y-6,x+2,y-7])
  }
  jetty(c,72,-15,96)
  c.restore()
}

function booth(c,x,y) {
  // Miniature rural letter box with a raised red flag.
  rect(c,ink,x,y-23,3.5,23)
  oval(c,'#d85434',x,y-25,6,7)
  rect(c,'#912c29',x,y-32,14,14)
  oval(c,'#492639',x+13,y-25,5,7)
  rect(c,'#ffd286',x-7,y-18,26,1.4)
  line(c,'#ff6e3b',2,[x+3,y-24,x+3,y-41,x+11,y-41])
  rect(c,'#ff6e3b',x+3,y-41,9,6)
}

// The prairie house stands on the left leaf of the illustration.
// The far right mirrors the jetty but the two houses have different lights.
export function shores(w, scale, seed) {
  const x = Math.min(.19*w, Math.max(.145*w, 162*scale))
  const r=random(seed+917)
  const lights = []
  const leaves = [{ x, june:true },{ x:w-x, june:false }]
  function place(c,leaf) {
    c.save()
    c.translate(leaf.x,0)
    c.scale(scale,scale)
  }
  function draw(c) {
    for (const leaf of leaves) {
      place(c,leaf)
      const {june}=leaf
      garden(c,r,leaf.x/scale+50,june)
      house(c,0,-31,1.14,june,r)
      for(let j=0;j<6;j++){
        rect(c,ink,-46-j*2,-30+j*4,36+j*3,4.5)
        rect(c,'#c2784c',-46-j*2,-30+j*4,36+j*3,1)
      }
      if(june)booth(c,63,-13)
      // Warm wire of bulbs from the house to the end of each pier.
      const dx=june?1:-1
      const y = u => -75 + 16*u + 19*Math.sin(Math.PI*u)
      const row=[]
      for(let j=0;j<=30;j++)row.push(dx*(72+85*j/30),y(j/30))
      line(c,night,1.75,row)
      for(let j=0;j<=8;j++)lamp(c,dx*(72+85*j/8),y(j/8),1.4)
      lights.push([leaf.x+dx*scale*157,.36],[leaf.x-27*scale,.77],[leaf.x+8*scale,.47])
      c.restore()
    }
  }
  function animate(c,t,left=1,right=1) {
    for(const leaf of leaves){
      const {june}=leaf
      place(c,leaf)
      if(june){
        c.save()
        c.translate(-113,-38)
        wheel(c,t)
        c.restore()
      }
      for(let j=0;j<9;j++){
        const u=(j/9+t*.11)%1
        c.globalAlpha=.16*(1-u)
        oval(c,'#ffcfad',36+u*(40+14*Math.sin(j+t*.36)),-185-50*u,4+u*22,3+u*10)
      }
      c.globalAlpha=1
      const power=june?left:right
      halo(c,-28,-116,59,amber,(.4+.048*Math.sin(t*1.38))*power)
      halo(c,-28,-116,27,'255,245,162',.45*power)
      c.restore()
    }
  }
  return {draw,animate,lights}
}
