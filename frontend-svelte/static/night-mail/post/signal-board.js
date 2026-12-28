import { clamp, halo, line, oval, path, rect, wash } from '../ink.js'
import { route } from './switchbox.js'

const colours=['#ffd06d','#68ede1','#ff8c86','#c6adff']
const shapes=[
  'M0 -10L2.9 -3.1L10 -2.9L4.4 2L6 9L0 5.3L-6 9L-4.4 2L-10 -2.9L-2.9 -3.1Z',
  'M4 -9A10 10 0 1 0 9 4A8.5 8.5 0 0 1 4 -9Z',
  'M0 9C-2 6 -10 1 -10 -4C-10 -10 -3 -10 0 -5C3 -10 10 -10 10 -4C10 1 2 6 0 9Z',
  'M0 -10L9 0L0 10L-9 0Z'
]
const dark='#061222', cream='#ffefb9', brass='#d19655'
export const names=['star','moon','heart','diamond']

export function spacing(w,h,lines) {
  const border=clamp(w*.08,29,55), gap=(w-2*border)/lines.length
  const pitch=(h-57)/4
  const y=i=>5+pitch*(i+.5)
  const x=i=>border+gap*(i+.5)
  return {x,y,border,gap,pitch}
}

function seal(c,id,x,y,size,lit) {
  c.save()
  c.translate(x,y)
  c.scale(size/16,size/16)
  if(lit)halo(c,0,0,36,'255,189,83',.44)
  oval(c,'#010b16',0,1,17.5)
  oval(c,lit?cream:brass,0,0,16)
  oval(c,dark,0,0,14.5)
  if(lit)oval(c,colours[id],0,0,12.5)
  path(c,shapes[id],lit?dark:null,lit?null:colours[id],1.9)
  c.restore()
}

function grip(c,x,y,cross,hint,i) {
  c.save()
  c.translate(x,y)
  const dir=cross?1:-1
  if(hint)halo(c,0,-2,59,'243,174,57',.97)
  oval(c,'#121424',0,0,19)
  oval(c,hint?cream:brass,0,0,17)
  oval(c,'#392537',0,0,15.3)
  line(c,'#080e1d',11,[-8*dir,10,9*dir,-10])
  line(c,cream,4,[-8*dir,10,9*dir,-10])
  c.translate(dir*2,-5)
  oval(c,'#241822',0,0,14)
  oval(c,wash(c,-13,14,hint?'#fffded':cross?'#ffead8':'#d0efdc',
    hint?'#ffd46d':cross?'#e98d63':'#58b5ba',hint?'#dfa640':cross?'#8c3738':'#1f6474'),0,-1,13)
  oval(c,hint?'#fee3a5':cross?'#802e2d':'#0f4551',0,-1,10.5)
  c.textAlign='center'
  c.textBaseline='middle'
  c.font='bold 14px Arial, sans-serif'
  c.fillStyle=hint?dark:'#fff5d6'
  c.fillText(String(i+1),0,0)
  c.restore()
}

// Follow the very same polyline as the enamel track. The white letter
// passes through each switch at its real position in the player's solution.
function mail(c,p,phase,colour) {
  if(phase<=0||phase>=1)return
  const x=p[0]+phase*(p.at(-2)-p[0])
  let i=2
  while(i<p.length-2 && x>p[i])i+=2
  const dy=p[i+1]-p[i-1], dx=p[i]-p[i-2]
  const y=p[i-1]+(x-p[i-2])*dy/dx
  c.save()
  c.translate(x,y)
  halo(c,0,0,28,'255,207,93',.88)
  c.rotate(.5*Math.atan2(dy,dx))
  rect(c,dark,-11,-8,22,16)
  rect(c,cream,-9.5,-6.5,19,13)
  line(c,'#8d482a',1.3,[-9,-6,0,1.5,9,-6])
  oval(c,dark,0,.5,3)
  oval(c,colour,0,.5,2)
  c.restore()
}

export function signalBoard(c,w,h,layout,mask,hint,trace,pulse=1) {
  const {lines,goal}=layout
  const {x,y,gap,pitch,border}=spacing(w,h,lines)
  const order=route(lines,mask)
  const mid=h-24,plate=h-51
  const radius=Math.min(pitch*.438,17)
  const a=border*.48
  const pen=(ink,size,...points)=>line(c,ink,size,points)
  rect(c,wash(c,0,plate,'#061626','#0d3040','#081a2b'),0,0,w,h)
  rect(c,wash(c,plate,h,'#78462f','#3c2530','#251829'),0,plate,w,51)
  for(const yy of [2,plate,plate+3,h-3])pen('#c7884d',1,2,yy,w-2,yy)
  for(const xx of [14,w-14]){
    oval(c,dark,xx,mid-1,4)
    oval(c,brass,xx,mid-2,3.6)
    pen('#543439',1.7,xx-2,mid-4,xx+2,mid)
  }

  // Each switch has a plate immediately behind the two affected lines.
  // Its column is a single hit target, including the grip below the tracks.
  for(const [i,b] of lines.entries()){
    const cx=x(i),cy=y(b+.5)
    const width=Math.min(66,gap*.93)
    const selected=hint===i
    pen(selected?cream:'#88694e',1.5,cx,cy,cx,mid)
    rect(c,'#111b2a',cx-width/2,cy-pitch*.91,width,pitch*1.82)
    c.lineWidth=selected?2.8:1.1
    c.strokeStyle=selected?cream:'#dcac65ab'
    c.strokeRect(cx-width/2,cy-pitch*.91,width,pitch*1.82)
    for(const side of [-1,1])oval(c,selected?cream:brass,cx+side*(width*.5-4),cy,1.6)
  }
  const letters=[]
  const paths=[0,1,2,3].filter(i=>i!==trace)
  if(trace>=0)paths.push(trace)
  for(const id of paths){
    let row=id
    const p=[a,y(row)]
    for(const [i,b] of lines.entries()) {
      if((mask&(1<<i)) && (row===b||row===b+1)) {
        const reach=Math.min(gap*.33,22)
        p.push(x(i)-reach,y(row))
        row=b+(row===b?1:0)
        p.push(x(i)+reach,y(row))
      }
    }
    p.push(w-a,y(row))
    const colour=colours[id],on=trace===id
    c.save()
    if(trace>=0&&!on)c.globalAlpha=.3
    line(c,dark,on?11:9,p)
    line(c,colour+'55',on?9:7,p)
    line(c,colour,on?5:3,p)
    if(on)line(c,'#fff5dc',1.5,p)
    c.restore()
    if(trace<0||on)letters.push({p,colour})
  }

  for(const [i,b] of lines.entries()){
    const crossed=!!(mask&(1<<i))
    if(!crossed) {
      for(const sign of [-1,1]){
        pen('#c9a25d',1.6,x(i)+sign*4,y(b+.5)-4,x(i)+sign*4,y(b+.5)+4)
      }
    }
    grip(c,x(i),mid,crossed,hint===i,i)
  }
  for(const {p,colour} of letters)mail(c,p,pulse,colour)
  for(let row=0;row<4;row++){
    if(row===trace)halo(c,a,y(row),48,'255,195,71',.95)
    seal(c,row,a,y(row),Math.min(a-1.4,radius),true)
    seal(c,goal[row],w-a,y(row),Math.min(a-1.4,radius),order[row]===goal[row])
  }
}
