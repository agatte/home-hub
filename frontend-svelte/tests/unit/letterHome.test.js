import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import * as drawer from '../../static/night-mail/album/drawer.js'
import * as art from '../../static/night-mail/flight/panorama.js'
import { dial } from '../../static/night-mail/home/den.js'
import { homebound } from '../../static/night-mail/home/home.js'
import { address, band, openLetter, practice, retained, ticket, tune } from '../../static/night-mail/home/postbag.js'
import * as press from '../../static/night-mail/home/press.js'
import * as leaves from '../../static/night-mail/home/art.js'
import * as folding from '../../static/night-mail/home/fold.js'
import * as widgets from '../../static/night-mail/post/controls.js'
import * as stage from '../../static/night-mail/home/stage.js'
import { sweep } from '../../static/night-mail/home/wireless.js'
import { decode, encode } from '../../static/night-mail/post/code.js'
import { control, el, panels } from '../../static/night-mail/post/controls.js'
import * as train from '../../static/night-mail/post/railway.js'
import * as signal from '../../static/night-mail/post/signal-board.js'
import { sample } from '../../static/night-mail/same-sky/clock.js'
import * as frame from '../../static/night-mail/same-sky/mount.js'

const towns=[
  {site:5363000,label:'Seattle, WA',state:{capital:8},lat:47.619,lon:-122.352,x:7,y:50},
  {site:2360545,label:'Portland, ME',state:{capital:9,ab:'ME'},lat:43.633,lon:-70.185,x:550,y:45}
]
const district={site:2,label:'A region',region:true,state:{capital:towns[0].site}}
const route=Object.freeze({site:towns[0].site,kind:'rail',tapped:true,beats:'--..',date:'2000-02-29'})
const index={
  places:[],
  states:[{name:'Maine',ab:'ME'}],
  get:i=>[...towns,district].find(p=>p.site===i),
  receive:decode,
  tune:(site,kind,date='')=>({site,kind,date,id:'TEST1',channel:6}),
  calls:new Map([['TEST1',['','Post','ME','',43,-70]]])
}
const start=()=>practice(index,towns)

describe('One letter, three postmarks and a reply',()=>{
  it('carries the exact postcard without changing the book or substituting a similar signal',()=>{
    const l=address(index,route,towns[1],'book')
    expect(l.record).toEqual(route)
    expect(l.code).toBe(encode(route))
    expect(l.plan.time).toBe(Date.UTC(2000,1,29,3,15))
    expect(l.station.site).toBe(towns[1].site)
    expect(retained(l,[{...route}])).toBe(true)
    expect(retained(l,[{...route,beats:'--.-'}])).toBe(false)
    expect(retained(l,[])).toBe(false)
    expect(retained(start(),[])).toBe(true)
  })

  it('uses the same reference town at each end and never substitutes the current time',()=>{
    expect(()=>address(index,route,district)).toThrow('another town')
    const l=address(index,{...route,site:2,date:''},towns[1])
    expect(l.plan.pair[0].site).toBe(towns[0].site)
    expect(l.plan.time).toBe(sample)
    expect(l.record.site).toBe(2)
    expect(l.record.date).toBe('')
  })

  it('does not stamp on back, failure, delayed duplicate or an earlier edition of this letter',()=>{
    const bag={letter:start()}
    const cancelled=ticket(bag)
    expect(cancelled(false)).toBe(false)
    expect(cancelled(true)).toBe(false)
    expect(ticket(bag)(true,true)).toBe(false)
    const old=ticket(bag), next=ticket(bag)
    expect(old(true)).toBe(false)
    expect(next(true)).toBe(true)
    expect(next(true)).toBe(false)
    expect(bag.letter.progress).toBe(1)
    const onBoard=ticket(bag)
    bag.letter=start()
    bag.letter.progress=1
    expect(onBoard(true)).toBe(false)
    expect(bag.letter.progress).toBe(1)
  })

  it.each([0,1,2,3,4,5,6])('matches the printed dial, movement and final reply on channel %i',channel=>{
    const letter=address({...index,tune:(...args)=>({...index.tune(...args),channel})},route,towns[1])
    const bag={letter}
    const initial=letter.step
    const angle=(channel/3-1)*sweep
    expect(stage.stationAt(dial.x+74*Math.sin(angle),dial.y-74*Math.cos(angle))).toBe(channel)
    expect(stage.stationAt(dial.x,dial.y)).toBeNull()
    expect(band(channel)).toBe((162.4+channel*.025).toFixed(3))
    expect(Math.abs(initial-channel)).toBeGreaterThanOrEqual(3)
    for(let i=0;i<3;i++){
      tune(letter,channel)
      expect(letter.step).toBe(initial)
      expect(openLetter(letter)).toBe(false)
      expect(ticket(bag)(true)).toBe(true)
    }
    expect(ticket(bag)(true)).toBe(false)
    for(const n of [-1,7,1.1,NaN])tune(letter,n)
    expect(letter.step).toBe(initial)
    expect(openLetter(letter)).toBe(false)
    tune(letter,channel)
    expect(openLetter(letter)).toBe(true)
    tune(letter,initial)
    expect(letter.step).toBe(channel)
    expect(openLetter(letter)).toBe(false)
  })
})

