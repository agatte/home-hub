import { amber, clamp, fir, halo, honey, ink, lamp, line, mod, oval, paper, path, random, rect, shape, wash } from '../ink.js'
import { evening, paintbox } from './evening.js'
import { highlands, under } from './highlands.js'
import { pier, town } from './town.js'

const tide=658
const pine='#0b1b32', black='#050f23', gold='#eea966'

function establishment(w,z,cells,p,seed,a,b) {
  const span=2370,total=w+span
  const r=random(seed^2781), ctx=paper(total,328,Math.min(z,4020/total))
  ctx.translate(0,-338)
  for(let j=0;j<2;j++){
    for(let x=-4;x<total+40;){
      const g=under(cells,w,span,x)
      if(!g.open && (g.glow>.81||r()<g.glow*(j ? .71 : 1.02))){
        town(ctx,r,x,tide-5,g.glow*r(.69,j ? .86 : 1.04),p,!j)
      }
      x+=r(48,129)
    }
    if(j===0)rect(ctx,wash(ctx,520,tide,p.haze+'00',p.haze+'cc'),0,445,total,225)
  }
  halo(ctx,w*.23,631,225,amber,.2,.41)
  halo(ctx,w*.58+span,630,300,amber,.23,.28)
  for(let x=-6;x<total+15;x+=6) {
    const g=under(cells,w,span,x)
    if(!g.open && g.style!=='tundra') {
      const y=tide-3
      if(g.style==='pines'||g.style==='snow'||g.style==='fir'){
        fir(ctx,r,x,y,r(9,35),pine)
      }else oval(ctx,ink,x,y,r(6,13),r(4,18))
      if(r()<.11+g.glow*.49)lamp(ctx,x,tide-r(3,15),r(.64,1.76))
    }
  }
  for(const [place,end] of [[a,0],[b,1]]) {
    const x=end ? w*.56+span : w*.197
    const g=under(cells,w,span,x)
    pier(ctx,r,place,x,tide-3,g.glow,g)
  }
  rect(ctx,pine,0,tide-6,total,12)
  return (c,u)=>{
    const x=-span*u
    c.drawImage(ctx.canvas,x,338,total,328)
    rect(c,wash(c,tide,920,p.haze,p.high,p.dark,black),0,tide,w,250)
    // A single tinted mirror under the water. Wavelets travel over the reflection.
    c.save()
    c.translate(x,tide)
    c.scale(1,-.76)
    c.globalAlpha=.56
    c.drawImage(ctx.canvas,0,-320,total,328)
    c.restore()
  }
}

function willow(c,r,x,y,h,col,palm) {
  c.save()
  c.translate(x,y)
  c.scale(h/110,h/110)
  c.rotate(r(-.18,.18))
  shape(c,col,[-4,0,-1,-90,3,-94,5,0])
  if(palm) {
    for(let j=0;j<13;j++){
      c.save()
      c.translate(1,-89)
      c.scale(j%2?1:-1,1)
      c.rotate(r(-1.07,.57))
      path(c,'M0 1Q30 -26 39 16L32 5L31 9L22 -1L21 1L14 -4L10 -3Z',col)
      c.restore()
    }
  }else{
    for(let j=0;j<5;j++) {
      const k=r(-31,31),v=r(-104,-68)
      line(c,col,3.2,[0,-39,k*.56,-61,k,v])
      oval(c,col,k,v,21,r(10,19))
      for(let z=0;z<4;z++){
        const d=k+r(-16,17)
        line(c,col,r(.5,2.3),[d,v,d+2,v+r(19,47)])
      }
    }
  }
  c.restore()
}

function tree(c,r,x,y,h,style,fg) {
  const col=fg?black:'#071831'
  if(['marsh','volcano','groves'].includes(style))willow(c,r,x,y,h,col,style!=='groves')
  else if(style==='mesa') {
    const v=h*.57
    line(c,col,6,[x,y,x,y-v])
    line(c,col,4.8,[x-12,y-v*.63,x-12,y-v*.36,x+10,y-v*.36,x+10,y-v*.8])
  } else if(style==='cypress') {
    line(c,col,5,[x,y,x-8,y-h*.68,x+6,y-h*.87])
    for(let i=0;i<8;i++)oval(c,col,x+r(-22,23),y-h*r(.76,1),r(9,34),r(7,16))
  }else fir(c,r,x,y,h,col,fg?'#683d3b':'#674053')
}

function fence(c,x,y) {
  for(let i=0;i<8;i++)rect(c,black,x+i*25,y-20,6,40)
  line(c,black,4,[x,y-13,x+179,y-13])
  line(c,black,4,[x,y-6,x+179,y-6])
}

function inn(c,r,x,y,h) {
  c.save()
  c.translate(x,y)
  c.scale((r()<.48?1:-1)*h/78,h/78)
  const roof=r()<.5?'#823a2f':'#234056'
  rect(c,'#102034',-40,-56,91,69)
  rect(c,'#481f2c',-33,-85,11,47)
  shape(c,roof,[-52,-48,-23,-88,45,-87,62,-48])
  shape(c,pine,[-6,0,-3,-54,34,-84,55,-49,55,0])
  line(c,black,6,[-52,-48,-23,-88,45,-87,62,-48])
  line(c,gold,1.5,[-52,-50,-23,-90,45,-89])
  rect(c,black,-34,-86,14,4)
  rect(c,'#0c1628',-42,-49,43,5)
  for(let k=0;k<4;k++)line(c,'#f3ac652d',1.7,[-48+6*k,-54-k*8,-6+6*k,-54-k*8])
  line(c,'#dc7955',2,[-9,-49,31,-85,53,-52])
  for(let i=0;i<5;i++){
    const k=-32+17*i
    if(r()<.16)continue
    halo(c,k,-28,33,amber,.25)
    rect(c,'#ff8f3d',k,-37,9,19)
    rect(c,'#fff09e',k,-36,9,12)
    rect(c,'#6a2d22',k+4,-37,1.5,19)
    rect(c,'#6a2d22',k,-30,9,1.5)
  }
  rect(c,'#06101c',21,-27,15,30)
  rect(c,gold,23,-25,11,24)
  rect(c,black,27,-24,7,24)
  oval(c,honey,32,-57,6)
  line(c,black,2,[32,-63,32,-51])
  line(c,black,2,[26,-57,38,-57])
  c.restore()
}

