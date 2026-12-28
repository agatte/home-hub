import { TAU, halo, line, oval, path, random, rect, shape, star, wash } from '../ink.js'

export const navy='#0c1b30', gold='#ffb441', ivory='#fff0ba', red='#d33d27'

// One ink vocabulary for the city, water and open-country prints.
export function plate(c,seed,...sky){
  c.save()
  c.beginPath(); c.rect(0,0,800,570); c.clip()
  c.lineJoin=c.lineCap='round'
  const r=random(seed)
  const tone=(top,bottom,...col)=>wash(c,top,bottom,...col)
  const box=(col,x,y,w,h)=>rect(c,col,x,y,w,h)
  const dot=(col,x,y,rx,ry=rx,a=0)=>oval(c,col,x,y,rx,ry,a)
  const pen=(col,w,...pt)=>line(c,col,w,pt)
  const poly=(col,...pt)=>shape(c,col,pt)
  const fill=(d,col,edge='',w=3)=>path(c,d,col,edge,w)
  const mark=(d,col=ivory,w=2)=>path(c,d,null,col,w)
  const glow=(x,y,h,a=.68,rgb='255,161,46',f=1)=>halo(c,x,y,h,rgb,a,f)
  const gleam=(x,y,h)=>{
    glow(x,y,h*3)
    star(c,x,y,h,'#fffad2')
  }
  const clip=(d,draw)=>{
    c.save();c.clip(new Path2D(d));draw();c.restore()
  }
  const rays=(x,y,n,col)=>{
    for(let i=0;i<n;i++){
      const a=i*TAU/n
      poly(col,x,y,x+930*Math.cos(a),y+930*Math.sin(a),
        x+930*Math.cos(a+.023),y+930*Math.sin(a+.023))
    }
  }
  const bird=(x,y,w,col=navy)=>{
    c.save();c.translate(x,y);c.scale(w/32,w/32)
    fill('M-16 -6Q-4 -6 0 0Q8 -6 16 -4Q5 -2 0 6Q-4 -1 -16 -6',col)
    c.restore()
  }
  const finish=()=>{
    for(let i=0;i<9200;i++)box(i%2?'#fff5b52a':'#20063230',r(0,800),r(0,570),r(.4,2.6),r(.3,1.4))
    c.restore()
  }
  box(tone(0,395,...sky),0,0,800,570)
  return {r,tone,box,dot,pen,poly,fill,mark,glow,gleam,clip,rays,bird,finish}
}
