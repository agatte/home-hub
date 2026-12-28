// The far shore and all of its swimmers are imaginary. A card chooses the
// visitor, the colour trace or the rhythm. Local hours turn the painted sky.
import { fir, halo, honey, ink, lamp, lerp, line, mod, oval, paper, random, rect, shape, star, wash } from '../ink.js'
import { grain, moon } from '../sky.js'
import { shores } from '../ferry/shore.js'
import { colours } from './tide.js'

const pearl='#fff8d6'
function summit(c,w,h,r,layer,col) {
  // Subdivide each ridge at random instead of repeating a fixed tile.
  const edge=[]
  function fold(x,y,a,b,k){
    if(a-x<3){edge.push(x,y);return}
    const f=r(.37,.63)
    const p=lerp(x,a,f),q=lerp(y,b,f)+r(-1,1)*k
    fold(x,y,p,q,k*.6)
    fold(p,q,a,b,k*.6)
  }
  const n=Math.max(4,Math.ceil(w/120))
  const fall=u=>.28+Math.pow(Math.abs(2*u-1),1.4)
  const climb=i=>h-(.95-layer*.25)*r(114,216)*fall(i/n)
  let b=climb(0)
  for(let i=1;i<=n;i++) {
    const a=b
    b=climb(i)
    fold((i-1)*w/n,a,i*w/n,b,layer===0?32:15)
  }
  edge.push(w,b,w,h,0,h)
  shape(c,col,edge)
  if(layer===2) {
    for(let k=0;k<edge.length-6;k+=6) {
      if(r()<.68)fir(c,r,edge[k],edge[k+1]+4,r(6,24),col)
    }
  }
}

function cloud(c,x,y,length,r,night) {
  const n=39, crest=[]
  c.save()
  c.globalAlpha=lerp(.47,.17,night)
  for(let i=0;i<=n;i++){
    const u=i/n, h=length*.071*Math.sin(Math.PI*u)
    const a=x+length*u
    const b=y-h*(.51+.24*Math.sin(i*.44)+r(.05,.24))
    crest.push(a,b)
    if(i>4&&i<32)oval(c,'#ffdbb258',a,b+r(2,5),h*r(1.2,1.8),h*r(.18,.61))
  }
  shape(c,wash(c,y-length*.063,y,'#ffeece00','#ffb484'),[...crest,x+length*.68,y+2,x+length*.35,y+3])
  line(c,pearl,.8,[x+length*.24,y+2,x+length*.67,y+2])
  for(let i=0;i<7;i++)rect(c,'#ffcfab71',x+r(.08,.74)*length,y+r(4,12),r(.05,.22)*length,r(.45,1.7))
  c.restore()
}

function paintSky(c,plan,r,hour,scheme) {
  const { w, horizon:h, narrow }=plan
  const {top,sky,cloud:mist,line:edge,night,far,sea}=scheme
  const u=mod(hour-6,12)/12
  const day=hour>=6 && hour<18
  // A single disc crosses the window in twelve hours and sets behind the ridge.
  const x=w*(.19+u*(narrow?.61:.448))
  const y=h*(.92-.566*Math.sin(Math.PI*u))
  const z=Math.min(1.25,w/835+.24)
  rect(c,wash(c,0,h,top,sky,mist,edge),0,0,w,h+1)
  halo(c,x,y,462*z,'255,142,72',.62-.37*night,1)
  halo(c,x,y,152*z,'255,201,106',.86-.49*night)
  const stars=[]
  c.globalAlpha=night
  for(let i=0;i<w*1.4;i++) {
    const px=r(0,w),py=r(0,h*.81),size=r(.29,1.41)
    if((px-x)**2+(py-y)**2<(51*z)**2)continue
    if(i%51===0)stars.push([px,py,r(2,5.7)])
    else rect(c,i%4?'#fff2e3a5':'#55caff7c',px,py,size,size)
  }
  c.globalAlpha=1
  if(day){
    oval(c,wash(c,y-46*z,y+46*z,'#fffce0','#ffdb7b'),x,y,46*z)
    halo(c,x,y,118*z,'255,242,168',.61)
  }else c.drawImage(moon(),x-140*z,y-140*z,280*z,280*z)
  for(let j=0;j<14;j++)cloud(c,r(-280,w-60),r(h*.27,h*.93),r(109,504),r,night)
  summit(c,w,h,r,0,wash(c,h-200,h,far,mist))
  summit(c,w,h,r,1,wash(c,h-150,h,far,sea))
  summit(c,w,h,r,2,wash(c,h-96,h,sea,ink))
  // The last lights on the headland.
  for(let j=0;j<78;j++){
    const a=r(0,w), b=h-r(2,12)
    rect(c,ink,a-6,b-6,r(7,14),14)
    shape(c,far,[a-8,b-6,a,b-13,a+7,b-6])
    if(r()<.23+.72*night)lamp(c,a,b-3,r(.5,1.45))
  }
  return {x,stars}
}

