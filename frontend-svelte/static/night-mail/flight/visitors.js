import { amber, clamp, halo, lerp, line, mod, oval, paper, path, random, rect, smooth, star, TAU, wash } from '../ink.js'
import { drawWhale } from './sky-whale.js'
import { nightOwl } from './sky-owl.js'

const cream='#fff8cc', copper='#bd5126', dark='#2b122b'

// An entire night sky fits in Fig's envelope. Lanterns drift up from the
// town. The second sky is a star shower with gold dust behind each meteor.
function floatLamp() {
  const c=paper(206,240)
  c.translate(103,106)
  halo(c,0,0,101,amber,.77)
  for(const sign of [-1,1]){
    c.save()
    c.scale(sign,1)
    path(c,'M15 9Q8 26 14 60C2 82 31 81 10 109',null,copper,2.7)
    path(c,'M16 40Q25 58 14 61Q3 60 16 40Z',cream)
    c.restore()
  }
  path(c,'M-22 -38Q0 -45 22 -38Q41 0 19 33Q0 42 -19 33Q-41 0 -22 -38Z',
    wash(c,-39,39,'#b72527','#ff9060','#fff89b',cream),dark,2.6)
  path(c,'M-5 -37Q-13 -30 -5 33 M-17 -38Q-28 -5 -13 33 M12 -37Q26 -1 13 33',null,'#97222388',1.6)
  rect(c,dark,-21,-42,42,6)
  oval(c,copper,0,33,20,6)
  oval(c,dark,0,33,17,4)
  oval(c,cream,0,32,14,3)
  star(c,0,-8,20,cream)
  return c.canvas
}

export function visitors(seed) {
  let owl=null, lantern=null
  const r=random(seed^718888)
  const dots=Array.from({length:103},()=>[r(),r(),r(),r()])
  function lights(c,w,t,p,close) {
    lantern??=floatLamp()
    for(let i=0;i<(close?6:45);i++){
      const [u,offset,k,s]=dots[i+(close?45:0)]
      const f=mod(t*(.028+.013*k)+offset,1)
      const q=close?.57+s*.4:.15+.3*s*s
      const x=close ? w*(i%2?.957-.1*u:.023+.1*u):w*u
      const y=lerp(713,4,f)
      // Keep both the pilot and the porter clear of near lanterns.
      const pass=close?smooth((620-y)/146):1
      const bright=smooth(Math.min(f*8,(1-f)*5))*p*pass
      if(bright<.04)continue
      c.save()
      c.translate(x+30*Math.cos(t*.58+i),y)
      c.globalAlpha*=bright
      c.rotate(Math.sin(t*.6+i)*.11+.09)
      c.scale(q,q)
      c.drawImage(lantern,-103,-106)
      c.restore()
    }
  }
  function rain(c,w,t,p) {
    c.save()
    for(let i=0;i<25;i++){
      const [u,offset,k,s]=dots[i]
      const f=mod(t*(.11+.096*k)+offset,1)
      const y=f*(477+179*k)-9
      const x=w*(u*1.62-.04)-y*1.5
      if(x<-330||x>w+14)continue
      const dx=70+s*246
      const tail=c.createLinearGradient(x,y,x+dx,y-.65*dx)
      tail.addColorStop(0,cream)
      tail.addColorStop(.43,i%3?'#94ecff9e':'#ffaa5c98')
      tail.addColorStop(1,'#bfc0ff00')
      const z=p*smooth(Math.min(f*3.4,(1-f)*5))
      c.globalAlpha=z
      line(c,tail,.97+1.8*s,[x,y,x+dx,y-dx*.65])
      star(c,x,y,3+8*s,cream)
      if(s>.49)halo(c,x,y,46,i%3?'166,244,255':amber,.5)
      for(let j=0;j<12;j++){
        const l=(j+1)/13,g=dx*l
        c.globalAlpha=z*(1-l)
        star(c,x+g,y-g*.65+Math.sin(j*52+x*.08)*24*l,4*(1-l),cream)
      }
    }
    c.restore()
  }

  function companion(c,w,t,p,isOwl) {
    if(p<=0)return
    const f=smooth(p)
    const x=w*(isOwl?.5+.03*Math.sin(.61*t):.475+.023*Math.cos(t*.37))
    const y=(isOwl?252:220)+Math.sin(t*.86)*18
    const size=Math.min(isOwl?1:1.084,w*(isOwl?.79:.83)/900)
    const X=isOwl?x:lerp(w*.184,x,f),Y=lerp(580,y,f)
    const z=lerp(.091,size,f)
    c.save()
    c.globalAlpha*=f
    c.translate(X,Y)
    c.scale(z,z)
    c.rotate((isOwl?-.135:-.57)*(1-f))
    halo(c,0,0,598,isOwl?amber:'77,219,246',.34,.57)
    if(isOwl) {
      owl??=nightOwl()
      owl(c,t)
    }else drawWhale(c,t)
    c.restore()
    c.save()
    // A train of salt or stardust traces their path up from the estuary.
    for(let i=54;i<103;i++){
      const [a,b,d,k]=dots[i]
      const v=mod(a+t*.167,1)
      const h=1-v
      c.globalAlpha=p*Math.sin(v*Math.PI)
      const length=32+(isOwl?368:446)*z
      const start=X-(isOwl&&i%2===0?-1:1)*length
      const xx=start-46*v+(b-.5)*v*210
      const yy=Y+v*248+77*Math.sin(d*11+t*.31)
      if(i%6===0) {
        c.beginPath()
        c.arc(xx,yy,6+h*8,0,TAU)
        c.strokeStyle='#fffad0'
        c.lineWidth=1.4
        c.stroke()
      }else star(c,xx,yy,h*(5+5*k),cream)
    }
    c.restore()
  }
  return (c,w,t,r,front=false)=>{
    const p=clamp((r.elapsed-.38)/2.79)
    const f=smooth((r.elapsed-.81)/2.2)
    const [owlChoice,shower]=r.choices
    if(!front&&shower)rain(c,w,t,f)
    if(!shower)lights(c,w,t,f,front)
    if(!front)companion(c,w,t,p,owlChoice)
  }
}
