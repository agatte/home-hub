import { TAU, clamp, halo, lerp, line, oval, shape, smooth, star, wash } from '../ink.js'

const navy='#081632', light='#fff5cc'
export const silk=['#ffcc52','#5becd6','#ff8c86']

export function hoop(c,x,y,r,ink,weight=1) {
  c.lineWidth=weight
  c.strokeStyle=ink
  c.beginPath()
  c.arc(x,y,r,0,TAU)
  c.stroke()
}

// Each spool leaves a different stitch. Circles get rings, diamonds
// are cut from crossed threads and the third is an eight-petalled rose.
export function knot(c,kind,x,y,z,lit=false) {
  c.save()
  c.translate(x,y)
  c.scale(z,z)
  const col=silk[kind]
  if(lit)halo(c,0,0,55,'255,204,79',.55)
  oval(c,'#15092495',0,3,22)
  oval(c,wash(c,-22,24,'#fff2b5','#bf773b','#ffda7d'),0,0,22)
  oval(c,navy,0,0,20)
  hoop(c,0,0,16.6,col,lit?2.2:1.3)
  if(kind===0) {
    for(let i=0;i<12;i++) {
      c.rotate(TAU/12)
      line(c,col,1.8,[0,8,0,11.5])
    }
    oval(c,col,0,0,6)
  }else if(kind===1) {
    for(let d of [-1,1]) {
      line(c,col,2.6,[0,-12,9*d,0,0,12])
    }
    shape(c,light,[0,-6,4,0,0,6,-4,0])
  }else{
    for(let i=0;i<8;i++) {
      c.rotate(TAU/8)
      oval(c,col,0,8,2.1,4.45)
    }
    oval(c,light,0,0,3.4)
  }
  if(lit) {
    c.setLineDash([2,4])
    hoop(c,0,0,25.7,light,2)
  }
  c.restore()
}

function laid(c,ink,z) {
  c.lineWidth=5*z
  c.strokeStyle='#18132dc9'
  c.stroke()
  c.lineWidth=3.3*z
  c.strokeStyle=ink
  c.stroke()
  c.lineWidth=1.35*z
  c.strokeStyle=light
  c.setLineDash([1.4*z,4.8*z])
  c.stroke()
  c.setLineDash([])
}

// The slack has a real resting point, at the tip of the cat’s paw.
// A smooth midpoint lets the letter glide over the join.
export function span(a,b,holder) {
  return holder||{x:(a.x+b.x)/2,y:(a.y+b.y)/2+Math.min(26,(b.x-a.x)*.065)}
}

export function cord(c,a,b,middle,ink,z=1) {
  c.save()
  const bend=point=>lerp(point.x,middle.x,.66)
  c.beginPath()
  c.moveTo(a.x,a.y)
  c.quadraticCurveTo(bend(a),middle.y,middle.x,middle.y)
  c.quadraticCurveTo(bend(b),middle.y,b.x,b.y)
  laid(c,ink,z)
  c.restore()
}

export function guide(c,a,b,z,kind) {
  c.save()
  c.beginPath()
  c.moveTo(a.x,a.y)
  c.quadraticCurveTo((a.x+b.x)*.5,(a.y+b.y)*.5+25,b.x,b.y)
  laid(c,silk[kind],z)
  halo(c,b.x,b.y,25*z,'255,178,65',.7)
  star(c,b.x,b.y,9*z,light)
  c.restore()
}

function sliding(p,m,t) {
  const u=1-t
  return {x:p.x*u*u+2*lerp(p.x,m.x,.66)*u*t+m.x*t*t, y:p.y*u*u+(1-u*u)*m.y}
}

function wings(c,side,f) {
  c.save()
  c.scale(side,1)
  c.translate(8,0)
  c.rotate(.25+f*.66)
  shape(c,'#a85136',[1,-2,24,-14,20,-4,11,4,0,5])
  shape(c,light,[0,-2,25,-16,19,-4,10,3,16,-5,6,2,9,-3,0,3])
  line(c,'#cc8654',1.15,[4,0,17,-8])
  c.restore()
}

export function letter(c,x,y,z,flap) {
  c.save()
  c.translate(x,y)
  c.scale(z,z)
  halo(c,0,0,62,'255,196,71',.57)
  wings(c,-1,flap)
  wings(c,1,flap)
  c.fillStyle='#b3623b'
  c.fillRect(-13,-8,26,18)
  c.fillStyle=light
  c.fillRect(-12,-8,24,16)
  line(c,'#cc8756',1.5,[-12,-8,0,2,12,-8])
  oval(c,'#be3725',0,1,3)
  c.restore()
}

export function shuttle(c,a,b,m,z,time,elapsed,ok) {
  const t=smooth(clamp((elapsed-.1)/(ok?1.35:.7)))*(ok?1:.5)
  const p=t<.5?sliding(a,m,2*t):sliding(b,m,2-2*t)
  const gain=ok?smooth(t/.1)*smooth((1-t)/.12):smooth(t/.12)
  if(gain<=0)return
  letter(c,p.x,p.y-(ok?0:15*z),gain*z,Math.cos(time*17))
}
