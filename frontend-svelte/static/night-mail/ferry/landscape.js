import { amber, clamp, halo, honey, ink, lerp, line, oval, paper, rect, smooth, star, wash } from '../ink.js'
import { bedrooms } from './bedrooms.js'
import { berths, craft } from './boats.js'
import { encounter } from './encounters.js'
import { inlet } from './inlet.js'

const parchment = '#fff3ce'
const light = ['#ffe391','#9ef5f3']
const shade = [amber,'60,214,255']

// The five rings on the horizon are the same five marks the player steers for.
// The two threads record the actual paths, including ties and swaps.
export function weave(c,x,y,width,state,t,grown=0) {
  const { course, pattern, step, boats, finished }=state
  const unit=Math.min(1,width/301)
  const gap=width/4
  const pitch=(grown ? 25 : 20)*unit
  const X=i=>x-2*gap+i*gap
  const Y=(h,i)=>y+(h-2)*pitch-Math.sin(i*Math.PI/4)*grown*29
  c.save()
  if(!finished) {
    c.setLineDash([2,7])
    line(c,'#ffedbc73',1.7,Array.from(pattern,(n,i)=>[X(i),Y(Number(n),i)]).flat())
    c.setLineDash([])
  }
  for (const [i,ring] of Array.from(pattern).entries()) {
    const a=X(i), b=Y(Number(ring),i)
    const k=i===step
    if(i>=step) {
      if(k)halo(c,a,b,46,amber,.66)
      oval(c,k?parchment:'#f7f1dbac',a,b,(k?10:6)*unit)
      oval(c,ink,a,b,(k?7:4)*unit)
      if(k)star(c,a,b,5,parchment)
    }
  }
  for(const id of [0,1]) {
    const path=[]
    course.forEach((levels,i)=>{
      const a=X(i)
      const b=Y(2*levels[id],i) + (levels[0]===levels[1] ? (id?2:-2) : 0)
      const offset=path.length
      path.push(a,b)
      if(offset) {
        const tail=path.slice(-4)
        line(c,'#0f2035a6',3.9,tail)
        if(id)c.setLineDash([5,3.5])
        line(c,light[id],1.8,tail)
        c.setLineDash([])
      }
      halo(c,a,b,29,shade[id],.6)
      const r=1+.18*Math.sin(t*1.9+id+i)
      star(c,a,b,(grown?9:8)*r,light[id])
      oval(c,'#fffef1',a,b,1.95)
      if(grown && offset) {
        for(let q=0;q<5;q++) {
          const f=(t*.16+q*.2)%1
          const h=lerp(path[offset-1],b,f)
          star(c,a-gap*(1-f),h,2.6*Math.sin(Math.PI*f),parchment)
        }
      }
    })
    if(!finished)oval(c,light[id],X(step),Y(2*boats[id],step),2.1)
  }
  c.restore()
}

function nightfall(c,w,t,phase,play,short) {
  if(!play || phase<=0)return
  const grow=smooth(phase/.34)
  // Each dispatch becomes a rising pair of sparks.
  const width=Math.min(398,w*.63)
  for(let i=0;i<5;i++) {
    const u=smooth((phase*3.8-.15*i)*1.02)
    if(u===1)continue
    const y=lerp(524,154,u)
    const x=w/2+width*.25*(i-2)*u
    for(const j of [0,1]) {
      const a=x+(j?1:-1)*74*Math.sin(u*4.6)
      halo(c,a,y,56,shade[j],.6)
      star(c,a,y,19*Math.sin(u*Math.PI),light[j])
      for(let k=0;k<21;k++){
        star(c,a+k*Math.sin(k*9.4+t),y+k*4.7,
          k*.35*Math.sin(u*Math.PI)*(1-k/24),light[j])
      }
    }
  }
  c.save()
  c.globalAlpha=smooth((phase-.12)/.23)
  weave(c,w/2,short?187:w<985?212:165,width*grow,play,t,1)
  c.restore()
}

