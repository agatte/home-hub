import { encode } from '../post/code.js'
import { addRecords, bookLimit, norm } from '../post/directory.js'

// A search ranking is useful when choosing a place, but a partial
// name must never silently create a visit. Prefer a missing stop to a
// guessed one. Full labels may contain commas of their own.
export function stationList(index) {
  const states = new Map(), towns = new Map()
  // A comma can be part of the name, or the user may have put two
  // towns on one line. Never turn "Liberty, Center" into "Liberty Center".
  const key = (name, ab) => ab+'|'+name.normalize('NFD').replace(/\p{M}/gu,'')
    .replace(/[A-Za-z0-9. ’ʻ']+/g,word=>norm(word))
  for (const state of index.states) {
    const p=index.get(state.site)
    states.set(norm(state.name), p)
    states.set(state.ab.toLowerCase(), p)
  }
  for (const town of index.places) {
    if (town.region) continue
    const id=key(town.name, town.state.ab)
    towns.set(id, towns.has(id) ? null : town)
  }
  return name => {
    const comma=name.lastIndexOf(',')
    if (!/^[\p{L}\p{M}0-9. ,’ʻ'()/-]+$/u.test(name) || /,\s*,/.test(name)) return null
    const state=name.slice(comma+1).trim()
    if(!/^[a-z][a-z .]*$/i.test(state))return null
    const region=states.get(norm(state))
    if (!region || /^[\s,.\/-]*$/.test(name) || /^[.,/-]|[,/-]$/.test(name)) return null
    if (comma<0) return region
    const town=name.slice(0,comma).trim()
    if(/^[./-]|[,/-]$/.test(town))return null
    return towns.get(key(town,region.state.ab)) || null
  }
}

const invalidDate='Use a real YYYY-MM-DD date from 1970 to 2099.'
function placeOnLine(input,resolve) {
  const m=/^(\d{4}-\d{2}-\d{2})\s+(.+)$/.exec(input)
  const date=m?.[1]||''
  if (date) {
    const stamp=Date.parse(date+'T00:00:00Z')
    if (!(stamp>=0 && stamp<Date.UTC(2100,0,1)) || new Date(stamp).toISOString().slice(0,10)!==date)
      return {error:invalidDate}
  } else if (/^\d+[-/.]\d+/.test(input)) return {error:invalidDate}
  const name=(m?.[2]||input).replace(/\s+/g,' ')
  const place=resolve(name)
  return place ? {place,date} : {name,date,error:'Use one state or one full town and state per line.'}
}

// This only prepares a preview. Nothing is added if even one line needs
// attention. Identical cards mean an identical existing LP1 postmark.
export function itinerary(index,resolve,book,text) {
  const fail=error=>({rows:[],error,additions:0,added:[],records:null})
  if(typeof text!=='string'||text.length>64000)return fail('Try a shorter list.')
  const lines=text.split(/\r\n?|\n/).map((raw,i)=>({n:i+1,input:raw.trim()})).filter(l=>l.input)
  if(!lines.length)return fail('Type a state or town on each line.')
  if(lines.length>bookLimit)return fail('Try 500 lines or fewer at once.')
  const known=new Set(book.map(encode))
  /** @type {any[]} */
  const added=[]
  let errors=0
  const rows=lines.map(({n,input})=>{
    const parsed=input.length>128?{error:'Use a shorter place name.'}:placeOnLine(input,resolve)
    const {place,date,error}=parsed
    if(!place){
      errors++
      const name=parsed.name
      // Offer explicit corrections, only on the first few bad lines.
      // Never preselect an alternative or use a ranking as a match.
      const options=errors<=3 && name && norm(name).length>=3 && name.length<=96 ?
        index.search(name).filter(p=>resolve(p.label)?.site===p.site).slice(0,3).map(p=>p.label) : []
      return {n,error,options,date}
    }
    const card=index.tune(place.site,'station',date)
    if(!card){errors++;return {n,error:'No station in this edition.'}}
    const mark=encode(card)
    const repeat=known.has(mark)
    if(!repeat){known.add(mark);added.push(card)}
    return {n,place,repeat,card}
  })
  const error=errors?'Check '+errors+(errors===1?' line.':' lines.') :
    known.size>bookLimit?'This would take the book past 500 cards. Use a shorter list or start another volume.':''
  return {rows,error,additions:added.length,added,records:error?null:addRecords(book,added)}
}
