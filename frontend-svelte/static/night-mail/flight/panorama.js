import { amber, clamp, halo, lerp, smooth, star } from '../ink.js'
import { receivingTower } from './aerodrome.js'
import { airship } from './airship.js'
import { dispatch, onCover } from './dispatch.js'
import { distance, dockY, launchY } from './mail.js'
import { countryView } from './valley.js'
import { visitors } from './visitors.js'
import { express, lineX } from './wind.js'

export const aspect=w=>Math.round(clamp(w,920,2070))

export function scenery(density=1) {
  const ship=airship(density)
  const tower=receivingTower(density,520)
  return {ship,tower}
}

// Currents affect the hull visually. The brass hook uses the exact spool
// length for each action, independently of the display refresh rate.
export function panorama(w,z,from,to,cells,card,seed,props=scenery(z)){
  const land=countryView(w,z,from,to,cells,card,seed)
  const guest=visitors(seed)
  const pose={height:1,winch:0}

  return (c,t,r,still=false,dt=0)=>{
    const arriving=r.stage==='arrival'
    if(still){
      t=arriving?3.88:2.817
      if(arriving)r={...r,elapsed:5.2}
    }
    const a=arriving?r.elapsed:0
    const joy=clamp(a/1.3)
    const s=still||!dt?1:1-Math.exp(-dt*16)
    pose.height=lerp(pose.height,r.height,s)
    pose.winch=lerp(pose.winch,r.winch,s)
    c.save()
    c.lineJoin=c.lineCap='round'
    land(c,t,distance(r),smooth((a-.6)/2.6))
    const final=r.stage==='exchange'&&r.mail.length===4
    const close=final?smooth((r.elapsed-.76)/.49):0
    const drift=smooth((a-.12)/1.81)
    const k=clamp(w*.3/800,.342,.692)*(1-.07*drift)
    const dock={x:lineX(w,0)-327*k+drift*.026*w,
      y:launchY-74*k+drift*(261+9*Math.sin(t)),k}
    if(r.stage==='cover'){
      const cover=onCover(w,t)
      c.translate(cover.x,cover.y)
      c.rotate(cover.turn)
      c.scale(cover.k,cover.k)
      props.ship(c,t)
    }else if(r.stage==='approach'||r.stage==='exchange') {
      dispatch(c,w,t,r,pose,props.ship,still,dock,close)
    }else{
      if(arriving)guest(c,w,t,r)
      c.save()
      c.translate(dock.x,dock.y)
      c.rotate(-.092*drift)
      c.scale(k,k)
      props.ship(c,t,{wind:.32,lamp:1})
      c.restore()
    }
    if(r.stage==='wind'||r.stage==='send'||arriving||final) {
      const cx=lineX(w,1)
      const scale=clamp(w/1388,.72,1.16)
      c.save()
      c.translate(cx,final?lerp(1050,dockY,close):dockY)
      c.scale(scale,scale)
      props.tower(c,t,joy)
      c.restore()
      if(arriving){
        if(a<1.57){
          const lift=Math.sin(Math.PI*a/1.57)
          halo(c,cx,dockY,262,amber,lift*.55)
          for(let i=0;i<32;i++){
            const x=(i%3+1)*a*55*Math.cos(i*46)
            const y=Math.sin(i*5)*144*a-a*(199-a*130)
            star(c,cx+x,dockY+y,(7+i%4)*lift,'#ffeeba')
          }
        }
        guest(c,w,t,r,true)
      }else if(!final)express(c,w,t,r)
    }
    c.restore()
  }
}