export function landscape(w,ratio,spec,short=false) {
  const box=berths(w,short)
  const scene=inlet(w,ratio,spec)
  const boats=craft(Math.min(1.65,Math.max(1,ratio)))
  const mid=w/2
  function paint(c,t,frame) {
    const {play, cover=false, reveal=0, quiet=false, hideGuide=false}=frame
    const ready=play?.finished
    const night=ready?smooth(reveal/.36):0
    const horizon=cover ? (short?407:457) : lerp(box.horizon,482,night)
    scene(c,horizon,t,cover ? .38 : .07*(play?.step??0)+night)
    if(cover) {
      rect(c,wash(c,23,425,'#06173662','#0a163800'),0,0,w,425)
    }else if(!ready && play && !hideGuide) {
      rect(c,wash(c,12,221,'#041325de','#050f2c8e','#0c152400'),0,0,w,225)
      const width=Math.min(318,w*.56)
      weave(c,mid,short?161:w<985?201:157,width,play,t)
    }
    if(ready) {
      nightfall(c,w,t,reveal,play,short)
      const size=Math.min(w/881,short?1.11:1.19)
      c.save()
      c.translate(mid,lerp(519,559,smooth(w/840)))
      c.scale(size,size)
      encounter(c,play.sight,reveal,t)
      c.restore()
    }
    boats(c,box,t,frame)
    if(!quiet)rect(c,wash(c,683,900,'#08153100','#030d25a6'),0,673,w,227)
    return box
  }
  return { paint, box }
}

// Unit of the shared spread. Keep the central brass button at precisely the
// same anchor in portrait, landscape, animated, paused and fitted-to-print.
export function seam(w,short=false) {
  const folded=w<750
  const z=folded?Math.min(w/600,.698):Math.min(w/1200,short?.91:.95)
  return { x:w/2, y:short?424:421, z, folded }
}

export function storybook(w,ratio,short=false) {
  const {x,y,z,folded}=seam(w,short)
  const half=(folded?300:600)*z
  const left=x-half, top=y-(folded?500:331)*z
  const bottom=top+(folded?1000:680)*z
  const draw=bedrooms(z*ratio,folded)
  return function spread(c,t,pose){
    rect(c,wash(c,0,900,'#07162b','#291932','#091327'),0,0,w,900)
    halo(c,x,y,w*.79,'210,120,66',.24,.61)
    c.save()
    c.translate(left,top)
    c.scale(z,z)
    draw(c,{...pose,time:t})
    c.restore()
    rect(c,wash(c,top-2,top+89*z,'#071021f7','#07132900'),0,top-2,w,89*z+2)
    rect(c,wash(c,bottom-58*z,bottom+z,'#09132700','#091327eb'),0,bottom-58*z,w,60*z)
    for(const side of [-1,1])for(let i=0;i<77;i++) {
      const q=.51+.5*Math.sin(t*.42+i*1.62)
      const h=y+315*Math.sin(i*7.3)
      const k=side*(w*.51-half)*(.5+.5*Math.cos(8*i))
      if((side===1 && k>0) || (side===-1 && k<0)) {
        star(c,x+side*half+k,h,(i%5)*q,i%2?honey:'#ca8057')
      }
    }
    if(!pose.cat) {
      // June's brass button, with four holes and a red thread.
      const s=Math.max(.87,z)
      c.save()
      c.translate(x,y)
      c.scale(s,s)
      halo(c,0,0,67,amber,.61)
      oval(c,'#5a3115',0,3,26)
      oval(c,wash(c,-25,24,'#fffab6','#efb451','#be6625'),0,0,25)
      oval(c,'#7d3c16',0,0,20.5)
      oval(c,wash(c,-18,17,'#d18736','#ffdd82'),0,0,19)
      for(const a of [-7,7])for(const b of [-7,7])oval(c,'#4f2317',a,b,3)
      line(c,'#91261d',3,[-7,-7,7,-7])
      line(c,'#b43b24',3,[-7,7,7,7])
      star(c,-13,-17,7+2*Math.sin(t*1.84),parchment)
      c.restore()
    }
  }
}

export function photo(spec,play,w=1920,h=1080) {
  const width=w*900/h
  const c=paper(w,h)
  c.scale(h/900,h/900)
  const scene=landscape(width,h/900,spec)
  scene.paint(c,3.5,{play,lanes:play.boats,reveal:.64,quiet:true})
  return c.canvas
}

// Save both full pages after Fig has settled, even if the player pressed
// through the dialogue quickly or the screen was small.
export function keepsake(folded=false) {
  const w=folded?600:1200, h=folded?1000:680
  const c=paper(w,h,2)
  bedrooms(2,folded)(c,{time:5,left:1,right:1,read:1,cat:1})
  return c.canvas
}
