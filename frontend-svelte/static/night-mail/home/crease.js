import { order } from './fold.js'
import { clamp, line, oval, smooth as ease } from '../ink.js'

const amber='#ffcd7b', sea='#7be0ce', ivory='#fff2d7', night='#0c1c33', cherry='#b33729'

// The folded sheet shown on a table, units in finished page widths.
// In the local frame x runs along the cut, y down the page, z toward you.
// Before the cut there are eight panels. After it, the two rims of the
// slit become two paths from the left end of the cut to its right end.
const h=17/11, pi=Math.PI, co=Math.cos, si=Math.sin

// First fold a grid. Bring the ends together only once the slit is on
// top. At a full press, four double-sided wings share one vertical spine.
export function paperScene(t) {
  const q=(a,b)=>ease((t-a)/(b-a))
  const faces=Array()
  function tile(num,o,r,d) {
    faces.push({num,o,r,d})
  }
  // Time in seconds. Each crease has one angle shared by both ends.
  const a=q(2.6,4.2)-q(4.8,6.25)+q(28.7,31.6)
  const b=q(7.3,8.65)-q(9.6,10.85)+q(16.4,18.3)-q(23,25.25)
  const flaps=q(12.1,13.45)-q(14.2,15.55)
  function base(x,y) {
    let z=0
    if(y<0){ z=y*si(a*pi);y*=co(a*pi) }
    if(x<0&&b){ z=x*si(b*pi);x*=co(b*pi) }
    if(Math.abs(x)>1&&flaps) {
      const s=Math.sign(x),extra=Math.abs(x)-1
      z=-extra*si(flaps*pi)
      x=s*(1+extra*co(flaps*pi))
    }
    return [x,y,z]
  }
  const join=q(34.1,39.65)
  const pinch=q(42.55,46.05)
  const tip=q(46.2,49.5)
  const roll=q(50.4,52.65)-q(54.45,56.5)
  if(t<31.6){
    for(let i=0;i<4;i++){
      const x=i-2
      tile(order[i+4],base(x,0),base(x+1,0),base(x,h))
      tile(order[i],base(x+1,0),base(x,0),base(x+1,-h))
    }
  }else{
    const c=co(join*pi/2), z=si(join*pi/2)
    const spread=pi/2*(1-pinch)+.028*pinch
    // Opposite short edges travel along x. The cut edges open along z.
    function wing(i,n,reverse){
      const hit=i===2? -c:c
      const anchor=[hit,0,0]
      const angle=-i*spread-3*pi/4*pinch
      const end=i%2===0?[hit+co(angle),0,si(angle)]:[z*co(angle),0,z*si(angle)]
      const from=i%2===1?[i===3?-c:c,0,0]:anchor
      const to=i%2===1?[i===3?c:-c,0,0]:anchor
      const o=reverse?end:from,r=reverse?to:end
      tile(n,o,r,[o[0],h,o[2]])
    }
    for(let i=0;i<4;i++){
      wing(i,2*i+1,false)
      wing(i,2*i+2,true)
    }
  }
  const pitch=.09*(q(2,3)-q(5.6,6.5))+.18*(q(7,8)-q(10.3,11.2))+.15*(q(11.9,13)-q(15.1,16))+
    .16*(q(16,17.8)-q(18,19.25))+1.18*q(30.4,36.2)-.22*q(37.35,39.6)+.54*q(40,41.45)-.54*q(44.2,46)-.92*tip
  const yaw=-.12*(q(7,8)-q(10,11))-.12*(q(16,17.2)-q(17.4,18.7))+
    .55*q(35,39.65)-.55*q(40,41.45)+pi*.75*tip+roll*pi
  const spin=q(29,31.6)
  const across=q(17.25,19.25)-q(22.65,24.55)
  const scale=162+13*across+77*join+88*tip
  function project([x,y,z]){
    x-=across
    y-=spin*h*.5
    if(tip){
      const r=.5*tip
      x-=r*co(-.75*pi)
      z-=r*si(-.75*pi)
    }
    const u=x*co(yaw)-z*si(yaw),l=z*co(yaw)+x*si(yaw)
    return [u*scale,(y*co(pitch)+l*si(pitch))*scale,l*co(pitch)-y*si(pitch)]
  }
  return {faces,base,project,scale,cut:q(20,22),join}
}


