import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { control, el, isOpen } from '../../static/night-mail/post/controls.js'
import { atlas, byJourney, openBook, saveBook } from '../../static/night-mail/post/directory.js'
import { crossing, pass } from '../../static/night-mail/post/orbit.js'
import { nightGlobe } from '../../static/night-mail/globe/room.js'
import { flight, location, overview, peakMatch, pick, receiving, route, turn } from '../../static/night-mail/globe/route.js'
import { itinerary, stationList } from '../../static/night-mail/globe/stops.js'
import * as display from '../../static/night-mail/globe/viewport.js'
import * as prints from '../../static/night-mail/globe/print.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(bytes:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const bytes=gunzipSync(readFileSync('static/night-mail/post/chart.gz'))
const index=atlas(JSON.parse(new TextDecoder().decode(bytes)))

const place=stationList(index)
const plan=(input,book=[])=>itinerary(index,place,book,input)
const trip=plan('Seattle, WA\nSan Francisco, CA\nDenver, CO\nChicago, IL\nCharleston, SC\nPortland, ME').added

describe('A trip with no geolocation',()=>{
  it('resolves the printed town labels and state aliases, without choosing a similar name',()=>{
    const missing=[]
    for(const p of index.places){
      if(place(p.label)?.site!==p.site)missing.push(p.label)
      if(p.region&&place(p.state.ab)?.site!==p.site)missing.push(p.state.ab)
    }
    expect(missing).toEqual([])
    expect(place('Indiana').region).toBe(true)
    expect(place('Indiana, PA').region).toBeFalsy()
    expect(place('Portland, Maine').site).not.toBe(place('Portland, OR').site)
    expect(place('Liberty, Center, IN')).toBeNull()
    expect(place('Liberty / Center, IN')).toBeNull()
    expect(place('White, Plains, GA')).toBeNull()
    expect(place('Liberty Center, IN').label).toBe('Liberty Center, IN')
    expect(place('Lynchburg, Moore County, TN').label).toBe('Lynchburg, Moore County, TN')
    expect(place('Louisville/Jefferson County, KY').label).toBe('Louisville/Jefferson County, KY')
    expect(place('St. Louis, Missouri')).toEqual(place('Saint Louis, MO'))
    expect(place('Washington, DC').region).toBeFalsy()
    expect(place('District of Columbia').region).toBe(true)
    for(const s of ['New','Washingt','Portland','Indianap, IN','Portland, -OR','Portland, OR?','Denver, ,CO','42.09,-71.2','TN/','<i>CA</i>']){
      expect(place(s),s).toBeNull()
    }
    const a=place('Denver, CO')
    expect(stationList({...index,places:[a,{...a,site:42}]})(a.label)).toBeNull()
  })

  it('orders only explicit dates and merges exactly identical radio stamps once',()=>{
    const rows='2024-02-29 Seattle, WA\r\n\n  Oregon\n2023-10-09 Portland, OR\nWA\nOR\nSeattle, WA'
    const first=plan(rows)
    expect(first.error).toBe('')
    expect(first.rows.map(r=>r.n)).toEqual([1,3,4,5,6,7])
    expect(first.rows.map(r=>r.repeat)).toEqual([false,false,false,false,true,false])
    expect(first.additions).toBe(5)
    const book=first.records
    if(!book)throw new Error('Expected a preview of five valid cards')
    expect(first.added).toEqual(book)
    expect(openBook(index,saveBook(book))).toEqual(book)
    expect(byJourney(book).map(c=>c.date)).toEqual(['2023-10-09','2024-02-29','','',''])
    expect(plan(rows,book).additions).toBe(0)
    expect(plan('2024-02-28 Seattle, WA',book).additions).toBe(1)
    expect(book).toHaveLength(5)
  })

  it('rejects the whole addition on a bad date, typo, oversized input or overflowing book',()=>{
    for(const text of [' ', 'OR\n2025-02-29 CA','OR\n2024/02/29 DC','1969-12-31 VA','2100-01-01 NC',
      'IA\nPortl, OR','MT\n'+'Z'.repeat(129),' '.repeat(64001),'UT\n'.repeat(501)]){
      expect(plan(text).records).toBeNull()
    }
    const rows=index.places.slice(0,500).map(p=>p.label)
    const full=plan(rows.join('\n'))
    expect(full.added).toHaveLength(500)
    expect(plan('2099-12-31 VA',full.added).records).toBeNull()
    expect(plan(rows[0],full.added).records).toHaveLength(500)
    expect(plan('1970-01-01 CA\n2099-12-31 CA').additions).toBe(2)
  })
})

