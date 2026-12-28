import { clamp, halo, line, oval, random, rect, shape, star, wash } from '../ink.js'
import { sea } from './harbor.js'

// Draw the inverted plate in strips. Far ripples are almost straight.
// Closer ones break the printed silhouette into wider, darker facets.
export function mirror(c, image, x, bottom, width, height, depth, opacity, rand) {
  c.save()
  c.translate(x,bottom)
  c.scale(1,-1)
  const bands=depth*height
  const dark=rand(.3,.5)
  for(let y=0;y<bands;){
    const t=y/bands
    const h=Math.min(rand(1.3,3.7)+t*7,bands-y)
    const d=rand(-1,1)*(.82+13*t)
    c.globalAlpha=opacity*(1-t)*rand(dark,1)
    c.drawImage(image,0,image.height*(1-(y+h)/bands),image.width,h*image.height/bands,d,-y-h,width,h+.75)
    y+=h
  }
  c.restore()
}

export function tides(c,L,phase) {
  const {w,h,sunX:x,r,waterline:top}=L
  const p=sea[phase]
  const rand=random(37)
  const depth=h-top, dusk=phase==='dusk'
  rect(c,wash(c,top,h,...p.swell),0,top,w,depth+3)
  for(let i=0;i<480;i++){
    const v=rand(),u=rand(-.15,1)*w,y=top+v*depth
    const a=(.42+v)*rand(5,130)
    const height=rand(.3,2.3)*(1+v*2.6)
    const fill=i%4?i%3?'#082a4031':'#16385364':p.wave+'55'
    shape(c,fill,[u,y,u+a*.44,y-height,u+a,y-.8,u+a*.24,y+height*.4])
  }
  halo(c,x,top,r*1.78,dusk?'255,186,55':phase==='night'?'244,241,162':'255,231,168',dusk?.68:.34,1.75)
  c.save()
  // The reflection stretches, then thins to a chain of glints.
  for(let i=0;i<171;i++){
    const t=i/171
    const u=x+(rand(-1,1)+rand(-1,1))*r*(.26+.43*t)
    const y=top+t*depth*.97
    const a=(1.05-t*.5)*rand(.07,.79)*r
    const height=rand(.66,2.9)*(1+t)
    c.globalAlpha=(1-t)*rand(.62,1)
    const fill=i%4?p.reflection:'#fff3cc'
    shape(c,fill,[u-a,y,u,y-height,u+a,y-.4,u-.24*a,y+height*.48])
  }
  c.restore()
}

export function glints(c,L,phase,t) {
  const p=sea[phase], rand=random(349)
  for(let n=0;n<115;n++){
    const d=rand(),y=L.waterline+(L.h-L.waterline)*d
    const x=rand(-30,L.w)+13*Math.sin(t*.45+n)
    const s=d*rand(8,135)+11
    const f=clamp(.24+.36*Math.sin(t*(.63+rand())+n))*rand(.23,.89)
    c.globalAlpha=f
    line(c,n%4?p.wave:p.spark,d*2+1,[x-s/2,y,x+s/2,y+.33])
    if(n%4===0 && f>.26)star(c,x,y,d*7+2,'#ffefb8')
  }
  for(let n=0;n<21;n++){
    const v=.5+.5*Math.sin(t*1.2+n*9)
    const x=L.sunX+(rand(-1,1)*L.r)*1.16
    const y=L.waterline+rand(.012,.43)*(L.h-L.waterline)
    c.globalAlpha=v*v
    oval(c,'#fff5b9',x,y,rand(6,28)*v,1.1)
    if(v>.92)star(c,x,y,4,'#fffad2')
  }
  c.globalAlpha=1
}

export function gleam(c,x,y,w,t) {
  for(let i=0;i<5;i++){
    const a=Math.sin(.87*t+i*3.735),u=x+a*w*.21
    line(c,'#e5fadd99',2+i*.24,[u-w*.4,y+i*5,u+w*.31,y+i*5])
    line(c,'#a6d8cf',1,[u+w*.42,y+i*5,u+w*.53,y+i*5])
  }
}
