import { halo, line, mod, oval, rect, shape, smooth, TAU, wash } from '../../ink.js'
import { wing, tall } from './panels.js'

// Orthographic paper model. Each fold joins the next edge in x and z.
// Ease the *whole* binding back to face us as the chain straightens.
const rad=TAU/6
export function folds(at,fold=1){
  const a=mod(at+.5,6)-.5
  const theta=fold*rad
  const faces=[]
  let x=0,z=0
  for(let i=0;i<6;i++){
    const d=(i-2.5)*theta+(2.5-a)*rad*smooth((fold-.45)/.55)
    const w=Math.cos(d),u=-Math.sin(d)
    faces.push({x,z,w,u,d,i})
    x+=w
    z+=u
  }
  const xs=[x,...faces.map(p=>p.x)],zs=[z,...faces.map(p=>p.z)]
  const left=Math.min(...xs),right=Math.max(...xs)
  const low=Math.min(...zs),high=Math.max(...zs)
  for(const p of faces){
    p.x-=(left+right)/2
    p.z-=(low+high)/2
  }
  return {faces,span:right-left,depth:high-low}
}

export function paperLight(c,faces,at,f,lit=1,inside=0,insert=null){
  const x=560,y=438+32*inside,w=1044,h=728+56*inside
  const {faces:leaves,span,depth}=folds(at,f)
  const tilt=.233*f+1.308*inside,S=Math.sin(tilt),C=Math.cos(tilt)
  const size=Math.min(w/(Math.max(span,2)+.025), h/(tall/wing*C+Math.max(depth,2-.268*inside)*S))
  const high=tall/wing*size*C
  c.save()
  c.translate(x,y)

  const glow=f*lit*(1-inside)
  halo(c,0,-high*.54,size*1.68,'255,167,65',.55*glow,.65)
  // A flattened reflection runs away from the foot of each pane.
  halo(c,0,high*.5,size*span*1.02,'6,0,11',.98,.19)
  for(const p of leaves)if(p.w>.003){
    const X=size*p.x,Y=high*.5+size*p.z*S
    c.save()
    c.translate(X,Y)
    c.transform(size*p.w/wing,size*p.u*S/wing,0,-.58*glow*size*C/wing-.001,0,0)
    c.globalAlpha=.21*glow
    c.drawImage(faces[p.i],0,-tall,wing,tall)
    c.restore()
    c.save()
    c.translate(X,Y)
    c.transform(size*p.w/wing,size*p.u*S/wing,0,1,0,0)
    rect(c,wash(c,0,250,'#260e1bd9','#36192361','#36192300'),0,-1,wing,254)
    halo(c,171,20,258,'255,141,48',.37*glow,.42)
    line(c,'#160d1ccf',6,[0,0,wing,0])
    c.restore()
  }
  if(f>.01)shape(c,'#1f1221',leaves.flatMap(p=>[p.x*size,high*.5+p.z*size*S]))
  else oval(c,'#190f19',0,high*.5,size*3,6)
  for(const front of [false,true]){
    // Lay the note on the table between the back and front walls.
    // The front rim reveals it as we rise above the lantern.
    if(front&&insert&&inside>0){
      c.drawImage(insert,-size,high/2-.868*size*S,2*size,1.736*size*S)
    }
    if(front&&glow){
      halo(c,0,-high*.27,size*1.47,'255,190,73',.54*glow,1.1)
      halo(c,0,-high*.40,size*.89,'255,220,118',.74*glow,.68)
    }
    const shown=leaves.filter(p=>front?p.w>.001:p.w<-.001)
    for(const p of shown){
      c.save()
      const h=tall
      c.translate(size*p.x,-high/2+size*p.z*S)
      c.transform(size*p.w/wing,size*p.u*S/wing,0,size*C/wing,0,0)
      if(front){
        const a=c.createLinearGradient(0,0,wing,20)
        const spec=Math.max(0,Math.cos(p.d+.69))
        a.addColorStop(0,'#07051255')
        a.addColorStop(.14,'rgba(56,40,62,.06)')
        a.addColorStop(.75,'rgba(231,219,163,'+(.11*spec)+')')
        a.addColorStop(1,'#1d0c1d66')
        c.drawImage(faces[p.i],-1,0,402,h)
        rect(c,a,0,0,wing,h)
        rect(c,'rgba(14,17,39,'+(.044*f+.45*(1-p.w)+.16*(1-lit))+')',0,0,wing,h)
        if(glow){
          c.save()
          c.beginPath();c.rect(0,0,wing,h);c.clip()
          c.globalCompositeOperation='screen'
          halo(c,201,221,306,'244,151,55',(.19+.17*p.w)*glow,1.12)
          halo(c,180,567,254,'231,149,59',.21*glow,.73)
          c.restore()
        }
        line(c,'#ffdf8eaa',1.8,[1,h,1,0,wing,0])
      }else{
        rect(c,wash(c,0,h,'#4e2931','#e38932','#ffcf70','#b0471f'),0,0,wing,h)
        c.globalAlpha=.19+.06*lit
        c.drawImage(faces[p.i],0,0,wing,h)
        c.globalAlpha=1
        line(c,'#fff4c4',3,[0,h,0,0,wing,0])
      }
      c.restore()
    }
  }
  c.restore()
}