// A ribbon is built once per frame and feathered in six broad passes.
// A trace reuses the eight magnetometer samples on the postmark.
function northern(c,plan,t,scheme,reading,energy) {
  const {w,horizon:h}=plan
  const trace=reading.kind==='sun'?reading.trace:null
  const height=h*(.34-.045*Math.sin(t*.126))
  const alpha=trace ? .43+.23*energy : (scheme.night**3)*(.24+.18*energy)
  if(alpha<.005)return
  c.save()
  for(let j=0;j<2;j++) {
    const points=[]
    for(let i=-1;i<=66;i++) {
      const u=i/64
      const n=Math.max(0,Math.min(6.99,7*u)), k=Math.floor(n)
      const bias=trace?lerp(trace[k],trace[k+1],n-k)*.87:0
      const y=height+55*j+33*Math.sin(u*7+t*.23+j)+19*Math.cos(u*4-t*.39)
        +7*Math.sin(u*19+t*.41)-bias
      points.push(u*w,y)
    }
    for (const a of [1,.58,.34,.18,.08,.027]) {
      const d=a*(87+21*Math.sin(t*.27))
      const back=[]
      for(let i=points.length-2;i>=0;i-=2){
        back.push(points[i]+a*43,points[i+1]-d*(1+.22*Math.sin(i*.23+t*.44)))
      }
      c.globalAlpha=alpha*.192
      shape(c,j?'#f5bcff':'#7fffee',[...points,...back])
    }
    c.globalAlpha=alpha
    line(c,j?'#e791f0':'#a1ffed',1.15,points)
  }
  c.restore()
}

function reflections(c,src,plan,t,scheme,x,lights) {
  const {w,horizon:h,sill}=plan, high=sill-h+12
  rect(c,wash(c,h,sill,scheme.far,scheme.sea,'#081531'),0,h,w,high)
  const py=src.height/h
  c.save()
  c.translate(0,h)
  c.scale(1,-1)
  for(let j=0;j<high;){
    const u=j/high
    const q=1.55+u*3.24
    const dx=Math.sin(j*4.36+t*.75)*u*22+Math.sin(j*.61-t*1.3)*5
    c.globalAlpha=.83-u*.67
    c.drawImage(src,0,(h-1.36*j-q*1.7-1)*py,src.width,(q*1.7+.8)*py,dx,-j-q,w,q+.54)
    j+=q
  }
  c.restore()
  c.save()
  for(let i=0;i<190;i++){
    const a=i/190
    const v=Math.sin(i*18.94+t*1.47)
    c.globalAlpha=(.48+.41*v)*(1-a*.6)
    const d=3+11*a
    rect(c,i%3?pearl:'#ffc582',x+Math.cos(t*.92+i*16)*(a*76+8)-d,h+a*high,d*2,1.22+a)
    c.globalAlpha*=.55
    rect(c,'#c4f1ff',mod(i*244.16+v*7,w),h+a*high,8+32*a,1.4)
  }
  for (const [a,b] of lights){
    c.globalAlpha=.72
    for(let j=0;j<21;j++) {
      const u=j/21
      line(c,j%3?honey:'#ff8734',1.3,[a-2-7*u+Math.sin(t+j)*12*u,h+7+u*97*b,a+4+7*u,h+7+u*97*b])
    }
  }
  c.restore()
}

// Repaint the sky only on a change of card, size or five-minute colour.
export function scenery(plan,ratio,reading,seed,hour) {
  const { w,horizon:h }=plan
  const r=random(seed+5237), scheme=colours(hour)
  const sky=paper(w,h,ratio), village=paper(w,h,ratio), inlet=paper(w,h,ratio)
  const view=paintSky(sky,plan,r,hour,scheme)
  const coast=shores(w,Math.min(w/916,.907),seed)
  village.translate(0,h)
  coast.draw(village)
  rect(sky,sky.createPattern(grain(),'repeat'),0,0,w,h)
  return function(c,t,energy,passer,phase) {
    inlet.drawImage(sky.canvas,0,0,w,h)
    northern(inlet,plan,t,scheme,reading,energy)
    for(const [x,y,radius] of view.stars) {
      inlet.globalAlpha=scheme.night
      star(inlet,x,y,radius*(.68+.32*Math.cos(t*1.35+y)),pearl)
    }
    inlet.globalAlpha=1
    inlet.save()
    inlet.translate(0,h)
    passer(inlet,plan,t,phase)
    inlet.restore()
    inlet.drawImage(village.canvas,0,0,w,h)
    inlet.save()
    inlet.translate(0,h)
    coast.animate(inlet,t,1+energy,1+energy)
    inlet.restore()
    c.drawImage(inlet.canvas,0,0,w,h)
    reflections(c,inlet.canvas,plan,t,scheme,view.x,coast.lights)
  }
}
