import { places } from '../album/punch.js'
import { shift } from '../sort/mail.js'
import { addTicket, readTicket, serial } from '../sort/ticket.js'
import { encode } from './code.js'
import { addRecords, bookLimit } from './directory.js'

// A bag is a deliberate download, separate from the LP1 book and the pictures.
// No current address, unfinished letter, search, imported weather or sky table.
const edition='Night Mail Bag 1'
const fields=['edition','cards','finds','ticket','visits','samples','track']
const damaged=()=>{throw new Error('This travel bag is incomplete or damaged. Try the original JSON file.')}

// A small check for copying mistakes, never proof of who made a file.
function tag(data) {
  const text=JSON.stringify(data)
  let h=2166136261
  for(let i=0;i<text.length;i++)h=Math.imul(h^text.charCodeAt(i),16777619)
  return (h>>>0).toString(16).padStart(8,'0')
}

const trackId=orbit=>orbit.start+'-'+tag([orbit.step,orbit.xyz])
const sites=list=>new Set(list.map(r=>r.site))

export function pack(index,desk) {
  const {stars,finds,sorting}=desk.progress
  const {orbit}=index.db
  const marked=(list,set)=>stars.orbit===orbit?[...sites(list)].filter(id=>set.has(id)):[]
  const visits=marked(desk.cards,stars.visits)
  const samples=marked(desk.samples,stars.samples)
  const bag={
    edition,cards:desk.cards.map(encode),finds:places.filter(ab=>finds.has(ab)),
    ticket:serial(sorting.log),visits,samples,
    track:visits.length||samples.length?trackId(orbit):''
  }
  return {...bag,check:tag(bag)}
}

function checkList(list,allowed) {
  if(!Array.isArray(list)||list.length>allowed.size||new Set(list).size!==list.length||
    !list.every(k=>allowed.has(k)))damaged()
}

function incoming(index,samples,value) {
  if(Object.keys(value).length!==fields.length+1||
    ![...fields,'check'].every(k=>Object.hasOwn(value,k)))damaged()
  const {cards,finds,ticket,visits,samples:example,track}=value
  if(!Array.isArray(cards)||cards.length>bookLimit||!readTicket(ticket))damaged()
  const list=cards.map(code=>{
    const record=index.receive(code)
    if(encode(record)!==code)damaged()
    return record
  })
  if(new Set(cards).size!==cards.length)damaged()
  checkList(finds,new Set(places))
  checkList(visits,sites(list))
  checkList(example,sites(samples))
  if(visits.length||example.length) {
    if(typeof track!=='string'||!/^\d{12,16}-[a-f0-9]{8}$/.test(track))damaged()
  }else if(track!=='')damaged()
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
  const existing=pack(index,desk)
  const {orbit}=index.db
  const matching=!bag.track||bag.track===trackId(orbit)
  const trial=shift()
  addTicket(trial.log,existing.ticket)
  const more=(here,there)=>there.filter(k=>!here.includes(k)).length
  const added={
    cards:next.length-desk.cards.length,
    finds:more(existing.finds,bag.finds),
    letters:addTicket(trial.log,bag.ticket),
    stars:matching?more(existing.visits,bag.visits)+more(existing.samples,bag.samples):0
  }
  const fresh=Object.values(added).some(Boolean)
  function accept() {
    if(!fresh||index.db.orbit!==orbit||JSON.stringify(pack(index,desk))!==JSON.stringify(existing))return false
    if(added.cards)desk.change(next,next[next.length-1],!existing.cards.length)
    const {stars,sorting,finds}=desk.progress
    if(added.stars){
      if(stars.orbit!==orbit){
        stars.orbit=orbit
        stars.visits.clear()
        stars.samples.clear()
      }
      for(const id of bag.visits)stars.visits.add(id)
      for(const id of bag.samples)stars.samples.add(id)
    }
    for(const ab of bag.finds)finds.add(ab)
    if(added.letters)addTicket(sorting.log,bag.ticket)
    return true
  }
  return {list,bag,matching,added,fresh,accept}
}
