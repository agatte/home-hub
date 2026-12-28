import { TAU, clamp, halo, lerp, line, mod, oval, path, random, rect, smooth, star, wash } from '../ink.js'
import { paw } from '../album/press.js'
import { drawWhale } from '../flight/sky-whale.js'
import { basePose, boarding, symbols, sealInk } from './cargo.js'
import { at } from './harbor.js'

const lamp='#ffefb0', gold='#ffbd4a', blue='#112541'
const {cos,sin}=Math

// chart.gz supplies the same little Census outlines as the map. Some
// outlines are made up of many pieces, including Alaska's islands.
export function moonCut(outline) {
  let x1=Infinity, x2=-Infinity, y1=Infinity, y2=-Infinity
  for(const m of outline.matchAll(/(\d+),(\d+)/g)){
    const x=Number(m[1]), y=Number(m[2])
    x1=Math.min(x1,x); x2=Math.max(x2,x)
    y1=Math.min(y1,y); y2=Math.max(y2,y)
  }
  const span=Math.hypot(x2-x1,y2-y1)
  if(!Number.isFinite(span) || span<1)return null
  const region=new Path2D(outline)
  return (c,L,phase,reveal)=>{
    const r=L.r*(phase==='night'?.73:1)
    const y=Math.min(L.sunY,L.railY-74*L.railScale-.63*r)
    at(c,L.sunX,y,(1.46*r/span)*reveal,.18*(1-reveal),()=>{
      c.translate(-(x1+x2)/2,-(y1+y2)/2)
      c.lineWidth=.026*span
      c.strokeStyle='#fff7b9'
      c.stroke(region)
      c.fillStyle=phase==='night'?'#124556':'#aa4129'
      c.fill(region)
    })
  }
}

function envelope(c,t) {
  halo(c,0,0,105,'255,207,55',.7)
  for(let d=-1;d<=1;d+=2) {
    c.save()
    c.scale(d,1)
    c.translate(19,2)
    c.rotate(.45*sin(19*t)-.35)
    path(c,'M0 -7Q29 -4 54 -25C56 -12 52 -4 45 -2Q50 0 46 5Q41 11 30 12Q24 23 0 13Z',
      lamp,blue,3.5)
    path(c,'M5 1Q31 1 46 -8M3 9Q29 10 41 2',null,'#ca7236',2)
    c.restore()
  }
  rect(c,blue,-38,-26,76,53)
  rect(c,wash(c,-24,20,'#fffde5','#ffebad','#edaa55'),-35,-22,70,45)
  line(c,'#be5926',2.4,[-35,20,0,-4,35,20])
  path(c,'M-35 -22L0 4L35 -22','#fffada',blue,2.8)
  oval(c,'#ad2821',0,2,13)
  paw(c,0,1,.31,lamp)
}

// The letter leaves the selected crate after the cat's paws touch down.
export function mail(c,L,t,bags,key,elapsed) {
  const time=(elapsed-.85)/1.42
  if(time<=0 || time>1.45)return
  const {x,y,s}=basePose(L,t,bags,null,1)
  const seat=boarding(bags)
  const x0=x+seat.x*s,y0=y+seat.y*s
  const [tx,ty]=L.anchors[key]
  const lift=Math.max(L.h*.17,(ty-y0)*.5+95)
  const place=u=>[lerp(x0,tx,u),lerp(y0,ty,u)-4*lift*u*(1-u)]
  for(let i=0;i<30;i++){
    const u=smooth(time-i/97)
    if(u<=0 || u>=1)continue
    const [a,b]=place(u)
    const r=(1-i/30)*s
    oval(c,'#dd5c11',a,b,4*r)
    oval(c,lamp,a,b,3*r)
    if(i%5===2)star(c,a+8*cos(i),b+9*sin(i*7),13*r,lamp)
  }
  const u=smooth(time)
  if(u<1){
    const [a,b]=place(u)
    const amount=smooth(time*6)*smooth((1-time)*5)
    at(c,a,b,s*amount*(1+1.01*sin(Math.PI*u)),.25*cos(8*u),()=>envelope(c,t))
  } else {
    const v=smooth((time-1)/.45)
    halo(c,tx,ty,139*s,'255,192,69',.88*(1-v))
    for(let i=0;i<11;i++){
      const a=TAU*i/11
      star(c,tx+110*v*s*cos(a),ty+110*v*s*sin(a),13*s*(1-v),lamp)
    }
  }
}

