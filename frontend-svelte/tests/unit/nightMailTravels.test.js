import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { chart } from '../../static/night-mail/post/atlas.js'
import { atlas, openBook, saveBook } from '../../static/night-mail/post/directory.js'
import { exampleYear, nearestStop, postmarks, volume } from '../../static/night-mail/post/journeys.js'
import { letters } from '../../static/night-mail/post/notes.js'
import { postOffice } from '../../static/night-mail/post/postoffice.js'
import { perSheet } from '../../static/night-mail/post/year-print.js'
import * as ui from '../../static/night-mail/post/controls.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(data:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const index=atlas(JSON.parse(new TextDecoder().decode(gunzipSync(readFileSync('static/night-mail/post/chart.gz')))))
const seattle=index.search('Seattle WA')[0]
const stop=(date,kind='station',place=seattle)=>index.tune(place.site,kind,date)
const first=stop('2025-12-18'), back=stop('2026-01-01')
const stack=[first,back,stop('2026-01-01','rail'),stop('2026-01-02'),stop(''),stop('','rail')]
const repeated=n=>Array.from({length:n},(_,i)=>stop(new Date(Date.UTC(2020,0,i+1)).toISOString().slice(0,10)))

describe('My travels',()=>{
  it('shows one dated stop per site and day, preserving channels and cross-year returns',()=>{
    const entries=postmarks(index,stack)
    expect(entries.map(s=>s.cards.length)).toEqual([1,2,1,2])
    expect(entries.map(s=>s.previous)).toEqual([undefined,first.date,back.date,undefined])
    expect(entries[3].note).toBe('')
    expect(volume(index,entries,'2026')).toMatchObject({count:3,days:2,dated:2,places:1,states:1,repeats:1})
    expect(volume(index,entries,'undated')).toMatchObject({count:2,days:0,dated:0,places:1,repeats:0})
    expect(volume(index,entries)).toMatchObject({count:6,days:3,dated:3,repeats:1})
    let current
    for(const n of [0,1,2,3,0]) {
      current=nearestStop(entries,current,seattle.x,seattle.y,20)
      expect(current).toBe(entries[n])
    }
    expect(nearestStop(entries,current,0,0,1)).toBeUndefined()
  })

  it('keeps state-only stops apart from the capital even on the same date',()=>{
    const dc=index.get(index.states.find(s=>s.ab==='DC').site)
    const capital=index.get(dc.state.capital)
    const entries=postmarks(index,[stop(back.date,'station',dc),stop(back.date,'station',capital),back])
    expect(entries).toHaveLength(3)
    expect(volume(index,entries)).toMatchObject({count:3,days:1,dated:3,places:2,states:1,dc:true})
    expect(nearestStop(entries,null,dc.x,dc.y,1)).toBe(entries[1])
    expect(nearestStop(entries.slice(0,1),null,dc.x,dc.y,1)).toBeUndefined()
  })

  it('keeps every letter through a backfill and a saved book, including at capacity',()=>{
    const cards=repeated(499)
    const before=postmarks(index,cards)
    const imported=openBook(index,saveBook([...cards,stop('1970-01-01')]))
    const after=postmarks(index,imported)
    expect(after).toHaveLength(500)
    expect(after.slice(1).map(s=>s.note)).toEqual(before.map(s=>s.note))
    expect(new Set(after.map(s=>s.note)).size).toBe(104)
    expect(letters).toHaveLength(104)
    expect(before[0].note).toBe(before[104].note)
    expect(before[0].previous).toBeUndefined()
    expect(after[1].previous).toBe('1970-01-01')
  })

  it('fits the example year on one print',()=>{
    const v=volume(index,postmarks(index,exampleYear(index)),'2026')
    expect(v).toMatchObject({count:42,dated:42,days:42,places:29,states:25,repeats:9})
    expect(v.stops.length).toBeLessThanOrEqual(perSheet)
    expect(new Set(v.stops.map(s=>s.note)).size).toBe(42)
    expect(new Set(v.stops.map(s=>s.date.slice(5,7))).size).toBe(12)
  })
})

afterEach(()=>{
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function reader(cards) {
  const doc=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...doc.body.children)
  const modal=ui.el('window',HTMLDialogElement)
  modal.showModal=()=>{ modal.open=true }
  modal.close=()=>{ modal.open=false }
  vi.stubGlobal('requestAnimationFrame',vi.fn())
  vi.stubGlobal('Path2D',class {moveTo(){} lineTo(){} closePath(){}})
  class Ink {
    constructor(canvas){ this.canvas=canvas }
    measureText(s){ return {width:s.length*20} }
    createImageData(){ return {data:new Uint8ClampedArray(4)} }
  }
  vi.stubGlobal('CanvasRenderingContext2D',Ink)
  const empty=()=>({addColorStop(){}})
  /** @this {HTMLCanvasElement} */
  function getContext() {
    const ctx=new Proxy(new Ink(this),{get:(target,k)=>k in target?target[k]:empty})
    return /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (ctx))
  }
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockImplementation(getContext)
  const save=vi.spyOn(ui,'saveImage').mockImplementation(()=>{})
  const globe=vi.fn(), change=vi.fn()
  const map=chart(index)
  const office=postOffice(index,ui.panels(()=>{}),{cards,globe,map,change,moving:()=>false})
  office.book()
  ui.control('my-travels').click()
  return {globe,change,save,modal}
}

const count=()=>document.querySelectorAll('#travel-register button').length
const tap=id=>ui.control('travel-'+id).click()
const read=id=>ui.el('travel-'+id).textContent
const select=()=>ui.el('travel-year',HTMLSelectElement)

