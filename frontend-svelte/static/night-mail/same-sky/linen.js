import { TAU, clamp, colour, line, oval, paper, random, rect, star, wash } from '../ink.js'

// A small square of crossed strands. Make it once per backing density,
// then print it across the painted area in a single pass.
export function weave(scale) {
  const size=Math.max(96,Math.round(96*scale))
  const c=paper(size,size)
  const rand=random(1718)
  c.scale(size/96,size/96)
  for(let i=0;i<96;i+=4) {
    line(c,'#0f0e3335',1,[0,i,96,i])
    line(c,'#fff7b723',.7,[i,0,i,96])
    for(let j=0;j<96;j+=4) {
      const x=j+2,y=i+2
      const dir=(i+j)%8?1:-1
      c.globalAlpha=rand(.27,.82)
      line(c,'#1111244d',1.25,[x-1.5,y+dir+.6,x+1.5,y-dir+.6])
      line(c,'#fff2d83f',.92,[x-1.5,y+dir-.2,x+1.5,y-dir-.2])
    }
  }
  return c.canvas
}

export function press(c,H,tile) {
  const fill=c.createPattern(tile,'repeat')
  if(!fill)return
  c.save()
  const z=96/tile.width
  c.scale(z,z)
  rect(c,fill,0,0,1000/z,H/z)
  c.restore()
}

export function braid(c,x,y,w,h,thread,spacing=9) {
  c.save()
  c.lineJoin='round'
  c.strokeStyle=thread
  c.lineWidth=1.55
  c.setLineDash([spacing*.58,spacing*.42])
  c.strokeRect(x,y,w,h)
  c.restore()
}

// Satin stitch, mirrored at the corners of the book.
function tendril(c,x,y,u,v,z) {
  c.save()
  c.translate(x,y)
  c.scale(u*z,v*z)
  const gold='#ecae68'
  for(let k=0;k<2;k++) {
    line(c,gold,1.5,[0,0,9,11,23,16,44,15,61,10,81,14])
    for(let i=0;i<5;i++) {
      const a=12+i*11
      oval(c,i===3?'#ed926a':'#ffda8b',a+3,10+3*Math.sin((a-15)/12),5.5,1.85,.88)
      if(i<4)oval(c,i===0?'#ef9e5a':'#f4ca88',a+9,18+3*Math.sin((a-11)/13),4.4,1.8,-.8)
    }
    star(c,82,14,4.6,'#ffe39a')
    c.transform(0,1,1,0,0,0)
  }
  oval(c,'#f29264',24,25,3.7)
  oval(c,'#ed785e',30,28,4.3)
  oval(c,'#ffe8a6',26,33,3)
  c.restore()
}

export function edges(c,H,z) {
  const fold=c.createLinearGradient(470,0,530,0)
  for(const [p,col] of [[0,'#160c2c00'],[.45,'#160c2c59'],[.5,'#160c2c88'],[.54,'#fcdfa833'],[1,'#fcdfa800']])fold.addColorStop(p,col)
  rect(c,fold,470,0,60,H)
  c.save()
  c.setLineDash([5*z,6*z])
  line(c,'#f2c69777',1.4,[500,12,500,H-28])
  c.restore()
  c.lineWidth=9
  c.strokeStyle='#09172a'
  c.strokeRect(0,0,1000,H)
  braid(c,9,9,982,H-18,'#ffda979c',8*z)
  for(const i of [1,-1]) {
    const x=i>0?14:986
    tendril(c,x,15,i,1,z*.91)
    tendril(c,x,H-15,i,-1,z*.77)
  }
}

// The cloth keeps some evening blue in the daylight. Its stars and
// clouds are decorative. Only the six eyelets measure height.
export function dye(altitude) {
  const f=Math.round(clamp((altitude+17)/25)*10)/10
  return {day:f>=.65,tone:f,band:[
    colour('#071635','#0c3048',f),colour('#1b2954','#186887',f),
    colour('#533e70','#75b6c1',f),colour('#c67577','#a7ddd0',f),
    colour('#ffb86e','#ffe5a4',f)]}
}

export function backdrop(c,H,style,side,seed) {
  const {tone,band}=style
  const left=side*500
  const rand=random(seed+side*151)
  c.save()
  c.beginPath()
  c.rect(left,0,500,H)
  c.clip()
  rect(c,wash(c,0,H-62,...band),left,0,500,H)
  // Rows of running stitches arc into the horizon.
  for(let k=0;k<27;k++) {
    c.save()
    c.translate(left+250,H*.62+55)
    c.rotate(-.27)
    c.scale(1,.4)
    c.setLineDash([3,3,7,4])
    c.strokeStyle=k%5?'#ebce9815':'#f8d59333'
    c.lineWidth=1.5
    c.beginPath()
    c.arc(0,0,32+k*21,Math.PI*1.1,TAU)
    c.stroke()
    c.restore()
  }
  for(let i=0;i<Math.round(H*.58);i++) {
    const x=left+rand(12,488),y=rand(8,H-117)
    c.globalAlpha=rand(.25,.84)*(1-tone*.38)
    if(y<65)c.globalAlpha*=.38
    if(i%13===0)star(c,x,y,rand(2.4,5),'#fff3bf')
    else oval(c,i%7?'#fff2cf':'#ffc9b8',x,y,rand(.5,1.45))
  }
  for(let i=0;i<7;i++) {
    const x=left+rand(20,463),y=H-rand(128,222)
    const span=rand(32,87)
    c.globalAlpha=rand(.23,.42)
    for(let j=0;j<6;j++) {
      const r=span*(1-j/7)
      const start=x-r+j*4, end=x+r+j*4
      const dy=y-j*2.6
      line(c,'#ffe7bb',rand(.9,2.6),[start,dy,end,dy])
      line(c,'#fff1c7',1.7,[end+6,dy,end+12,dy])
    }
  }
  c.restore()
}

export function legend(c,pair,H,z) {
  c.textAlign='center'
  for(let j=0;j<2;j++) {
    const x=250+500*j
    const title=pair[j].label
    const width=352-140*(z-1)
    let size=32*z
    c.font='italic '+size+'px Georgia, serif'
    size=Math.max(19,Math.min(size,width*size/(c.measureText(title).width||1)))
    c.font='italic '+size+'px Georgia, serif'
    c.fillStyle='#fff3cc'
    c.fillText(title,x,48*z,width)
    for(const dir of [1,-1]){
      const a=x+dir*(Math.min(width,c.measureText(title).width)/2+14)
      if(Math.abs(a-x)<252-88*z)star(c,a,39*z,5*z,'#efaf6c')
    }
  }
}
