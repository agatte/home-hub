import { TAU, halo, line, oval, random, rect, shape, star, wash } from '../ink.js'
import { turn } from './route.js'

const R=357
const width=960,height=920
const bright='#fff2bd'
const cyan='#7bfff5'

function hoop(c,x,y,r,w,col){
  c.beginPath()
  c.arc(x,y,r,0,TAU)
  c.strokeStyle=col;c.lineWidth=w;c.stroke()
}

function beacon(c,x,y,active){
  halo(c,x,y,active?64:27,active?'255,104,15':'249,132,53',active?1:.88)
  if(active)hoop(c,x,y,15,2,'#ffe496ef')
  oval(c,'#b84307',x,y,active?7:4.8)
  oval(c,active?'#fffae7':'#ffed9e',x,y,active?5.9:3.5)
  if(active)star(c,x,y,23,'#fff8c6')
}

function tray(c){
  const r=random(183)
  rect(c,wash(c,0,height,'#080e22','#111733','#25213d','#1d1231'),0,0,width,height)
  halo(c,445,710,680,'138,65,81',.25)
  for(let j=0;j<1300;j++){
    const x=r(0,width),y=r(0,height)
    oval(c,['#a3ebe97e','#deb168a7','#fff2c1a3'][j%3],x,y,r(.25,1.55))
    if(j%51===0){halo(c,x,y,28,'227,155,76',.5);star(c,x,y,r(3.8,7.5),'#ffde91')}
  }
}

function rose(c,top){
  c.save()
  if(!top)c.rotate(Math.PI)
  c.translate(0,-R-49)
  shape(c,'#f6cb80',[0,26,-9,-3,0,-22,9,-3])
  shape(c,'#913c10',[0,20,0,-19,6,-3])
  shape(c,'#fdf1ae',[-6,-3,0,-19,0,20])
  hoop(c,0,-3,5,3,'#501b11')
  oval(c,'#ffebbe',0,-3,3)
  c.restore()
}

export function frame(c){
  tray(c)
  c.save()
  c.translate(width/2,height/2)
  halo(c,0,0,R*1.34,'64,172,225',.62)
  const k=wash(c,-R,R,'#72371e','#ffe1a2','#804324','#f5bc74','#6e3721')
  for(const [d,w,b] of [[33,33,'#101127'],[52,2,'#c48444'],[48,4,k],[43,2,'#150b0a'],[18,3,'#8e6437'],[14,4,k]]){
    hoop(c,0,0,R+d,w,b)
  }
  c.save()
  for(let j=0;j<180;j++){
    line(c,j%5?'#a97743':'#ffe3a0',j%5?1.4:2.1,[0,R+21,0,R+(j%5?27:38)])
    if(j%5===0)oval(c,k,0,R+43,2)
    c.rotate(TAU/180)
  }
  c.restore()
  for(const x of [-R-49,R+49]){
    const y=wash(c,-28,28,'#7d3913','#ffca7e','#642512','#f7c261','#642512')
    oval(c,'#170d1e',x,0,19,33)
    oval(c,y,x,0,16,29)
    hoop(c,x,0,11,1.5,'#4f1723')
    oval(c,'#190d20',x,0,9)
    oval(c,'#78b6b3',x,0,5)
    oval(c,'#c8f0cb',x-1,-2,2)
  }
  rose(c,true)
  rose(c,false)
  hoop(c,0,0,R,15,'#0b2a47')
  c.restore()
}

function water(c,img){
  c.drawImage(img,-R,-R,R*2,R*2)
  const shade=c.createRadialGradient(-R*.51,-R*.69,0,0,0,R)
  for(const [f,color] of [[0,'#feb36b66'],[.23,'#b98e6542'],[.66,'#02071e1c'],[.862,'#00052188'],[1,'#06071dd8']]){
    shade.addColorStop(f,color)
  }
  oval(c,shade,0,0,R)
  const rim=c.createRadialGradient(0,0,R*.8,0,0,R)
  rim.addColorStop(0,'#0c496200')
  rim.addColorStop(.68,'#25677d55')
  rim.addColorStop(.88,'#22bac790')
  rim.addColorStop(1,'#baf3df')
  oval(c,rim,0,0,R)
}

