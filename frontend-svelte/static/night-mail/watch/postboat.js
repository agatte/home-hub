import { amber, clamp, halo, honey, ink, lamp, lerp, line, oval, path, rect, shape, smooth, star, wash } from '../ink.js'
import { skyWhale } from '../ferry/encounters.js'

const ivory='#fff2d3'
const coral='#dd5136'
const cool='140,247,255'

function gannet(c,t) {
  // The lantern swings low enough to light the letters behind the flukes.
  const f=Math.cos(t*1.6)
  const x=315*f
  const d=c.createLinearGradient(0,-132,x,-140)
  d.addColorStop(0,'#fff4a8ad')
  d.addColorStop(1,'#ffe9a000')
  shape(c,d,[0,-153,x,-254,x,-119,0,-143])
  c.save()
  c.translate(-95,-4)
  const wire=[]
  for(let j=0;j<=8;j++){
    const x=j*20, y=-19-58*(1-j/8)**3-41*(j/8)**3
    wire.push(x,y)
  }
  line(c,ink,3,wire)
  for(let i=0;i<wire.length;i+=2)lamp(c,wire[i],wire[i+1],2)
  c.restore()
  line(c,ink,4,[-95,7,-95,-83])
  lamp(c,-95,-84,3)
  // Airmail bunting.
  for(let j=0;j<3;j++){
    const y=-78+j*16
    const d=3*Math.sin(t*3+j)
    shape(c,[coral,honey,'#67c7d7'][j],[-93,y,-64,y+7+d,-93,y+14])
  }
  line(c,ink,3,[65,6,65,-62])
  lamp(c,65,-65,2.4)
  path(c,'M-118 6Q-70 -28 17 -11Q49 -2 90 35L57 43L-121 18Z',ink,'#ffb84c',2)
  path(c,'M-119 -5H-19V25H-119Z','#90422e',ink,3)
  path(c,'M-125 -4L-106 -31H-52L-19 -3Z',wash(c,-32,-4,'#ff9a4f','#bb342b','#491f30'),ink,3)
  for(let i=0;i<5;i++){
    rect(c,ink,-113+i*18,2,14,17)
    rect(c,i===1?'#ec7a28':honey,-111+i*18,4,10,13)
  }
  // Short white tower with a broad vermilion stripe.
  path(c,'M-18 -125H17L34 29H-37Z',wash(c,-115,-4,'#fffadc','#ffc477','#eb7b4c'),ink,3.5)
  shape(c,coral,[-23,-84,20,-84,25,-52,-26,-52])
  shape(c,'#67244077',[3,-124,16,-124,34,27,15,25])
  rect(c,ink,-9,-35,10,18)
  rect(c,honey,-7,-33,6,14)
  path(c,'M-28 -124H27V-130H-28Z M-20 -132V-168H18V-132Z',ink,ink,3)
  rect(c,'#ffd960',-16,-164,30,30)
  line(c,'#86362e',2,[-8,-163,-8,-133])
  path(c,'M-28 -166L-3 -189L24 -166Z',coral,ink,3.7)
  line(c,ink,3,[-3,-188,-3,-202])
  lamp(c,-3,-204,3.5)
  halo(c,-1,-149,98,amber,.99)
  halo(c,-1,-149,38,'255,248,189',.9)
  star(c,-1,-149,14,ivory)
}

// Two knocks on the clock. The five lamp positions belong to the same
// postmark as the boat puzzle. Everything here is illustrated in memory.
export function nightFlight(c,plan,pattern,t,elapsed) {
  const {w,narrow,horizon}=plan
  const u=clamp(elapsed/18)
  const k=smooth(u*6)*smooth((1-u)*6)
  if(!k)return
  const z=Math.min(.88,w/(narrow?960:1780),horizon/563)
  const stage=lerp(w/2,Math.min(w*.386,w/2-120),smooth((w-650)/580))
  const x=u<.5 ? lerp(w+360*z,stage,smooth(u*2)) : lerp(stage,-400*z,smooth((u-.5)*2))
  const y=horizon*(.62+.07*Math.cos(2*Math.PI*u)) + 45*z + 9*Math.sin(t*1.3)
  c.save()
  c.globalAlpha=k
  // The clear blue outside briefly turns into open sky.
  rect(c,wash(c,0,plan.sill,'#031938ed','#103b69df','#3cbcb72b','#06305245'),0,0,w,plan.sill)
  halo(c,x,y,581*z,'105,235,255',.65,.6)
  for(let i=0;i<100;i++){
    const f=(i/100+t*.115)%1
    const h=Math.cos(i*49.71)
    const a=x+(121+851*f)*z,b=y+(19+129*Math.sin(f*3.3)*h)*z
    const r=z*(1-f)*(4+3*Math.cos(i*47+t*1.5))
    if(a<w && a>0){
      halo(c,a,b,6*r,cool,.4)
      star(c,a,b,r,ivory)
    }
  }
  // Bright seams of cloud behind the mail carrier.
  c.save()
  c.translate(x,y)
  c.scale(z,z)
  c.rotate(-.221+.043*Math.cos(t*1.08)-.11*Math.sin(2*u*Math.PI))
  c.save()
  c.translate(-42,-79)
  c.rotate(.264)
  gannet(c,t)
  c.restore()
  skyWhale(c,t,pattern)
  c.restore()
  const f=elapsed*.44
  for(let i=0;i<7;i++){
    const u=(i*.152+f*.29)%1
    const a=x+z*(250+510*u)
    if(a>w || a<0)continue
    c.save()
    c.translate(a,y+z*(33+71*Math.sin(t+i*17)))
    c.rotate(Math.sin(t*2.3+i*4.1)*.48)
    c.scale(z*(1-u*.6),z*(1-u*.6))
    rect(c,ivory,-14,-9,28,18)
    line(c,'#873a28',1.7,[-14,-9,0,2,14,-9])
    oval(c,coral,0,1,2.9)
    c.restore()
  }
  c.restore()
}