const tap=k=>control('lh-'+k).click()
const signalPage=n=>window.dispatchEvent(new Event(n))
const title=document.title
afterEach(()=>{
  if(document.getElementById('homebound')?.hasAttribute('open'))tap('exit')
  document.title=title
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function play(progress=0,cards=[]) {
  const doc=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...doc.body.children)
  for(const id of ['homebound','lh-slip','window','starling','st-log','same-sky','ss-panel']){
    const dialog=el(id,HTMLDialogElement)
    dialog.showModal=()=>{dialog.open=true}
    dialog.close=()=>{dialog.open=false}
  }
  vi.spyOn(document,'hidden','get').mockReturnValue(false)
  vi.stubGlobal('matchMedia',()=>Object.assign(new window.EventTarget(),{matches:true}))
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect(){}})
  vi.stubGlobal('cancelAnimationFrame',vi.fn())
  vi.spyOn(stage,'illustration').mockReturnValue({
    mount:vi.fn(),sync:vi.fn(),unload:vi.fn(),paintOnce:vi.fn(),stop:vi.fn(),paused:()=>true
  })
  vi.spyOn(stage,'marks').mockImplementation(()=>{})
  const bag={letter:start()}
  bag.letter.progress=progress
  const caller=control('open-letter')
  caller.disabled=false
  caller.focus()
  const visit=vi.fn(),exit=vi.fn()
  const chart={paint:vi.fn(),stateAt:()=>null}
  homebound({bag,index,chart,panel:panels(()=>{}),samples:towns,cards:()=>cards,paused:true,visit,exit})
  expect(el('homebound',HTMLDialogElement).open).toBe(true)
  return {bag,caller,visit,exit,chart}
}

