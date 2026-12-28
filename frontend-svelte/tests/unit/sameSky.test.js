import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import * as download from '../../static/night-mail/album/drawer.js'
import { buildIndex } from '../../static/night-mail/harbor/deck.js'
import { lostCards } from '../../static/night-mail/post/directory.js'
import { solarHeight } from '../../static/night-mail/post/almanac.js'
import { control, el } from '../../static/night-mail/post/controls.js'
import { bearing, hourglass, instant, light, sample, skies, stamp } from '../../static/night-mail/same-sky/clock.js'
import { project, scope } from '../../static/night-mail/same-sky/atlas.js'
import { points, eyelet } from '../../static/night-mail/same-sky/fabric.js'
import { openSky } from '../../static/night-mail/same-sky/game.js'
import { clears, knots, sampler } from '../../static/night-mail/same-sky/loom.js'
import * as stage from '../../static/night-mail/same-sky/mount.js'
import { cardTowns } from '../../static/night-mail/same-sky/picker.js'
import * as print from '../../static/night-mail/same-sky/print.js'

const samples=[
  {site:5363000,label:'Seattle, WA',lat:47.619,lon:-122.352},
  {site:2360545,label:'Portland, ME',lat:43.633,lon:-70.185}
]
const towns=[
  ...samples,{site:3,lat:71.29,lon:-156.79,label:'Utqiagvik, AK'},
  {site:4,lat:51.91,lon:-176.598,label:'Adak, AK'},
  {site:5,lat:21.31,lon:-157.86,label:'Honolulu, HI'},
  {site:6,lat:39.777,lon:-86.146,label:'Indianapolis, IN'},
  {site:7,lat:39.784,lon:-86.11,label:'Near city, IN'}
]
const directory=[...towns,{site:8,region:true,state:{capital:6}}]
const index={
  get:i=>directory.find(p=>p.site===i),
  search(q,ab='') {
    if(['WA','Washington'].includes(q))return [{region:true,state:{ab:'WA',name:'Washington',capital:9}}]
    return towns.filter(p=>p.label.includes(q)&&p.label.endsWith(ab))
  }
}
const book=Object.freeze([
  Object.freeze({site:4,date:'2026-11-10'}),Object.freeze({site:8,date:'2026-11-09'})
])

