import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { control, el, isOpen } from '../../static/night-mail/post/controls.js'
import { atlas } from '../../static/night-mail/post/directory.js'
import { nightGlobe } from '../../static/night-mail/globe/room.js'
import { itinerary, stationList } from '../../static/night-mail/globe/stops.js'
import * as display from '../../static/night-mail/globe/viewport.js'
import * as table from '../../static/night-mail/globe/lantern/workshop.js'
import * as art from '../../static/night-mail/globe/lantern/set.js'
import * as model from '../../static/night-mail/globe/lantern/folds.js'
import * as envelope from '../../static/night-mail/globe/lantern/gift.js'
import * as press from '../../static/night-mail/globe/lantern/paper.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(bytes:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const bytes=gunzipSync(readFileSync('static/night-mail/post/chart.gz'))
const index=atlas(JSON.parse(new TextDecoder().decode(bytes)))

const place=stationList(index)
const cards=input=>itinerary(index,place,[],input).added
const trip=cards('Seattle, WA\nSan Francisco, CA\nDenver, CO\nChicago, IL\nCharleston, SC\nPortland, ME')

const tap=id=>control(id).click()
const label=id=>el(id).textContent
const show=id=>el(id,HTMLDialogElement).open

describe('The same six windows on the table and the paper',()=>{
  it('keeps even hinges and closes the last seam at any full turn',()=>{
    for(const at of [-6.1,-.5,0,.37,1,3,5,5.5,6.3,18]){
      const strip=model.folds(at,0)
      expect(strip.span).toBe(6)
      expect(strip.depth).toBe(0)
      for(const fold of [0,.1,.39,.5,.61,.95,1]){
        const {faces}=model.folds(at,fold)
        for(let i=0;i<6;i++){
          const p=faces[i]
          expect(Math.hypot(p.w,p.u)).toBeCloseTo(1,10)
          if(i===5&&fold<1)continue
          const q=faces[(i+1)%6]
          expect([p.x+p.w,p.z+p.u]).toEqual([
            expect.closeTo(q.x,10),expect.closeTo(q.z,10)
          ])
        }
      }
    }
    const v=press.hexagon(0,0)
    for(let j=0;j<12;j+=2){
      const k=(j+2)%12
      expect(Math.hypot(v[j]-v[k],v[j+1]-v[k+1])).toBeCloseTo(press.edge,9)
    }
    expect(press.edge*6+press.tab+2*180).toBe(3168)
  })

  it('spreads a short run without reordering visits or printing dates',()=>{
    const places=cards('2026-08-16 GA\n2026-08-17 GA\nChicago, IL').map(r=>index.get(r.site))
    const lit=[true,true,false]
    const set=art.windows(index,places,{lit},1)
    expect(set.front).toBe(2)
    expect(set.count).toBe(3)
    for(let i=0;i<6;i++){
      const p=set.pieces[i]
      if(i%2)expect(p).toEqual({slot:i})
      else{
        expect(p).toMatchObject({slot:i,pos:i/2,lit:lit[i/2],ab:places[i/2].state.ab})
        expect(p).not.toHaveProperty('date')
        expect(p).not.toHaveProperty('site')
        expect(p).not.toHaveProperty('card')
      }
    }
    expect(JSON.stringify(set)).not.toContain('2026-08-1')
  })

  it('follows the last stop to lantern 84 in a full book',()=>{
    const sites=[...index.places].slice(0,500)
    const set=art.windows(index,sites,{lit:sites.map((_,i)=>i===499)},499)
    expect(set).toMatchObject({front:3,count:2,total:84,base:498})
    expect(set.pieces[3]).toMatchObject({pos:499,lit:true})
    expect(set.pieces[0]).toMatchObject({pos:498,lit:false})
  })
})

