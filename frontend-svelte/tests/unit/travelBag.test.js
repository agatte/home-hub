import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { places } from '../../static/night-mail/album/punch.js'
import { panels } from '../../static/night-mail/post/controls.js'
import { atlas, openBook, saveBook } from '../../static/night-mail/post/directory.js'
import * as press from '../../static/night-mail/post/press.js'
import { postOffice } from '../../static/night-mail/post/postoffice.js'
import { inspectBag, pack, tally, trackId } from '../../static/night-mail/post/satchel.js'
import { current, post, shift } from '../../static/night-mail/sort/mail.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(data:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const db = JSON.parse(new TextDecoder().decode(gunzipSync(readFileSync('static/night-mail/post/chart.gz'))))
const index = atlas(db)
const cards = Array.from({length:501}, (_,i) => index.tune(index.places[i*64].site,'station','2026-10-01'))
const samples = cards.slice(0,6)
const sky=trackId(db.orbit)

/** @param {typeof cards} [list] */
function session(list=[]) {
  return {
    cards:list, samples, downloaded:vi.fn(), album:vi.fn(),
    change(next) { this.cards=next },
    progress:{
      stars:{samples:new Map(),visits:new Map()},
      finds:new Set(), sorting:shift()
    }
  }
}
function review(world,desk,raw) {
  const copy=inspectBag(world,desk,raw)
  if(!copy)throw new Error('Expected a travel bag')
  return copy
}
const snapshot = desk => JSON.stringify(pack(desk))

