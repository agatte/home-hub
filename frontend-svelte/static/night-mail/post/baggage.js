import { amber, halo, line, oval, paper, path, random, rect, shape, star, wash } from '../ink.js'
import { littlePaw } from '../tabby.js'
import { fig } from '../album/frame.js'
import { paw } from '../album/press.js'
import { node } from './controls.js'
import { tally } from './satchel.js'

// The four stickers on the luggage match the four parts of the save.
export function figures(count,skipZero=false) {
  return [[count.cards,'card'],[count.finds,'Fig find'],[count.letters,'sorted letter'],[count.stars,'star']]
    .filter(([n])=>n||!skipZero)
    .map(([n,s])=>n+' '+s+(n===1?'':'s')).join(' · ')
}

export function bagPanel(bag,heading,detail,buttons) {
  const count=tally(bag)
  const panel=node('div','','travel-bag')
  const body=node('div')
  try{
    const cover=luggage(count)
    cover.setAttribute('aria-hidden','true')
    panel.append(cover)
  }catch{/* A missing illustration must not block local saves. */}
  const caption=node('p',figures(count),'bag-total')
  if(bag.samples.length)caption.append(node('span','Includes '+bag.samples.length+' sample '+(bag.samples.length===1?'star':'stars')+'.'))
  body.append(node('h3',heading),caption)
  if(buttons.length){
    const row=node('div','','row')
    row.append(...buttons)
    body.append(row)
  }
  if(detail)body.append(node('p',detail,'small'))
  panel.append(body)
  return panel
}

const ink='#101931',brass='#ffd98d',cream='#ffefc9'

function platform(c) {
  const rand=random(3208)
  rect(c,wash(c,0,176,'#101d36','#165069','#f58953'),0,0,360,208)
  halo(c,159,126,190,amber,.89)
  for(let j=0;j<54;j++)oval(c,cream,rand(0,360),rand(3,88),rand(.35,1.15))
  for(let i=0;i<360;){
    const y=rand(58,118),w=rand(13,29)
    rect(c,'#152740',i,y,w,140)
    for(let k=i+4;k<i+w-3;k+=6)
      for(let j=y+6;j<131;j+=9)rect(c,rand()>.48?brass:'#365974',k,j,2.7,4.8)
    i+=w
  }
  rect(c,wash(c,141,212,'#62454a','#111d33'),0,139,360,69)
  for(let j=140;j<=206;j+=12)line(c,'#fa966958',1,[0,j,360,j])
  for(const x of [29,331]){
    rect(c,ink,x-6,0,12,140)
    rect(c,'#39616a',x-4,0,2,140)
    rect(c,ink,x-11,123,22,17)
    rect(c,brass,x-9,120,18,2)
    path(c,'M'+(x-48)+' 0 q48 14 48 55 q0-41 48-55',ink,ink,3)
    halo(c,x,78,46,amber,.78)
    oval(c,brass,x,78,5,8)
    oval(c,cream,x,78,3,7)
  }
  halo(c,179,182,180,'0,6,13',.84,.23)
}

export function luggage(count) {
  const c=paper(360,208,2)
  platform(c)
  const leather=wash(c,83,189,'#f0a04d','#ac452e','#72252a')
  // Fig has already taken the window seat.
  const tail='M272 182 Q302 206 324 182 C348 151 300 152 307 166 Q321 172 296 171Z'
  path(c,tail,ink,'#ffcb77',1)
  c.save()
  c.clip(new Path2D(tail))
  path(c,'M321 155L317 166M338 170L316 168M327 186L313 175M308 198L304 181',null,'#76656b',5)
  c.restore()
  rect(c,ink,66,76,228,84)
  path(c,'M65 109 L69 42 Q69 33 82 33 H276 Q289 33 290 45 L295 111Z',ink,ink,6)
  path(c,'M66 103 L70 44 Q70 34 82 34 H277 Q287 34 289 45 L293 103Z',
    wash(c,26,99,'#cb6b39','#7f382e','#432434'),brass,2)
  path(c,'M74 101 L78 49 Q78 42 84 42 H276 Q282 42 282 48 L285 102Z','#271b31','#662936',4)
  for(const dir of [-1,1]){
    c.save()
    c.translate(180,96)
    c.scale(dir,1)
    c.rotate(.25)
    rect(c,cream,18,-47,61,48)
    for(let i=20;i<78;i+=8)rect(c,'#d24d38',i,-46,4,3)
    path(c,'M18 -43 L48 -24 79 -43',null,'#b88656',1.4)
    oval(c,'#b83d2d',48,-23,6)
    c.restore()
  }
  halo(c,179,51,84,amber,.87)
  c.save()
  c.translate(180,56)
  c.scale(2.42,2.33)
  fig(c,0,0,-1,false)
  c.restore()
  path(c,'M64 96 Q64 85 76 85 H284 Q296 85 296 96 L304 172 Q305 186 291 186 H69 Q54 186 56 172Z',leather,ink,5)
  path(c,'M59 111 H301 M62 94 H298 M64 180 H297',null,brass,2.2)
  path(c,'M63 116 H299',null,'#64202a',5)
  for(const x of [89,271]){
    rect(c,'#532533',x-13,86,26,98)
    for(const off of [-10,10])for(let y=88;y<182;y+=6)rect(c,'#e89a58',x+off,y,1.3,3)
    rect(c,ink,x-12,103,24,33)
    rect(c,'#bd6c36',x-11,105,22,28)
    rect(c,brass,x-10,105,20,23)
    oval(c,ink,x,115,3)
    rect(c,ink,x-1,115,2,7)
  }
  for(const d of [-1,1]){
    littlePaw(c,180+d*33,87,2.66)
  }
  for(const [i,k] of ['cards','finds','letters','stars'].entries()){
    const x=120+40*i
    c.save()
    c.translate(x,147)
    c.rotate(x%80===0?.14:-.17)
    if(count[k]) {
      oval(c,ink,0,1,18)
      oval(c,cream,0,0,17)
      oval(c,k==='finds'?'#b63e2f':'#115566',0,0,15)
      if(k==='finds')paw(c,0,1,.42,cream)
      else if(k==='stars')star(c,0,0,12,brass)
      else if(k==='letters'){
        rect(c,cream,-10,-7,20,14)
        path(c,'M-10 -7 L0 1 10 -7',null,'#85402c',1.6)
        oval(c,'#b63828',0,1,2.7)
      }else{
        shape(c,cream,[-12,6,-3,-6,1,0,5,-4,12,6])
        oval(c,brass,5,-7,3)
      }
    }else{
      oval(c,'#682431',0,1,8)
      oval(c,brass,0,0,4)
      oval(c,'#ec9a42',0,1,2)
    }
    c.restore()
  }
  return c.canvas
}