describe('Two places, one instant',()=>{
  it('parses UTC minutes including leap days and rejects invalid local rollovers',()=>{
    expect(stamp(sample)).toBe('2026-12-27T03:15')
    expect(instant('2026-12-27','03:15')).toBe(sample)
    expect(instant('2000-02-29','00:00')).toBe(Date.UTC(2000,1,29))
    for(const date of ['1799-01-01','2200-01-01','1900-02-29','2026-06-31','2026-01-00','x'])
      expect(instant(date,'12:01')).toBeNull()
    for(const t of ['24:00','02:60','09:42:00','09:00Z','','9:24'])
      expect(instant('2026-01-02',t)).toBeNull()
  })

  it('keeps the Sun in the correct hemisphere and draws east to the left when looking up',()=>{
    for(const year of [1898,2026,2189]) {
      const noon=Date.UTC(year,2,20,12)
      expect(solarHeight(noon,{lat:0,lon:0})).toBeGreaterThan(85)
      expect(solarHeight(noon,{lat:0,lon:180})).toBeLessThan(-85)
    }
    expect([-19,-18,-17,-.1,0].map(light)).toEqual(['Night','Night','Twilight','Twilight','Day'])
    const lens=scope(615,0)
    expect(project(lens,{alt:90,az:42})).toEqual({x:lens.x,y:lens.y})
    expect(project(lens,{alt:0,az:0}).y).toBeCloseTo(lens.y-lens.r*.82)
    expect(project(lens,{alt:0,az:90}).x).toBeLessThan(lens.x)
    expect(project(lens,{alt:0,az:270}).x).toBeGreaterThan(lens.x)
    expect(bearing(undefined)).toBe('Below horizon')
    expect(bearing({alt:89.5,az:300})).toBe('Overhead')
    expect(bearing({alt:.29,az:357})).toBe('N · <1° up')
  })

  it('makes the sample solvable from either page and carries three distinct badges into the clock',()=>{
    const plan=sampler(samples,sample)
    expect(plan?.threads.map(({name,l,r,slot})=>[name,l,r,slot])).toEqual([
      ['Mirfak',71,73,2],['Alioth',14,22,1],['Menkar',42,43,0]
    ])
    expect(plan?.views.map(v=>bearing(v.above.get(plan.threads[0].n)))).toEqual(['ENE · 71° up','WNW · 73° up'])
    expect(plan?.rounds[0].choices.map(s=>s.name)).toEqual(['Schedar','Capella','Mirfak'])
    expect(knots([{above:new Map()},{above:new Map()}])).toBeNull()
  })

  it('has exactly one answer for short and long separations, even at the solstices',()=>{
    let count=0
    for(const a of towns)for(const b of towns) {
      if(a===b)continue
      for(const t of [sample,Date.UTC(1800,11,21),Date.UTC(2028,5,21,4),Date.UTC(2199,11,31,23,59)]) {
        const plan=sampler([a,b],t)
        if(!plan)throw Error('Missing pattern')
        expect(new Set(plan.threads.map(star=>star.slot)).size).toBe(3)
        expect(new Set(plan.threads.map(star=>star.n)).size).toBe(3)
        for(const r of plan.rounds) {
          expect(r.choices.filter(x=>clears(r,x))).toEqual([r.target])
          expect(r.choices).toHaveLength(3)
          for(const edge of [r.low,r.high])if(edge!=null)
            expect(r.choices.some(p=>p.l===edge||p.r===edge)).toBe(false)
        }
        count++
      }
    }
    expect(count).toBe(168)
  })

  it('stops at the earliest qualifying mark and reports a polar summer without inventing dusk',()=>{
    const plan=sampler(samples,sample)
    if(!plan)throw Error('Missing sample')
    const h=hourglass(samples,sample,plan.threads)
    expect(h.tick(144)-sample).toBe(86400000)
    expect(h.afterglow[1]).toBe(6)
    for(const [k,index] of h.afterglow.entries()) {
      for(let i=0;i<=index;i++) {
        const both=skies(samples,h.tick(i)).every(v=>v.sun<=-6 && v.above.get(plan.threads[k].n)?.alt>=15)
        expect(both).toBe(i===index)
      }
    }
    const pair=[towns[2],towns[4]]
    expect(hourglass(pair,Date.UTC(2028,5,21),plan.threads).afterglow).toEqual([-1,-1,-1])
  })

  it('sizes the cloth to the available space and finds each of the six stars',()=>{
    const plan=sampler(samples,sample)
    if(!plan)throw Error('No plan')
    for(const [w,h] of [[308,249],[378,540],[1200,400],[2260,1100]]) {
      const {width,height,cols,rows,H}=stage.clothSize(w,h,3)
      expect(width).toBeLessThanOrEqual(w)
      expect(height).toBeLessThanOrEqual(h)
      expect(cols*rows).toBeLessThan(1652500)
      for(const r of plan.rounds) {
        const all=points(H,r)
        for(const [i,pair] of all.entries())for(const [j,p] of pair.entries())
          expect(eyelet(all,p.x,p.y,68)).toEqual({i,j})
        expect(eyelet(all,500,H-12,68)).toBeNull()
      }
    }
  })
})

const tap=k=>control('ss-'+k).click()
const enter=k=>el('same-sky').dispatchEvent(new KeyboardEvent('keydown',{key:k,bubbles:true}))
const title=document.title
afterEach(()=>{
  document.getElementById('ss-back')?.click()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  document.body.replaceChildren()
  document.title=title
})

function play(cards=[]) {
  const parsed=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...parsed.body.children)
  for(const id of ['same-sky','ss-panel']) {
    const dialog=el(id,HTMLDialogElement)
    dialog.showModal=()=>{dialog.open=true}
    dialog.close=()=>{dialog.open=false}
  }
  vi.spyOn(document,'hidden','get').mockReturnValue(false)
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(null)
  vi.stubGlobal('matchMedia',()=>Object.assign(new window.EventTarget(),{matches:true}))
  const screen={sync:vi.fn(),play:vi.fn(),paint:vi.fn(),fresh:vi.fn(),focus:vi.fn()}
  vi.spyOn(stage,'mount').mockReturnValue(screen)
  const session={last:null}, exit=vi.fn()
  const caller=control('open-sky')
  caller.disabled=false
  caller.focus()
  const open=()=>openSky({session,index,samples,cards:()=>cards,paused:true,origin:'Listening Post',exit})
  open()
  return {session,exit,open,caller}
}

function finish() {
  for(const key of ['3','2','1']) {
    enter(key)
    expect(document.activeElement).toBe(control('ss-next'))
    tap('next')
  }
  expect(document.activeElement).toBe(el('ss-step'))
}

