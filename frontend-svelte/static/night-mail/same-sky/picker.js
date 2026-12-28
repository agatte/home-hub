import { node } from '../post/controls.js'
import { byJourney } from '../post/directory.js'
import { focus, input, key, part, write } from './controls.js'
import { instant, stamp, now, sample } from './clock.js'
import { sampler } from './loom.js'

// Regional cards stand for a state. Use the named capital as the
// observation point, and always show the actual town being plotted.
export function town(index,place) {
  return place.region?index.get(place.state.capital):place
}

export function cardTowns(index,cards) {
  return byJourney(cards).map(r=>town(index,index.get(r.site)))
}

export function tailor({index,state,cards,present,press,listen,begin,samples}) {
  const query=input('query')
  const list=part('results')
  const day=input('day'), hour=input('hour')
  let pair=[], page=0, book=false, used=false
  const message='Starting replaces these three stitches. Your travel book stays as it is.'
  const date=t=>{
    day.value=stamp(t).slice(0,10)
    hour.value=stamp(t).slice(11)
  }
  function preview() {
    for(const [j,id] of ['left','right'].entries()) {
      const label=key(id).querySelector('span')
      if(label)label.textContent=pair[j].label
    }
    key('book').hidden=cards().length<2
    write('note',message)
  }
  function setup() {
    preview()
    present('setup','Towns & time')
    focus(key(page?'right':'left'))
  }
  function edit() {
    page=0
    pair=state.plan.pair.slice()
    used=state.book
    date(state.time)
    setup()
  }
  function results() {
    const q=query.value.trim()
    let all=index.search(q)
    const state=all[0]?.region?all[0].state:null
    if(state && q && [state.name,state.ab].some(name=>name.toLowerCase()===q.toLowerCase())) {
      all=index.search('',state.ab)
    }
    const matches=book?new Set(cardTowns(index,cards()).map(p=>p.site)):null
    const from=book&&!q?Array.from(matches??[]).map(site=>index.get(site)):all
    const rows=new Map()
    for(const found of from) {
      const p=town(index,found)
      if(matches&&!matches.has(p.site))continue
      if(!rows.has(p.site))rows.set(p.site,p)
      if(rows.size>=75)break
    }
    list.replaceChildren()
    list.scrollTop=0
    if(!rows.size)list.append(node('p','No match. Try the town or its two-letter state.'))
    for(const p of rows.values()) {
      const b=node('button',p.label)
      b.dataset.site=String(p.site)
      list.append(b)
    }
  }
  function source(value) {
    book=value
    key('browse').setAttribute('aria-pressed',String(!book))
    key('cards').setAttribute('aria-pressed',String(book))
    key('cards').hidden=!cards().length
    results()
  }
  function pick(j) {
    page=j
    present('find',j?'Right page':'Left page')
    query.value=''
    source(false)
    focus(query)
  }
  function commit() {
    const start=instant(day.value,hour.value)
    if(start===null) {
      write('note','Choose a UTC date from 1800 to 2199 and a time in hours and minutes.')
      return
    }
    if(pair[0].site===pair[1].site) {
      write('note','Choose two different towns for the two ends of your thread.')
      return
    }
    const plan=sampler(pair.slice(),start)
    if(plan)begin(plan,used)
    else write('note','Too few shared stars for three stitches. Try a different time.')
  }

  press('places',edit)
  press('pair',edit)
  press('time',edit)
  press('left',()=>pick(0))
  press('right',()=>pick(1))
  press('now',()=>{
    date(now())
    write('note','Set to the current minute in UTC. It stays fixed while you play.')
  })
  press('original',()=>{
    pair=samples.slice()
    date(sample)
    used=false
    preview()
  })
  press('book',()=>{
    const route=cardTowns(index,cards())
    if(route.length<2)return
    pair=[route[0],route[route.length-1]]
    used=true
    preview()
    write('note','First and last in journey order. Each state card uses its capital. Choose a shared time below.')
  })
  press('start',commit)
  press('browse',()=>source(false))
  press('cards',()=>source(true))
  press('over',setup)
  listen(query,'input',results)
  listen(query,'keydown',e=>{
    if(e.key==='ArrowDown'||e.key==='Enter') {
      e.preventDefault()
      list.querySelector('button')?.focus()
    }
  })
  listen(list,'click',e=>{
    const b=e.target.closest('button[data-site]')
    const p=b && index.get(Number(b.dataset.site))
    if(!p)return
    pair[page]=p
    used=used||book
    query.value=''
    list.replaceChildren()
    setup()
  })
  return {
    setup,
    clear(){
      pair=[]
      query.value=day.value=hour.value=''
      list.replaceChildren()
      for(const id of ['left','right']) {
        const span=key(id).querySelector('span')
        if(span)span.textContent=''
      }
    }
  }
}