// Keep the real dialog, keyboard, pointer, frame clock and export flow.
// Only the drawing surfaces and encoder are replaced.
function enter(visits=[],foldFirst=true){
  const doc=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...doc.body.children)
  for(const id of ['night-globe','ng-sheet','tl-room']){
    const d=el(id,HTMLDialogElement)
    d.showModal=()=>{d.open=true}
    d.close=()=>{d.open=false}
  }
  const hide=vi.spyOn(document,'hidden','get').mockReturnValue(false)
  const motion=Object.assign(new EventTarget(),{matches:false})
  vi.stubGlobal('matchMedia',()=>motion)
  vi.useFakeTimers()
  const viewport={still:vi.fn(),pulse:vi.fn(),open:vi.fn(),end:vi.fn(),reset:vi.fn(),change:vi.fn(),dispose:vi.fn()}
  vi.spyOn(display,'viewport').mockReturnValue(viewport)
  const canvas=el('tl-print',HTMLCanvasElement)
  const layer=()=>document.createElement('canvas')
  const skip=()=>{}
  vi.spyOn(envelope,'note').mockImplementation(layer)
  const shapes=vi.spyOn(art,'panels').mockImplementation(p=>p.map(layer))
  vi.spyOn(table,'workshop').mockImplementation(layer)
  const draw=vi.spyOn(model,'paperLight').mockImplementation(skip)
  Object.assign(canvas,{getContext:()=>({drawImage:skip,setTransform:skip,save:skip,restore:skip}),
    setPointerCapture:skip,getBoundingClientRect:()=>({width:600,left:0})})
  const desk={samples:trip,cards:visits,change:vi.fn()}
  const stars={samples:new Set(),visits:new Set(),orbit:index.db.orbit,last:''}
  const exit=vi.fn()
  nightGlobe({index,desk,stars,paused:false,from:'map',exit,foldFirst})
  expect(isOpen()).toBe(true)
  expect(show('tl-room')).toBe(foldFirst)
  return {canvas,draw,viewport,desk,stars,shapes,motion,hide,exit}
}

