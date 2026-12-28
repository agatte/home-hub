import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { control, el } from '../../static/night-mail/post/controls.js'
import { openAlbum } from '../../static/night-mail/album/album.js'
import { advance, focus, magnification, purring, spotted, step, within } from '../../static/night-mail/album/lens.js'
import { designs, editions, ribbons } from '../../static/night-mail/album/registers.js'
import { foil, height, ivory, navy, places, readCard, readPunches, spot, station, tooth, width } from '../../static/night-mail/album/punch.js'
import { download } from '../../static/night-mail/album/drawer.js'
import * as press from '../../static/night-mail/album/press.js'
import * as print from '../../static/night-mail/album/pass.js'
import * as punch from '../../static/night-mail/album/punch.js'
import * as controls from '../../static/night-mail/post/controls.js'

const index={
  states: places.map(ab=>({ab,name:ab})),
  get:site=>({ state:{ab:places[site]}, label:'Private test location' })
}
const cards=['IN','CO','DC','CO'].map(ab=>Object.freeze({site:places.indexOf(ab),date:'2030-01-09',kind:'rail'}))
const {all}=editions(index,[])

describe('The U.S. series',()=>{
  it('has one illustration and hiding place per state and district',()=>{
    expect(new Set(places).size).toBe(51)
    expect(Object.keys(designs).sort()).toEqual(places.slice().sort())
    expect(Object.keys(ribbons).sort()).toEqual(places.slice().sort())
    for(const key of ['name','draw','hint','note','alt']){
      const values=all.map(p=>p[key])
      expect(values.every(Boolean)).toBe(true)
      expect(new Set(values).size).toBe(51)
    }
    for(const p of all) {
      expect(p.ink).toMatch(/^#[0-9a-f]{6}$/i)
      expect(p.x>=52 && p.x<=748 && p.y>=52 && p.y<=518).toBe(true)
    }
  })

  it('gives the press only the set of states, in print order, and keeps a separate opening place',()=>{
    const {book,latest}=editions(index,Object.freeze(cards))
    expect(book.map(p=>p.ab)).toEqual(['CO','DC','IN'])
    expect(book[1].title).toBe('Washington, D.C.')
    expect(latest).toBe('CO')
    expect(book).toEqual(editions(index,[...cards].reverse()).book)
    expect(JSON.stringify(book)).not.toMatch(/Private test|2030-01-09|"(site|date|kind|beats|code)":/)
    expect(editions(index,Array(500).fill(cards[0])).book.map(p=>p.ab)).toEqual(['IN'])
    expect(editions(index,[]).book).toEqual([])
    expect(all.every(p=>!p.kept)).toBe(true)
  })

  it('wraps both ways and never repeats a find when advancing to the next puzzle',()=>{
    const list=all.slice(0,3)
    expect(advance(list,list[0].ab,-1)).toBe(list[2])
    const found=new Set()
    let current=list[2]
    for(const item of list){
      current=advance(list,current.ab,1,found)
      expect(current).toBe(item)
      found.add(current.ab)
    }
    expect(advance(list,current.ab,1,found)).toBeNull()
    expect(advance([],current.ab,-1)).toBeNull()
  })

  it('keeps every printable sheet within bounds, including the last partial row',()=>{
    expect(()=>press.layout(0)).toThrow()
    expect(()=>press.layout(52)).toThrow()
    for(let n=1;n<=51;n++){
      const {width:w,height:h,cell,head}=press.layout(n)
      const cells=Array.from({length:n},(_,i)=>cell(i))
      expect(w<=3000 && h<=4080).toBe(true)
      expect(cells.every(({x,y,scale})=>x>0 && x+900*scale<w && y>=head && y+780*scale<h)).toBe(true)
      expect(cells.every(({x,y,scale},i)=>cells.slice(i+1).every(b=>x+900*scale<=b.x || y+780*scale<=b.y))).toBe(true)
    }
  })
})

describe('The detail lens',()=>{
  it('keeps every cat in reach with a twelve-pixel error on the smallest touch screen',()=>{
    for(const p of all){
      const ok=[270,296,406,810].every(w=>[-12,0,12].every(dx=>[-12,0,12].every(dy=>{
        const v=focus(p.x+dx*900/w,p.y+dy*900/w)
        const u=450+(p.x-v.x)*magnification
        const y=390+(p.y-v.y)*magnification
        const target=within(v,u,y)
        return spotted(p,v,u,y,w) && Math.abs(target.x-p.x)<.001 && Math.abs(target.y-p.y)<.001
      })))
      expect(ok,p.ab).toBe(true)
    }
    const far={x:500,y:500}
    expect(spotted(far,focus(0,0),450,390,355)).toBe(false)
    expect(spotted(far,null,450,390,355)).toBe(false)
  })

  it('finds every hiding place by keyboard and rejects stamps outside the lens',()=>{
    const views=[]
    let v=step(null)
    for(const k of ['ArrowUp','ArrowLeft'])v=step(v,k)
    for(let y=0;y<3;y++){
      for(let x=0;x<4;x++){
        views.push(v)
        v=step(v,y===1?'ArrowLeft':'ArrowRight')
      }
      v=step(v,'ArrowDown')
    }
    expect(new Set(views.map(t=>t.name)).size).toBe(12)
    for(const p of all) {
      expect(views.some(t=>purring(p,t)),p.ab).toBe(true)
      expect(views.filter(t=>purring(p,t)).length).toBeLessThanOrEqual(4)
      expect(purring(p,focus(p.x,p.y))).toBe(true)
    }
  })
})

describe('The punch card',()=>{
  it('recognizes each punch only when the ticket edge agrees',()=>{
    const pixels=new Uint8ClampedArray(width/2*height*4)
    function dot({x,y},color){
      const rgb=[1,3,5].map(i=>parseInt(color.slice(i,i+2),16))
      for(const dx of [-2,0,2])for(const dy of [-2,0,2])pixels.set([...rgb,255],4*((y+dy)*(width/2)+x+dx-width/2))
    }
    for(let i=0;i<51;i++){
      const {x,y}=spot(i)
      dot({x:x-26,y},navy)
      dot(spot(i),ivory)
      dot(tooth(i),navy)
    }
    expect(readPunches(pixels)).toEqual([])
    for(let i=0;i<51;i++){
      dot(spot(i),foil)
      expect(()=>readPunches(pixels)).toThrow()
      dot(tooth(i),foil)
      expect(readPunches(pixels)).toEqual(places.slice(0,i+1))
    }
    expect(()=>readPunches(pixels.subarray(1))).toThrow()
    expect(station(0)).toEqual({title:'Passenger',next:1})
    expect(station(50).next).toBe(51)
    expect(station(51)).toEqual({title:'Postmaster',next:0})
  })

  it('rejects oversized files without reading them and rejects junk before asking for a bitmap',async()=>{
    const arrayBuffer=vi.fn(), decode=vi.fn()
    vi.stubGlobal('createImageBitmap',decode)
    await expect(readCard({size:12*1024*1024+1,arrayBuffer})).rejects.toThrow()
    expect(arrayBuffer).not.toHaveBeenCalled()
    await expect(readCard({size:10,arrayBuffer:async()=>new ArrayBuffer(10)})).rejects.toThrow()
    expect(decode).not.toHaveBeenCalled()
  })

  it('discards delayed output after a change of page or a failed self-check',async()=>{
    const url=vi.fn(), done=vi.fn()
    vi.stubGlobal('URL',{createObjectURL:url})
    let live=true
    const canvas={toBlob:fn=>fn(new Blob())}
    download(canvas,'pass',()=>live,done,async()=>{live=false})
    await Promise.resolve()
    expect(done).not.toHaveBeenCalled()
    download(canvas,'pass',()=>true,done,async()=>{throw Error()})
    await Promise.resolve()
    expect(done).toHaveBeenCalledWith(expect.stringContaining('Couldn’t save'))
    expect(url).not.toHaveBeenCalled()
  })
})

afterEach(()=>{
  document.body.replaceChildren()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

async function launch(initial='IN',finds=new Set()) {
  const parsed=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...parsed.body.children)
  class Ctx {
    canvas
    constructor(html){this.canvas=html}
    clearRect(){} setTransform(){} save(){} restore(){} scale(){} translate(){} rotate(){}
    drawImage(){} clip(){} beginPath(){} rect(){} arc(){} stroke(){} fill(){} lineTo(){} moveTo(){} ellipse(){}
  }
  vi.spyOn(document,'hidden','get').mockReturnValue(false)
  vi.stubGlobal('CanvasRenderingContext2D',Ctx)
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockImplementation(/** @this {HTMLCanvasElement} */ function(){
    return /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (new Ctx(this)))
  })
  for(const id of ['album','print-drawer']){
    const dialog=el(id,HTMLDialogElement)
    dialog.showModal=()=>{dialog.open=true}
    dialog.close=()=>{dialog.open=false}
  }
  vi.stubGlobal('Path2D',class {})
  const frames=new Map()
  let token=0
  vi.stubGlobal('requestAnimationFrame',fn=>{frames.set(++token,fn);return token})
  vi.stubGlobal('cancelAnimationFrame',key=>frames.delete(key))
  const makeCanvas=()=>document.createElement('canvas')
  vi.spyOn(press,'plate').mockImplementation(makeCanvas)
  vi.spyOn(press,'sheet').mockImplementation(()=>({canvas:makeCanvas(),next:()=>true}))
  vi.spyOn(press,'courier').mockImplementation(()=>{})
  vi.spyOn(press,'paw').mockImplementation(()=>{})
  vi.spyOn(print,'pass').mockImplementation(makeCanvas)
  const covered=vi.fn()
  const show=()=>openAlbum({index,cards,finds,preferred:initial,remember:vi.fn(),covered})
  show()
  await vi.waitFor(()=>expect(el('binder-body').hidden).toBe(false),{interval:5})
  expect(el('album',HTMLDialogElement).open).toBe(true)
  return {finds,frames,covered,show}
}

const hit=id=>control(id).click()
const text=id=>el(id).textContent
const escape=id=>el(id).dispatchEvent(new Event('cancel',{cancelable:true}))
describe('On the desk',()=>{
  it('separates Show me, zooming out and finding Fig',async()=>{
    const {finds,covered}=await launch('IA')
    hit('album-hint')
    expect(text('album-message')).toBe(designs.IA.hint)
    hit('album-direct')
    expect(document.activeElement).toBe(el('stamp-face'))
    expect(el('stamp-wide').hidden).toBe(false)
    expect(finds.size).toBe(0)
    escape('album')
    expect(el('stamp-wide').hidden).toBe(true)
    expect(el('album',HTMLDialogElement).open).toBe(true)
    hit('stamp-face')
    for(const key of ['ArrowUp','ArrowRight'])el('stamp-face').dispatchEvent(new KeyboardEvent('keydown',{key}))
    expect(text('album-message')).toContain('Soft purring')
    hit('stamp-face')
    expect([...finds]).toEqual(['IA'])
    expect(text('album-message')).toContain(designs.IA.note)
    hit('album-next')
    expect(text('stamp-name')).not.toBe(designs.IA.name)
    escape('album')
    expect(covered).toHaveBeenLastCalledWith(false)
  })

  it('keeps one print per visited state and cancels a queued sheet before leaving the drawer',async()=>{
    const {frames,finds}=await launch('AK')
    expect(frames.size).toBe(1)
    hit('browse-stamps')
    hit('see-book')
    expect(el('print-rack').children).toHaveLength(3)
    hit('album-poster')
    expect(frames.size).toBe(2)
    hit('see-pass')
    expect(frames.size).toBe(0)
    expect(el('punch-card').children).toHaveLength(2)
    expect(finds.size).toBe(0)
    escape('print-drawer')
    expect(el('punch-card').children).toHaveLength(0)
    expect(frames.size).toBe(1)
    hit('album-motion')
    expect(frames.size).toBe(0)
    hit('album-back')
    expect(frames.size).toBe(0)
    expect(el('stamp-paint',HTMLCanvasElement).width).toBe(1)
  })

  it('pauses on a motion preference change even if the drawer is open',async()=>{
    const setting=Object.assign(new EventTarget(),{matches:false})
    vi.stubGlobal('matchMedia',()=>setting)
    const {frames}=await launch('AK')
    expect(frames.size).toBe(1)
    hit('browse-stamps')
    setting.matches=true
    setting.dispatchEvent(new Event('change'))
    escape('print-drawer')
    expect(frames.size).toBe(0)
    expect(el('album-motion').getAttribute('aria-label')).toBe('Play stamp animations')
    hit('album-back')
  })

  it('uses the current motion setting on the first frame after artwork loads',async()=>{
    const setting=Object.assign(new EventTarget(),{matches:false})
    vi.stubGlobal('matchMedia',()=>setting)
    const pending=launch('AK')
    setting.matches=true
    const {frames}=await pending
    expect(frames.size).toBe(0)
    expect(el('album-motion').getAttribute('aria-label')).toBe('Play stamp animations')
    hit('album-motion')
    expect(frames.size).toBe(1)
    hit('album-back')
  })

  it('clears a stationary hint when the lens is dragged',async()=>{
    await launch('AK')
    const face=control('stamp-face')
    face.setPointerCapture=vi.fn()
    vi.spyOn(el('stamp-paint'),'getBoundingClientRect').mockReturnValue(new DOMRect(0,0,296,256))
    hit('album-direct')
    expect(text('album-message')).toContain('There he is')
    for(const [kind,clientX] of [['pointerdown',16],['pointermove',280],['pointerup',280]]){
      face.dispatchEvent(Object.assign(new Event(String(kind)),{pointerId:1,button:0,isPrimary:true,clientX,clientY:94}))
    }
    expect(text('album-message')).toContain('Drag to explore')
    hit('album-back')
  })

  it('disables only the pass actions on a browser without a picture reader',async()=>{
    vi.stubGlobal('createImageBitmap',undefined)
    await launch()
    hit('collector-pass')
    expect(control('pass-open').disabled).toBe(true)
    expect(control('album-poster').disabled).toBe(true)
    expect(text('drawer-outcome')).toContain('You can still play')
    hit('see-all')
    expect(control('album-poster').disabled).toBe(false)
    escape('print-drawer')
    hit('album-back')
  })

  it('drops an out-of-date preview when redrawing a correctly merged pass fails',async()=>{
    vi.stubGlobal('createImageBitmap',vi.fn())
    const {finds}=await launch('IN',new Set(['IA']))
    vi.spyOn(punch,'readCard').mockResolvedValue(['IA','CO','IN'])
    vi.spyOn(controls,'chooseFile').mockImplementation((_accept,fn)=>fn(new Blob()))
    hit('collector-pass')
    expect(el('punch-card').children).toHaveLength(2)
    vi.spyOn(print,'pass').mockImplementationOnce(()=>{throw Error('Canvas unavailable')})
    hit('pass-open')
    await vi.waitFor(()=>expect(finds.size).toBe(3),{interval:5})
    expect(el('punch-card').children).toHaveLength(0)
    expect(control('album-poster').disabled).toBe(true)
    expect(text('see-found')).toBe('Found 3')
    hit('see-all')
    hit('see-pass')
    expect(el('punch-card').children).toHaveLength(2)
    expect(control('album-poster').disabled).toBe(false)
    escape('print-drawer')
    expect(text('album-found')).toBe('3 of 51 found')
    hit('album-back')
  })

  it('rewards the last find and never changes a postcard',async()=>{
    const before=JSON.stringify(cards)
    const {finds}=await launch('IN',new Set(places.filter(ab=>ab!=='IN')))
    hit('album-direct')
    hit('stamp-face')
    expect(finds.size).toBe(51)
    expect(text('album-question')).toBe('All 51 found!')
    hit('album-next')
    expect(text('pass-progress')).toContain('other side of the paper')
    hit('pass-play')
    expect(el('print-rack').children).toHaveLength(51)
    expect(JSON.stringify(cards)).toBe(before)
    escape('print-drawer')
    hit('album-back')
  })
})
