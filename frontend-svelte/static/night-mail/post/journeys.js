import { byJourney, totals } from './directory.js'
import { letters } from './notes.js'

export const months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')
export const plural = (n,unit) => n+' '+unit+(n===1?'':'s')

// The receiver may hear several channels on one day. A dated postmark gives
// us evidence for a place and a day, never how many separate trips took place.
export function postmarks(index, cards) {
  const groups=new Map()
  let next=0
  for(const card of cards) {
    const date=card.date||''
    const key=card.site+'/'+date
    if(!groups.has(key)) {
      // The bag preserves filing order. Assign mail before sorting for display.
      const note=date?letters[next++%letters.length]:''
      groups.set(key,{place:index.get(card.site),date,cards:[],note})
    }
    groups.get(key).cards.push(card)
  }
  const pages=byJourney([...groups.values()])
  const last=new Map()
  for(const page of pages) {
    if(!page.date)continue
    page.previous=last.get(page.place.site)
    last.set(page.place.site,page.date)
  }
  return pages
}

export function volume(index, pages, year='all') {
  const stops=pages.filter(p=>year==='all'||(p.date.slice(0,4)||'undated')===year)
  const days=new Set(stops.map(p=>p.date).filter(Boolean))
  const {count,places,states,dc}=totals(stops.flatMap(p=>p.cards),index)
  const dated=stops.filter(p=>p.date)
  const towns=dated.filter(p=>!p.place.region)
  const seen=new Set(), repeated=new Set()
  for(const {place} of towns) {
    if(seen.has(place.site))repeated.add(place.site)
    seen.add(place.site)
  }
  return {stops,count,places,states,dc,days:days.size,dated:dated.length,
    repeats:repeated.size}
}

// At the map’s scale different sites can share a point. Keep each entry
// distinct, cycling ties and repeat dates instead of hiding earlier mail.
export function nearestStop(stops, current, x, y, radius) {
  let best=radius
  const hits=[]
  for(const stop of stops) {
    const p=stop.place
    if(p.region)continue
    const d=Math.hypot(x-p.x,y-p.y)
    if(d>best)continue
    if(d<best)hits.length=0
    best=d
    hits.push(stop)
  }
  if(!hits.length)return
  return hits[(hits.indexOf(current)+1)%hits.length]
}

// A fictional year for an empty book. Never add it to the desk or a bag.
export function exampleYear(index) {
  const route=[
    ['Portland ME','Boston MA','Providence RI'],
    ['Raleigh NC','Richmond VA','Savannah GA','Boston MA'],
    ['Austin TX','Tulsa OK','Santa Fe NM'],
    ['Denver CO','Boise ID','Seattle WA','Portland OR'],
    ['Chicago IL','St. Louis MO','Denver CO'],
    ['Anchorage AK','Seattle WA','Spokane WA','San Francisco CA'],
    ['Honolulu HI','Tucson AZ','Austin TX'],
    ['Nashville TN','Atlanta GA','Boston MA','Portland ME'],
    ['Minneapolis MN','Madison WI','Chicago IL'],
    ['Boise ID','Denver CO','Albuquerque NM','Phoenix AZ'],
    ['New Orleans LA','Savannah GA','Raleigh NC'],
    ['Boston MA','Buffalo NY','Detroit MI','Chicago IL']
  ]
  const days=[4,11,19,26]
  const pad=n=>String(n).padStart(2,'0')
  return route.flatMap((cities,m)=>cities.map((city,d)=>{
    const date='2026-'+pad(m+1)+'-'+pad(days[d]+(m*5+d)%3)
    return index.tune(index.search(city)[0].site,'station',date)
  }))
}