describe('From the globe to a lantern and back',()=>{
  afterEach(()=>{
    if(show('tl-room'))tap('tl-exit')
    if(show('night-globe'))tap('ng-exit')
    vi.useRealTimers()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })
  it('visits the selected pass, then replaces only the caught moon with a star',()=>{
    const {shapes,desk,stars}=enter([],false)
    tap('ng-tour')
    tap('ng-lantern')
    expect(label('ng-tour')).toBe('Play trip')
    expect(label('tl-place')).toBe('Seattle, WA')
    tap('tl-left')
    expect(label('tl-place')).toBe('Portland, ME')
    tap('tl-pass')
    expect(show('tl-room')).toBe(false)
    expect(label('ng-place')).toBe('Portland, ME')
    expect(control('ng-lantern').hidden).toBe(true)
    expect(document.activeElement).toBe(el('ng-time'))
    tap('ng-help')
    expect(control('ng-lantern').hidden).toBe(false)
    tap('ng-lantern')
    expect(label('tl-place')).toBe('Portland, ME')
    expect(label('tl-note')).toContain('Star caught')
    expect(shapes.mock.calls.at(-1)?.[0].map(p=>p.lit)).toEqual([false,false,false,false,false,true])
    expect(stars.samples.size).toBe(1)
    expect(stars.visits.size).toBe(0)
    expect(desk.change).not.toHaveBeenCalled()
  })
  it('folds to a tapped window, steps via keyboard and stops after one turn',()=>{
    const {canvas,draw}=enter()
    tap('tl-fold')
    vi.advanceTimersByTime(1280)
    expect(label('tl-fold')).toBe('Fold up')
    expect(el('tl-turn').hidden).toBe(true)
    for(const type of ['pointerdown','pointerup']){
      const e=Object.assign(new Event(type),{pointerId:1,button:0,isPrimary:true,clientX:350,clientY:300})
      canvas.dispatchEvent(e)
    }
    expect(label('tl-place')).toBe('Chicago, IL')
    canvas.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft'}))
    expect(label('tl-place')).toBe('Denver, CO')
    tap('tl-play')
    vi.advanceTimersByTime(240)
    expect(canvas.width).toBe(672)
    vi.advanceTimersByTime(15700)
    expect(canvas.width).toBe(1120)
    expect(label('tl-place')).toBe('Denver, CO')
    expect(label('tl-play')).toBe('Turn once')
    draw.mockClear()
    vi.advanceTimersByTime(5000)
    expect(draw).not.toHaveBeenCalled()
  })
  it('honours reduced motion, hides the pass for spare panels and clears labels on Escape',()=>{
    const {motion,exit,draw}=enter(cards('UT\nNV'))
    motion.matches=true
    motion.dispatchEvent(new Event('change'))
    expect(label('tl-play')).toBe('Other side')
    tap('tl-right')
    expect(label('tl-place')).toBe('Fig at the lake')
    expect(control('tl-pass').hidden).toBe(true)
    tap('tl-left')
    tap('tl-play')
    expect(label('tl-place')).toBe('Nevada')
    draw.mockClear()
    vi.advanceTimersByTime(32000)
    expect(draw).not.toHaveBeenCalled()
    el('tl-room').dispatchEvent(new Event('cancel',{bubbles:true,cancelable:true}))
    expect(show('tl-room')).toBe(false)
    expect(label('tl-place')).toBe('')
    expect(label('tl-titles')).toBe('')
    expect(el('tl-print').getAttribute('aria-label')).not.toContain('Nevada')
    expect(show('night-globe')).toBe(true)
    expect(exit).not.toHaveBeenCalled()
  })
  it('cancels the spin when hidden and stays stopped on return',()=>{
    const {hide,draw}=enter()
    tap('tl-play')
    vi.advanceTimersByTime(950)
    hide.mockReturnValue(true)
    document.dispatchEvent(new Event('visibilitychange'))
    draw.mockClear()
    vi.advanceTimersByTime(20000)
    expect(draw).not.toHaveBeenCalled()
    hide.mockReturnValue(false)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(label('tl-play')).toBe('Turn once')
    expect(draw).toHaveBeenCalledOnce()
  })
  it.each(['switch','close','hide','away'])('drops a late PDF on %s without saving',async action=>{
    const {hide}=enter(cards('WA\nOR\nIA\nNJ\nCA\nTX\nVA\nME'))
    /** @type {Array<(b:Blob)=>void>} */
    const ready=[]
    const job=vi.spyOn(press,'modelPDF').mockImplementation(()=>new Promise(res=>ready.push(res)))
    const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{})
    tap('tl-save')
    expect(job).toHaveBeenCalledWith(expect.any(Array),false,1,2,null)
    if(action==='switch'){
      const menu=el('tl-select',HTMLSelectElement)
      menu.selectedIndex=1
      menu.dispatchEvent(new Event('change'))
      expect(label('tl-part')).toBe('Lantern 2 of 2')
      expect(label('tl-place')).toBe('Virginia')
    }else if(action==='close')tap('tl-exit')
    else if(action==='away')window.dispatchEvent(new Event('pagehide'))
    else{
      hide.mockReturnValue(true)
      document.dispatchEvent(new Event('visibilitychange'))
    }
    ready[0](new Blob())
    await Promise.resolve()
    expect(click).not.toHaveBeenCalled()
    expect(label('tl-news')).toBe('')
  })
  it('earns the printed note independently per group, including a lone last stop',async()=>{
    enter(cards('IA\nNJ\nCO\nME\nMA\nNY\nWA'))
    expect(control('tl-peek').hidden).toBe(true)
    const menu=el('tl-select',HTMLSelectElement)
    menu.selectedIndex=1
    menu.dispatchEvent(new Event('change'))
    expect(control('tl-peek').hidden).toBe(true)
    tap('tl-pass')
    tap('ng-help')
    tap('ng-lantern')
    expect(menu.selectedIndex).toBe(1)
    expect(control('tl-peek').hidden).toBe(false)
    expect(envelope.note).toHaveBeenCalledWith(2)
    tap('tl-peek')
    vi.advanceTimersByTime(1750)
    expect(label('tl-note')).toBe(envelope.message(2).join(' '))
    expect(el('tl-turn').hidden).toBe(true)
    const pdf=vi.spyOn(press,'modelPDF').mockRejectedValue(new Error('Press jammed'))
    tap('tl-save')
    await Promise.resolve()
    expect(pdf).toHaveBeenCalledWith(expect.any(Array),false,2,2,expect.any(HTMLCanvasElement))
    expect(label('tl-news')).toContain('couldn’t finish')
    expect(control('tl-save').disabled).toBe(false)
    menu.selectedIndex=0
    menu.dispatchEvent(new Event('change'))
    expect(el('tl-turn').hidden).toBe(false)
    expect(control('tl-peek').hidden).toBe(true)
    expect(label('tl-note')).not.toContain(envelope.message(2)[0])
    expect(label('tl-news')).toBe('')
  })
  it('clears a half-finished drag on loss of pointer capture',()=>{
    const {canvas,draw}=enter()
    for(const [type,x] of [['pointerdown',410],['pointermove',80],['lostpointercapture',78]]){
      const event=Object.assign(new Event(String(type)),{button:0,isPrimary:true,pointerId:2,clientX:x,clientY:80})
      canvas.dispatchEvent(event)
    }
    draw.mockClear()
    vi.advanceTimersByTime(1500)
    expect(draw).not.toHaveBeenCalled()
    expect(label('tl-place')).toBe('Seattle, WA')
    tap('tl-right')
    expect(label('tl-place')).toBe('San Francisco, CA')
  })
  it('leaves the globe usable if the workshop fails to render',()=>{
    const {draw,exit}=enter()
    draw.mockImplementation(()=>{throw new Error('No canvas')})
    tap('tl-right')
    vi.advanceTimersByTime(250)
    expect(show('night-globe')).toBe(true)
    expect(show('tl-room')).toBe(false)
    expect(label('ng-news')).toContain('lantern')
    expect(exit).not.toHaveBeenCalled()
  })
})
