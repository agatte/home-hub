import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { places } from '../../static/night-mail/album/punch.js'
import { panels } from '../../static/night-mail/post/controls.js'
import { atlas, openBook, saveBook } from '../../static/night-mail/post/directory.js'
import { postOffice } from '../../static/night-mail/post/postoffice.js'
import { inspectBag, pack, tally } from '../../static/night-mail/post/satchel.js'
import { current, post, shift } from '../../static/night-mail/sort/mail.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(data:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const db = JSON.parse(new TextDecoder().decode(gunzipSync(readFileSync('static/night-mail/post/chart.gz'))))
const index = atlas(db)
const cards = Array.from({length:501}, (_,i) => index.tune(index.places[i*64].site,'station','2026-10-01'))
const samples = cards.slice(0,6)

/** @param {typeof cards} [list] */
function session(list=[]) {
  return {
    cards:list, samples, downloaded:vi.fn(), album:vi.fn(),
    change(next) { this.cards=next },
    progress:{
      stars:{orbit:db.orbit,samples:new Set(),visits:new Set()},
      finds:new Set(), sorting:shift()
    }
  }
}
function review(world,desk,raw) {
  const copy=inspectBag(world,desk,raw)
  if(!copy)throw new Error('Expected a travel bag')
  return copy
}
const snapshot = desk => JSON.stringify(pack(index,desk))

function mailing() {
  const desk=session(cards.slice(0,2))
  const {finds,sorting,stars}=desk.progress
  finds.add('IN')
  stars.visits.add(cards[1].site)
  stars.samples.add(samples[0].site)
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
    desk.cards.forEach(r => stars.visits.add(r.site))
    samples.forEach(r => stars.samples.add(r.site))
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
    here.progress.stars.visits.add(cards[0].site)
    const copy=review(index,here,snapshot(mailing()))
    expect(copy.added).toEqual({cards:1,finds:1,letters:1,stars:2})
    expect(copy.accept()).toBe(true)
    expect(here.cards).toEqual([cards[2],cards[0],cards[1]])
    expect(here.progress.finds).toEqual(new Set(['KY','IN']))
    expect(here.progress.stars.samples).toEqual(new Set([cards[0].site]))
    const row=here.progress.sorting.log[0]
    expect(post(row,current(row),row.pile[0])).toBe('sent')
    expect(review(index,here,snapshot(mailing())).fresh).toBe(false)
    here.cards=[cards[1]]
    expect(pack(index,here).visits).toEqual([cards[1].site])
  })

  it('takes progress without a single pinned card and keeps older LP1 books separate', () => {
    const desk=session()
    desk.progress.stars.samples.add(samples[2].site)
    const here=session()
    expect(review(index,here,snapshot(desk)).accept()).toBe(true)
    expect(snapshot(here)).toBe(snapshot(desk))
    const old=saveBook(mailing().cards)
    expect(inspectBag(index,here,old)).toBeNull()
    expect(openBook(index,old)).toEqual(mailing().cards)
    expect(() => openBook(index,snapshot(desk))).toThrow()
  })

  it('leaves stars in the file if even one coordinate of the track changed', () => {
    const xyz=JSON.parse(JSON.stringify(db.orbit.xyz))
    xyz[0][0]++
    const other={...index,db:{...db,orbit:{...db.orbit,xyz}}}
    const here=session()
    here.progress.stars.orbit=other.db.orbit
    here.progress.stars.samples.add(samples[2].site)
    const raw=snapshot(mailing())
    const copy=review(other,here,raw)
    expect(copy.matching).toBe(false)
    expect(copy.added).toEqual({cards:2,finds:1,letters:1,stars:0})
    expect(copy.accept()).toBe(true)
    expect(pack(other,here).samples).toEqual([samples[2].site])
    expect(review(other,here,raw).fresh).toBe(false)
    expect(review(index,here,raw).accept()).toBe(true)
    expect(snapshot(here)).toBe(raw)
  })

  it('rejects interrupted reviews, damage and overfull unions without partial progress', () => {
    const here=session()
    const raw=snapshot(mailing())
    const view={...index,db:{...db}}
    const stale=review(view,here,raw)
    view.db.orbit={...db.orbit}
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
      {visits:[cards[5].site]},{samples:[cards[7].site]},{track:null},{finds:['AL']}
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

describe('Travel book controls', () => {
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
    expect(doc.querySelector('#notice')?.textContent).toContain('Added 2 cards')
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
