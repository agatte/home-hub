// The Starling. Match a light above the airship and a mailbag below it.
// Clocks advance only from step(). The same rules also work a move at a time.
import { clamp, lerp, smooth } from '../ink.js'
import { encode } from '../post/code.js'

const routes = ['0213','0231','1320','2013','3102','3120']
export const heights = ['High','Middle','Low']
export const sky = h => 104 + h * 128
export const hook = post => 310 + sky(post)
export const stars = [.21, .5, .79]
export const reach = 41
export const launchY = 353
export const dockY = 536

// A postmark has its own wind, independent of the order of play.
// This is a paint seed. Never use it to identify a card.
export function inkSeed(card) {
  let seed = 84
  for (const ch of encode(card)) seed = (Math.imul(seed,33) ^ ch.charCodeAt(0)) >>> 0
  return seed
}

export function letter(card, first=false) {
  const seed=inkSeed(card)
  const posts=routes[first ? 0 : seed % routes.length].split('').map(Number)
  const high=160+(seed>>>5)%90
  const low=574+(seed>>>14)%84
  const goal=(seed>>>25)%2 ? [high,low] : [low,high]
  return { seed, posts, goal }
}

// Curve through the two controls. Endpoints share the craft's lamp and the beacon.
export function thread(u, gust) {
  const n=clamp(u)*3, i=Math.min(2, Math.floor(n)), t=n-i
  const a=i===2 ? gust[0] : launchY
  const b=i===0 ? launchY : gust[i-1]
  const d=i===2 ? dockY : gust[i]
  const e=i===0 ? gust[1] : dockY
  return b + .5*t*((d-a)+t*(2*a-5*b+4*d-e + t*(3*(b-d)-a+e)))
}

export function lit(run) {
  return stars.map(u=>Math.abs(thread(u,run.gust)-thread(u,run.letter.goal))<=reach)
}

export function flight(card,first=false) {
  return {
    letter:letter(card,first), stage:'cover', elapsed:0,
    height:1, winch:0, manual:false, selected:false, waiting:false,
    mail:[], choices:[], inStride:0, assisted:false, auto:false,
    gust:[392,398], handle:0
  }
}

export function post(r) {
  return r.letter.posts[Math.min(r.mail.length,3)]
}
export const fork = j => j===1 || j===2
export function options(r) {
  const j=post(r)
  return heights.map((height,h)=>{
    const slack=j-h
    if(slack!==0 && slack!==1)return null
    const seal=slack?'Moon':'Sun'
    const name=r.choices.length===0 ? (slack?'Owl':'Whale') : (slack?'Meteors':'Lanterns')
    return {height,h,slack,seal,name:fork(j) ? name : seal}
  })
}

export function aligned(r) {
  return r.selected && r.height+r.winch===post(r)
}

function stage(r,name) {
  r.stage=name
  r.elapsed=0
}
function approach(r) {
  stage(r,'approach')
  r.waiting=r.selected=false
  if(!r.manual)r.winch=clamp(post(r)-r.height)
}

export function depart(r,auto=false) {
  if(r.stage!=='cover')return
  r.auto=auto
  if(auto)r.manual=false
  approach(r)
}

export function steer(r,h) {
  if(r.stage!=='approach'||!Number.isInteger(h)||h<0||h>2)return
  r.height=h
  r.selected=true
  if(!r.manual)r.winch=clamp(post(r)-h)
}
export function rig(r,manual) {
  r.manual=manual
  if(!manual)r.winch=clamp(post(r)-r.height)
}

function catchMail(r) {
  const j=post(r)
  if(fork(j))r.choices.push(r.winch)
  if(!r.waiting&&!r.auto&&r.elapsed>=passTime)r.inStride++
  r.mail.push({height:r.height,winch:r.winch})
  r.waiting=false
  stage(r,'exchange')
}

export function wind(r,handle,y) {
  if(r.stage!=='wind'||!Number.isFinite(y)||(handle!==0&&handle!==1))return
  r.handle=handle
  r.gust[handle]=Math.round(clamp(y,112,690))
}
export function guide(r) {
  if(r.stage!=='wind')return
  r.assisted=true
  r.gust=r.letter.goal.slice()
}
export function send(r,still=false) {
  if(r.stage!=='wind' || !lit(r).every(Boolean))return
  stage(r,still?'arrival':'send')
}

function onward(r) {
  if(r.mail.length<4)approach(r)
  else stage(r,'wind')
}

// Still mode also serves as a manual advance for slower readers.
export function advance(r) {
  if(r.stage==='approach' && aligned(r)){
    catchMail(r)
    onward(r)
  }else if(r.stage==='exchange')onward(r)
  else if(r.stage==='send')stage(r,'arrival')
  else if(r.stage==='wind')send(r,true)
}

// The jib and the mail hook line up in 4.4 seconds. If help is needed,
// hold well to the right of Fig, so the ship never covers the choice.
export const passTime = 4.4
export const handoff = 1.25
export const glide = 3.3
export const stopAt = passTime * .82
export function step(r,dt) {
  if(!(dt>0) || !Number.isFinite(dt))return
  r.elapsed+=Math.min(dt,.1)
  if(r.stage==='approach') {
    if(r.auto && r.elapsed>=1 && !aligned(r)) {
      const pick=options(r).filter(o=>o!==null)
      steer(r,pick[(r.letter.seed>>>(8+r.mail.length))%pick.length].h)
    }
    if(r.elapsed>=stopAt && !aligned(r)){
      r.elapsed=stopAt
      r.waiting=true
    }
    if(r.elapsed>=passTime && aligned(r))catchMail(r)
  }else if(r.stage==='exchange' && r.elapsed>=handoff)onward(r)
  else if(r.stage==='wind' && r.auto) {
    for (let i=0;i<2;i++) {
      const u=smooth((r.elapsed-.55-i*1.05)/1.1)
      r.gust[i]=lerp(392+6*i,r.letter.goal[i],u)
    }
    if(r.elapsed>3.8)send(r)
  }else if(r.stage==='send' && r.elapsed>=glide)stage(r,'arrival')
}

export function distance(r) {
  if(r.stage==='cover')return 0
  const part=passTime+handoff
  if(r.stage==='approach')return (r.mail.length+r.elapsed/part)/4
  if(r.stage==='exchange')return (r.mail.length-1+(passTime+r.elapsed)/part)/4
  return 1
}
