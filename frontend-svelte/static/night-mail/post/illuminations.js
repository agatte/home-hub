import { amber, colour, fir, halo, honey, ink, lamp, line, oval, paper, path, random, rect, shape, star, TAU, wash } from '../ink.js'
import { launch, paintBoat } from '../launch.js'
import { grain } from '../sky.js'
import { goes, plane, rail, station } from './carriers.js'

const light = '#ffeab8'
const paperWhite = '#fff7d5'
const dark = '#0b1428'
const colors = {
  orbit: ['#030d24','#082756','#2d5488','#7d8aaa','#f4b88a'],
  sun: ['#130f2e','#412462','#914571','#eb7052','#ffda6a'],
  station: ['#08152f','#1b3c62','#448494','#ce976e','#ffe697'],
  water: ['#071b36','#0a3653','#3b7c88','#b78a87','#ffedb5'],
  air: ['#232342','#79527a','#e07f65','#ffbe77','#ffd4a6'],
  rail: ['#0c1a30','#29315c','#614573','#bd5662','#ffbd7f']
}

function clouds(c,r,h) {
  for (let i = 0; i < 16; i++) {
    const x=r(0,960), y=r(80,h-20), w=r(130,460), height=w*r(.015,.14)
    c.globalAlpha=r(.22,.52)
    const p=[x-w*.52,y]
    for(let j=1;j<28;j++){
      const f=j/28
      p.push(x+w*(f-.5),y-height*Math.pow(Math.sin(f*Math.PI),2)*r(.75,1))
    }
    p.push(x+w*.5,y,x+w*.15,y+2)
    shape(c, wash(c,y-height,y,'#65366300','#fbb79999','#ffcf89'),p)
    line(c, light,1.8,[x+w*.05,y+6,x+w*.32,y+6])
  }
  c.globalAlpha=1
}

function lights(c,r,n,x,y,w,h) {
  for(let i=0;i<n;i++){
    const a=r(0,TAU), d=r()**2
    const sx=x+w*d*Math.cos(a),sy=y+h*d*Math.sin(a)
    if (i%9===0) halo(c,sx,sy,17,amber,.21)
    rect(c,i%4 ? honey : '#fff3d4',sx,sy,r(1,4),r(.7,2.1))
  }
}

function limb(c, r) {
  // City ribbons curve around a painted planet. No marks imply ground tracks.
  c.save()
  c.translate(623,1743)
  c.rotate(-.12)
  for(const [h, a] of [[1440,.08],[1418,.16],[1407,.45],[1400,.62],[1395,1]]) {
    c.globalAlpha=a
    oval(c,a===1?'#fff6cd':'#85dcff',0,0,h)
  }
  c.globalAlpha=1
  c.beginPath()
  c.arc(0,0,1391,0,TAU)
  c.clip()
  rect(c,wash(c,-1392,-1030,'#ffe29e','#607792','#15294c','#081930','#020b16'),-1250,-1393,2500,600)
  for (let n=0;n<53;n++) {
    const x=r(-940,630), y=-Math.sqrt(1390*1390-x*x)+r(2,248)
    const arr=[x,y]
    for(let i=0;i<18;i++)arr.push(x+i*14,y+Math.sin(i*.41+n)*11+i*(x/120)+r(-4,4))
    line(c,n%4?'#6696ba3d':'#d7eff62b',r(1,11),arr)
    if(n%3===0) {
      line(c,'#ffaa4144',1.3,arr)
      lights(c,r,120,x,y,88,19)
    }
  }
  for(let i=0;i<14;i++) {
    const a=r(-.5,.2),d=r(1070,1370)
    const x=d*Math.sin(a),y=-d*Math.cos(a)
    halo(c,x,y,90,amber,.4,.35)
    lights(c,r,130,x,y,164,39)
  }
  c.restore()
  halo(c,236,383,330,'255,165,88',.63)
  halo(c,236,383,171,'255,242,193',.92,.21)
}

