import { afterEach, describe, expect, it, vi } from 'vitest'
import { el as lookup } from '../../static/night-mail/post/controls.js'
import page from '../../static/night-mail/post/index.html?raw'
import { keepWatch, paneSize } from '../../static/night-mail/watch/keeper.js'
import { colours, lookout, skyRoute, watchTime } from '../../static/night-mail/watch/tide.js'
import { signature } from '../../static/night-mail/watch/thread.js'

const {paint,tune} = vi.hoisted(()=>({paint:vi.fn(),tune:vi.fn()}))
// Keep the real lifecycle and dial geometry. The native canvas is exercised in
// the built game. This suite doesn't need a graphics device or an audio player.
vi.mock('../../static/night-mail/watch/window.js',()=>({
  lightRoom:w=>({plan:lookout(w), paint, tune})
}))
vi.mock('../../static/night-mail/ferry/passages.js',()=>({
  fromCard:(_,record)=>({record,route:record.site})
}))

afterEach(()=>{
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

const watchSet=[{site:'First',kind:'air'},{site:'Last',kind:'rail'}]

function fixture(){
  vi.useFakeTimers()
  const doc=new DOMParser().parseFromString(page,'text/html')
  vi.stubGlobal('document',doc)
  const hidden=vi.spyOn(doc,'hidden','get').mockReturnValue(false)
  vi.stubGlobal('matchMedia',()=>Object.assign(new EventTarget(),{matches:false}))
  const disconnect=vi.fn()
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect=disconnect})
  const el=lookup
  const press=id=>el(id).click()
  for(const id of ['watch','watch-log']){
    const modal=el(id,HTMLDialogElement)
    modal.showModal=()=>{modal.open=true}
    modal.close=()=>{modal.open=false}
  }
  const canvas=el('seaview',HTMLCanvasElement)
  Object.defineProperties(canvas,{clientWidth:{value:390},clientHeight:{value:844}})
  class Drawing {canvas=canvas; setTransform=vi.fn()}
  vi.stubGlobal('CanvasRenderingContext2D',Drawing)
  Object.defineProperty(canvas,'getContext',{value:()=>new Drawing()})
  const change=vi.fn()
  const open=(paused=true)=>keepWatch(null,watchSet,change,{cards:watchSet,paused})
  return {open,press,el,disconnect,change,hidden}
}