function mailing() {
  const desk=session(cards.slice(0,2))
  const {finds,sorting,stars}=desk.progress
  finds.add('IN')
  stars.visits.set(cards[1].site,sky)
  stars.samples.set(samples[0].site,sky)
  const first=sorting.log[0]
  post(first,current(first),first.pile[0])
  return desk
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('a private Night Mail travel bag', () => {
  it('restores a full volume once, including replies and both kinds of stars', () => {
    const desk=session(cards.slice(0,500))
    const {finds,stars,sorting}=desk.progress
    places.forEach(p => finds.add(p))
    desk.cards.forEach(r => stars.visits.set(r.site,sky))
    samples.forEach(r => stars.samples.set(r.site,sky))
    for (const row of sorting.log) {
      for (const id of [...row.pile]) post(row,current(row),id)
      post(row,current(row),row.bundle.reply.index)
    }
    const raw=snapshot(desk)
    expect(raw.length).toBeLessThan(48000)
    const here=session()
    const copy=review(index,here,raw)
    const all={cards:500,finds:51,letters:63,stars:506}
    expect(tally(copy.bag)).toEqual(all)
    expect(copy.added).toEqual(all)
    expect(snapshot(here)).toBe(snapshot(session()))
    expect(copy.accept()).toBe(true)
    expect(snapshot(here)).toBe(raw)
    expect(copy.accept()).toBe(false)
    expect(review(index,here,raw).fresh).toBe(false)
  })

  it('adds only new items and never turns sample stars into personal visits', () => {
    const here=session([cards[2],cards[0]])
    here.progress.finds.add('KY')
    here.progress.stars.visits.set(cards[0].site,sky)
    const copy=review(index,here,snapshot(mailing()))
    expect(copy.added).toEqual({cards:1,finds:1,letters:1,stars:2})
    expect(copy.accept()).toBe(true)
    expect(here.cards).toEqual([cards[2],cards[0],cards[1]])
    expect(here.progress.finds).toEqual(new Set(['KY','IN']))
    expect(here.progress.stars.samples).toEqual(new Map([[cards[0].site,sky]]))
    const row=here.progress.sorting.log[0]
    expect(post(row,current(row),row.pile[0])).toBe('sent')
    expect(review(index,here,snapshot(mailing())).fresh).toBe(false)
    here.cards=[cards[1]]
    expect(pack(here).visits).toEqual([[cards[1].site,sky]])
  })

  it('takes progress without a single pinned card and keeps older LP1 books separate', () => {
    const desk=session()
    desk.progress.stars.samples.set(samples[2].site,sky)
    const here=session()
    expect(review(index,here,snapshot(desk)).accept()).toBe(true)
    expect(snapshot(here)).toBe(snapshot(desk))
    const old=saveBook(mailing().cards)
    expect(inspectBag(index,here,old)).toBeNull()
    expect(openBook(index,old)).toEqual(mailing().cards)
    expect(() => openBook(index,snapshot(desk))).toThrow()
  })

  it('keeps every earned star while distinguishing different tracks and identical copies', () => {
    const other={...index,db:{...db,orbit:JSON.parse(JSON.stringify(db.orbit))}}
    const here=session()
    const raw=snapshot(mailing())
    expect(trackId(other.db.orbit)).toBe(sky)
    expect(review(other,here,raw).accept()).toBe(true)
    expect(snapshot(here)).toBe(raw)

    other.db.orbit.xyz[0][0]++
    const another=trackId(other.db.orbit)
    expect(another).not.toBe(sky)
    here.progress.stars.samples.set(samples[0].site,another)
    expect(review(other,here,raw).fresh).toBe(false)
    expect(pack(here).samples).toEqual([[samples[0].site,another]])
    const light=review(index,here,raw)
    expect(light.relit).toBe(1)
    expect(light.added.stars).toBe(0)
    expect(light.accept()).toBe(true)
    expect(snapshot(here)).toBe(raw)

    const blank=session()
    const missing={...index,db:{...db,orbit:null}}
    expect(review(missing,blank,raw).accept()).toBe(true)
    expect(snapshot(blank)).toBe(raw)
  })

  it('rejects interrupted reviews, damage and overfull unions without partial progress', () => {
    const here=session()
    const raw=snapshot(mailing())
    const view={...index,db:{...db}}
    const stale=review(view,here,raw)
    view.db.orbit={...db.orbit,start:db.orbit.start+60000}
    expect(stale.accept()).toBe(false)
    const retry=review(index,here,raw)
    here.progress.finds.add('MD')
    expect(retry.accept()).toBe(false)
    expect(here.cards).toHaveLength(0)
    here.cards=cards.slice(1)
    const original=snapshot(here)
    expect(() => review(index,here,raw)).toThrow(/past 500/)
    const data=JSON.parse(raw)
    for(const patch of [
      {extra:1},{check:'x'},{cards:[data.cards[0],data.cards[0]]},{ticket:'invalid'},
      {cards:[null]},{cards:[data.cards[0].toLowerCase()]},{finds:['XX']},
      {visits:[[cards[5].site,sky]]},{samples:[[cards[7].site,sky]]},
      {visits:[[cards[1].site,'']]},{visits:[...data.visits,...data.visits]},{finds:['AL']}
    ]) expect(() => review(index,here,JSON.stringify({...data,...patch}))).toThrow()
    expect(() => review(index,here,' '.repeat(48001))).toThrow()
    expect(snapshot(here)).toBe(original)
  })
})

function reader(desk) {
  const doc=new DOMParser().parseFromString(page,'text/html')
  const dialog=doc.querySelector('dialog')
  if(!dialog) throw new Error('Missing dialog')
  dialog.showModal=()=>{dialog.open=true}
  dialog.close=()=>{dialog.open=false}
  vi.stubGlobal('document',doc)
  vi.stubGlobal('requestAnimationFrame',vi.fn())
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(null)
  const office=postOffice(index,panels(()=>{}),desk)
  const item=selector=>{
    const b=doc.querySelector(selector)
    if(!(b instanceof HTMLButtonElement)) throw new Error('Missing '+selector)
    return b
  }
  const open=async(text)=>{
    let ready
    /** @this {HTMLInputElement} */
    function select(){
      Object.defineProperty(this,'files',{value:[{name:'bag.json',size:200,text}]})
      ready=this.onchange?.(new Event('change'))
    }
    vi.spyOn(HTMLInputElement.prototype,'click').mockImplementationOnce(select)
    item('#load').click()
    await ready
  }
  office.book()
  return {doc,office,item,open}
}

describe('Travel book pictures', () => {
  function openPage(records) {
    const here=session(records)
    const {office}=reader(here)
    const picture=vi.spyOn(press,'thumbnail').mockImplementation(()=>{})
    const tick=()=>vi.mocked(requestAnimationFrame).mock.calls.shift()?.[0](0)
    return {office,here,picture,tick}
  }

  it('uses each radio stop’s own state without changing cards or other channels',async()=>{
    const towns=['Chicago, IL','Santa Fe, NM','NH'].map(q=>index.search(q)[0])
    const records=towns.map(p=>index.tune(p.site,'station'))
    records.push(index.tune(towns[0].site,'orbit'))
    const {here,picture,tick}=openPage(records)
    const before=snapshot(here)
    await vi.dynamicImportSettled()
    for(const expected of ['IL','NM','NH',undefined]){
      const i=picture.mock.calls.length
      tick()
      expect(picture).toHaveBeenCalledTimes(i+1)
      const [,card,place,print]=picture.mock.calls[i]
      expect(card).toBe(records[i])
      expect(place).toBe(index.get(card.site))
      expect(print?.ab).toBe(expected)
    }
    expect(snapshot(here)).toBe(before)
    expect(vi.mocked(requestAnimationFrame).mock.calls).toHaveLength(0)
  })

  it('paints signals while waiting and discards a late illustration after leaving',async()=>{
    const {office,picture,tick}=openPage(cards.slice(0,2))
    tick()
    expect(picture.mock.calls[0][3]).toBeUndefined()
    office.receive()
    await vi.dynamicImportSettled()
    tick()
    expect(picture).toHaveBeenCalledOnce()
  })

  it('repaints only a missing radio picture when the album arrives late',async()=>{
    const {picture,tick}=openPage([cards[0],index.tune(cards[1].site,'orbit')])
    tick()
    tick()
    expect(picture).toHaveBeenCalledTimes(2)
    await vi.dynamicImportSettled()
    tick()
    expect(picture).toHaveBeenCalledTimes(3)
    expect(picture.mock.calls[2][3].ab).toBe(index.get(cards[0].site).state.ab)
    expect(vi.mocked(requestAnimationFrame).mock.calls).toHaveLength(0)
  })
})

describe('Travel book controls', () => {
  it.each(['detached','changed','covered'])('rejects an old card-only import when the book is %s',async mode=>{
    const here=session(cards.slice(0,2))
    const {doc,item,open,office}=reader(here)
    const text=async()=>saveBook(cards.slice(5,7))
    await open(text)
    const old=item('#content .main-btn')
    if(mode==='detached')office.book()
    if(mode==='changed')here.change(cards.slice(1,4))
    if(mode==='covered')doc.documentElement.setAttribute('data-private-cover','')
    const before=snapshot(here)
    old.click()
    expect(snapshot(here)).toBe(before)
    doc.documentElement.removeAttribute('data-private-cover')
    office.book()
    const current=here.cards
    await open(text)
    item('#content .main-btn').click()
    expect(here.cards).toEqual([...current,...cards.slice(5,7)])
  })

  it('previews without adding, lets the player back out and ignores a stale file or button', async () => {
    const here=session()
    const {doc,item,open,office}=reader(here)
    const text=async()=>snapshot(mailing())
    await open(async()=>{office.receive();return text()})
    expect(doc.querySelector('#heading')?.textContent).toBe('Receive mail')
    await open(text)
    expect(doc.querySelector('.bag-change')?.textContent).toContain('2 cards')
    const old=item('#content .main-btn')
    item('#content .row button:last-child').click()
    old.click()
    expect(snapshot(here)).toBe(snapshot(session()))
    await open(text)
    item('#content .main-btn').click()
    expect(snapshot(here)).toBe(await text())
    expect(doc.querySelector('#notice')?.textContent).toContain('2 cards')
    await open(text)
    expect(doc.querySelector('#content .main-btn')).toBeNull()
    expect(doc.querySelector('.bag-change')?.textContent).toContain('already')
  })

  it('refreshes the book under the stamp album and confirms a copy by the save control', () => {
    vi.useFakeTimers()
    const here=session()
    const {doc,item,office}=reader(here)
    vi.stubGlobal('URL',{createObjectURL:()=> 'blob:bag',revokeObjectURL:vi.fn()})
    const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{})
    here.album.mockImplementation((_ab,_book,update)=>{
      here.progress.finds.add('HI')
      update()
    })
    item('#album-route').click()
    expect(doc.querySelector('.bag-total')?.textContent).toContain('1 Fig find')
    item('#bag-tools .main-btn').click()
    expect(click).toHaveBeenCalledOnce()
    expect(here.downloaded).not.toHaveBeenCalled()
    item('#bag-tools + #notice button').click()
    expect(here.downloaded).toHaveBeenCalledOnce()
    office.receive()
    expect(doc.querySelector('#content + #notice')?.textContent).toBe('')
    office.book()
    item('#bag-tools .main-btn').click()
    here.progress.finds.add('IL')
    item('#notice button').click()
    expect(here.downloaded).toHaveBeenCalledOnce()
  })
})