function terrain(c,r,kind) {
  for(let i=0;i<4;i++){
    const a = ['#675878','#465379','#233958','#11243b'][i]
    const p=[-4,463],h=kind==='air'?210:143
    const peak=r(.01,.024),off=r(0,20), mountain=x=>436-h*(1-i*.21)*(.73+.27*Math.cos(x*peak+off)+.12*Math.sin(.035*x+off)+.045*Math.sin(.081*x))
    for(let x=-4;x<=968;x+=4)p.push(x,mountain(x)+r(-3,3))
    p.push(968,466)
    shape(c,wash(c,239,442,a,colour(a,'#7c8998',.45)),p)
    for(let n=0;n<32;n++){
      const x=r(0,960), y=mountain(x)
      shape(c,'#ffcf9b15',[x,y,x+r(3,12),y+14,x-45,y+54])
    }
    if(i===3)for(let x=0;x<960;x+=3)fir(c,r,x,mountain(x)+10,r(14,41),a)
  }
  for(let i=0;i<72;i++){
    const x=r(4,956),w=r(5,22),y=435-r(3,33)
    rect(c,ink,x,y,w,450-y)
    shape(c,ink,[x-2,y+1,x+w*.45,y-7,x+w+2,y+1])
    if(r()<.7)lamp(c,x+3,y+4,r(.9,2.5))
  }
  rect(c,wash(c,438,588,'#566883','#364761','#0c1c34'),0,438,960,150)
  for(let i=0;i<640;i++){
    const x=r(0,960),y=r(438,590)
    rect(c,i%3 ? '#8fa6bb37' : '#101b3457',x,y,r(1,61),r(.6,3.4))
  }
}

function radioMast(c) {
  path(c,'M482 491l66 -331 68 331zm-75 0l141 -331 137 331',null,ink,3)
  rect(c,ink,546,107,5,306)
  for(let i=0;i<11;i++) {
    const y=160+i*29,w=5+i*5.1,col=i%3?'#b64637':light
    line(c,col,4,[548-w,y,548+w,y,544-w,y+29,552+w,y+29,548-w,y])
    line(c,ink,3,[548-w-4,y,548+w+4,y])
  }
  for(let i=0;i<3;i++) {
    const y=180+i*42
    line(c,ink,5,[493,y,602,y])
    for(const x of [506,586])rect(c,ink,x,y-20,4,37)
    oval(c,light,529,y+13,17,8,.62)
    lamp(c,598,y,3)
  }
  for(const y of [120,127,145])line(c,'#f7b37a',2,[521,y,579,y])
  path(c,'M0 595V536Q223 482 453 471Q836 426 960 487V600Z',dark)
  rect(c,'#a54737',332,395,122,88)
  shape(c,ink,[318,410,364,361,431,361,471,410])
  shape(c,'#e49a52',[329,410,364,371,395,410])
  rect(c,'#522739',331,410,65,76)
  for(const x of [343,370,408,433]) {
    rect(c,light,x,424,12,22)
    rect(c,'#815352',x+5,424,2,22)
    halo(c,x,434,43,amber,.37)
  }
  rect(c,ink,405,351,13,30)
}

function weatherMooring(c,t) {
  const y=468+5*Math.sin(t*1.4)
  c.save()
  c.translate(697,y)
  c.rotate(.064*Math.cos(1.6*t))
  path(c,'M-66 0l-23 -42 39 -9 87 -3 54 12 -27 42Z','#a33727',dark,7)
  oval(c,'#ffb24e',0,-43,87,11)
  rect(c,ink,-32,-94,63,52)
  rect(c,'#f6a934',-26,-91,52,45)
  line(c,ink,5,[-51,-49,-18,-169,18,-169,51,-49])
  for(let i=0;i<3;i++)line(c,ink,4,[-24-i*8,-158+i*30,35+i*6,-124+i*30])
  rect(c,ink,-31,-179,62,14)
  rect(c,light,-12,-206,24,28)
  rect(c,ink,-16,-210,32,5)
  line(c,ink,3,[0,-210,0,-252,24,-252])
  for(let i=0;i<3;i++)oval(c,ink,24+17*Math.sin(t*4+i*2.1),-251,6,4)
  lamp(c,0,-190,6+Math.cos(t*2)*3)
  c.restore()
  oval(c,'#9bcbdc',700,y+2,94,3)
}

