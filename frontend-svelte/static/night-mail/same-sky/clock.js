import { solarHeight } from '../post/almanac.js'
import { navigators } from '../post/navigators.js'

const minute=60000
export const sample=Date.UTC(2026,11,27,3,15)
export const stamp=t=>new Date(t).toISOString().slice(0,16)
export const now=()=>Math.floor(Date.now()/minute)*minute

export function instant(day,hour) {
  const mark=day+'T'+hour
  if(!/^(18|19|20|21)\d{2}-\d\d-\d\dT\d\d:\d\d$/.test(mark))return null
  const t=Date.parse(mark+':00Z')
  return Number.isFinite(t) && stamp(t)===mark?t:null
}

// At night the stars are still only calculated positions. Both places
// use the very same instant, including across the Alaska date line.
export function skies(pair,time) {
  return pair.map(p=>({
    sun:solarHeight(time,p),
    above:new Map(navigators(time,p.lat,p.lon).map(x=>[x.n,x]))
  }))
}

export function light(sun) {
  if(sun>=0)return 'Day'
  if(sun>-18)return 'Twilight'
  return 'Night'
}

export function bearing(p) {
  if(!p)return 'Below horizon'
  if(p.alt>=89.5)return 'Overhead'
  const dir='N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW'.split(' ')
  return dir[Math.round(p.az/22.5)%16]+' · '+(p.alt<.5?'<1':Math.round(p.alt))+'° up'
}

export function hourglass(pair,start,threads) {
  const tick=i=>start+i*10*minute
  // Only 145 marks. Look at each Sun first, then the actual stitched
  // stars. No guarantee of simultaneous darkness during a polar summer.
  const marks=Array.from({length:145},(_,i)=>{
    const t=tick(i)
    return pair.map(p=>solarHeight(t,p))
  })
  function find(n) {
    for(let i=0;i<marks.length;i++) {
      if(marks[i].every(h=>h<=-6) &&
        skies(pair,tick(i)).every(view=>(view.above.get(n)?.alt??0)>=15))return i
    }
    return -1
  }
  return {tick,marks,afterglow:threads.map(p=>find(p.n))}
}
