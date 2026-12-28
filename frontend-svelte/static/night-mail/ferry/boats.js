import { TAU, amber, halo, honey, ink, lerp, line, oval, rect, shape, smooth, star, wash } from '../ink.js'
import { launch, paintBoat } from '../launch.js'
import { reachable } from './crossing.js'

const gold = '#ffda79', snow = '#fffee4', blue = '#95f6ec'
const red = '#a53b2d'
const teal = '115,240,236'

export function berths(w, short = false) {
  const half = Math.min(.277*w,455)
  const xs = [w*.5-half, w*.5+half]
  const scale = Math.min(w/966,1.16)
  const gap = short ? 127 : w <= 850 ? 102 : 111
  const y0 = short ? 411 : w <= 850 ? 467 : 448
  const ys = [y0, y0+gap, y0+2*gap]
  const horizon = short ? 310 : w <= 850 ? 375 : 354
  // Keep the moorings beside the boats so neither sail masks the choice above.
  const pins = [xs[0]+110*scale, xs[1]-110*scale]
  return { w, xs, pins, ys, gap, scale, horizon }
}

function folded(c, t, flutter) {
  // Folded airmail, two inked seams and the remnant of a stamp.
  const lift=Math.sin(t*.82)*2+flutter*8
  c.save()
  c.lineJoin='round'
  line(c,'#462538',3,[-105,-52,-4,-86,106,-51,60,-5,-60,-5,-105,-52])
  shape(c,wash(c,-81,-26,'#dd9980','#a15d4a'),[-103,-52,-5,-87,103,-51,3,-18])
  shape(c,'#804749',[-104,-52,-46,-38,-23,-10,-60,-9])
  const tip=-119+lift
  shape(c,wash(c,tip,-18,'#fff9cc','#ffc77d','#d18a63'),[-55,-28,0,tip,55,-26,0,-13])
  shape(c,'#fffae7',[-54,-28,0,tip,-5,-7])
  line(c,'#fffdcd',2.2,[-54,-28,0,tip,55,-26])
  c.beginPath()
  c.moveTo(-101,-54);c.lineTo(60,-7);c.lineTo(-60,-3);c.closePath()
  c.fillStyle=wash(c,-54,-4,'#fffbd9','#ffc67d');c.fill()
  c.save()
  c.clip()
  for(let j=-115;j<50;j+=15){
    line(c,j%2?'#317788':red,6.6,[j,-21,j+12,-3])
  }
  shape(c,'#ffecb4',[-107,-54,61,-19,61,-11,-62,-9])
  c.restore()
  shape(c,'#ffecb8',[-60,-3,105,-54,61,-4])
  shape(c,'#e99f71',[-60,-3,105,-54,4,-16])
  line(c,'#fffad2',2,[-102,-53,0,-24,105,-54])
  line(c,'#fae9cc',1.6,[0,tip+2,-5,-29])
  // Blue postmark printed diagonally on the folded edge.
  c.save()
  c.translate(54,-22)
  c.rotate(-.31)
  rect(c,'#f5cc91',-15,-10,30,20)
  for(let n=-13;n<=13;n+=4) for(const y of [-9,9])oval(c,'#ffedae',n,y,1.15)
  rect(c,'#226377',-12,-7,24,14)
  star(c,0,0,7,snow,1.25)
  for(let k=-1;k<=1;k++)line(c,'#2a314577',1,[-36,k*3,-5,3*k-2])
  c.restore()
  oval(c,red,0,-25,6)
  oval(c,'#ce5932',-.8,-26,4.3)
  star(c,0,-26,3,gold)
  halo(c,-48,-18,42,'255,180,65',.46)
  c.restore()
}

function skiff(c,x,y,scale,t,speed,lean) {
  c.save()
  c.translate(x,y)
  c.scale(scale,scale)
  const bob=Math.sin(t*1.72)*2
  const roll=.026*Math.sin(t*1.34)+lean*.05
  c.save()
  c.scale(1,-.63)
  c.translate(1,bob)
  c.rotate(roll)
  c.globalAlpha=.23
  folded(c,t,speed)
  c.restore()
  for(let i=0;i<37;i++){
    const a=i/37
    c.globalAlpha=.57*(1-a)
    rect(c,i%2?'#162f45':honey,-75+37*a+Math.sin(i*11+t)*19,60*a,148-74*a,1.27)
  }
  c.globalAlpha=1
  c.save()
  c.translate(0,bob)
  c.rotate(roll)
  folded(c,t,speed)
  c.restore()
  oval(c,'#141f32b3',0,0,71,3.4)
  for(let j=0;j<62;j++){
    const u = (j/62 + t*.49)%1
    c.globalAlpha=(1-u)*(.4+.24*Math.sin(j*34))
    oval(c,j%4===0?snow:blue,72-u*(161+speed*140),Math.sin(j*8+t*2)*u*(13+speed*24),5+u*14,1.45)
  }
  c.restore()
}

function circle(c,x,y,r,stroke,lw){
  c.beginPath()
  c.arc(x,y,r,0,TAU)
  c.strokeStyle=stroke
  c.lineWidth=lw
  c.stroke()
}

function platform(c,x,y,s,cool,allowed,t) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  const light=cool?blue:honey
  if (allowed) {
    halo(c,0,0,56,cool?teal:amber,.32)
    oval(c,'#071331cb',0,0,18)
    circle(c,0,0,18,light,2.1)
    circle(c,0,0,12,light+'80',1)
    oval(c,light,0,0,4.8+Math.sin(t*2)*.9)
    for(let i=0;i<5;i++){
      const v=19+5*i
      line(c,light+'75',1.7,[-v,3+i*3,-v+5+i*3,3+i*3])
      line(c,light+'75',1.7,[v,3+i*3,v-5-i*3,3+i*3])
    }
  }else {
    circle(c,0,0,12,'#c0d7e37d',1.8)
    line(c,'#bfd2dfc7',1.8,[-8,8,8,-8])
  }
  c.restore()
}

