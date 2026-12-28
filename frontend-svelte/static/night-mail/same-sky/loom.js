import { random } from '../ink.js'
import { skies } from './clock.js'

// The two heights are rounded only once, before choosing thresholds.
// Keep a comfortable gap between the eyelets and each relevant seam.
function common([left,right]) {
  const list=[]
  for(const p of left.above.values()) {
    const q=right.above.get(p.n)
    if(!q)continue
    const [l,r]=[p,q].map(x=>Math.round(x.alt))
    list.push({n:p.n,name:p.name,l,r,lo:Math.min(l,r),hi:Math.max(l,r)})
  }
  return list
}

function seam(a,b,stars) {
  const mid=(a+b)/2, margin=Math.min(4,Math.floor((b-a)/2)-1)
  let best=Math.round(mid),bestScore=-Infinity
  for(let n=a+margin;n<=b-margin;n++) {
    let clearance=6
    for(const p of stars)clearance=Math.min(clearance,Math.abs(p.l-n),Math.abs(p.r-n))
    const score=clearance*3-Math.abs(mid-n)*.45+(n%5===0?2:0)
    if(score>bestScore){best=n;bestScore=score}
  }
  return best
}

export function clears({low,high},s) {
  return (low==null || s.lo>low) && (high==null || s.hi<high)
}

export function request({low,high}) {
  if(low==null)return 'Both ends below '+high+'°'
  if(high==null)return 'Both ends above '+low+'°'
  return 'Both ends between '+low+'° and '+high+'°'
}

function three(target,x,y,low,high) {
  const choices=[target,x,y]
  return {target,choices,low,high}
}

// Prefer decoys high on opposite sides. For nearby towns the two skies
// may be nearly identical, so each puzzle works with just vertical gaps.
function outer(all,used,up,gap) {
  const level=p=>up?p.lo:-p.hi
  const ordered=all.slice().sort((a,b)=>level(b)-level(a))
  const star=ordered.find(p=>!used.includes(p))
  if(!star)return null
  const rest=ordered.filter(p=>level(p)<=level(star)-gap)
  if(rest.length<2)return null
  const first=(arr,side)=>arr.reduce((a,b)=>(up?a[side]>b[side]:a[side]<b[side])?a:b)
  const a=first(rest,'l')
  const b=first(rest.filter(p=>p!==a),'r')
  const edge=Math.max(level(a),level(b))
  const choices=[star,a,b]
  return up ? three(star,a,b,seam(edge,star.lo,choices),null)
    : three(star,a,b,null,seam(star.hi,-edge,choices))
}

function ribbon(all,used,gap) {
  const pool=all.filter(p=>!used.includes(p))
  pool.sort((a,b)=>Math.abs(a.l+a.r-84)-Math.abs(b.l+b.r-84))
  for(const star of pool) {
    const a=pool.find(p=>p.hi>=star.hi+gap)
    const b=pool.find(p=>p!==a && p.lo<=star.lo-gap)
    if(a && b) {
      const low=seam(b.lo,star.lo,[star,a,b]), high=seam(star.hi,a.hi,[star,a,b])
      return three(star,a,b,low,high)
    }
  }
  return null
}

// Keep a separate color for each star in the finished pair of charts.
// Shuffle the destination spools and the two alternatives independently.
function arrange(rounds) {
  let seed=911
  for(const {target} of rounds)seed=Math.imul(seed,283)+target.n*4096+target.l*91+target.r
  const rand=random(seed)
  const unused=[0,1,2]
  for(const round of rounds) {
    const slot=unused.splice(Math.floor(rand(0,unused.length)),1)[0]
    const rest=round.choices.slice(1)
    if(rand()>.5)rest.reverse()
    rest.splice(slot,0,round.target)
    round.choices=rest
  }
  return rounds
}

// Each knot contributes a different star to the finished sky.
export function knots(views) {
  const stars=common(views)
  for(const gap of [13,10,8,6]) {
    const all=stars.filter(p=>p.lo>=(gap>=10?10:4) && p.hi<90)
    const first=outer(all,[],true,gap)
    if(!first)continue
    const remaining=all.filter(p=>!first.choices.includes(p))
    const second=outer(remaining,[],false,gap) || (gap===6 && outer(all,[first.target],false,gap))
    if(!second)continue
    const rest=remaining.filter(p=>!second.choices.includes(p))
    const last=ribbon(rest,[],gap) || (gap===6 && ribbon(all,[first.target,second.target],gap))
    if(last)return arrange([first,second,last])
  }
  return null
}

export function sampler(pair,time) {
  const views=skies(pair,time)
  const rounds=knots(views)
  if(!rounds)return null
  return {pair,time,rounds,views,threads:rounds.map(r=>({...r.target,slot:r.choices.indexOf(r.target)}))}
}
