import { project, route } from '../flight/country.js'
import { bookLimit } from '../post/directory.js'

// Project into the same map used for a click. A nearby town across a
// state line, or an island in another inset, is a poor guess for a visit.
export function localStop(index,stateAt,resolve,lat,lon,accuracy=0) {
  if(!Number.isFinite(lat)||Math.abs(lat)>90||!Number.isFinite(lon)||Math.abs(lon)>180||
    !Number.isFinite(accuracy)||accuracy<0||accuracy>5000)return null
  const {x,y,id}=project(lat,lon)
  const state=stateAt(x,y)
  if(!state||(state.ab==='HI'||state.ab==='AK'?state.ab:'main')!==id)return null

  // A device can report a coarse Wi-Fi fix near a border. Check four
  // points on its accuracy circle before suggesting even the state.
  if(accuracy>0){
    const dy=accuracy/111195, dx=dy/Math.cos(lat*Math.PI/180)
    for(const [a,b] of [[dy,0],[-dy,0],[0,dx],[0,-dx]]){
      const edge=project(lat+a,lon+b)
      if(edge.id!==id||stateAt(edge.x,edge.y)?.ab!==state.ab)return null
    }
  }

  // The points are rounded Census references. Large cities can have
  // distant centers. Offer just the state for a close call or a rural fix.
  const radius=accuracy/1000
  let first, best=Infinity, second=Infinity
  for(const p of index.places){
    if(p.region||p.state.ab!==state.ab||Math.abs(p.lat-lat)>.15)continue
    const km=route({lat,lon},p).km
    if(km<best){second=best;best=km;first=p}
    else if(km<second)second=km
  }
  if(first && best+radius<=8 && second-best>Math.max(1,2*radius) && resolve(first.label)?.site===first.site)
    return first
  return index.get(state.site)
}

export const visitLimit=2*1024*1024
const invalid=()=>new Error('Choose a TripLibre visits.csv export.')

// TripLibre quotes commas, double quotes and line breaks in private notes.
// Reject a broken record rather than shift coordinates into the next visit.
function* rows(text) {
  const field=/(?:"((?:[^"]|"")*)"|([^",\r\n]*))(,|\r?\n|$)/y
  let pos=0
  while(pos<text.length){
    const row=[]
    for(;;){
      field.lastIndex=pos
      const match=field.exec(text)
      if(!match||row.length>=64)throw invalid()
      pos=field.lastIndex
      row.push((match[1]??match[2]).replaceAll('""','"'))
      if(match[3]!==',')break
    }
    yield row
  }
}

function decimal(value) {
  return /^-?\d{1,3}(?:\.\d+)?$/.test(value)?Number(value):NaN
}

const time=value=>/^\d{1,10}(?:\.\d+)?$/.test(value)?Number(value)*1000:NaN

// Use the visit's own zone, even if the file is opened elsewhere.
function localDay(ms,zone,formats) {
  if(!Number.isFinite(ms)||!zone||zone.length>64)return null
  if(!formats.has(zone)){
    try{
      formats.set(zone,new Intl.DateTimeFormat('en-US',{
        timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'
      }))
    }catch{return null}
  }
  const parts=formats.get(zone).formatToParts(ms)
  const {year,month,day}=Object.fromEntries(parts.map(p=>[p.type,p.value]))
  return year>=1970 && year<=2099 ? [year,month,day].join('-') : null
}

// Return editable labels and counts only. No coordinates, visit identifiers,
// times, venue names or notes reach the draft or the card formats.
export async function visitFile(file,suggest) {
  if(!file.size||file.size>visitLimit)throw invalid()
  const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())
  if(text.includes('\0'))throw invalid()
  const csv=rows(text)
  const header=csv.next().value
  if(!header||new Set(header).size!==header.length)throw invalid()
  const fields=['visit_id','arrival_ts','tz','lat','lon'].map(name=>header.indexOf(name))
  if(fields.includes(-1))throw invalid()
  const exit=header.indexOf('departure_ts')
  const lines=new Set(), formats=new Map()
  let skipped=0,regions=0,repeats=0,n=0
  for(const row of csv){
    if(++n>2000||row.length!==header.length)throw invalid()
    const [id,ts,zone,lat,lon]=fields.map(i=>row[i])
    const start=time(ts), end=time(row[exit])
    const date=id&&localDay(start,zone,formats)
    const place=date&&suggest(decimal(lat),decimal(lon))
    if(!place){skipped++;continue}
    // Count only dates touched by this stay. The departure instant itself
    // is outside it. Never fill a gap to the next row or guess an open end.
    const last=end>start?localDay(Math.ceil(end)-1,zone,formats):null
    // Iterate date labels, not 24-hour intervals of elapsed local time.
    const until=Date.parse(last||date)
    for(let d=Date.parse(date);d<=until;d+=86400000){
      const line=new Date(d).toISOString().slice(0,10)+' '+place.label
      if(lines.has(line)){repeats++;continue}
      lines.add(line)
      if(lines.size>bookLimit)throw new RangeError('Choose a shorter date range. This file covers more than 500 stops.')
      if(place.region)regions++
    }
  }
  if(!n)throw invalid()
  return {lines:[...lines],skipped,regions,repeats}
}
