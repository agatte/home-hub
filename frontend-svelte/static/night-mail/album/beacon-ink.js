// Colour separations for the east coast prints.
import { oval, path, rect, shape, star, random, wash } from '../ink.js'

export const dark = '#0c2034', ink = '#13374a', jade = '#196366', sea = '#339894'
export const ivory = '#ffedba', gold = '#ffae47', flame = '#f54b32', wine = '#982f39'

export function block(c, seed, draw) {
  const r = random(seed)
  c.save()
  c.beginPath()
  c.rect(0, 0, 800, 570)
  c.clip()
  c.lineJoin = c.lineCap = 'round'
  draw(c,r)
  for (let i=0;i<2380;i++) {
    rect(c,i%3 ? '#ffdf9f33' : '#08192d38',r(0,800),r(0,570),r(.55,2.5),r(.6,2.2))
  }
  c.restore()
}

// Tapered gouge cuts, with a curve towards the uncut edge.
export function cut(c, color, x, y, u, v, w=2, bow=0) {
  const d = Math.hypot(u,v) || 1, p = -v/d, q = u/d
  const a = x+u*.51+bow*p, b = y+v*.51+bow*q
  c.fillStyle = color
  c.beginPath()
  c.moveTo(x,y)
  c.quadraticCurveTo(a+p*w,b+q*w,x+u,y+v)
  c.quadraticCurveTo(a-p*w,b-q*w,x,y)
  c.fill()
}

export function masked(c,d,fn) {
  c.save()
  c.clip(new Path2D(d))
  fn()
  c.restore()
}

export function sky(c,r,h,...palette) {
  rect(c,wash(c,0,h,...palette),0,0,800,570)
  for (let i=0;i<238;i++) {
    const x=r(-80,800), y=r(0,h)
    cut(c,i%3 ? '#0e263a26' : '#ffeca047',x,y,r(12,150),r(-1,1),r(.7,2.8))
  }
}

export function rays(c,x,y,rad,col,amount=40) {
  for (let i=0;i<=amount;i++) {
    const a = i*Math.PI/amount, u=Math.cos(a), v=-Math.sin(a)
    const h = rad*(i%3 ? 2.75 : 3.85)
    shape(c,col,[x+rad*u,y+rad*v,x+h*u,y+h*v,x+h*u-v*(i%5?2:7),y+h*v+u*(i%5?2:7)])
  }
}

export function disk(c,x,y,rad,fill,second) {
  oval(c,fill,x,y,rad)
  if (!second) return
  for(let i=1;i<8;i++){
    const b=rad*(.1+i*.108), a=Math.sqrt(rad*rad-b*b)
    cut(c,second,x-a,y+b,2*a,0,i*rad*.009)
  }
}

export function streak(c,x,y,w,color) {
  shape(c,color,[x,y,x+.24*w,y-4,x+.56*w,y-2,x+.68*w,y-8,x+w,y-7,x+.78*w,y-4,
    x+.55*w,y+2,x+.72*w,y+4,x+.14*w,y+6,x+.41*w,y+2])
}

export function gull(c,x,y,w,col=dark,tilt=0) {
  c.save()
  c.translate(x,y)
  c.rotate(tilt)
  c.scale(w/80,w/80)
  path(c,'M-42 -11Q-15 -14 0 3Q13 -12 42 -12Q13 -4 2 12L-4 10Q-13 -4 -42 -11',col)
  c.restore()
}

export function water(c,r,h,fill,a,b) {
  rect(c,fill,0,h,800,570-h)
  for (let i=0;i<294;i++) {
    const t=r()**1.55, y=h+t*(570-h)
    cut(c,i%4?a:b,r(-120,790),y,r(12,118)*(1+t*.72),r(-1,2),r(.65,2.1+3*t),-t*r(1,7))
  }
}

export function sheen(c,r,x,y,w,h,col) {
  for(let j=0;j<65;j++) {
    const t=r(), z=w*(1-t*.72)
    cut(c,col,x+r(-z*.7,z*.2),y+t*h,r(.04,.69)*z,-1,r(1.3,3+t*4),1)
  }
}

export function sparkle(c,x,y,t,phase=0) {
  const size = (Math.cos(t*2.3+phase)*.5+.5)**5
  if(size>.04)star(c,x,y,12*size,ivory)
}

export function pine(c,r,x,y,h,tint=ink,glint=jade) {
  const k=h*.14
  shape(c,tint,[x-k*.23,y,x,y-h,x+k*.18,y])
  for (let i=0;i<12;i++) {
    const t=(i+1)/13, b=y-h+t*h*.91, w=k*(.13+t)
    for (const d of [1,-1]) {
      const u=w*d*r(.66,1.3)
      shape(c,tint,[x,b-h*.15,x+u,b+4,x+.66*u,b,x+.86*u,b+6,x,b-2])
      if(i%2 && d<0)cut(c,glint,x+u,b+4,-u*.87,-h*.09,k*.18,-1)
    }
  }
}