// All drawings use a parallel projection. All panels are rigid. Even the
// narrowest opening uses the exact four paper edges rather than a dissolve.
function drawPaper(c,t,images,scene) {
  const {faces,project,scale,base,cut,join}=scene
  const panels=faces.map(({num,o,r,d})=>{
    const [x,y,z]=project(o), [x1,y1,z1]=project(r), [x2,y2,z2]=project(d)
    const a=x1-x,b=y1-y,g=x2-x,l=y2-y,face=(a*l-b*g)/(scale*scale*h)
    const zv=(z1+z2)/2
    return {num,face,zv,x,y,a,b,g,l}
  })
  panels.sort((u,v)=>(Math.abs(u.zv-v.zv)>1e-5?u.zv-v.zv:u.face-v.face))
  const top=t>=31.6
  /** @param {number[]} [dash] */
  function edge(points,st,width,dash=[]){
    c.save()
    c.beginPath()
    for(const [i,[x,y]] of points.entries())i===0?c.moveTo(x,y):c.lineTo(x,y)
    c.setLineDash(dash)
    c.lineWidth=width;c.strokeStyle=st;c.stroke()
    c.restore()
  }
  function poly(points,fill) {
    c.beginPath();c.moveTo(...points[0])
    for(const [x,y] of points.slice(1))c.lineTo(x,y)
    c.closePath();c.fillStyle=fill;c.fill()
  }
  function corners(f){
    const {x,y,a,b,g,l}=f
    return [[x,y],[x+a,y+b],[x+a+g,y+b+l],[x+g,y+l],[x,y]]
  }
  c.save()
  for(const f of panels) {
    // The outer wings and the closed cross have paper on both sides.
    // Suppress the hidden reverse face when two surfaces coincide.
    if(Math.abs(f.face)<.00003)continue
    if(top&&f.face<0&&(join===1||[1,2,5,6].includes(f.num)))continue
    const {num,face,x,y,a,b,g,l}=f
    const outline=corners(f)
    if(face>0){
      c.save()
      c.transform(a,b,g,l,x,y)
      c.drawImage(images[num-1],0,0,1,1)
      const shade=clamp((1-face)*.5+(b<0 ? .03 : 0),0,.46)
      c.fillStyle='rgba(4,24,49,'+shade+')'
      c.fillRect(0,0,1,1)
      const e=c.createLinearGradient(0,0,1,0)
      const dark=(num%2===0?'#462A0C3E':'#462A0C16')
      e.addColorStop(0,'#42321A2B')
      e.addColorStop(.045,'#352A1700')
      e.addColorStop(.95,'#38251200')
      e.addColorStop(1,dark)
      c.fillStyle=e;c.fillRect(0,0,1,1)
      c.restore()
    }else poly(outline,face<-.4?'#DBC9A3':'#AC9970')
    edge(outline,'#beae92',1.1)
  }
  c.restore()
  if(t<28.7){
    const p=(x,y)=>project(base(x,y))
    if(t>=20&&t<23||t>=25.25&&t<28.7){
      const start=t<23?0:-1
      edge([p(start,0),p(cut,0)],'#192334',5.6)
    }
    if(t<20||t>=23&&t<25.25) {
      edge([p(0,0),p(1,0)],'#AE3426',2.2,[5,4])
      if((t<7.3||t>=10.85)&&t<16.4)edge([p(-1,0),p(0,0)],'#AE3426',2.2,[5,4])
    }
  }
  if(t>=31.6&&t<40){
    const shape=[7,8,3,4,7].map(n=>{
      const f=panels.find(p=>p.num===n)
      return [f.x,f.y]
    })
    edge(shape,'#60371c',5)
    edge(shape,'#ffc46e',3)
  }
  return panels
}


