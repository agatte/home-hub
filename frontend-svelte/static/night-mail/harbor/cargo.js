import { clamp, halo, lerp, line, mod, oval, path, rect, shape, smooth, star, wash } from '../ink.js'
import { at } from './harbor.js'
import { postcat } from './postcat.js'
import { gleam } from './sea.js'
import { weigh } from './shipment.js'

const deep='#0a1e31', cream='#fff2be', gold='#f8b25c'
export const symbols = {
  air:'M-16 -2Q-11 -11 4 -10C20 -10 20 5 4 6Q-9 7 -16 -2ZM-5 6L-3 12H5L7 5M-12 -6L-18 -8V4L-12 2M-12 -2H14',
  rail:'M-14 9H14M-12 9V-6Q-11 -13 0 -13T12 -6V9M-12 0H12M0 0V-12M-8 9L-14 15M8 9L14 15M-8 5H-5M5 5H8',
  watch:'M-9 14L-5 -2H5L9 14ZM-6 4L7 7M-8 -2H8M-5 -3V-10H5V-3M-8 -10L0 -15 8 -10M-14 -9L-10 -7M14 -9L10 -7M-13 14H13',
  post:'M-15 -10H15V10H-15ZM-15 -10L0 2L15 -10M-6 -2L-15 10M6 -2L15 10',
  ferry:'M-16 -2L-8 10H8L16 -2L-11 9M-15 -2L0 4M-10 -2L0 -12L10 -2M0 -12V3',
  album:'M-14 -14H14V14H-14ZM-9 9V-8L-2 -3H2L9 -8V9ZM-5 2V4M5 2V4'
}
export const sealInk={air:'#176660',rail:'#953e36',post:'#a23f2e',ferry:'#28466f',watch:'#954025',album:'#305c74'}

function loadOne(c,bag,focused) {
  const postal=!!bag.address
  if(focused)halo(c,0,-34,100,'255,207,52',.88)
  rect(c,deep,-50,-66,100,68)
  rect(c,postal?'#a34222':'#6c3f32',-47,-62,94,61)
  rect(c,wash(c,-61,-3,postal?'#ffffde':'#ffd184',postal?'#e3b55e':'#b67845'),-45,-61,89,55)
  rect(c,postal?'#d7472f':'#90442b',-40,-63,7,58)
  rect(c,postal?'#d7472f':'#90442b',34,-63,6,58)
  rect(c,cream,-46,-61,91,4)
  rect(c,deep,-49,-58,98,2.2)
  const x=postal?-16:0
  oval(c,postal?cream:'#fff1b9',x,-30,postal?17:22)
  c.fillStyle=deep
  c.textAlign='center'
  c.textBaseline='middle'
  c.font='bold '+(postal?'32':'37')+'px Georgia, serif'
  c.fillText(String(bag.weight),x,-27,32)
  if(postal) {
    const col=sealInk[bag.address]
    oval(c,deep,18,-30,21)
    oval(c,col,18,-30,19)
    at(c,18,-31,.91,0,()=>path(c,symbols[bag.address],null,cream,3.3))
  }
  for(const j of [-1,1])oval(c,gold,36*j,-51,1.9)
  if(focused){
    line(c,'#fffacc',4,[-48,0,-48,-65,48,-65,48,0,-48,0])
    star(c,41,-59,13,'#fffce3')
  }
}

// One address sits on top. In a winning trim there is exactly one in
// each hold. Its position is also the seat for Fig's front paws.
export function stack(bags) {
  const positions=new Array(bags.length)
  for(const side of [-1,1]){
    const keys=bags.map((_,i)=>i).filter(i=>bags[i].side===side)
    const wide=keys.length===5
    const bottom=wide?3:2, z=wide?.76:1
    keys.forEach((i,j)=>{
      const top=j>=bottom
      const n=top?keys.length-bottom:Math.min(keys.length,bottom)
      const col=top?j-bottom:j
      const x=side*(190+z*102*(col-(n-1)/2))
      positions[i]={x,y:top?-85-64*z:-85,z}
    })
  }
  return positions
}

// A damped roll settles before Fig leaves the wheelhouse.
export function roll(diff) {
  return Math.sign(diff)*Math.min(.089,.033*Math.sqrt(Math.abs(diff)))
}

