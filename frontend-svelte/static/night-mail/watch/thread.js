// On a single card these are its five sailing lights. In a book they are
// stops on the printed atlas. In a finished crossing the threads separate
// into the two paths the player actually sailed.
import { amber, clamp, halo, honey, lerp, line, oval, smooth, star } from '../ink.js'
import { skyRoute } from './tide.js'

const ice='86,234,255'
const ivory='#fff8d9'

export function signature(index,cards,route,play) {
  if(play?.finished)return [0,1].map(k=>play.course.map((p,i)=>[i/4,p[k]/2]))
  return [skyRoute(index,cards,route.pattern)]
}

function point(c,x,y,scale,tone,t) {
  halo(c,x,y,scale*5,tone,.54)
  star(c,x,y,scale*(1+.22*Math.sin(t*2.31+x)),ivory)
  oval(c,ivory,x,y,scale*.27)
}

export function traceLights(c,plan,paths,t,phase) {
  const power=smooth(phase/2.4)*smooth((24-phase)/6)
  if(power===0)return
  const {w,narrow,horizon:h}=plan
  const width=Math.min(w*(narrow?.54:.354),649)
  const height=Math.min(width*.39,narrow?83:120)
  const x=w*(narrow?.5:.411)-width*.5
  const y=Math.min(h*.27,143)-height/2
  // Route stars must also read against the bright day sky.
  const unit=clamp(width/390,.72,1.3)
  const large=paths[0].length>42
  c.save()
  c.globalAlpha=power
  halo(c,x+width/2,y+height*.5,width*.9,'8,28,73',.47,.61)
  for (const [lane,vertices] of paths.entries()) {
    const tone=lane?ice:amber
    const a=lane?'#99fff4':honey
    const p=vertices.map(([u,v])=>[x+u*width,y+height*v+Math.sin(u*Math.PI)*-17])
    const step=clamp((phase-1.1)/7.3)*(p.length-1)
    const n=Math.floor(step)
    const d=step-n
    const [sx,sy]=p[n],[ex,ey]=p[n+1]??p[n]
    const gx=lerp(sx,ex,d),gy=lerp(sy,ey,d)
    const segment=p.slice(0,n+1).flat()
    segment.push(gx,gy)
    const k=large?.76:2
    line(c,'#13305a91',k*2.36,segment)
    if(lane)c.setLineDash([4,5])
    line(c,a,k,segment)
    c.setLineDash([])
    for(let i=0;i<=n;i++) {
      const [px,py]=p[i]
      if(large)oval(c,a,px,py,1.7*unit)
      else point(c,px,py,7*unit,tone,t)
    }
    if(large){point(c,p[0][0],p[0][1],7*unit,tone,t)}
    point(c,gx,gy,11*unit,tone,t)
    if(n<p.length-1) {
      for(let j=1;j<=10;j++) {
        const u=step-j*.018
        const k=Math.floor(u),f=u-k
        if(k<0)break
        const [a,b]=p[k],[z,g]=p[k+1]
        oval(c,ivory,lerp(a,z,f),lerp(b,g,f),3.4*(1-j*.074)*unit)
      }
    }
  }
  c.restore()
}
