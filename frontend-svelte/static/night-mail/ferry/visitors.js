// The tiny travelers are illustrations. Only their named inputs are readings.
// Inlet y=0 joins the far bank, water and the start of the reflection.
import { amber, halo, honey, ink, lamp, line, oval, rect, shape } from '../ink.js'
import { goes, plane, station } from '../post/carriers.js'

export function shortwave(c,t,channel) {
  // Seven frequencies. Higher ones emit a more closely spaced pulse.
  const x = 0, top=-111
  line(c,ink,4,[-18,0,0,top,18,0])
  for(let j=1;j<=7;j++) {
    const y=top*(1-j/7), b=18*j/7
    line(c,j%2?'#c94038':ink,2.7,[-b,y,b,y,-b+.8,y-16,b-.8,y-16,b,y])
  }
  line(c,ink,2,[0,top,0,top-15])
  const f=(t*(.34+.064*channel))%1
  for(const dx of [-1,1]) for(let j=0;j<3;j++) {
    const q=(f+j/3)%1
    c.beginPath()
    const a=dx>0?0:Math.PI
    c.arc(x,top-15,8+q*77,a-.79,a+.79)
    c.strokeStyle='rgba(255,243,155,'+.85*(1-q)+')'
    c.lineWidth=1.7
    c.stroke()
  }
  lamp(c,x,top-15,3.7)
  halo(c,x,top-15,49,amber,.95*(1-f))
}

function train(c,t,beats) {
  const base=-28
  line(c,ink,6,[-700,base,700,base])
  line(c,'#ffde9a',1.4,[-700,base-.8,700,base-.8])
  for(let x=-700;x<700;x+=45) {
    line(c,ink,2.3,[x,base,x,1,x+45,base,x+45,1,x,base])
  }
  // A short tap lights one compartment. A long one lights all three.
  c.translate((t*68+60)%1600-550,base)
  express(c,t,beats)
}

export function express(c,t,beats){
  for(let i=0;i<beats.length;i++){
    const x=-103-i*53
    rect(c,'#822a28',x,-23,49,21)
    rect(c,ink,x-2,-25,53,4)
    rect(c,ink,x,-5,53,4)
    for(let j=0;j<3;j++){
      rect(c,j===1 || beats[i]==='-'?'#ffed9c':'#612934',x+5+j*14,-18,11,9)
    }
    lamp(c,x+24,-14,1.6)
  }
  rect(c,'#a93b2f',-50,-31,19,26)
  rect(c,ink,-53,-32,25,4)
  rect(c,ink,-31,-17,27,15)
  line(c,ink,7,[-14,-16,-14,-26])
  rect(c,ink,-21,-28,13,4)
  rect(c,honey,-46,-25,12,8)
  for(let j=-44;j<0;j+=13) oval(c,ink,j,-4,5)
  shape(c,'#ffde7840',[0,-14,88,-26,88,-2])
  lamp(c,-2,-13,3.6)
  for(let i=0;i<19;i++) {
    const u=(i/19+.31*t)%1
    const brim=beats[i%beats.length]==='-'?24:12
    c.globalAlpha=.55*(1-u)
    oval(c,'#ffa98c',-15-u*183,-27-66*Math.sqrt(u)+6*Math.sin(u*22),3+u*brim,4+u*brim*.8)
  }
}

function cutter(c,t,speed,dir) {
  const drift = Math.min(18,speed??4)*.95
  c.translate(165*Math.sin(t*(.045+drift*.0025)),1.7*Math.sin(t*2.2))
  c.rotate(.025*Math.sin(t*1.7))
  if(dir!=null && dir<180)c.scale(-1,1)
  line(c,ink,2,[2,-7,2,-86])
  shape(c,'#ffd16c',[1,-77,-16,-25,-39,-20])
  shape(c,'#fff0bd',[1,-77,-2,-25,-32,-21])
  shape(c,'#b34336',[6,-56,33,-23,6,-25])
  shape(c,ink,[-48,-15,51,-15,33,-2,-34,-2])
  line(c,'#ed7656',2,[-44,-13,47,-13])
  lamp(c,1,-85,2)
  lamp(c,19,-13,3)
  for(let j=0;j<10;j++) {
    const x=-41-j*6
    const y=Math.sin(t*1.8+j*1.3)*.82
    line(c,'#c3eeeeb8',1,[x,y,x-10,y-.5])
  }
}

export function visitors(c,w,t,spec) {
  if(spec.kind!=='card')return
  const r=spec.record
  const scale=Math.min(w/980,1.12)
  c.save()
  c.translate(w/2,0)
  c.scale(scale,scale)
  if(r.kind==='air' || r.kind==='orbit') {
    const iss=r.kind==='orbit'
    const speed=iss?36:42+Math.min(16,r.speed??0)
    const span=1.25*w/scale
    const x=(t*speed+span*.3)%span-span*.5
    const h=iss ? 146+.75*r.elevation : 161
    line(c,'#ffefb766',1.6,[x-231,-h+13,x,-h])
    c.translate(x,-h)
    c.scale(.21,.21)
    if(iss) {
      c.translate(-544,-243)
      station(c,t,r.elevation)
    }else{
      c.translate(-474,-240)
      plane(c,t)
    }
  }else if(r.kind==='sun') {
    c.translate(-194,-182)
    c.scale(.2,.2)
    c.translate(-620,-227)
    goes(c,t)
  }else if(r.kind==='rail'){
    train(c,t+5,r.beats)
  }else if(r.kind==='station'){
    c.translate(-174,0)
    shortwave(c,t,r.channel)
  }else if(r.kind==='water') {
    cutter(c,t,r.speed,r.dir)
  }
  c.restore()
}