let boat
// Backdrop and grain are painted once per tuning change.
export function illustration(stamp) {
  const {kind,site} = stamp
  const r=random(site ^ 3187)
  const stage=paper(960,588)
  const palette=colors[kind]
  rect(stage,wash(stage,0,413,...palette),0,0,960,588)
  const starMap=[]
  for(let j=0;j<410;j++){
    const x=r(0,960),y=r(0,320)
    if(j%24===0)starMap.push([x,y])
    oval(stage,j%4?'#e9f9fc95':'#fff5d3',x,y,r(.25,1.62))
  }
  const moonX=kind==='station'||kind==='orbit'?189:r(.14,.32)*960
  const moonY=kind==='sun'?213:r(89,150)
  const radius=kind==='sun'?130:kind==='orbit'?29:55
  halo(stage,moonX,moonY,radius*3.5,amber,.32)
  oval(stage,wash(stage,moonY-radius,moonY+radius,paperWhite,'#ffebaf','#ffb471'),moonX,moonY,radius)
  if(kind==='orbit'){
    limb(stage,r)
  }else{
    clouds(stage,r,339)
    terrain(stage,r,kind)
    if(kind==='station')radioMast(stage)
  }
  const texture=stage.createPattern(grain(),'repeat')
  if(!boat&&kind==='water')boat=paintBoat(1.8)
  const trees=paper(960,588)
  for(let i=0;i<80;i++){
    const x=r(-25,132),left=i%2
    fir(trees,r,left?x:960-x,606,r(35,265)*(1-x/180),dark,'#7a4c4c')
  }
  return function draw(c,t=0) {
    c.save()
    c.drawImage(stage.canvas,0,0)
    starMap.forEach(([x,y],i)=>star(c,x,y,4+3*Math.cos(t*1.15+i*1.7),'#fff4cccf'))
    if(kind==='orbit'){
      station(c,t,stamp.elevation)
    }else{
      if(kind!=='station') {
        for(let i=0;i<54;i++){
          const f=i/54, y=440+148*f
          const dx=Math.sin(i*48+t)*f*69
          rect(c,'#ffbe797a',moonX+dx-23-24*f,y,14+36*f+Math.sin(i+t*1.7)*13,1.7)
        }
      }
      if(kind==='air')plane(c,t*(.8+Math.min(25,stamp.speed??0)*.025))
      if(kind==='rail')rail(c,t,stamp.beats)
      if(kind==='sun'){
        goes(c,t)
        // A normalized trace of eight magnetometer samples.
        const points=stamp.trace.flatMap((v,i)=>[40+i*127,486-v*1.7])
        line(c,'#fff2aabc',2.5,points)
        for(let i=0;i<points.length;i+=2)lamp(c,points[i],points[i+1],3)
      }
      if(kind==='water'){
        weatherMooring(c,t)
        launch(c,boat,318+65*Math.sin(t*.27),494,1.38,t,.8,0,2)
      }
      if(kind==='station'){
        for(let i=0;i<4;i++) {
          const f=(.25*i+t*.23)%1
          c.globalAlpha=1-f
          c.strokeStyle='#ffdc7b'
          c.lineWidth=2.5
          for(const d of [-1,1]) {
            const a=d===1?0:Math.PI
            c.beginPath()
            c.arc(548,105,26+f*211,a-.64,a+.64)
            c.stroke()
          }
        }
        c.globalAlpha=1
        lamp(c,548,106,6+Math.sin(t*6)*3)
      }
      if(kind!=='water')c.drawImage(trees.canvas,0,0)
    }
    rect(c,texture,0,0,960,588)
    c.restore()
  }
}
