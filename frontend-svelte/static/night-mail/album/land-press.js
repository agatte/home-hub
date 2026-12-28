// The same cut block vocabulary across the eight plates. All work stays inside the bleed.
import { line, oval, path, random, rect, shape, star, wash } from '../ink.js'

export const navy = '#102239', bone = '#fff0bf', peach = '#ffbd64'

export function print(c, seed, draw) {
  c.save()
  c.beginPath()
  c.rect(0,0,800,570)
  c.clip()
  c.lineJoin = c.lineCap = 'round'
  const r = random(seed)
  const p = (fill,d,stroke='',width=1) => path(c,d,fill,stroke,width)
  const b = (ink,x,y,w,h) => rect(c,ink,x,y,w,h)
  const s = (ink,...points) => shape(c,ink,points)
  const l = (ink,w,...points) => line(c,ink,w,points)
  const o = (ink,x,y,a,h=a,turn=0) => oval(c,ink,x,y,a,h,turn)
  const glint = (ink,x,y,size) => star(c,x,y,size,ink)
  const k = (ink,x,y,u,v,w) => {
    const a = x + .32*u, h = y + .32*v
    const d = w / Math.hypot(u,v)
    s(ink,x,y, a-v*d,h+u*d, x+u,y+v, a+v*d*.4,h-u*d*.4)
  }
  const mask = (d,f) => {
    c.save()
    c.clip(new Path2D(d))
    f()
    c.restore()
  }
  const sky = (depth,...tones) => {
    b(wash(c,0,depth,...tones),0,0,800,570)
    for (let i=0;i<255;i++) {
      const x = r(-80,798), y = r(-2,depth)
      k(i%3 ? '#fff2b524' : '#11294328',x,y,r(16,170),r(-1,1),r(.6,2.5))
    }
  }
  draw({c,r,p,b,s,l,o,k,mask,sky,glint})
  c.restore()
}