function station(c,x,y,slant){
  c.save()
  c.translate(x,y);c.rotate(slant)
  halo(c,0,0,119,'69,198,255',.75)
  c.transform(1,.06,.17,.91,0,0)
  rect(c,'#121027',-76,-6,152,12)
  rect(c,wash(c,-4,6,'#b7fdff','#86a0b4','#414765','#0c1d35'),-74,-4,148,9)
  for(const edge of [-1,1]){
    for(const anchor of [edge*67,edge*41]){
      rect(c,'#fad198',anchor-1.6,-21,3.2,42)
      for(const side of [-1,1]){
        const y=side===1?11:-47
        const gold=wash(c,y,y+36,'#fdc881','#894029','#6a2832','#e8802f')
        rect(c,'#100e23',anchor-11,y-1,22,38)
        rect(c,'#ffe4a1',anchor-10,y,20,36)
        rect(c,gold,anchor-9,y+1,18,34)
        for(let i=4;i<=32;i+=4)line(c,'#311a2f',1,[anchor-9,y+i,anchor+9,y+i])
        line(c,'#ffc577',1.5,[anchor,y,anchor,y+36])
      }
    }
    rect(c,'#fcd793',edge*23-2,-15,4,27)
    rect(c,'#70a5ba',edge*23-7,-24,14,14)
    rect(c,'#c1ffff',edge*23-7,-24,14,3)
  }
  const hull=c.createLinearGradient(-11,0,11,0)
  ;['#6884a5','#fff4c1','#bbcbdf','#4f5885','#232544'].forEach((tone,i)=>hull.addColorStop(i/4,tone))
  rect(c,'#151935',-11,-34,22,67)
  rect(c,hull,-9,-33,18,65)
  for(const y of [-26,-17,-8,10,23])rect(c,'#2b3652',-10,y,20,3)
  rect(c,hull,-6,-41,12,10)
  oval(c,'#d6fafa',-2,-1,11)
  oval(c,'#264769',-3,-1,8)
  oval(c,'#89f7fd',-5,-3,3)
  halo(c,-77,-45,32,'255,170,88',.7)
  star(c,-77,-45,12,bright)
  c.restore()
}

// Stroke short visible arcs, with no line joining the far side of the world.
function curve(c,list,subpoint,ink,wide){
  let open=false
  c.beginPath()
  for(const p of list){
    const {x,y,near}=subpoint(p)
    if(!near){open=false;continue}
    if(open)c.lineTo(x,y)
    else c.moveTo(x,y)
    open=true
  }
  c.lineWidth=wide
  c.strokeStyle=ink
  c.stroke()
}

function relay(c,play,project,town){
  const {pass,minute,caught,progress}=play
  const path=pass.samples.map(row=>row.point)
  // A pointer connects the station illustration to the radial projection
  // of the sample. The ornament is neither to scale nor a satellite fix.
  curve(c,path,project,'#070b24bf',7)
  curve(c,path,project,'#3cdbdf',3)
  const track=path.map(project)
  for(const p of track)if(p.visible){
    oval(c,'#09243c',p.x,p.y,5.3)
    oval(c,'#a6ffff',p.x,p.y,3)
  }
  const pointer=track[minute]
  if(!pointer.visible)return null
  const east=track[0].y>track[track.length-1].y
  const x=pointer.x*.70+(east?-89:89)
  const y=pointer.y*.74-115
  const cord=[x,y,pointer.x,pointer.y]
  line(c,'#051330cc',6,cord)
  line(c,cyan,2,cord)
  if(caught && town?.visible){
    const beam=[x,y,town.x,town.y]
    line(c,'#5df7f75c',13,beam)
    line(c,'#fffacb',3.5,beam)
    if(progress<1){
      const t=progress*3%1,u=x+(town.x-x)*t,v=y+(town.y-y)*t
      halo(c,u,v,50,'81,250,255',1)
      star(c,u,v,14,'#fffce5')
      hoop(c,town.x,town.y,18+progress*78,2,'#affffe')
    }
  }
  halo(c,pointer.x,pointer.y,44,'16,225,255',.85)
  hoop(c,pointer.x,pointer.y,11,3,cyan)
  if(!caught)oval(c,'#fcfff7',pointer.x,pointer.y,5)
  return {x,y,slant:east?-.24:.24}
}

export function dial(c,img,chart,view,focus,play) {
  c.save()
  c.translate(width/2,height/2)
  c.save()
  oval(c,'#0b1c36',0,0,R);c.clip()
  water(c,img)
  const face=turn(view)
  const project=p=>{
    const [e,n,z]=face(p)
    const x=e*R*view.zoom,y=-n*R*view.zoom
    return {x,y,near:z>=0,visible:z>=0&&x*x+y*y<=(R-1)**2}
  }
  const points=chart.points.map(project)
  if(!play){
    c.save()
    c.globalAlpha=chart.points.length>100 ? .58 : 1
    for(const arc of chart.path){
      curve(c,arc,project,'#48203777',7)
      curve(c,arc,project,'#fc832779',5)
      curve(c,arc,project,'#ffdf93',2.1)
    }
    // Preserve a lit stop when two sites fall on the same few pixels.
    const marked=new Map()
    for(const [i,p] of points.entries())if(p.visible){
      const id=Math.round(p.x/6)+','+Math.round(p.y/6)
      if(!marked.has(id)||chart.lit?.[i])marked.set(id,{...p,lit:chart.lit?.[i]})
    }
    c.globalAlpha=1
    for(const {x,y,lit} of marked.values()){
      if(!lit){beacon(c,x,y,false);continue}
      halo(c,x,y,42,'39,233,251',.9)
      hoop(c,x,y,8,1.4,cyan)
      star(c,x,y,16,'#ecfffc')
    }
    c.restore()
  }
  const town=points[focus]
  const symbol=play?relay(c,play,project,town):null
  if(town?.visible){
    if(!play&&chart.lit?.[focus])hoop(c,town.x,town.y,22,2,cyan)
    beacon(c,town.x,town.y,true)
  }
  c.restore()
  hoop(c,0,0,R,2,'#bcfbf9')
  if(symbol)station(c,symbol.x,symbol.y,symbol.slant)
  c.restore()
  return points.map(p=>p.visible?{x:p.x+width/2,y:p.y+height/2}:null)
}