describe('The sewing table',()=>{
  it('lets the player retry, open the clock, select a star and resume in this tab',()=>{
    const {caller,exit,open}=play()
    tap('spool-0')
    expect(el('ss-hint').textContent).toContain('right end is too low')
    finish()
    tap('spool-1')
    tap('dark')
    expect(el('ss-time').textContent).toContain('04:15 UTC')
    tap('back')
    expect(exit).toHaveBeenCalledWith(false)
    expect(document.activeElement).toBe(caller)
    expect(document.title).toBe(title)
    expect(el('ss-options').textContent).toBe('')
    open()
    expect(el('ss-order').textContent).toBe('Alioth')
    expect(el('ss-time').textContent).toContain('04:15 UTC')
  })

  it('maps region cards to named capitals without changing the original journey or appending cards',()=>{
    expect(cardTowns(index,book)).toEqual([towns[5],towns[3]])
    const {session}=play([...book])
    tap('pair')
    tap('book')
    expect(el('ss-left').textContent).toContain('Indianapolis')
    expect(el('ss-right').textContent).toContain('Adak')
    tap('start')
    tap('back')
    expect(session.last).toMatchObject({book:true})
    expect(el('same-sky').textContent).not.toContain('Adak')
    expect(book.map(p=>p.site)).toEqual([4,8])
  })

  it('keeps the train target in front of the overlapping edge of the sun',()=>{
    play()
    buildIndex()
    const order=[...el('wh-sites').children].map(b=>b.id)
    expect(order).toContain('wh-to-sky')
    expect(order.indexOf('wh-to-sky')).toBeLessThan(order.indexOf('wh-to-rail'))
  })

  it('keeps book progress on an insert or reorder and detects removal and replacement',()=>{
    const cards=book.map(p=>({...p,kind:'rail',beats:'--.-',tapped:false}))
    const more={...cards[0],site:5}
    expect(lostCards(cards,[more,{...cards[1]},cards[0]])).toBe(false)
    expect(lostCards(cards,[cards[1]])).toBe(true)
    expect(lostCards(cards,[cards[0],more])).toBe(true)
    expect(lostCards(cards,[cards[0],{...cards[1],beats:'...',tapped:true}])).toBe(true)
  })

  it('lets My book filter by a state even when its capital is not in the book',()=>{
    play(samples)
    tap('pair')
    tap('left')
    tap('cards')
    for(const q of ['Washington','WA']) {
      const input=el('ss-query',HTMLInputElement)
      input.value=q
      input.dispatchEvent(new Event('input'))
      expect(el('ss-results').textContent).toBe('Seattle, WA')
    }
  })

  it('keeps a cancelled pair out of the result and rejects two copies of one town',()=>{
    const {session}=play()
    tap('pair')
    tap('right')
    el('ss-results').querySelector('button')?.click()
    tap('start')
    expect(el('ss-note').textContent).toContain('different')
    enter('3')
    tap('close')
    expect(control('ss-next').hidden).toBe(true)
    tap('back')
    expect(session.last).toMatchObject({book:false,round:0,picked:-1})
  })

  it('invalidates a delayed save after closing the proof, hiding or leaving the page',()=>{
    play()
    finish()
    const sheet=document.createElement('canvas')
    vi.spyOn(print,'clothPrint').mockReturnValue(sheet)
    const commands=[]
    vi.spyOn(download,'download').mockImplementation((_,file,current,done)=>commands.push({file,current,done}))
    tap('print')
    expect(el('ss-disclose').textContent).toContain('Seattle, WA and Portland, ME')
    tap('save')
    expect(commands[0].current()).toBe(true)
    tap('close')
    tap('print')
    expect(commands[0].current()).toBe(false)
    tap('save')
    window.dispatchEvent(new Event('pagehide'))
    window.dispatchEvent(new Event('pageshow'))
    expect(commands[1].current()).toBe(false)
    expect(control('ss-save').disabled).toBe(false)
    tap('save')
    commands[1].done('Late result')
    expect(el('ss-save-note').textContent).not.toContain('Late result')
    expect(commands[2].current()).toBe(true)
    vi.spyOn(document,'hidden','get').mockReturnValue(true)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(commands[2].current()).toBe(false)
    tap('back')
    expect(el('ss-proof-paper').childElementCount).toBe(0)
    expect(el('ss-disclose').textContent).toBe('')
  })
})