function target(c,x,y,g,aligned,t){
  const r=aligned ? 1.07 : 1+.04*Math.sin(t*2.8)
  c.save()
  c.translate(x,y)
  c.scale(g*r,g*r)
  halo(c,0,0,aligned?98:72,amber,aligned ? .84 : .55)
  oval(c,'#462610a3',0,0,33)
  circle(c,0,0,34, '#382021',5.7)
  circle(c,0,0,34, gold,3.6)
  circle(c,0,0,28.5,'#ffe69d85',1.3)
  for(let j=0;j<4;j++){
    c.rotate(TAU/4)
    star(c,0,35,aligned?12:8.5,snow)
    for(let k=0;k<7;k++){
      const a=.18+k*.20
      oval(c,gold,40*Math.cos(a),40*Math.sin(a),k===3?1.6:.88)
    }
  }
  if (aligned) {
    c.rotate(t*.42)
    for(let i=0;i<19;i++){
      const f=(t*.63+i*.41)%1
      c.globalAlpha=Math.sin(f*Math.PI)
      c.rotate(2.4)
      star(c,0,44+f*37,1.4+f*2.75,i%2?snow:honey)
    }
  }
  c.restore()
}

function envelope(c,x,y,s,t,sealed) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  c.rotate(Math.sin(t*1.7)*.046)
  halo(c,0,0,50,amber,sealed ? .58 : .28)
  rect(c,ink,-21,-14,42,29)
  rect(c,wash(c,-12,12,'#fff8cd','#ffcc79'),-19.5,-12.5,39,26)
  line(c,'#b7482e',1.4,[-19,12,0,-1,19,12])
  shape(c,snow,[-19,-12,0,2,19,-12])
  line(c,red,1.4,[-19,-12,0,2,19,-12])
  oval(c,'#96241d',0,2,4.8)
  oval(c,'#d25536',.4,1.5,3.8)
  if (sealed)star(c,0,1.5,2.8,snow)
  c.restore()
}

function string(c,x1,x2,x,y,y1,y2,t,fade) {
  c.save()
  c.globalAlpha=fade
  for (const [x0,y0,i] of [[x1,y1,0],[x2,y2,1]]) {
    c.beginPath()
    c.moveTo(x0,y0)
    const droop=8+Math.sin(t*.9+i)*4
    c.quadraticCurveTo((x0+x)*.5,(y0+y)*.5+droop,x,y)
    c.strokeStyle='#112234b8'
    c.lineWidth=4.5
    c.stroke()
    c.lineWidth=2.15
    c.strokeStyle=i ? blue : gold
    c.setLineDash(i?[6,4]:[])
    c.stroke()
    c.setLineDash([])
    for(let j=0;j<8;j++){
      const f=(t*.27+j/8)%1
      const px=lerp(x0,x,f), py=lerp(y0,y,f)+2*droop*f*(1-f)
      c.globalAlpha=fade*Math.sin(Math.PI*f)
      star(c,px,py,2.1+(j%2)*1.94,snow)
    }
    c.globalAlpha=fade
  }
  c.restore()
}

export function craft(density) {
  const boat=paintBoat(density)
  return function draw(c,box,t,frame){
    const { w, scale, xs, pins, ys, gap }=box
    const { lanes, drift=0, cover=false, reveal=0, pulse=0, play, lean=[0,0] }=frame
    const spread=smooth(reveal/.32)
    const x=w/2
    const h=cover ? 591 : ys[0]
    const mx=lerp(xs[0],Math.min(w*.115,170),spread)
    const px=w-mx
    const g=Math.min(1.03,Math.max(.62,w/850))
    const y=lanes.map(a=>lerp(h+(cover?a*28:gap*a),645,spread))
    const sizes=lanes.map(a=>scale*(.86+a*.115)*(1-spread*.43))
    const letterY=(y[0]+y[1])/2
    if(spread<1) string(c,mx+62*sizes[0],px-61*sizes[1],x,letterY,y[0],y[1],t,1-spread)
    launch(c,boat,mx,y[0],sizes[0],t,drift,lean[0],2)
    skiff(c,px,y[1],sizes[1],t,drift,lean[1])
    if(play && !play.finished) {
      for(const [i,bx] of pins.entries()) {
        line(c,'#e4ece529',1.6,[bx,ys[0],bx,ys[2]])
        for(const [k,by] of ys.entries()) {
          if (k!==play.boats[i]) platform(c,bx,by,g,i===1,reachable(play.course.at(-1),i,k),t+k)
          else {
            circle(c,bx,by,10*g,i?blue:gold,1.6)
            star(c,bx,by,8*g,snow)
          }
        }
      }
      target(c,x,h+Number(play.pattern[play.step])*gap*.5,g,play.aligned&&!play.blocked,t)
    }
    if(spread<1){
      const f=smooth(pulse)
      const dy=f*(letterY-246)
      if(f>0){
        for(let i=0;i<29;i++){
          const u=i/29
          star(c,x+Math.sin(9*i+f*7)*u*38,letterY-dy*(1-u*.85),(.4+u*4)*Math.sin(f*Math.PI),gold)
        }
      }
      const size=(cover ? 1.55 : 1)*g*(1-f*.79)*(1-spread)
      envelope(c,x,letterY-dy,size,t,cover||play?.aligned)
      if(pulse>0 && play && !play.finished)envelope(c,x,letterY,g*f,t,play.aligned)
    }
  }
}
