import { places } from '../album/punch.js'
import { shift } from '../sort/mail.js'
import { addTicket, readTicket, serial } from '../sort/ticket.js'
import { encode } from './code.js'
import { addRecords, bookLimit } from './directory.js'

// A bag is a deliberate download, separate from the LP1 book and the pictures.
// No current address, unfinished letter, search, imported weather or sky table.
const edition='Night Mail Bag 1'
const fields=['edition','cards','finds','ticket','visits','samples']
const damaged=()=>{throw new Error('This travel bag is incomplete or damaged. Try the original JSON file.')}

// A small check for copying mistakes, never proof of who made a file.
function tag(data) {
  const text=JSON.stringify(data)
  let h=2166136261
  for(let i=0;i<text.length;i++)h=Math.imul(h^text.charCodeAt(i),16777619)
  return (h>>>0).toString(16).padStart(8,'0')
}

// Each stop remembers its most recently caught pass. Replacing a coordinate
// table with an identical copy must never change which stops are lit.
export const trackId=orbit=>orbit?.xyz?tag([orbit.start,orbit.step,orbit.xyz]):null
const sites=list=>new Set(list.map(r=>r.site))

export function pack(desk) {
  const {stars,finds,sorting}=desk.progress
  const marked=(list,map)=>[...sites(list)].filter(id=>map.has(id)).map(id=>[id,map.get(id)])
  const bag={
    edition,cards:desk.cards.map(encode),finds:places.filter(ab=>finds.has(ab)),
    ticket:serial(sorting.log),visits:marked(desk.cards,stars.visits),
    samples:marked(desk.samples,stars.samples)
  }
  return {...bag,check:tag(bag)}
}

function checkMarks(list,allowed) {
  if(!Array.isArray(list)||list.length>allowed.size)damaged()
  for(const mark of list){
    if(!Array.isArray(mark)||mark.length!==2||!allowed.delete(mark[0])||
      typeof mark[1]!=='string'||!/^[a-f0-9]{8}$/.test(mark[1]))damaged()
  }
}

function incoming(index,samples,value) {
  if(Object.keys(value).length!==fields.length+1||
    ![...fields,'check'].every(k=>Object.hasOwn(value,k)))damaged()
  const {cards,finds,ticket,visits,samples:example}=value
  if(!Array.isArray(cards)||cards.length>bookLimit||!readTicket(ticket))damaged()
  const list=cards.map(code=>{
    const record=index.receive(code)
    if(encode(record)!==code)damaged()
    return record
  })
  if(new Set(cards).size!==cards.length)damaged()
  if(!Array.isArray(finds)||finds.length>places.length||new Set(finds).size!==finds.length||
    !finds.every(ab=>places.includes(ab)))damaged()
  checkMarks(visits,sites(list))
  checkMarks(example,sites(samples))
  if(value.check!==tag(Object.fromEntries(fields.map(k=>[k,value[k]]))))damaged()
  return list
}

export function tally(bag) {
  const cards=bag.cards.length,finds=bag.finds.length
  const letters=addTicket(shift().log,bag.ticket)
  const stars=bag.visits.length+bag.samples.length
  return {cards,finds,letters,stars}
}

// Nothing changes until the player approves a preview. A duplicate, a stale
// preview or an overfull book must never partly advance the other games.
export function inspectBag(index,desk,raw) {
  if(typeof raw!=='string'||raw.length>48000)damaged()
  let bag
  try { bag=JSON.parse(raw) } catch { return null }
  if(bag?.edition!==edition)return null
  const list=incoming(index,desk.samples,bag)
  const next=addRecords(desk.cards,list)
  const existing=pack(desk)
  const sky=trackId(index.db.orbit)
  const trial=shift()
  addTicket(trial.log,existing.ticket)
  const added={
    cards:next.length-desk.cards.length,
    finds:bag.finds.filter(ab=>!existing.finds.includes(ab)).length,
    letters:addTicket(trial.log,bag.ticket),
    stars:0
  }

  // An older souvenir can fill an empty spot. Only a catch from the
  // current sky can replace a stamp and light that stop again.
  let relit=0
  function changes(key){
    const here=new Map(existing[key])
    return bag[key].filter(([id,pass])=>{
      if(!here.has(id)){added.stars++;return true}
      if(pass===sky&&here.get(id)!==sky){relit++;return true}
      return false
    })
  }
  const visits=changes('visits'), samples=changes('samples')
  const fresh=relit>0||Object.values(added).some(Boolean)
  function accept() {
    if(!fresh||trackId(index.db.orbit)!==sky||JSON.stringify(pack(desk))!==JSON.stringify(existing))return false
    if(added.cards)desk.change(next,next[next.length-1],!existing.cards.length)
    const {stars,sorting,finds}=desk.progress
    for(const [id,pass] of visits)stars.visits.set(id,pass)
    for(const [id,pass] of samples)stars.samples.set(id,pass)
    for(const ab of bag.finds)finds.add(ab)
    if(added.letters)addTicket(sorting.log,bag.ticket)
    return true
  }
  return {list,bag,added,relit,fresh,accept}
}