describe('The instrument',()=>{
  it('frames the extremities, repeated pins and a Pacific crossing',()=>{
    const sides=[{lat:51,lon:179},{lat:51,lon:-179}]
    const island=route(sides)
    expect(Math.abs(island.home.lon)).toBe(180)
    expect(island.miles).toBe(87)
    expect(route([sides[0],sides[0]]).miles).toBe(0)
    expect(route(trip.map(r=>index.get(r.site))).miles).toBe(4247)
    const home=overview(index.places),project=turn(home)
    expect(index.places.every(p=>{
      const [x,y,z]=project(location(p))
      return z>0&&Math.hypot(x,y)*home.zoom<.999
    })).toBe(true)
    const start={...sides[0],zoom:1},end={...sides[1],zoom:3}
    const step=flight(start,end)
    expect(step(0)).toEqual(start)
    expect(step(1)).toEqual(end)
    expect(Math.abs(step(.5).lon)).toBeCloseTo(180,7)
    expect(step(.5).zoom).toBe(2)
    const pins=[null,{x:17,y:1},{x:17,y:1},{x:12,y:1}]
    expect(pick(pins,17,1,1,10)).toBe(2)
    expect(pick(pins,17,1,2,10)).toBe(1)
    expect(pick(pins,8,1,2,10)).toBe(3)
    expect(pick(pins,35,1,3,10)).toBe(-1)
  })

  it('reproduces the book peak and places every dot at the corresponding sampled instant',()=>{
    const data=index.db.orbit
    for(const p of [...index.states.map(s=>index.get(s.site)),...trip.map(r=>index.get(r.site))]){
      const result=crossing(data,p.lat,p.lon)
      if(!result)throw new Error(p.label)
      const {peak,samples}=result
      const best=pass(data,p.lat,p.lon)
      expect(samples[peak]).toMatchObject(best||{})
      expect(samples[peak].time).toBe(index.tune(p.site,'orbit').time)
      expect(peakMatch(result,peak)).toBe(true)
      const view=receiving(p,result),map=turn(view)
      for(const [i,s] of samples.entries()){
        expect(s.time).toBe(samples[0].time+i*60000)
        expect(s.elevation).toBeLessThanOrEqual(samples[peak].elevation)
        const [x,y,z]=data.xyz[(s.time-data.start)/60000]
        const norm=Math.hypot(x,y,z)
        expect(s.point).toEqual([y/norm,z/norm,x/norm])
        const [e,n,a]=map(s.point)
        expect(a).toBeGreaterThan(0)
        expect(Math.hypot(e,n)*view.zoom).toBeLessThan(.81)
      }
    }
    expect(crossing(null,40,-90)).toBeNull()
    expect(crossing({...data,xyz:data.xyz.slice(1)},40,-90)).toBeNull()
    expect(crossing(data,-91,11)).toBeNull()
    const match={peak:1,samples:[7.27,7.34,7.24].map(elevation=>({elevation}))}
    expect(peakMatch(match,0)).toBe(true)
    expect(peakMatch(match,2)).toBe(false)
  })
})

const tap=id=>control('ng-'+id).click()
const content=id=>el('ng-'+id).textContent
function setup(cards=[],from='map') {
  const doc=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...doc.body.children)
  for(const id of ['night-globe','ng-sheet']){
    const d=el(id,HTMLDialogElement)
    d.showModal=()=>{d.open=true}
    d.close=()=>{d.open=false}
  }
  const hide=vi.spyOn(document,'hidden','get').mockReturnValue(false)
  const motion=Object.assign(new EventTarget(),{matches:false})
  vi.stubGlobal('matchMedia',()=>motion)
  const panel={still:vi.fn(),pulse:vi.fn(),end:vi.fn(),open:vi.fn(),reset:vi.fn(),change:vi.fn(),dispose:vi.fn()}
  vi.spyOn(display,'viewport').mockReturnValue(panel)
  const desk={samples:trip,cards,change:vi.fn(next=>{desk.cards=next})}
  const stars={samples:new Map(),visits:new Map(),last:''}
  const exit=vi.fn()
  const enter=()=>nightGlobe({index,desk,stars,paused:false,from,exit})
  enter()
  expect(isOpen()).toBe(true)
  return {panel,hide,stars,desk,enter,exit,motion}
}