// Store a single band, with a low near bank framing the water. On dry
// stretches the river narrows to a thread through trees and hedgerows.
function outskirts(w,z,cells,p,seed) {
  const span=3830,total=w+span
  const c=paper(total,378,Math.min(z,3940/total)), r=random(seed^843508)
  c.translate(0,-532)
  for(let j=0;j<2;j++){
    const edge=[]
    let last=-100
    for(let x=-80;x<=total+100;x+=15){
      const g=under(cells,w,span,x)
      const shore=696+j*92
      const water=g.open ? 1 : clamp(g.shimmer*2.4)
      const y=shore+(j?157:235)*water+(22+j*10)*Math.cos(x*.009+j)+r(-5,6)
      edge.push(x,y)
      if(y>890)continue
      if(r()<.37) {
        if(g.glow>.29 && r()<.22 && x-last>128 && y<815) {
          inn(c,r,x,y+9,r(j?38:26,j?85:58))
          last=x
        }
        else tree(c,r,x,y+6,r(20,j?140:67),g.style,false)
      }
    }
    shape(c,wash(c,655,910,j?'#0d2638':p.high,black),[...edge,total+100,926,-80,926])
    line(c,j?'#2b3142':p.haze,2,edge)
    for(let i=0;i<edge.length;i+=2){
      const x=edge[i],y=edge[i+1]
      if(y>900)continue
      if(j===0) {
        shape(c,'#ffd58924',[x,y+6,x+r(-40,8),y+20,x-69,y+43,x-37,y+17])
        if(r()<.18)lamp(c,x,y+1,r(.8,2.4))
      }else{
        for(let k=0;k<4;k++)line(c,'#ffb76252',r(.6,2),[x-21,y+8+k*6,x+r(5,36),y+10+k*6])
        if(r()<.05)fence(c,x,y+24)
      }
    }
  }
  return (ctx,u)=>ctx.drawImage(c.canvas,-span*u,532,total,378)
}

function glints(w,p,seed) {
  const r=random(seed^722)
  const waves=Array.from({length:435},()=>[r(0,w),Math.pow(r(),1.6),r(4,66)])
  const glow=paper(w,238,.5)
  halo(glow,w*.695,4,339,amber,.68,.45)
  return (c,t,u)=>{
    c.drawImage(glow.canvas,0,tide,w,238)
    for(let i=0;i<waves.length;i++){
      const [xx,y,size]=waves[i],phase=Math.sin(t*(1.12+y)+xx)
      const x=mod(xx-2370*u-186*y*u+10*phase,w)
      c.globalAlpha=.08+.52*(phase+1)*.5
      rect(c,i%4?i%2?p.tusk:pine:gold,x,tide+y*235,size*(.33+y),.74+y*1.5)
    }
    c.globalAlpha=1
  }
}

function headlands(w,z,cells,seed) {
  const r=random(seed^69728)
  const tiles=[]
  for(let i=0;i<3;i++){
    const c=paper(620,289,z)
    oval(c,black,320,299,300,61)
    for(let j=0;j<19;j++) {
      const x=r(90,517), h=r(42,216)*(1-Math.abs(x-310)/450)
      tree(c,r,x,262,h,under(cells,w,1,(i*.499)+w*.46).style,true)
    }
    tiles.push(c.canvas)
  }
  return (c,u)=>{
    const dx=w*4.4*u
    for(let i=0;i<6;i++){
      const x=w*(.935*i+.017)-420-dx
      if(x>-620&&x<w)c.drawImage(tiles[i%tiles.length],x,636,620,289)
    }
  }
}

function birds(c,w,t,u) {
  for(let i=0;i<10;i++){
    const x=mod(195+42*t+u*w+i*26,w+497)-319
    const y=467+55*Math.cos(i*.6)+19*Math.cos(i+t*.36)
    const b=7*Math.sin(t*3+i)
    line(c,ink,2,[x-10,y-b,x-4,y-3-b*.6,x,y,x+4,y-3-b*.6,x+10,y-b])
  }
}

export function countryView(w,z,skyFrom,skyTo,cells,card,seed) {
  const paint=paintbox(card)
  const sky=evening(w,z,card,skyTo,seed)
  const peaks=highlands(w,z,cells,paint,seed)
  const buildings=establishment(w,z,cells,paint,seed,skyFrom,skyTo)
  const water=glints(w,paint,seed)
  const fields=outskirts(w,z,cells,paint,seed)
  const front=headlands(w,z,cells,seed)
  return (c,t,u,shine=0)=>{
    sky(c,t,u,shine)
    peaks(c,u)
    birds(c,w,t,u)
    buildings(c,u)
    water(c,t,u)
    fields(c,u)
    front(c,u)
    rect(c,wash(c,783,925,'#04102000','#07142aaf'),0,782,w,119)
  }
}