describe('Gannet Light',()=>{
  it('follows the local wall clock including a backwards jump',()=>{
    const read=(h,m,s)=>watchTime(new Date(2026,9,12,h,m,s,625))
    expect(read(0,9,2)).toEqual({h:0,m:9,s:2.625,tint:5/60,label:'12:09 AM'})
    expect(read(12,37,8).label).toBe('12:37 PM')
    expect(read(1,59,59).label).toBe('1:59 AM')
    expect(read(1,0,0).label).toBe('1:00 AM')
    expect(colours(24)).toEqual(colours(0))
    expect(colours(3).night).toBeGreaterThan(colours(13).night)
    for(let m=0;m<1440;m+=5)expect(colours(m/60).line).toMatch(/^#[0-9a-f]{6}$/)
  })

  it('retains return legs and uses separate traces of both actual boats',()=>{
    const index={get:site=>site==='First'?{x:19,y:2}:{x:71,y:22}}
    const [a,b]=watchSet
    const pattern='14232'
    const one=skyRoute(index,[a],pattern)
    expect(skyRoute(index,[a,a],pattern)).toEqual(one)
    expect(skyRoute(index,[],pattern)).toEqual(one)
    expect(one).toEqual([[0,.25],[.25,1],[.5,.5],[.75,.75],[1,.5]])
    expect(signature(index,[a,b,a],{pattern},null)).toEqual([[[0,0],[1,1],[0,0]]])
    const course=[[2,1],[2,0],[1,0],[0,1],[1,2]]
    const [gold,blue]=signature(index,[],{pattern},{finished:true,course})
    expect(gold.map(p=>p[1])).toEqual([1,1,.5,0,.5])
    expect(blue.map(p=>p[1])).toEqual([.5,0,0,.5,1])
  })

  it('fits portrait, landscape, tablet and large screens in one bounded pane',()=>{
    for(const [x,y] of [[320,568],[390,844],[844,390],[768,1024],[920,760],[3840,2160],[5120,1440]]){
      const size=paneSize(x,y,3)
      expect(size.x*size.y).toBeLessThan(1550000)
      expect(size.x/size.y).toBeCloseTo(x/y,2)
      const p=lookout(size.w)
      for(const rect of [p.dial,p.fig,p.letter]){
        expect(rect.x-rect.w/2).toBeGreaterThan(0)
        expect(rect.x+rect.w/2).toBeLessThan(size.w)
      }
    }
  })

  it('keeps a running clock on a still picture and offers both surprises without motion',()=>{
    const {el,open,press,change,disconnect}=fixture()
    vi.setSystemTime(new Date(2026,8,16,18,59,58))
    open()
    expect(tune).toHaveBeenCalledOnce()
    expect(el('watch-time').textContent).toContain('6:59 PM')
    expect(el('watch').textContent).not.toContain('First')
    vi.advanceTimersByTime(2010)
    expect(paint).toHaveBeenCalledOnce()
    vi.advanceTimersByTime(30)
    expect(el('watch-time').textContent).toContain('7:00 PM')
    expect(paint.mock.lastCall?.slice(2)).toEqual([9,9.5,0,0,true])
    press('pet-fig')
    press('chime')
    expect(paint.mock.lastCall?.[4]).toBe(0)
    press('chime')
    expect(paint.mock.lastCall?.slice(4)).toEqual([9,.45,true])
    press('wax')
    expect(el('log-title').textContent).toBe('First')
    press('shut-log')
    expect(el('log-title').textContent).toBe('')
    press('after-watch')
    expect(el('watch-time').textContent).toContain('Rail')
    press('leave-watch')
    expect(disconnect).toHaveBeenCalledOnce()
    expect(change.mock.calls).toEqual([[false],[false]])
    expect(vi.getTimerCount()).toBe(0)
  })

  it('keeps a way back from the unobstructed view and resets it on close',()=>{
    const {open,press,el}=fixture()
    open()
    press('wax')
    press('clear-watch')
    expect(el('watch-tray').hidden).toBe(true)
    expect(el('wake-watch').hidden).toBe(false)
    el('watch').dispatchEvent(new Event('cancel'))
    expect(el('watch',HTMLDialogElement).open).toBe(true)
    expect(el('watch-tray').hidden).toBe(false)
    press('watch-time')
    press('clear-watch')
    press('wake-watch')
    expect(el('watch-tray').hidden).toBe(false)
    press('wax')
    press('clear-watch')
    el('watch').dispatchEvent(new Event('close'))
    el('watch',HTMLDialogElement).close()
    el('watch').dispatchEvent(new Event('close'))
    expect(el('watch-tray').hidden).toBe(false)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('returns to the atlas if the canvas fails while open',()=>{
    const {open,press,el,change}=fixture()
    open()
    paint.mockImplementationOnce(()=>{throw Error('no graphics context')})
    press('pet-fig')
    expect(el('watch',HTMLDialogElement).open).toBe(false)
    expect(el('seaview',HTMLCanvasElement).width).toBe(1)
    expect(change).toHaveBeenLastCalledWith(true)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('pauses offscreen and behind a letter, changes cards while visible and releases the canvas',()=>{
    const {el,open,press,hidden}=fixture()
    open(false)
    const hide=state=>{hidden.mockReturnValue(state);document.dispatchEvent(new Event('visibilitychange'))}
    hide(true)
    const count=paint.mock.calls.length
    vi.advanceTimersByTime(90000)
    expect(paint).toHaveBeenCalledTimes(count)
    hide(false)
    expect(tune).toHaveBeenCalledOnce()
    press('watch-time')
    vi.advanceTimersByTime(60000)
    expect(tune).toHaveBeenCalledOnce()
    el('watch-log').dispatchEvent(new Event('cancel'))
    expect(el('watch',HTMLDialogElement).open).toBe(true)
    vi.advanceTimersByTime(56000)
    expect(tune).toHaveBeenCalledTimes(2)
    expect(tune.mock.lastCall?.[1].record).toBe(watchSet[1])
    el('watch').dispatchEvent(new Event('cancel'))
    expect(el('seaview',HTMLCanvasElement).width).toBe(1)
    expect(vi.getTimerCount()).toBe(0)
    open()
    press('chime')
    expect(paint.mock.lastCall?.[4]).toBe(0)
    press('leave-watch')
    expect(vi.getTimerCount()).toBe(0)
  })
})
