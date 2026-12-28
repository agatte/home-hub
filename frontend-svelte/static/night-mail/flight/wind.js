import { amber, clamp, halo, lerp, line, mod, oval, path, smooth, star, TAU, wash } from '../ink.js'
import { envelope } from './dispatch.js'
import { glide, launchY, lit, stars, thread } from './mail.js'

const ink='#071326', red='#cd3628', gold='#ffbe60', butter='#fff9d1', water='#67f5eb'
export function lineX(w,u) {return w*(.298+(.855-.298)*u)}

function brass(c,x,y,active,t) {
  c.save()
  c.translate(x,y)
  if(active)halo(c,0,0,135,amber,.67)
  const brass=wash(c,-44,44,'#b45829',gold,butter,'#e5792c','#954327')
  oval(c,ink,0,0,49)
  oval(c,brass,0,0,45)
  oval(c,ink,0,0,38)
  oval(c,active?red:'#16565f',0,0,32)
  for (const d of [-1,1]){
    path(c,'M-16 '+d*9+'L0 '+d*22+'L16 '+d*9,null,butter,6)
  }
  oval(c,ink,0,0,6)
  oval(c,butter,-1,-1,3.5)
  c.rotate(.4*Math.sin(t))
  for(let i=0;i<12;i++){
    c.rotate(TAU/12)
    oval(c,ink,0,-41,1.69)
  }
  c.restore()
}

function wish(c,x,y,on,t) {
  const col=on?water:gold
  c.save()
  c.translate(x,y)
  halo(c,0,0,on?121:99,on?'114,255,249':amber,on?.9:.66)
  const beat=1+.09*Math.sin(t*3.4)
  c.scale(beat,beat)
  if(on){
    star(c,0,0,39,ink)
    star(c,0,0,33,water)
    star(c,0,0,22,butter)
    star(c,21,-17,9,butter)
  }else{
    oval(c,ink,0,0,40)
    c.beginPath()
    c.arc(0,0,36,0,TAU)
    c.setLineDash([2,9])
    c.lineWidth=3
    c.strokeStyle=gold
    c.stroke()
    star(c,0,0,31,col)
    star(c,0,0,15,ink)
  }
  c.restore()
}

function paperBird(c,w,u,gust,t) {
  const x=lineX(w,u),y=thread(u,gust)
  const slope=(thread(u+.002,gust)-thread(u-.002,gust))/(lineX(w,.004)-lineX(w,0))
  c.save()
  c.translate(x,y)
  c.rotate(Math.atan(slope)*.43)
  const flap=Math.sin(t*12)
  for(const s of [-1,1]){
    c.save()
    c.scale(s,1)
    c.translate(21,3)
    c.rotate(-.3+.52*flap)
    path(c,'M0 0Q32 -39 67 -21Q53 -10 53 -8Q55 0 33 2Q35 14 7 12',butter,ink,2.8)
    path(c,'M6 5Q34 -7 52 -13M13 7L32 2',null,'#e49432',2.2)
    c.restore()
  }
  envelope(c,0,0,.83)
  c.restore()
}

export function express(c,w,t,r) {
  const sending=r.stage==='send'
  const u=sending?smooth(r.elapsed/glide):0
  const ready=lit(r), all=ready.every(Boolean)
  c.save()
  const points=[]
  for(let i=0;i<=108;i++){
    const p=lerp(u,1,i/108)
    points.push(lineX(w,p),thread(p,r.gust))
  }
  if(sending)c.globalAlpha*=1-smooth((u-.84)/.16)
  if(!sending)for(const x of [lineX(w,1/3),lineX(w,2/3)]){
    c.setLineDash([2,15])
    line(c,'#021426b2',6,[x,112,x,690])
    line(c,'#fff0af',2.4,[x,112,x,690])
    c.setLineDash([])
  }
  line(c,all?'#45ffdf75':'#ef701961',15,points)
  line(c,ink,8.2,points)
  line(c,all?water:gold,4.8,points)
  for(let i=0;i<15;i++){
    const k=mod(t*.16+i/15,1)
    if(k<u)continue
    const x=lineX(w,k),y=thread(k,r.gust)
    star(c,x,y,5.7,butter)
  }
  for(const [i,k] of stars.entries()){
    if(k<u)continue
    const x=lineX(w,k), y=thread(k,r.letter.goal)
    const at=thread(k,r.gust)
    if(!ready[i]){
      line(c,ink,3.5,[x,at,x,y])
      line(c,'#f09242',1.5,[x,at,x,y])
    }
    wish(c,x,y,ready[i],t+i*2)
  }
  if(sending){
    for(let i=1;i<31;i++){
      const k=u-i*.005
      if(k<=0)break
      const x=lineX(w,k),y=thread(k,r.gust)
      star(c,x,y+.51*i*Math.sin(2*i+t),12-i*.37,i%2?water:butter)
    }
    paperBird(c,w,u,r.gust,t)
  }else{
    for(const [i,y] of r.gust.entries()){
      brass(c,lineX(w,(i+1)/3),y,r.handle===i,t)
    }
    envelope(c,lineX(w,0),launchY,.63,-.16+.06*Math.cos(t*2.8))
  }
  c.restore()
}

export function handleAt(r,w,x,y) {
  let nearest=-1,best=114
  for(let i=0;i<2;i++){
    const dx=Math.abs(lineX(w,(i+1)/3)-x)
    const dist=Math.hypot(dx,r.gust[i]-y)
    if(dist<best){
      best=dist
      nearest=i
    }
  }
  return nearest
}
