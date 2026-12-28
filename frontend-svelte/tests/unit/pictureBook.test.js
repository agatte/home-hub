import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { openPicture, pngImage } from '../../static/night-mail/post/book-png.js'
import { el, panels } from '../../static/night-mail/post/controls.js'
import { saveBook } from '../../static/night-mail/post/directory.js'
import { postOffice } from '../../static/night-mail/post/postoffice.js'
import { band, crc32, flat, floors, paintBook, readBookLights, square } from '../../static/night-mail/post/windows.js'

const sample = {kind:'rail', site:12345, date:'2026-12-22', tapped:true, beats:'--..-.'}
const index = {
  verify(r) {
    if (r.site>12845) throw new Error('Unknown site')
    return r
  },
  get(site) { return { label:'Port '+site, state:{ab:'ME'} } }
}
const cards = Array.from({length:500}, (_,i) => ({...sample, site:12345+i, date:i%2?'':sample.date}))
const pixels = (rows) => {
  const a = new Uint8ClampedArray(square*band.height*4)
  paintBook(rows,(x,y,_pitch,on)=>{
    a.set(on?[255,231,166,255]:[39,67,88,255], 4*((y-band.y)*square+x))
  })
  return a
}

afterEach(()=>{
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('A whole travel book in the harbor lights',()=>{
  it('reads the published one-card diagram independently of the painter',()=>{
    const image = new Uint8ClampedArray(2400*640*4)
    const light = (x,y,bit) => image.set(bit==='1' ? [255,231,166,255] : [39,67,88,255],4*((y-1040)*2400+x))
    const bits = hex => BigInt('0x'+hex).toString(2).padStart(160,'0')
    const sign = bits('4c5042310001624898f1b3afbdcefffe9db7670e')
    const panes = bits('a39803039514adc886a000000000000000000000')
    for(let i=0;i<160;i++){
      light(92+284*Math.floor(i/20)+12*(i%20),1664,sign[i])
      light(98+24*(i%10),1072+24*Math.floor(i/10),panes[i])
    }
    expect(readBookLights(index,image)).toEqual([sample])
    expect(saveBook([sample])).toBe('{"edition":"Night Mail LP1","cards":["LP1-C060W-N2JPW-H1N0"]}')
    expect(crc32(new TextEncoder().encode('123456789'))).toBe(0xcbf43926)
  })

  it('keeps insertion order at every change of scale',()=>{
    for (const n of [1,8,9,32,33,128,129,500]) {
      const kept=cards.slice(0,n)
      expect(readBookLights(index,pixels(kept))).toEqual(kept)
    }
    expect(flat(499,floors(500))).toEqual({x:1118,y:1566,pitch:3})
    for(const n of [0,3.5,501,Infinity])expect(()=>floors(n)).toThrow()
  })

  it('rejects a miscount, bad or swapped windows, duplicates and unknown places',()=>{
    const rows=cards.slice(0,2)
    for (const [x,y,value] of [[92,1664,255],[98,1072,0],[98,1072,39],[98,1072,-1]]) {
      const a=pixels(rows)
      const p=4*((y-band.y)*square+x)
      if(value<0)a[p+3]=0
      else a.set(value===255?[255,231,166]:value===39?[39,67,88]:[0,0,0],p)
      expect(()=>readBookLights(index,a)).toThrow()
    }
    const copy=pixels([...rows].reverse())
    copy.set(pixels(rows).subarray((1664-band.y)*square*4),(1664-band.y)*square*4)
    expect(()=>readBookLights(index,copy)).toThrow()
    expect(()=>readBookLights(index,pixels([sample,sample]))).toThrow()
    expect(()=>readBookLights(index,pixels([{...sample,site:12846}]))).toThrow('Unknown site')
    expect(()=>readBookLights(index,new Uint8Array(1))).toThrow()
  })
})

const big = n=>[n>>>24,(n>>>16)&255,(n>>>8)&255,n&255]
function chunk(tag,body=[]) {
  const bytes = new Uint8Array([...new TextEncoder().encode(tag),...body])
  return [...big(body.length),...bytes,...big(crc32(bytes))]
}
const signature = [137,80,78,71,13,10,26,10]
const header = (w=2400,h=2400,color=6) => chunk('IHDR',[...big(w),...big(h),8,color,0,0,0])
const stream = chunk('IDAT',[1,2,3])
const end = chunk('IEND')
const raw = (...sections)=>new Uint8Array([...signature,...sections.flat()])
const bytes = raw(header(),stream,end)

describe('Original, local PNG files only',()=>{
  it('strips comments, orientation and profiles before giving pixels to the browser',()=>{
    const copy=raw(header(),chunk('tEXt',[9]),chunk('iCCP',[8]),chunk('eXIf',[7]),stream,chunk('tIME'),end)
    expect(pngImage(copy).size).toBe(bytes.length)
    expect(pngImage(raw(header(2400,2400,2),stream,stream,end)).size).toBe(bytes.length+stream.length)
    const bad=bytes.slice()
    bad[bad.length-1]^=1
    for(const data of [
      bad,bytes.slice(1),bytes.slice(0,-1),raw(header(),end), raw(header(),stream,end,1),
      raw(header(2399),stream,end),raw(header(2400,50000),stream,end),raw(header(2400,2400,3),stream,end),
      raw(header(),stream,chunk('tEXt'),stream,end),
      ...['acTL','fcTL','fdAT','PLTE','tRNS','IHDR'].map(k=>raw(header(),chunk(k),stream,end))
    ]) expect(()=>pngImage(data)).toThrow()
  })

  it('refuses empty or oversized files before reading, closes even on a bad image',async()=>{
    const arrayBuffer=vi.fn()
    for(const size of [0,24*1024*1024+1]){
      await expect(openPicture(index,{size,arrayBuffer})).rejects.toThrow()
    }
    expect(arrayBuffer).not.toHaveBeenCalled()
    const close=vi.fn()
    vi.stubGlobal('createImageBitmap',async()=>({width:2400,height:2,close}))
    await expect(openPicture(index,{size:bytes.length,arrayBuffer:async()=>bytes.buffer})).rejects.toThrow()
    expect(close).toHaveBeenCalledOnce()
  })
})

function officeFor(list) {
  const doc=new DOMParser().parseFromString(page,'text/html')
  vi.stubGlobal('document',doc)
  const dialog=el('window',HTMLDialogElement)
  dialog.showModal=()=>{dialog.open=true}
  dialog.close=()=>{dialog.open=false}
  vi.stubGlobal('requestAnimationFrame',vi.fn())
  vi.stubGlobal('cancelAnimationFrame',vi.fn())
  const panel=panels(()=>{})
  const change=vi.fn()
  const office=postOffice(index,panel,{cards:list,samples:cards.slice(0,6),change})
  const pic={width:2400,height:2400,close:vi.fn()}
  vi.stubGlobal('createImageBitmap',vi.fn().mockResolvedValue(pic))
  const context={drawImage:vi.fn(),getImageData:()=>({data:pixels(cards.slice(0,2))})}
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(
    /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */(context))
  )
  /** @type {HTMLInputElement | undefined} */
  let current
  /** @this {HTMLInputElement} */
  function pick(){ current=this }
  vi.spyOn(HTMLInputElement.prototype,'click').mockImplementation(pick)
  async function load(arrayBuffer=async()=>bytes.buffer) {
    el('load').click()
    if(!(current instanceof HTMLInputElement))throw Error('No file control')
    expect(current.accept).toContain('.png')
    Object.defineProperty(current,'files',{value:[{size:bytes.length,name:'trip.PNG',type:'',arrayBuffer}]})
    await current.onchange?.(new Event('change'))
  }
  return {panel,office,load,change,pic}
}

describe('Receiving pictures',()=>{
  it('offers the JSON fallback only when there are cards to save',async()=>{
    const art=await import('../../static/night-mail/post/picture-book.js')
    vi.spyOn(art,'pictureBook').mockImplementation(()=>document.createElement('canvas'))
    vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(done=>done(null))
    for(const list of [[],[sample]]){
      const {office,change}=officeFor(list)
      const frame=vi.fn()
      vi.stubGlobal('requestAnimationFrame',frame)
      office.book()
      el('open-shop').click()
      await frame.mock.calls.at(-1)?.[0]()
      expect(el('collect-print').hidden).toBe(true)
      expect(el('press-state').textContent?.includes('Save book')).toBe(!!list.length)
      el('to-book').click()
      expect(el('store',HTMLButtonElement).disabled).toBe(!list.length)
      expect(change).not.toHaveBeenCalled()
    }
  })

  it('previews and asks before adding cards, keeping overlapping trips unsaved',async()=>{
    const {office,load,change,pic}=officeFor([cards[1]])
    office.book()
    await load()
    expect(pic.close).toHaveBeenCalledOnce()
    expect(el('heading').textContent).toBe('Incoming picture book')
    expect(el('content').textContent).toContain('2 cards · 1 new')
    expect(change).not.toHaveBeenCalled()
    el('content').querySelector('button')?.click()
    expect(change).toHaveBeenCalledExactlyOnceWith([cards[1],cards[0]],cards[0],false)
  })

  it('does not redraw a dismissed dialog on late completion or mutate the current book',async()=>{
    const {office,panel,load,change}=officeFor([])
    office.receive()
    const waiting=load()
    panel.hide()
    office.book()
    await waiting
    expect(el('heading').textContent).toBe('Travel book')
    expect(el('open-shop').textContent).toBe('Try a picture book')
    expect(el('notice').textContent).toBe('')
    await load(async()=>bytes.slice(0,-1).buffer)
    expect(el('load',HTMLButtonElement).disabled).toBe(false)
    expect(el('notice').textContent).not.toBe('')
    expect(change).not.toHaveBeenCalled()
  })
})