function pointers(c,u,panels,scene) {
  const {project,base,cut}=scene
  const pt=(x,y)=>project(base(x,y)).slice(0,2)
  function fade(a,b,edge=.27){return ease((u-a)/edge)*ease((b-u)/edge)}
  function tack(a,b,alpha){
    if(!alpha)return
    c.save()
    c.globalAlpha=alpha
    line(c,'#fff5cb',6,[...a,...b])
    c.setLineDash([7,6])
    line(c,'#157872',4,[...a,...b])
    c.restore()
  }
  function arrow(alpha,[x,y],angle,len=60) {
    if(!alpha)return
    c.save()
    c.translate(x,y)
    c.rotate(angle)
    c.globalAlpha=alpha
    c.lineCap='round';c.lineJoin='round'
    c.translate(-8*si(u*6.2),0)
    for(const [w,col] of [[12,'#062837'],[5,sea]]){
      line(c,col,w,[0,0,-len,0])
      line(c,col,w,[-16,-15,0,0,-16,15])
    }
    c.restore()
  }
  if(u<31.6){
    const wa=fade(1.85,4.8),wb=fade(6.45,9.08),wc=fade(11.15,13.9),wd=fade(15.91,18.7),we=fade(28.29,30.8)
    if(wa||we){
      tack(pt(-2,0),pt(2,0),wa+we)
      arrow(wa+we,pt(-2.21,0),pi/2,82)
      arrow(wa+we,pt(2.21,0),pi/2,82)
    }
    if(wb||wd){
      tack(pt(0,-h),pt(0,h),wb+wd)
      arrow(wb+wd,pt(0,-h-.19),0,82)
      arrow(wb+wd,pt(0,h+.19),0,82)
    }
    if(wc){
      for(const k of [-1,1]){
        tack(pt(k,-h),pt(k,h),wc)
        for(const s of [-1,1])arrow(wc,pt(k,s*(h+.19)),k===1?pi:0)
      }
    }
    if(u>18.9&&u<22.94){
      const reveal=fade(18.9,22.94)
      c.save()
      c.globalAlpha=reveal
      const [x,y]=pt(0,0),[end]=pt(1,0)
      if(u<22){
        c.save();c.setLineDash([8,5])
        line(c,cherry,4.8,[x+cut*(end-x),y,end,y]);c.restore()
      }
      oval(c,'#941712',end,y,8)
      oval(c,ivory,end,y,4.6)
      const d=5*(1-co(5*cut*pi*2))*Math.sin(cut*pi)
      const right=x+cut*(end-x)-72-28*(1-ease((u-19.1)/.8))
      c.translate(right,y)
      c.lineCap='round'
      for(const k of [-1,1]){
        c.save();c.rotate(k*(.024+d*.015))
        line(c,'#112331',9,[-47,0,68,0])
        line(c,'#bad4d8',5,[-13,0,66,0])
        line(c,'#ffcf7a',5,[-45,-k*12,-25,0,-14,0])
        for(const [col,w] of [['#161b2d',9],['#fbb956',5]]){
          c.beginPath();c.ellipse(-48,-k*14,14,12,0,0,2*pi);c.strokeStyle=col;c.lineWidth=w;c.stroke()
        }
        c.restore()
      }
      oval(c,'#122035',0,0,8)
      oval(c,'#ffce7c',0,0,5)
      c.restore()
    }
    if(u>=25.15&&u<28.35){
      const alpha=fade(25.15,28.35)
      for(const k of [-1,1]){
        const [x,y]=pt(k,0)
        c.save();c.globalAlpha=alpha
        oval(c,cherry,x,y,9);oval(c,ivory,x,y,5)
        c.restore()
      }
    }
  }else if(u<40.8){
    const a=fade(32.7,40.7)
    for(const [num,l,k] of [[6,0,-1],[1,1,1]]){
      const p=panels.find(f=>f.num===num)
      const x=p.x+p.a*l,y=p.y+p.b*l+p.l*.5
      const dx=p.a,dy=p.b,r=Math.hypot(dx,dy)
      arrow(a,[x+22*dx/r*k,y+dy/r*k*22],Math.atan2(dy,dx)+(k<0?0:pi),42)
    }
  }else if(u<45.8){
    // Look straight down the spine. The page numbers sit beside the actual
    // two faces of each wing. Keep each pair in the empty space it will close.
    const alpha=fade(41,44.1,.55)
    if(!alpha)return
    c.save()
    c.globalAlpha=alpha
    const arms=[1,3,5,7].map(num=>panels.find(f=>f.num===num))
    for(const arm of arms){
      const x=arm.x+arm.g*.5,y=arm.y+arm.l*.5
      c.lineCap='round'
      line(c,'#102034',12,[x,y,x+arm.a,y+arm.b])
      line(c,ivory,6,[x,y,x+arm.a,y+arm.b])
    }
    oval(c,ivory,0,0,7)
    const shades=[ivory,amber,sea,'#ff9c8b',ivory]
    for(const [i,f] of arms.entries()){
      const r=Math.atan2(f.b,f.a)
      for(const j of [-1,1]) {
        const w=i+(j<0?1:0),x=201*co(r+j*.249),y=201*si(r+j*.249)
        oval(c,night,x,y,30);oval(c,shades[w],x,y,27)
        c.textAlign='center'
        c.textBaseline='middle'
        c.font='bold 32px Georgia, serif'
        c.fillStyle=night
        c.fillText(String(f.num+(j<0?1:0)),x,y+1)
      }
    }
    for(let i=1;i<4;i++){
      const e=arms[i-1],f=arms[i]
      const b=Math.atan2(e.b,e.a)-.425,a=Math.atan2(f.b,f.a)+.425
      if((b-a+pi*2)%(pi*2)>.9)continue
      c.beginPath();c.arc(0,0,201,a,b)
      c.strokeStyle=shades[i];c.lineWidth=3.8;c.setLineDash([5,4]);c.stroke()
    }
    c.restore()
  }
}


// A single frame can also be drawn directly from a paused seek.
export function picture(c,t,pages) {
  const scene=paperScene(t)
  c.clearRect(0,0,848,666)
  c.save()
  c.translate(424,333)
  c.scale(.966,.966)
  const panels=drawPaper(c,t,pages,scene)
  pointers(c,t,panels,scene)
  c.restore()
}