describe('Reading a travel volume',()=>{
  it('opens a fictional year only on an empty desk, including its print and exit',()=>{
    const {globe,change,save,modal}=reader([])
    expect(count()).toBe(42)
    expect(ui.el('travel-demo').hidden).toBe(false)
    expect(read('more')).toContain('Here on')
    expect(read('more')).not.toContain('Open')
    tap('earlier')
    const where=read('place')
    tap('print')
    expect(save).not.toHaveBeenCalled()
    tap('save')
    expect(save).toHaveBeenCalledOnce()
    tap('again')
    expect(read('place')).toBe(where)
    tap('add')
    expect(change).not.toHaveBeenCalled()
    expect(modal.open).toBe(false)
    expect(globe).toHaveBeenCalledWith(expect.objectContaining({year:'2026'}))
  })

  it('links earlier years, shows every signal and returns to the same letter',()=>{
    const {change}=reader(stack)
    expect(select().value).toBe('2026')
    expect(count()).toBe(2)
    const picker=()=>ui.el('travel-more')
    picker().querySelector('button')?.click()
    expect(read('date')).toContain('Jan 1, 2026')
    const menu=picker().querySelector('select')
    expect(menu).toBeInstanceOf(HTMLSelectElement)
    if(!(menu instanceof HTMLSelectElement))throw Error('No card list')
    menu.selectedIndex=1
    const note=read('body')
    picker().lastElementChild?.dispatchEvent(new MouseEvent('click'))
    expect(ui.el('piece-about').textContent).toContain('Crossing rhythm')
    ui.control('keep').previousElementSibling?.dispatchEvent(new MouseEvent('click'))
    expect(read('body')).toBe(note)
    picker().querySelector('button')?.click()
    expect(select().value).toBe('2025')
    expect(read('date')).toContain('Dec 18, 2025')
    select().value='all'
    select().dispatchEvent(new Event('change'))
    expect(count()).toBe(4)
    expect(read('date')).toContain('Jan 2, 2026')
    tap('later')
    expect(read('date')).toBe('Undated')
    expect(ui.el('travel-foot').hidden).toBe(true)
    expect(change).not.toHaveBeenCalled()
  })

  it('prints a dated letter with the correct sky only on request',()=>{
    const {save}=reader([first])
    const note=read('body')
    tap('stars')
    const image=ui.el('travel-picture').querySelector('canvas')
    expect(image?.getAttribute('aria-label')).toContain('Seattle, WA · Dec 18, 2025 · '+note)
    expect(save).not.toHaveBeenCalled()
    tap('save')
    expect(save).toHaveBeenCalledExactlyOnceWith(image,'Night Mail - Letter & stars',expect.any(Function))
    tap('again')
    expect(read('body')).toBe(note)
  })

  it.each(['sheet','back','close','hide','pagehide','replace','current'])(
    'finishes only a current private print after %s',event=>{
      const {save}=reader(repeated(61))
      save.mockRestore()
      /** @type {BlobCallback[]} */
      const callbacks=[]
      vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(f=>{callbacks.push(f)})
      const download=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{})
      vi.stubGlobal('URL',class extends URL {
        static createObjectURL=()=> 'blob:print'
        static revokeObjectURL=()=>{}
      })
      if(event==='back'||event==='hide')tap('stars')
      else tap('print')
      tap('save')
      expect(callbacks).toHaveLength(1)
      if(event==='sheet'){
        ui.el('folio').nextElementSibling?.dispatchEvent(new MouseEvent('click'))
        ui.el('folio').previousElementSibling?.dispatchEvent(new MouseEvent('click'))
      }else if(event==='back')tap('again')
      else if(event==='close')ui.control('close').click()
      else if(event==='pagehide'){
        window.dispatchEvent(new Event('pagehide'))
        window.dispatchEvent(new Event('pageshow'))
      }else if(event==='hide'){
        const hidden=vi.spyOn(document,'hidden','get').mockReturnValue(true)
        document.dispatchEvent(new Event('visibilitychange'))
        hidden.mockReturnValue(false)
        document.dispatchEvent(new Event('visibilitychange'))
      }else if(event==='replace')tap('save')
      callbacks[0](new Blob(['sample']))
      expect(download).toHaveBeenCalledTimes(event==='current'?1:0)
      if(event==='replace'){
        callbacks[1](new Blob(['fresh']))
        expect(download).toHaveBeenCalledOnce()
      }
      if(event!=='close')ui.control('close').click()
    }
  )

  it('does not let a late image failure overwrite a different page',()=>{
    const {save}=reader([first])
    save.mockRestore()
    /** @type {BlobCallback[]} */
    const pending=[]
    vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(f=>{pending.push(f)})
    tap('stars')
    tap('save')
    tap('again')
    ui.say('notice','Reading')
    pending[0](null)
    expect(ui.el('notice').textContent).toBe('Reading')
  })

  it('keeps a full register and every print sheet available at capacity',()=>{
    const {save}=reader(repeated(500))
    select().value='all'
    select().dispatchEvent(new Event('change'))
    expect(count()).toBe(500)
    tap('print')
    expect(read('sheet')).toContain('Sheet 1 of 9')
    for(let i=1;i<9;i++)ui.el('folio').nextElementSibling?.dispatchEvent(new MouseEvent('click'))
    expect(read('sheet')).toContain('Sheet 9 of 9')
    tap('save')
    expect(save).toHaveBeenCalledExactlyOnceWith(expect.any(HTMLCanvasElement),expect.stringContaining('Sheet 9 of 9'),expect.any(Function))
    tap('again')
    expect(count()).toBe(500)
  })
})
