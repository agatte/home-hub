import { encode } from '../post/code.js'
import { cardPattern } from '../ferry/passages.js'
import { byJourney } from '../post/directory.js'
import { manifest, move, stops, weigh } from './shipment.js'

// The quay keeps a tiny tally in the page. It deliberately doesn't own a
// copy of the book. Even a souvenir only sees the seals and the state art.
export function newShift(start=0) {
  return {
    start, seals:/** @type {{key:string,ab:string}[]} */ ([]), bags:manifest([],start).bags,
    sent:false, carry:false, offset:0
  }
}

export function moveBag(shift, i) {
  if(shift.sent || !Number.isInteger(i) || !shift.bags[i])return false
  shift.bags=move(shift.bags,i)
  return true
}

export function send(shift, ab) {
  if(shift.sent)return false
  const {address}=weigh(shift.bags)
  if(!address || shift.seals.some(s=>s.key===address))return false
  shift.seals.push({key:address, ab})
  shift.sent=true
  return true
}

export function advance(shift) {
  if(!shift.sent)return false
  if(shift.seals.length===stops.length) {
    const {carry,offset}=shift
    Object.assign(shift,newShift((shift.start+1)%stops.length),{carry,offset})
  } else {
    const keys=shift.seals.map(s=>s.key)
    shift.sent=false
    shift.bags=manifest(keys,shift.start).bags
  }
  return true
}

// A deck of samples never enters the book. A real stop can only come
// from the book after the player chooses it in the current tab.
export function cargoFrom(index,samples,cards,shift) {
  const own=shift.carry && cards.length>0
  const source=own?byJourney(cards):samples
  const i=shift.seals.length-Number(shift.sent)
  const pos=(i+(own?shift.offset:0))%source.length
  const record=source[pos]
  const place=index.get(record.site)
  return {
    own, pos, count:source.length, ab:place.state.ab, label:place.label,
    record:own?record:null, lights:cardPattern(record)
  }
}

export function choose(shift,cards,own) {
  if(shift.sent)return
  shift.carry=own && cards.length>0
  shift.offset=shift.carry?(cards.length-shift.seals.length%cards.length)%cards.length:0
}

// A book edit can change the order or remove a location. Keep the solved
// puzzles, but never exhibit a removed state on an old launch or print.
export function refile(shift,index,samples,oldCards,nextCards) {
  if(!oldCards.length || (!shift.carry && !shift.seals.length))return
  const ids=new Set(nextCards.map(encode))
  if(oldCards.some(r=>!ids.has(encode(r)))) {
    shift.carry=false
    shift.offset=0
    shift.seals.forEach((s,i)=>{s.ab=index.get(samples[i].site).state.ab})
    return
  }
  if(!shift.carry)return
  const before=cargoFrom(index,samples,oldCards,shift)
  const i=shift.seals.length-Number(shift.sent)
  const selected=encode(before.record)
  const pos=byJourney(nextCards).findIndex(r=>encode(r)===selected)
  if(pos>=0)shift.offset=(pos-i+6*nextCards.length)%nextCards.length
}

export function replies(shift) {
  const k=shift.seals.at(-1)?.key
  if(shift.seals.length===1)return '“There. You forgot to weigh the postman.”'
  if(shift.seals.length===6)return '“All six lights. Look up.”'
  return {
    air:'“The pilot left a window open for me.”',
    rail:'“The conductor saved me the warm seat.”',
    ferry:'“Two taps. Someone’s home.”',
    post:'“I can hear the sea inside the paper.”',
    album:'“I put my paw on that one.”',
    watch:'“He blinks twice when he sees us.”'
  }[k]
}
