import { random } from '../ink.js'
import { bags } from './letters.js'

// Only this copy of the game keeps the shift. A sorted envelope is
// neither a visit to a place nor a stamp on a player's own letter.
function deal(number) {
  const dice=random(1401+number*103)
  const pile=[0,1,2,3,4,5]
  for(let i=pile.length-1;i>0;i--){
    const at=Math.floor(dice(0,i+1))
    const kept=pile[i]
    pile[i]=pile[at]
    pile[at]=kept
  }
  return pile
}

export function newBag(number) {
  const bundle=bags[number]
  const {letters,reply}=bundle
  const original=letters[reply.index]
  return {
    number,bundle,
    slots:letters.map((_,i)=>i).sort((a,b)=>letters[a].town.localeCompare(letters[b].town,'en')),
    pile:number===0?[3,1,4,2,0,5]:deal(number),
    returning:{...reply,to:original.by,by:original.to,from:'Postmark lost'},
    filed:/** @type {number[]} */([]),
    done:false
  }
}

export function shift() {
  return {run:0, log:bags.map((_,i)=>newBag(i))}
}

export function current(run) {
  if(run.done)return null
  return run.pile.length?run.bundle.letters[run.pile[0]]:run.returning
}

export function saveForLater(run) {
  if(run.pile.length>1)run.pile.push(run.pile.shift())
}

// A reply reopens all six pigeonholes. Match it to the place where
// the writer received the original letter, not the town on its stamp.
export function post(run,letter,target) {
  if(!letter||letter!==current(run)||!run.slots.includes(target))return 'stale'
  if(!run.pile.length) {
    if(run.bundle.reply.index!==target)return 'miss'
    run.done=true
    return 'home'
  }
  if(!run.pile.includes(target))return 'stale'
  if(run.pile[0]!==target)return 'miss'
  run.filed.push(run.pile.shift())
  return 'sent'
}

export function town(index,label) {
  const place=index.search(label).find(p=>p.label===label&&!p.region)
  if(!place)throw new Error('Unknown sorting address')
  return place
}
