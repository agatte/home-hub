import { editions } from '../../album/registers.js'
import { windowFace } from './panels.js'

// The globe already sorted the trip. Keep every visit in that order
// and spread short groups around the six faces. Neither book nor
// postmarks are passed to the printer.
export function windows(index,sites,chart,start){
  const base=Math.floor(start/6)*6
  const stops=sites.slice(base,base+6)
  const drawings=editions(index,[]).all
  const order=stops.map((_,i)=>Math.floor(6*i/stops.length))
  const pieces=Array.from({length:6},(_,slot)=>{
    const i=order.indexOf(slot)
    if(i<0)return {slot}
    const s=stops[i],ab=s.state.ab
    return {
      slot,pos:base+i,ab,title:s.name,region:!!s.region,
      lit:!!chart.lit?.[base+i],plate:drawings.find(p=>p.ab===ab)
    }
  })
  const front=order[start-base]
  return {pieces,front,base,count:stops.length,total:Math.ceil(sites.length/6)}
}

export function panels(pieces) {
  return pieces.map(piece=>windowFace(piece,1.2))
}