export function boarding(bags) {
  const trim=weigh(bags)
  const i=bags.findIndex(b=>b.address&&b.side===trim.seat)
  const perch=stack(bags)[i]
  return {side:trim.seat, x:perch.x, y:perch.y-66*perch.z}
}

// Locations and arc are relative to the launch. Both feet remain
// planted through the crouch and the weight transfer after contact.
export function jump(seat,pose) {
  const u=clamp((pose-.21)/.57)
  return {x:seat.x*u,y:lerp(-166,seat.y,u)-296*u*(1-u)}
}

function stacks(c,bags,chosen,transition) {
  const to=stack(bags)
  const p=smooth(transition?.progress??1)
  const arc=4*p*(1-p)
  const a=transition?.from
  const raised=transition?.i
  const draw=i=>{
    const end=to[i],start=a?.[i]||end
    const {x,y,z}=end
    at(c,lerp(start.x,x,p),lerp(start.y,y,p)-(i===raised?116:0)*arc,
        lerp(start.z,z,p),i===raised?.13*arc:0,()=>loadOne(c,bags[i],i===chosen))
  }
  for(let i=0;i<bags.length;i++)if(i!==raised)draw(i)
  if(raised!=null)draw(raised)
}

export function basePose(L,t,bags,transition,pose) {
  const {diff}=weigh(bags)
  const still=transition?.progress??1
  const tilt=lerp(roll(transition?.diff??diff),roll(diff),smooth(still))
  const board=smooth((pose-.78)/.17)
  const settle=pose>.77?Math.sin((pose-.77)*27)*.013*(1-board)*Math.sign(diff):0
  return {x:L.w*.5+4*Math.sin(.58*t),y:L.boatY+2.7*Math.sin(1.63*t),s:L.boatScale,
    angle:tilt*(1-board)-settle+.003*Math.sin(t*1.22)}
}

export function launch(c,L,t,hull,bags,chosen,transition,pose=0) {
  const {x,y,s,angle}=basePose(L,t,bags,transition,pose)
  at(c,x,y,s,0,()=>{
    oval(c,'#081b31ac',0,10,344,26)
    oval(c,'#01152d93',0,24,241,22)
    // Only the disturbed surface between the crests catches the reflection.
    for(let i=0;i<8;i++) {
      const y=i*6
      c.save()
      c.beginPath()
      c.rect(-415,y,830,5)
      c.clip()
      c.translate(8*Math.sin(i*1.69+2*t),6)
      c.scale(1,-.33)
      c.rotate(angle)
      c.globalAlpha=.34-i*.032
      c.drawImage(hull,-377,-170,758,188)
      c.restore()
    }
    gleam(c,-211,9,240,t)
    gleam(c,205,4,313,t+.42)
    c.save()
    c.rotate(angle)
    c.drawImage(hull,-377,-170,758,188)
    stacks(c,bags,chosen,transition)
    c.save()
    const side=weigh(bags).seat || 1
    if(pose>0) {
      const {x,y}=jump(boarding(bags),pose)
      c.translate(x,y)
    } else c.translate(0,-166)
    c.scale(side,1)
    postcat(c,t,pose)
    c.restore()
    for(let i=-1;i<=1;i+=2){
      line(c,deep,5,[i*78,-85,i*310,-90])
      line(c,gold,2,[i*78,-87,i*310,-92])
    }
    c.restore()
    const tide=Math.sin(1.63*t)
    // The water stays level when the crates make the boat list.
    path(c,'M-340 0Q-317 2 -280 2Q-237 -3 -147 3L-106 0L-66 5Q31 -3 111 5Q220 0 304 2L315 7L218 24L-244 28Z','#0e3049b0')
    for(const d of [-1,1]) {
      const u=angle*d*10
      at(c,260*d,-2-tide,1,0,()=>{
        c.scale(d,1)
        c.globalAlpha=clamp(.52+u)
        path(c,'M-61 6L-32 1Q29 3 57 -8L71 -4L52 -1L132 -4L35 4L17 9Z','#73c5bc')
        line(c,cream,2,[-42,4,13,1,43,-4,56,-9])
      })
    }
    if(pose>.75 && pose<1){
      for(let i=0;i<12;i++){
        const u=mod((pose-.75)*4+i*1.3,1),a=i*18
        oval(c,cream,side*(160+a),2-47*u*(1-u),2,4*(1-u))
      }
    }
  })
}
