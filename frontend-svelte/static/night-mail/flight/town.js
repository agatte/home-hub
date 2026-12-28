import { amber, clamp, colour, halo, honey, lamp, line, oval, path, rect, shape, wash } from '../ink.js'

const goldTint='#edaa6d96'
const glass='#ffe3a5',blue='#0c2036', red='#a54332'

function windowBank(c,r,x,y,w,h,light,scale) {
  const sx=scale*6.7, sy=scale*9.2
  for(let j=4;j<h-2;j+=sy){
    const lit=r(.2,.92)
    for(let i=4;i<w-2;i+=sx){
      if(r()>lit)continue
      c.globalAlpha=light*r(.38,.98)
      rect(c,i%3>1?glass:'#ff9e51',x+i,y+j,sx*.45,sy*.57)
    }
  }
  c.globalAlpha=1
}

function highrise(c,r,x,base,w,h,col,light) {
  const floors=r()>.4?1:3
  const lean=r(.46,.8)
  for(let j=0;j<floors;j++) {
    let z=h*(1-j*.093)
    const dx=w*((floors-1-j)*.067),u=x+dx,v=base-z
    rect(c,col,u,v,w-2*dx,z)
    rect(c,'#05112682',u+(w-2*dx)*lean,v,(1-lean)*(w-2*dx),z)
    if(j===0&&r()>.71){
      const k=u+3
      line(c,col,1.6,[k,v,k,v-22])
      oval(c,'#ff8354',k,v-22,2)
    }
    rect(c,'#ffc477ba',u,v,2,z)
    rect(c,'#ffc47780',u,v,w-2*dx,1)
    windowBank(c,r,u,v,w-2*dx,j===floors-1?z:h*.094,light,.92)
  }
}

function needle(c,x,y) {
  c.save()
  c.translate(x,y)
  const rim='#ffbb76'
  for(const dir of [1,-1]) {
    c.save()
    c.scale(dir,1)
    path(c,'M2 0H25Q1 -85 12 -188H6Q-1 -64 2 0Z',blue)
    path(c,'M21 0Q1 -90 10 -184',null,rim,1.5)
    c.restore()
  }
  rect(c,blue,-4,-184,8,184)
  line(c,blue,3,[0,-207,0,-259])
  rect(c,blue,-4,-222,8,18)
  oval(c,blue,0,-193,23,12)
  oval(c,blue,0,-201,31,7)
  oval(c,rim,0,-202,32,3)
  oval(c,blue,0,-205,28,4)
  for(let i=-17;i<20;i+=5) rect(c,glass,i,-198,3,6)
  line(c,rim,2,[-21,-190,21,-190])
  halo(c,0,-197,58,amber,.22)
  lamp(c,0,-259,1.8)
  c.restore()
}

function bridge(c,x,y) {
  c.save()
  c.translate(x,y)
  const a=-203,b=190
  for(const shift of [0,8]){
    for(let j=-1;j<2;j++){
      const v=a+j*(b-a)+shift,pts=[]
      for(let i=0;i<=64;i++){
        const t=i/64,u=v+t*(b-a)
        const z=-182+(j===0 ? 454*t*(1-t) : 128*(1-(j===1 ? 1-t : t)**2))
        pts.push(u,z)
        if(i%2===1)line(c,'#722741c2',1.06,[u,z,u,-51])
      }
      line(c,red,3.8,pts)
      line(c,'#ffb858cf',1.36,pts)
    }
    for(const u of [a,b]){
      rect(c,blue,u-12,-16,38,23)
      rect(c,red,u-5+shift,-195,10,193)
      for(let j=1;j<=4;j++)rect(c,red,u-5,-190+j*40,19,6)
      rect(c,'#ff9b57',u-5+shift,-195,2.8,152)
      lamp(c,u-2+shift,-193,1.53)
    }
  }
  rect(c,red,-596,-53,1190,8)
  line(c,'#56203c',3,[-596,-45,594,-45])
  for(let i=-540;i<570;i+=15)rect(c,glass,i,-53,5,2)
  for(const side of [1,-1]) {
    c.save()
    c.scale(side,1)
    for(let i=0;i<4;i++)rect(c,red,430+i*48,-46,5,47)
    shape(c,blue,[461,4,519,-19,541,-35,565,-36,571,-57,605,-58,666,-21,726,4])
    for(let i=0;i<7;i++)rect(c,honey,570+8*i,-24+5*Math.sin(i),3,3)
    c.restore()
  }
  c.restore()
}

function spire(c,x,y,h,r) {
  c.save()
  c.translate(x,y)
  c.scale(h/180,h/180)
  rect(c,blue,-30,-74,60,80)
  shape(c,blue,[-41,-71,0,-98,41,-71])
  shape(c,blue,[-14,-74,-12,-124,0,-191,12,-124,14,-74])
  for(let i=-9;i<11;i+=7){
    rect(c,glass,i,-116,4,18)
    oval(c,glass,i+2,-116,2,5)
  }
  for(let i=-20;i<26;i+=12)rect(c,'#ffc172',i,-60,6,r(16,31))
  line(c,'#ffb369',1.8,[-12,-124,0,-182])
  line(c,'#f6924a',2,[-9,-124,11,-124])
  oval(c,glass,0,-88,6)
  lamp(c,0,-190,2)
  c.restore()
}

