import { paper, random, rect, wash, TAU } from '../ink.js'
import { coast, lakes } from './plates.js'
import { radians, wrap } from './route.js'

// Plate scale is deliberately modest. Bring it up only for a visit to
// this room. The original flat projection remains the guide to states.
export function texture(index){
  const w=2520,h=w/2,d=w/7200
  const c=paper(w,h)
  c.save()
  c.scale(d,d)
  const land=new Path2D(coast), lake=new Path2D(lakes)
  const r=random(41)
  const ocean=wash(c,0,3600,'#135268','#0c2542','#071c36','#0c2542','#123c59')
  rect(c,ocean,0,0,7200,3600)
  c.strokeStyle='#599691a1';c.lineWidth=6
  c.stroke(land)
  const tone=wash(c,0,3600,'#bdd4b2','#33857b','#18465d','#1e5a61','#14435c','#266b75','#8ebfc3')
  c.fillStyle=tone;c.fill(land,'evenodd')
  c.fillStyle=ocean;c.fill(lake,'evenodd')
  c.strokeStyle='#ffda9188';c.lineWidth=2.45
  c.stroke(lake);c.stroke(land)
  c.beginPath()
  for(let a=0;a<7200;a+=200){c.moveTo(a,0);c.lineTo(a,3600)}
  for(let b=0;b<3600;b+=200){c.moveTo(0,b);c.lineTo(7200,b)}
  c.strokeStyle='#97cdb146'
  c.stroke()
  c.restore()
  const pixels=c.getImageData(0,0,w,h).data
  c.canvas.width=1
  // Specks of light are a decorative sample of the atlas places, not
  // population, recorded light intensity or the owner’s visits.
  for(let i=0;i<pixels.length;i+=4){
      const t=r(-8,8)
      pixels[i]+=t
      pixels[i+1]+=t
      pixels[i+2]+=t
  }
  function light(cx,cy,factor){
      const x=Math.floor(cx),y=Math.floor(cy)
      const a=cx-x,b=cy-y
      for(let j=0;j<2;j++)for(let i=0;i<2;i++){
          const p=((x+i)%w+(y+j)*w)*4
          const t=(i?a:1-a)*(j?b:1-b)*factor
          pixels[p]+=t*198
          pixels[p+1]+=t*84
          pixels[p+2]+=t*7
      }
  }
  for(const p of index.places){
      if(p.region)continue
      const x=(p.lon+180)*w/360-.5,y=(90-p.lat)*w/360-.5
      if(p.site===p.state.capital){
          for(let i=-3;i<=3;i++)for(let j=-3;j<=3;j++)light(x+i,y+j,1.5/(1+2*(i*i+j*j)))
      }else light(x,y,r(.035,.52))
  }
  return {w,h,src:new Uint32Array(pixels.buffer)}
}

// The chart is a lat/lon print. Look up each point on the near
// hemisphere in that print, blending the four nearest ink samples.
export function marble({w,h,src},dim){
  const c=paper(dim,dim),R=dim/2,img=c.createImageData(dim,dim)
  const cells=new Uint32Array(img.data.buffer),deg=w/TAU
  const starts=Uint32Array.from({length:dim},(_,i)=>{
      const a=(R-.5-i)/R
      return Math.max(0,Math.ceil(R-.5-R*Math.sqrt(1-a*a)))
  })
  function project(view){
      const rot=view.lat*radians,C=Math.cos(rot),S=Math.sin(rot)
      const x0=w*(.5+wrap(view.lon)/360)-.5,dx=1/(view.zoom*R)
      for(let j=0;j<dim;j++){
          let head=j*dim+starts[j]
          const end=dim-starts[j],y=(R-.5-j)*dx
          const a=1-y*y,u=C*y,v=S*y
          for(let i=starts[j];i<end;i++){
              const x=(i+.5-R)*dx,z=Math.sqrt(Math.max(0,a-x*x)),d=C*z-v
              const base=Math.min(h-1,Math.max(0,h/2-Math.asin(Math.max(-1,Math.min(1,u+z*S)))*deg-.5))
              let col=x0+Math.atan2(x,d)*deg
              if(col>=w)col-=w
              else if(col<0)col+=w
              const px=Math.floor(col),py=Math.floor(base),k=py*w+px
              const next=k+(px+1===w?1-w:1),below=py+1===h?0:w
              const f=col-px,g=base-py
              const n=src[k],e=src[next],a2=src[k+below],b2=src[next+below]
              const nw=(1-f)*(1-g),ne=f*(1-g),sw=(1-f)*g,se=f*g
              const rr=(((n&255)*nw+(e&255)*ne+(a2&255)*sw+(b2&255)*se)+.5)|0
              const gg=(((n&65280)*nw+(e&65280)*ne+(a2&65280)*sw+(b2&65280)*se)+128)&65280
              const bb=(((n&16711680)*nw+(e&16711680)*ne+(a2&16711680)*sw+(b2&16711680)*se)+32768)&16711680
              cells[head++]=0xff000000|bb|gg|rr
          }
      }
      c.putImageData(img,0,0)
      return c.canvas
  }
  return project
}