afterEach(()=>{
  if(document.getElementById('ng-sheet')?.hasAttribute('open'))tap('cancel')
  if(document.getElementById('night-globe')?.hasAttribute('open'))tap('exit')
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('A night in the chart room',()=>{
  it('returns directly to My travels on cancel or to the first new dated letter on save',()=>{
    const {desk,enter,exit}=setup([],'travels')
    expect(el('ng-sheet').hasAttribute('open')).toBe(true)
    tap('cancel')
    expect(isOpen()).toBe(false)
    expect(exit).toHaveBeenCalledWith('travels',undefined,true)
    expect(desk.change).not.toHaveBeenCalled()
    enter()
    el('ng-lines',HTMLTextAreaElement).value='IN\n2024-02-29 Seattle, WA'
    tap('check')
    tap('commit')
    expect(isOpen()).toBe(false)
    expect(el('ng-sheet').hasAttribute('open')).toBe(false)
    expect(desk.cards).toHaveLength(2)
    expect(exit).toHaveBeenLastCalledWith('travels',desk.cards[1],false)
  })

  it('can play the example to the end without writing the book, then return with the same lights',()=>{
    const {desk,panel,stars,enter,exit}=setup()
    tap('pass')
    tap('catch')
    expect(content('tip')).toContain('later minute')
    tap('more')
    tap('less')
    tap('help')
    expect(panel.pulse).toHaveBeenCalledOnce()
    for(let i=1;i<6;i++){tap('another');tap('help')}
    expect(content('score')).toContain('6 / 6')
    expect(content('tip')).toContain('All stops')
    tap('another')
    tap('exit')
    expect(isOpen()).toBe(false)
    expect(stars.samples.size).toBe(6)
    expect(stars.visits.size).toBe(0)
    expect(panel.dispose).toHaveBeenCalledOnce()
    enter()
    tap('pass')
    tap('letter')
    expect(exit.mock.lastCall?.[0]).toBe('post')
    expect(exit.mock.lastCall?.[1].kind).toBe('orbit')
    expect(exit.mock.lastCall?.[2]).toBe(true)
    expect(desk.change).not.toHaveBeenCalled()
  })
  it('does not mistake an old preview, cancelled list or example for new travel',()=>{
    const {desk,stars}=setup()
    tap('pass')
    tap('help')
    tap('back')
    tap('add')
    const lines=el('ng-lines',HTMLTextAreaElement)
    lines.value='Seattle, WA\n??'
    tap('check')
    expect(content('count')).toContain('Check 1 line')
    expect(control('ng-commit').disabled).toBe(true)
    lines.value='OR'
    tap('check')
    lines.value='IN'
    tap('commit')
    expect(desk.change).not.toHaveBeenCalled()
    expect(content('rows')).toContain('Indiana')
    lines.dispatchEvent(new Event('input'))
    expect(content('rows')).toBe('')
    tap('cancel')
    expect(lines.value).toBe('')
    tap('add')
    lines.value='Seattle, WA\n2026-01-15 CO\nWA\nWA'
    tap('check')
    tap('commit')
    expect(desk.change).toHaveBeenCalledOnce()
    expect(desk.cards).toHaveLength(3)
    expect(content('place')).toBe('Seattle, WA')
    expect(content('score')).toContain('0 / 3')
    expect(lines.value).toBe('')
    expect(content('rows')).toBe('')
    expect(stars.visits.size).toBe(0)
    tap('exit')
    expect(content('place')).toBe('')
    expect(el('ng-site').children).toHaveLength(0)
    expect(el('ng-site').title).toBe('')
  })
  it('requires an explicit correction, preserves the date and still asks before adding',()=>{
    const {desk}=setup()
    tap('add')
    const lines=el('ng-lines',HTMLTextAreaElement)
    lines.value='IN\n\n2024-02-29 Honolulu, HI'
    tap('check')
    expect(control('ng-commit').disabled).toBe(true)
    const match=[...el('ng-rows').querySelectorAll('button')].find(b=>b.textContent==='Urban Honolulu, HI')
    if(!match)throw new Error('Expected an explicit atlas choice')
    match.click()
    expect(lines.value).toBe('IN\n\n2024-02-29 Urban Honolulu, HI')
    expect(desk.change).not.toHaveBeenCalled()
    tap('commit')
    expect(desk.cards).toHaveLength(2)
    expect(content('score')).toContain('0 / 2')
  })
  it('keeps a draft when switching tabs and clears it on departure',()=>{
    const {hide,desk}=setup()
    tap('add')
    const lines=el('ng-lines',HTMLTextAreaElement)
    lines.value='VT'
    tap('check')
    for(const hidden of [true,false]){
      hide.mockReturnValue(hidden)
      document.dispatchEvent(new Event('visibilitychange'))
      expect(lines.value).toBe('VT')
    }
    window.dispatchEvent(new Event('pagehide'))
    expect(el('ng-sheet',HTMLDialogElement).open).toBe(false)
    expect(lines.value).toBe('')
    window.dispatchEvent(new Event('pageshow'))
    expect(content('rows')).toBe('')
    expect(desk.change).not.toHaveBeenCalled()
  })
  it('relights a new copy of the same sky and offers a fresh pass on a changed track',()=>{
    const original=index.db.orbit
    const {stars,enter}=setup()
    try {
      tap('pass')
      tap('help')
      tap('exit')
      index.db.orbit=JSON.parse(JSON.stringify(original))
      enter()
      expect(content('score')).toContain('1 / 6')
      expect(content('pass')).toContain('View ISS pass')
      tap('exit')
      index.db.orbit.xyz[0][0]++
      enter()
      expect(content('score')).toContain('0 / 6')
      expect(content('story')).toContain('another sky')
      expect(content('pass')).toContain('Catch the ISS')
      expect(stars.samples.size).toBe(1)
      tap('pass')
      tap('help')
      expect(content('score')).toContain('1 / 6')
      expect(stars.samples.size).toBe(1)
    } finally {
      index.db.orbit=original
    }
  })

  it('gives one light per location but preserves the visit date on the caught postmark',()=>{
    const cards=plan('2024-02-29 AK\n2024-07-20 AK\nVT').added
    const {stars,exit}=setup(cards)
    tap('pass')
    const slider=el('ng-time',HTMLInputElement)
    const p=index.get(cards[0].site)
    const replay=crossing(index.db.orbit,p.lat,p.lon)
    if(!replay)throw new Error('Missing replay')
    slider.value=slider.max
    slider.dispatchEvent(new Event('input'))
    tap('catch')
    expect(content('tip')).toContain('earlier minute')
    slider.value=String(replay.peak)
    slider.dispatchEvent(new Event('input'))
    tap('catch')
    expect(stars.visits.size).toBe(1)
    expect(content('score')).toContain('1 / 2')
    tap('another')
    expect(content('place')).toBe('Vermont')
    tap('prev')
    tap('letter')
    expect(exit).toHaveBeenCalledWith('post',index.tune(p.site,'orbit','2024-07-20'),false)
  })
  it('pauses on backgrounding and discards an unfinished export after a change of stop',()=>{
    vi.useFakeTimers()
    const {hide,exit,panel}=setup()
    tap('tour')
    vi.advanceTimersByTime(3200)
    expect(content('place')).toBe('San Francisco, CA')
    hide.mockReturnValue(true)
    document.dispatchEvent(new Event('visibilitychange'))
    vi.advanceTimersByTime(24000)
    expect(content('place')).toBe('San Francisco, CA')
    hide.mockReturnValue(false)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(panel.reset).toHaveBeenCalled()
    /** @type {Array<BlobCallback>} */
    const results=[]
    const page=document.createElement('canvas')
    page.toBlob=cb=>{results.push(cb)}
    vi.spyOn(prints,'keepsake').mockReturnValue(page)
    const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{})
    tap('save')
    tap('next')
    results[0](new Blob())
    expect(click).not.toHaveBeenCalled()
    expect(content('news')).toBe('')
    tap('save')
    tap('exit')
    results[1](new Blob())
    expect(click).not.toHaveBeenCalled()
    expect(exit).toHaveBeenCalledOnce()
  })
})