function floatingLamp(c,x,y,r,t,i) {
  const tint=i%4===2?'103,255,231':'255,158,55'
  at(c,x,y,r,.07*sin(t*1.7+i),()=>{
    halo(c,0,0,92,tint,.61)
    const a=i%4===2?'#00a8a4':'#d3481e'
    path(c,'M-9 18Q-21 -7 -14 -21Q-11 -30 0 -29Q15 -29 16 -17Q19 -8 10 18Z',
      wash(c,-25,18,a,'#ffae45',lamp),blue,2.6)
    line(c,'#a04426',1.3,[-9,15,-8,-17,-4,-27])
    line(c,'#a04426',1.3,[8,15,9,-17,5,-27])
    oval(c,blue,0,17,11,3)
    oval(c,gold,0,15,8,2)
    halo(c,0,12,40,tint,.66)
    star(c,1,9,9,'#ffffea')
  })
}

// A lantern run takes one long breath. Leaving it at its midpoint
// gives reduced-motion players the entire tableau, including the whale.
export const keepsakeTime=7.25
export function procession(c,L,t,elapsed,seals,still) {
  const u=clamp((elapsed-2.2)/10)
  if(u===0 || u===1)return
  const {w,h,waterline}=L
  const rand=random(923)
  const s=Math.min(w/1860,h/1300)
  const v=smooth(u*6)*smooth((1-u)*6)
  const X=still?w*.571:lerp(-475*s,w+501*s,u)
  const Y=still?waterline*.308:waterline*(.37+.09*cos(TAU*u))-.027*h*sin(2*TAU*u)
  c.save()
  c.globalAlpha=v
  for(let i=0;i<51;i++){
    const p=mod(u*rand(.54,.93)+rand(),1)
    const x=(rand(.06,.92)+.04*sin(3*u+i))*w
    const y=waterline*(1-p*1.14)
    const a=rand(.13,.77)*L.stampScale
    floatingLamp(c,x,y,a,t,i)
    oval(c,i%4===2?'#affee8':'#ffdf86',x,waterline*(1.025+.082*p)+3*sin(i+t),11*a,2*a)
  }
  c.restore()
  if(!still)for(let i=0;i<6;i++) {
    const a=TAU*i/6
    const x=X-(495+i*114)*s
    if(x<-70)continue
    at(c,x,Y+(cos(a+2*t)*47+62)*s,s,.1*cos(t+a),()=>{
      halo(c,0,0,110,'255,192,89',.7)
      oval(c,blue,0,0,41)
      oval(c,gold,0,0,37)
      const key=seals[i].key
      oval(c,sealInk[key],0,0,32)
      c.scale(1.61,1.61)
      path(c,symbols[key],null,lamp,3)
    })
  }
  at(c,X,Y,s,-.04-.09*cos(TAU*u),()=>drawWhale(c,t))
}

export function docking(c,L,t,keys,hover) {
  for(const key of keys){
    const [x,y]=L.anchors[key]
    halo(c,x,y,92*L.stampScale,'255,187,65',.58)
    star(c,x,y,L.stampScale*(14+4*cos(1.72*t)),lamp)
  }
  if(hover) {
    const [x,y]=L.anchors[hover]
    at(c,x,y,Math.max(.75,L.stampScale),0,()=>{
      halo(c,0,0,110,'255,207,55',.68)
      oval(c,blue,0,0,38)
      oval(c,gold,0,0,35)
      oval(c,sealInk[hover],0,0,32)
      c.scale(1.5,1.5)
      path(c,symbols[hover],null,lamp,3)
    })
  }
}