export function beacon(c,x,y,s,t) {
  c.save()
  c.translate(x,y)
  c.scale(s,s)
  const sweeper=Math.sin(t*.54)
  c.save()
  c.translate(0,-127)
  c.scale(sweeper,1)
  const beam=c.createLinearGradient(0,0,336,0)
  beam.addColorStop(0,'#fff8b692')
  beam.addColorStop(1,'#ffe6ac00')
  shape(c,beam,[0,-7,334,-71,334,10,0,6])
  c.restore()
  shape(c,blue,[-20,3,-11,-121,11,-121,20,3])
  shape(c,wash(c,-118,0,'#fff2d4','#cf7b4c'),[-18,3,-10,-119,2,-119,6,3])
  shape(c,'#b64631',[-16,-32,-14,-56,15,-56,17,-32])
  for(let i=0;i<3;i++)rect(c,blue,-5,-94+i*31,4,7)
  rect(c,blue,-16,-116,32,5)
  rect(c,blue,-10,-141,20,28)
  rect(c,honey,-8,-136,16,19)
  shape(c,blue,[-17,-139,0,-157,17,-139])
  line(c,blue,2,[0,-149,0,-164])
  lamp(c,0,-127,6.1)
  c.restore()
}

// Six whimsical skylines for the sample run, based on a small area
// around each town's point in the atlas. Elsewhere use the region.
function landmark(p) {
  if(p.region)return ''
  const near=(lat,lon,size=.31)=>Math.abs(p.lat-lat)<size && Math.abs(p.lon-lon)<size
  if(near(47.6,-122.33))return 'tower'
  if(near(37.73,-122.64,.47))return 'bridge'
  if(near(39.76,-104.95))return 'station'
  if(near(41.86,-87.64))return 'loop'
  if(near(32.78,-79.94))return 'steeple'
  if(near(43.65,-70.25))return 'beacon'
  return ''
}

export function pier(c,r,p,x,y,light,ground) {
  const mark=landmark(p)
  if(mark==='loop') {
    for(let i=-5;i<6;i++)highrise(c,r,x+i*55,y,r(37,74),r(88,148),i%2?'#0e2445':'#233355',.85)
    highrise(c,r,x-95,y,66,218,'#16264a',.98)
    highrise(c,r,x+45,y,43,143,'#121e36',.92)
    for(let i=-86;i<-37;i+=38) {
      line(c,blue,3,[x+i,y-190,x+i,y-271])
      lamp(c,x+i,y-271,1.3)
    }
  } else if(mark==='tower')needle(c,x,y)
  else if(mark==='bridge')bridge(c,x,y)
  else if(mark==='station'){
    rect(c,blue,x-98,y-51,196,58)
    shape(c,blue,[x-105,y-50,x-75,y-65,x+83,y-65,x+104,y-50])
    for(let i=-90;i<97;i+=10)rect(c,honey,x+i,y-42,5,26)
    highrise(c,r,x-24,y,48,108,blue,1)
    shape(c,blue,[x-27,y-108,x,y-128,x+27,y-108])
    oval(c,honey,x,y-92,12)
    line(c,blue,2,[x-6,y-95,x,y-92,x+4,y-99])
    lamp(c,x,y-128,2)
  } else if(mark==='steeple')spire(c,x,y,223,r)
  else if(mark==='beacon'||ground.shimmer>.32)beacon(c,x,y,1.14,2.5)
  else if(light>.67)highrise(c,r,x-33,y,59,154,blue,.84)
  else spire(c,x,y,122,r)
}

export function town(c,r,x,y,glow,p,far=false) {
  const col=far?colour(p.high,p.dark,.5):colour(p.dark,blue,.65)
  for(let j=0;j<3;j++) {
    const width=r(18,62)
    const h=Math.floor(r(9,32)+glow**2*r(12,far ? 191 : 134))
    const a=x+r(-64,49)
    if(h>69||glow>.71||r()<glow*.34)highrise(c,r,a,y,width,h,col,far ? .59 : .85)
    else {
      rect(c,col,a,y-h,width,h)
      const roof=y-h,peak=a+width*r(.36,.65)
      const pitch=r()
      if(pitch<.49) {
        const top=roof-r(6,25)
        shape(c,col,[a-2,roof,peak,top,a+width+3,roof])
        line(c,goldTint,1,[a-2,roof,peak,top])
        if(pitch<.25)rect(c,col,a+3,top,5,roof-top)
      }else if(pitch<.69){
        oval(c,col,a+.5*width,roof,width*.5,r(6,19))
        line(c,col,1.6,[peak,roof-7,peak,roof-31])
      }else rect(c,col,a-1,roof-2,width+3,5)
      windowBank(c,r,a,y-h,width,h-4,clamp(.36+glow*.53),.76)
      rect(c,'#e89764a2',a,y-h,1.4,h)
    }
  }
}
