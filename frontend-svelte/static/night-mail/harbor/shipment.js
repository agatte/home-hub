// A launch with two equal holds. The seals on the two biggest parcels
// are for different buildings. In a legal load one is in each hold.
// Fig weighs one, so choosing where to put him also picks the address.
export const stops = ['air','rail','ferry','album','watch','post']
export const docks = {
  air:   ['The Starling',   'Catch letters from an airship and steer the wind.'],
  rail:  ['Midnight Local', 'Set the switches, or take a window seat with Fig.'],
  ferry: ['Two Knocks',     'Send a paper boat and listen for an answer.'],
  album: ['Stamp album',    'Find Fig in 51 pictures. Save your stars on a pass.'],
  watch: ['Night Watch',    'Watch the lighthouse tell time in little stories.'],
  post:  ['Listening Post', 'Make a postcard from a place and a signal.']
}

// Each manifest starts out of trim. Each has two endings, and at
// every unsolved position at least one move brings the boat closer.
/** @type {Array<[number[], number]>} */
const loads = [
  [[1,2,2],1],
  [[1,2,4,4],12],
  [[1,2,4,6],4],
  [[2,3,6,6],3],
  [[1,2,3,6,7],7],
  [[1,2,4,5,9],3]
]

function nextPair(order, stamps) {
  const remaining = order.filter(key=>!stamps.includes(key))
  if(remaining.length<2)return [remaining[0], remaining[0]]
  // Offer each of the six once, then the addresses that are left.
  return stamps.length<3 ? order.slice(2*stamps.length,2*stamps.length+2) : remaining.slice(0,2)
}

export function manifest(stamps, start=0) {
  if(stamps.length>=stops.length)throw new Error('All letters delivered')
  const order=stops.map((_,i)=>stops[(i+start)%stops.length])
  const pair=nextPair(order,stamps)
  const [weights,mask]=loads[stamps.length]
  const bags=weights.map((weight,i)=>({
    weight, address:pair[i-weights.length+2] || '',
    side: mask & (1<<i) ? 1 : -1
  }))
  return {bags, pair}
}

export function weigh(bags) {
  let left=0, right=0
  for(const bag of bags) {
    if(bag.side<0)left+=bag.weight
    else right+=bag.weight
  }
  const diff=right-left
  const seat = Math.abs(diff)===1 ? -diff : 0
  const address = seat ? bags.find(b=>b.address && b.side===seat).address : ''
  return { left, right, diff, seat, address }
}

export function move(bags, i) {
  return bags.map((bag,j)=>i===j ? {...bag, side:-bag.side} : bag)
}

// The manifests are tested from every load, including all parcels in one hold.
export function hint(bags) {
  let best=Math.abs(weigh(bags).diff), which=-1
  for(let i=0;i<bags.length;i++) {
    const amount=Math.abs(weigh(move(bags,i)).diff)
    if(amount<best) { which=i;best=amount }
  }
  return which
}

export function phaseAt(hours) {
  return hours<5||hours>=20?'night':hours<15?'dawn':'dusk'
}

export const nameOf = id=>docks[id][0]