describe('A Letter Home at the post office',()=>{
  const buttons=()=>Array.from(el('lh-insert').querySelectorAll('button'))
  function pick(text) {
    const choice=buttons().find(v=>v.textContent===text)
    if(!choice)throw new Error('Missing choice '+text)
    choice.click()
  }

  it('keeps an invalid date visible through picker attempts and preserves a corrected leap day',()=>{
    const {bag}=play(1,[route])
    tap('towns')
    const input=el('lh-insert').querySelector('input')
    if(!input)throw new Error('Missing trip date')
    input.value='1968-02-20'
    for(const b of buttons().filter(b=>b.textContent!=='Cancel')){
      b.click()
      expect(input.isConnected).toBe(true)
      expect(el('lh-message').textContent).toContain('1970')
      expect(input.value).toBe('1968-02-20')
      expect(bag.letter.progress).toBe(1)
    }
    input.value=route.date
    pick('Start new letter')
    expect(bag.letter.record.date).toBe(route.date)
  })

  it('distinguishes two tapped rhythms from the same place and day before replacing the route',()=>{
    const second=Object.freeze({...route,beats:'.--.'})
    const original=[route,second]
    Object.freeze(original)
    const {bag}=play(1,original)
    tap('towns')
    pick('Choose from my book')
    const select=el('lh-insert').querySelector('select')
    if(!select)throw new Error('Missing postcard picker')
    expect(select.textContent).toContain('━ ━ • •')
    const other=Array.from(select.options).find(v=>v.textContent?.includes('• ━ ━ •'))
    if(!other)throw new Error('Missing second rhythm')
    select.selectedIndex=other.index
    select.dispatchEvent(new Event('change'))
    expect(el('lh-insert').querySelector('[role=status]')?.textContent).toContain('• ━ ━ •')
    pick('Use card')
    expect(el('lh-insert').textContent).toContain('• ━ ━ •')
    expect(bag.letter.progress).toBe(1)
    pick('Start new letter')
    expect(bag.letter.record).toEqual(second)
    tap('towns')
    pick('Choose from my book')
    expect(el('lh-insert').querySelector('select')?.selectedIndex).toBe(other.index)
    expect(el('lh-insert').querySelector('[role=status]')?.textContent).toContain('• ━ ━ •')
    expect(original).toEqual([route,second])
  })

  it('returns from the train without a stamp until the passenger accepts it',async()=>{
    const {bag}=play()
    class Ctx {canvas=document.createElement('canvas')}
    vi.stubGlobal('CanvasRenderingContext2D',Ctx)
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(
      /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */(new Ctx())))
    vi.spyOn(train,'railway').mockReturnValue(vi.fn())
    vi.spyOn(signal,'signalBoard').mockImplementation(()=>{})
    tap('next')
    expect(el('window',HTMLDialogElement).open).toBe(true)
    control('print-return').click()
    await Promise.resolve()
    expect(bag.letter.progress).toBe(0)
    tap('next')
    control('take-seat').click()
    control('depart').click()
    expect(el('depart').textContent).toBe('Stamp my letter')
    control('depart').click()
    await Promise.resolve()
    expect(bag.letter.progress).toBe(1)
    expect(el('lh-next').textContent).toBe('Board the Starling')
  })

  it('flies to the addressee and keeps the sender’s exact postcard for the wind and reading',()=>{
    const {bag,chart}=play(1)
    const letter=bag.letter
    const code=letter.code
    const theatre=el('st-theatre')
    Object.defineProperties(theatre,{clientHeight:{value:650},clientWidth:{value:390}})
    class Ctx {canvas=el('st-air');setTransform(){} clearRect(){} scale(){}}
    vi.stubGlobal('CanvasRenderingContext2D',Ctx)
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(
      /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */(new Ctx())))
    vi.spyOn(art,'scenery').mockReturnValue({ship:vi.fn(),tower:vi.fn()})
    const view=vi.spyOn(art,'panorama').mockReturnValue(vi.fn())
    tap('next')
    expect(el('st-note').textContent).toMatch(/Seattle, WA.*Portland, ME/)
    expect(view.mock.calls[0].slice(2,4)).toEqual(towns)
    expect(view.mock.calls[0][5]).toBe(letter.record)
    control('st-plan').click()
    expect(chart.paint.mock.calls[0][1]).toEqual(towns)
    expect(el('st-insert').textContent).toContain('Postcard from Seattle, WA')
    control('st-close').click()
    control('st-begin').click()
    for(let i=0;i<4;i++)el('st-levels').querySelector('.st-lit')?.dispatchEvent(new MouseEvent('click'))
    control('st-guide').click()
    control('st-send').click()
    expect(el('st-station').textContent).toContain('Portland, ME')
    expect(el('st-next').textContent).toBe('Stamp my letter')
    control('st-next').click()
    expect(encode(letter.record)).toBe(code)
    expect(letter.progress).toBe(2)
  })

  it('picks up an unfinished stitch and expects all three before tuning',()=>{
    vi.spyOn(frame,'mount').mockReturnValue({sync:vi.fn(),play:vi.fn(),paint:vi.fn(),fresh:vi.fn(),focus:vi.fn()})
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(null)
    const {bag}=play(2)
    tap('next')
    control('ss-help').click()
    expect(el('ss-mail-guide').hidden).toBe(false)
    expect(el('ss-clock-guide').hidden).toBe(true)
    expect(el('ss-slider-guide').hidden).toBe(true)
    control('ss-understood').click()
    expect(control('ss-places').hidden).toBe(true)
    expect(control('ss-time').disabled).toBe(true)
    control('ss-spool-2').click()
    control('ss-next').click()
    control('ss-back').click()
    expect(bag.letter.progress).toBe(2)
    tap('next')
    for(const k of [1,0]){
      control('ss-spool-'+k).click()
      control('ss-next').click()
    }
    expect(bag.letter.progress).toBe(3)
    expect(control('lh-next').disabled).toBe(true)
    tap('find')
    expect(el('lh-frequency').textContent).toBe('162.550 MHz')
    tap('next')
    expect(bag.letter.opened).toBe(true)
  })

  it('returns to the letter if dismissed before the reader loads',async()=>{
    const {bag}=play(3)
    vi.spyOn(press,'keepsake').mockImplementation(()=>document.createElement('canvas'))
    const build=vi.spyOn(leaves,'paintBook')
    tap('find')
    tap('next')
    tap('next')
    pick('Read pocket book')
    tap('close')
    await vi.dynamicImportSettled()
    expect(build).not.toHaveBeenCalled()
    expect(el('lh-insert').childElementCount).toBe(0)
    expect(bag.letter.opened).toBe(true)
  })

  it('turns only open leaves and refuses a delayed PDF after pagehide',async()=>{
    const {bag}=play(3)
    const media=Object.assign(new window.EventTarget(),{matches:false})
    vi.stubGlobal('matchMedia',()=>media)
    const canvas=()=>document.createElement('canvas')
    const pages=Array.from({length:8},canvas)
    vi.spyOn(press,'keepsake').mockImplementation(canvas)
    vi.spyOn(leaves,'paintBook').mockReturnValue(pages)
    const ctx={
      canvas:canvas(),scale:vi.fn(),fillRect:vi.fn(),setLineDash:vi.fn(),beginPath:vi.fn(),
      moveTo:vi.fn(),lineTo:vi.fn(),fill:vi.fn(),stroke:vi.fn()
    }
    vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockImplementation(
      ()=>Object.assign(/** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (ctx)),{canvas:canvas()}))
    /** @type {(pdf: Blob) => void} */
    let finish=()=>{throw new Error('PDF encoding never started')}
    const late=vi.spyOn(folding,'fold').mockImplementation(()=>new Promise(resolve=>{finish=resolve}))
    const save=vi.spyOn(widgets,'save').mockImplementation(()=>{})
    tap('find')
    tap('next')
    tap('next')
    pick('Read pocket book')
    await vi.waitFor(()=>expect(el('lh-heading').textContent).toBe('Pocket book'))
    const turn=()=>el('lh-insert').querySelector('.pk-turns span')?.textContent
    expect(turn()).toBe('Cover')
    pick('Next')
    expect(turn()).toBe('Pages 2–3')
    const arrow=()=>el('lh-slip').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}))
    arrow()
    expect(turn()).toBe('Pages 4–5')
    media.matches=true
    media.dispatchEvent(new Event('change'))
    expect(turn()).toBe('Page 4 of 8')
    const view=/** @type {HTMLElement} */(document.querySelector('.pk-frame'))
    view.setPointerCapture=vi.fn()
    function gesture(dx,dy=0) {
      const at=(x,y)=>/** @type {PointerEvent} */({isPrimary:true,pointerId:1,button:0,clientX:x,clientY:y})
      view.onpointerdown?.(at(170,120))
      view.onpointerup?.(at(170+dx,120+dy))
    }
    gesture(24)
    expect.soft(turn()).toBe('Page 4 of 8')
    gesture(-12)
    gesture(2,10)
    gesture(45,55)
    expect.soft(turn()).toBe('Page 4 of 8')
    gesture(27)
    expect.soft(turn()).toBe('Page 3 of 8')
    gesture(-27)
    expect.soft(turn()).toBe('Page 4 of 8')
    gesture(2)
    expect.soft(turn()).toBe('Page 5 of 8')
    pick('Previous')
    pick('How to fold')
    expect.soft(document.activeElement?.className).toBe('pk-steps')
    arrow()
    expect.soft(turn()).toBe('Page 4 of 8')
    pick('Back to reading')
    expect.soft(document.activeElement?.className).toBe('pk-reader')
    arrow()
    expect(turn()).toBe('Page 5 of 8')
    pick('Save PDF')
    pick('Save PDF')
    expect(late).toHaveBeenCalledTimes(1)
    signalPage('pagehide')
    signalPage('pageshow')
    expect(pages.every(p=>p.width===1&&p.height===1)).toBe(true)
    finish(new Blob(['fake']))
    await Promise.resolve()
    expect(save).not.toHaveBeenCalled()
    expect(el('lh-insert').childElementCount).toBe(0)
    expect(el('lh-message').textContent).toBe('')
    expect(bag.letter.opened).toBe(true)
  })

  it('clears a print on hide, rejects old save callbacks and restores focus on return',()=>{
    const {caller,exit}=play(3)
    const calls=[]
    vi.spyOn(press,'keepsake').mockImplementation(()=>document.createElement('canvas'))
    vi.spyOn(drawer,'download').mockImplementation((_,__,live)=>{calls.push(live)})
    tap('find')
    tap('next')
    const request=()=>{
      tap('next')
      expect(el('lh-insert').textContent).toContain('Seattle, WA and Portland, ME')
      el('lh-insert').querySelector('button')?.click()
      expect(calls.at(-1)()).toBe(true)
    }
    request()
    tap('close')
    request()
    expect(calls[0]()).toBe(false)
    signalPage('pagehide')
    signalPage('pageshow')
    expect(calls[1]()).toBe(false)
    expect(el('lh-insert').childElementCount).toBe(0)
    request()
    vi.spyOn(document,'hidden','get').mockReturnValue(true)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(calls[2]()).toBe(false)
    tap('exit')
    expect(exit).toHaveBeenCalledExactlyOnceWith(false)
    expect(el('lh-route').textContent).toBe('')
    expect(document.activeElement).toBe(caller)
  })
})
