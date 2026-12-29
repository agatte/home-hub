import { line, oval, paper, path, rect, star, wash } from '../ink.js'
import { littlePaw } from '../tabby.js'
import { stamp, fig } from './frame.js'

export function plate(print, scale=2) {
  const c=paper(900,780,scale)
  stamp(c,print,print.title,print.ab,print.ink,scale>=1)
  return c.canvas
}

export function paw(c, x, y, size, fill) {
  c.save()
  c.translate(x,y)
  c.scale(size,size)
  path(c,'M-21 13 C-18 4 -8 -7 0 -6 C10 -6 19 5 21 13 C26 29 9 20 0 20 C-9 20 -26 28 -21 13Z',fill)
  for(const dir of [-1,1]){
    oval(c,fill,dir*8,-18,6,9,.25*dir)
    oval(c,fill,dir*21,-8,5,8,.41*dir)
  }
  c.restore()
}

// The little envelope Fig keeps tucked under one paw.
export function courier(c) {
  const paper='#ffedcb', edge='#342638', amber='#f4ba59'
  c.save()
  c.translate(100,78)
  oval(c,amber,0,0,52)
  for(const dir of [-1,1]){
    c.save()
    c.scale(dir,1)
    for(let i=0;i<3;i++)path(c,'M42 '+(-12+i*11)+' q15 -4 28 -1 t28 0',null,paper,2.2)
    c.restore()
  }
  for(let i=0;i<20;i++) {
    c.rotate(Math.PI/10)
    line(c,paper,1.7,[0,55,0,60])
  }
  path(c,'M-42 -1 L-42 50 H42 V-1 L0 -28Z',paper,edge,2.5)
  path(c,'M-42 -1 L0 25 L42 -1 L0 -27Z','#bb7343',edge,2.5)
  c.save()
  c.beginPath()
  c.moveTo(-39,-44)
  c.lineTo(39,-44)
  c.lineTo(39,2)
  c.lineTo(0,28)
  c.lineTo(-39,2)
  c.clip()
  c.scale(1.62,1.62)
  fig(c,0,-5)
  c.restore()
  path(c,'M-41 49 L-7 22 Q0 17 7 22 L41 49Z','#f3dba8',edge,2)
  oval(c,'#b03729',0,21,10)
  paw(c,0,21,.24,paper)
  littlePaw(c,-19,16,1.36)
  star(c,-51,-37,7,amber)
  star(c,52,-36,8,amber)
  c.restore()
}

export function layout(n) {
  if (!Number.isInteger(n) || n<1 || n>51)throw new Error('Select one to 51 stamps.')
  const cols = n===1 ? 1 : n<7 ? 2 : Math.ceil(Math.sqrt(n*.84))
  const rows = Math.ceil(n/cols)
  const tile = Math.min(1380,Math.floor(2680/cols),Math.floor(3390/rows/.88))
  const width = Math.round((cols+.21)*tile)
  const head = Math.round(Math.min(356,width*.165))
  const gap = Math.round(.105*tile)
  const stride = Math.round(.88*tile)
  const height = head + rows*stride + gap*2
  function cell(i) {
    const row = Math.floor(i/cols)
    const count = Math.min(cols,n-row*cols)
    return { x:width/2+tile*(i%cols-count/2+.034), y:head+gap+row*stride, scale:tile*.932/900 }
  }
  return { width,height,head,gap,cell }
}

// Drawing one tile per turn also lets a long sheet be interrupted cleanly.
export function sheet(list) {
  const {width,height,head,gap,cell} = layout(list.length)
  const c=paper(width,height)
  const cream='#ffe4a5', gold='#d3a969'
  rect(c,wash(c,0,height,'#133847','#082037','#101d35'),0,0,width,height)
  for (const offset of [.33,.47]) {
    const m=gap*offset
    line(c,gold,offset===.33?2.6:1.2,[m,m,width-m,m,width-m,height-m,m,height-m,m,m])
  }
  const y=gap+.43*head,s=head/305
  c.save()
  c.translate(width/2,y)
  c.scale(s,s)
  c.translate(-587,-68)
  courier(c)
  c.restore()
  c.textAlign='center'
  c.textBaseline='middle'
  c.fillStyle=cream
  const x=width/2+head*.39
  c.font='italic '+Math.round(head*.365)+'px Georgia,serif'
  c.fillText('Fig’s Stamp Album',x,y-head*.073,width-head*1.87)
  c.font='bold '+Math.round(head*.092)+'px Georgia,serif'
  c.textAlign='right'
  c.fillText('N I G H T    M A I L',x-head*.1,y+.225*head,head*1.17)
  star(c,x,y+.214*head,head*.046,cream)
  c.textAlign='left'
  c.fillText('U. S.    S E R I E S',x+head*.1,y+.225*head,head*1.17)
  for(const d of [-1,1]){
    if(width<head*6.1)break
    const extent=(width*.5-gap-head*1.98)
    if(extent>head*.25){
      line(c,gold,2,[width/2+d*head*1.98,y,width/2+d*(width*.5-gap),y])
      star(c,width/2+d*(width*.5-gap),y,head*.036,gold)
    }
  }
  let i=0
  function next() {
    if(i===list.length)return true
    const piece=list[i], {x,y,scale}=cell(i)
    c.save()
    c.translate(x,y)
    c.scale(scale,scale)
    stamp(c,piece,piece.title,piece.ab,piece.ink,scale>.9)
    c.restore()
    i++
    return i===list.length
  }
  return { canvas:c.canvas, next }
}
