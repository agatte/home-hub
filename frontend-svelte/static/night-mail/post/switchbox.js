import { random } from '../ink.js'
import { encode } from './code.js'

// Each handle exchanges one neighboring pair. A permutation can have
// several solutions. Measure from the player's actual switch positions.
export function route(lines, mask) {
  const mail = [0,1,2,3]
  lines.forEach((y,i) => {
    if (mask & (1<<i)) [mail[y],mail[y+1]] = [mail[y+1],mail[y]]
  })
  return mail
}

function weight(mask) {
  let n = 0
  for (; mask; mask &= mask-1) n++
  return n
}

export function nextHandle(layout,mask) {
  let remaining = Infinity, lever = -1
  for (const option of layout.solutions) {
    const difference = mask^option
    if (!difference) return {remaining:0,lever:-1}
    if (weight(difference) < remaining) {
      remaining = weight(difference)
      lever = Math.log2(difference & -difference)
    }
  }
  return {remaining,lever}
}

export function signalSeed(record) {
  let n = 218
  for (const ch of encode(record)) n = Math.imul(n ^ ch.charCodeAt(0), 16777619)
  return n >>> 0
}

const rounds = [[3,2],[4,3],[5,3],[5,4],[6,4],[6,5],[6,4],[6,5],[6,6]]

// The first run teaches the levers. Every further tour has its own
// shuffle. At six levers this weave can send the letters in all 24 orders.
export function switchbox(record, round) {
  const [size, target] = rounds[round < rounds.length ? round : 4 + (round-4)%5]
  const dice = random(signalSeed(record)+Math.imul(1771,round))
  const ends = () => dice()<.5 ? [0,2] : [2,0]
  const lines = [...ends(),1,...ends(),1].slice(0,size)
  const ways = Array.from({length:1<<size},(_,i)=>route(lines,i))
  const orders = new Map()
  for(const [i,way] of ways.entries()) {
    const code = way.join('')
    if(!orders.has(code)) orders.set(code,[])
    orders.get(code).push(i)
  }

  // Start with four misdirected letters and a unique shortest repair.
  const options = []
  for(const [start,way] of ways.entries()) {
    for(const solutions of orders.values()) {
      const goal = ways[solutions[0]]
      if(goal.some((v,i)=>v===way[i]))continue
      const distances = solutions.map(mask=>weight(start^mask))
      if(Math.min(...distances)===target && distances.filter(v=>v===target).length===1) {
        options.push({start,goal,solutions})
      }
    }
  }
  return {lines,...options[Math.floor(dice()*options.length)]}
}
