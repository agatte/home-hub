import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { el, control } from '../../static/night-mail/post/controls.js'
import * as controls from '../../static/night-mail/post/controls.js'
import { cardPattern } from '../../static/night-mail/ferry/passages.js'
import { basePose, boarding, jump, stack } from '../../static/night-mail/harbor/cargo.js'
import { compose } from '../../static/night-mail/harbor/harbor.js'
import { aperture, parcelAt } from '../../static/night-mail/harbor/projection.js'
import { advance, cargoFrom, choose, moveBag, newShift, refile, send } from '../../static/night-mail/harbor/shift.js'
import { hint, manifest, move, phaseAt, stops, weigh } from '../../static/night-mail/harbor/shipment.js'
import * as stage from '../../static/night-mail/harbor/panorama.js'
import { harbor, harborSession } from '../../static/night-mail/harbor/wharf.js'

const states=['WA','CA','CO','IL','SC','ME','IN','NM','MN']
const index={get:site=>({label:'City '+site,state:{ab:states[site-1]}})}
const card=(site,date='')=>Object.freeze({kind:'rail',site,date,beats:'--.-',tapped:false})
const samples=states.slice(0,6).map((_,i)=>card(i+1))

function arrangements(bags){
  return Array.from({ length:1<<bags.length },(_,mask)=>
    bags.map((b,i)=>({...b,side:(mask&(1<<i))?1:-1})))
}

function settle(shift){
  while(!weigh(shift.bags).seat) {
    if(!moveBag(shift,hint(shift.bags)))throw Error('Unsolvable load')
  }
}

describe('One More Passenger',()=>{
  it('offers both addresses, then delivers to every destination once in every run',()=>{
    let runs=0
    function play(prev,start) {
      if(prev.length===stops.length){
        expect([...prev].sort()).toEqual(stops.slice().sort())
        runs++
        return
      }
      const {bags,pair}=manifest(prev,start)
      expect(weigh(bags).seat).toBe(0)
      const possible=new Set(arrangements(bags).map(b=>weigh(b).address).filter(Boolean))
      expect(possible).toEqual(new Set(pair))
      expect(possible.size).toBe(prev.length===5?1:2)
      for(const key of possible)play([...prev,key],start)
    }
    stops.forEach((_,i)=>play([],i))
    expect(runs).toBe(6*32)
  })

  it('has a strictly improving hint or a legal seat from all 120 positions',()=>{
    let count=0
    for(let i=0;i<stops.length;i++) {
      for(const bags of arrangements(manifest(stops.slice(0,i)).bags)){
        const {seat,diff,left,right}=weigh(bags)
        const next=hint(bags)
        if(!seat) {
          expect(next).toBeGreaterThanOrEqual(0)
          expect(Math.abs(weigh(move(bags,next)).diff)).toBeLessThan(Math.abs(diff))
        }else{
          expect(next).toBe(-1)
          expect(left-right).toBe(seat)
          const home=boarding(bags)
          expect(home.side).toBe(seat)
          expect(jump(home,0)).toEqual({x:seat<0?-0:0,y:-166})
          expect(jump(home,1)).toEqual({x:home.x,y:home.y})
          expect(jump(home,.5).y).toBeLessThan(Math.min(-166,home.y))
        }
        count++
      }
    }
    expect(count).toBe(120)
  })

  it('picks the painted parcel even on a rolling or overloaded boat',()=>{
    for(const [w,h] of [[320,446],[812,275],[900,900],[3440,1440]]) {
      const {cols,rows}=aperture(w,h,3)
      expect(cols*rows).toBeLessThan(2055000)
      const L=compose(cols/rows)
      for(let i=0;i<6;i++)for(const bags of arrangements(manifest(stops.slice(0,i)).bags)) {
        const t=i+.31
        const {x,y,angle,s}=basePose(L,t,bags,null,0)
        const c=Math.cos(angle),d=Math.sin(angle)
        const picked=stack(bags).map(p=>{
          const b=p.y-33*p.z
          return parcelAt(L,t,bags,x+s*(c*p.x-d*b),y+s*(d*p.x+c*b))
        })
        expect(picked).toEqual(bags.map((_,i)=>i))
        expect(parcelAt(L,t,bags,x,y)).toBe(-1)
      }
    }
  })

  it('never sends twice or loses the print by accepting a move while sent',()=>{
    const shift=newShift()
    expect(moveBag(shift,7)).toBe(false)
    for(const ab of states.slice(0,6)) {
      expect(advance(shift)).toBe(false)
      expect(send(shift,ab)).toBe(false)
      settle(shift)
      expect(send(shift,ab)).toBe(true)
      expect(send(shift,ab)).toBe(false)
      expect(moveBag(shift,1)).toBe(false)
      if(ab!=='ME')expect(advance(shift)).toBe(true)
    }
    expect(shift.seals.map(s=>s.ab)).toEqual(states.slice(0,6))
    expect(advance(shift)).toBe(true)
    expect(shift).toEqual(newShift(1))
    expect([0,4,5,14,15,19,20,23].map(phaseAt)).toEqual(
      ['night','night','dawn','dawn','dusk','dusk','night','night'])
  })
})

describe('Carry a card',()=>{
  const book=[card(7),card(8,'2026-04-04')]
  it('defaults to samples and only carries a chosen card in journey order',()=>{
    const shift=newShift()
    choose(shift,[],true)
    expect(cargoFrom(index,samples,book,shift)).toMatchObject({own:false,record:null,ab:'WA'})
    settle(shift)
    send(shift,'WA')
    choose(shift,book,true)
    expect(shift.carry).toBe(false)
    advance(shift)
    choose(shift,book,true)
    expect(cargoFrom(index,samples,book,shift)).toMatchObject({
      own:true,record:book[1],ab:'NM',lights:cardPattern(book[1])})
    settle(shift)
    send(shift,'NM')
    expect(cargoFrom(index,samples,book,shift).record).toBe(book[1])
    advance(shift)
    expect(cargoFrom(index,samples,book,shift).record).toBe(book[0])
    choose(shift,book,false)
    expect(cargoFrom(index,samples,book,shift)).toMatchObject({own:false,record:null,ab:'CO'})
    expect(book.map(r=>r.site)).toEqual([7,8])
  })

  it('preserves selection on insert and replaces private stamps on removal, even after switching to samples',()=>{
    const shift=newShift()
    choose(shift,book,true)
    settle(shift)
    send(shift,'NM')
    const more=[...book,card(9,'2025-12-24')]
    refile(shift,index,samples,book,more)
    expect(cargoFrom(index,samples,more,shift).record).toBe(book[1])
    expect(shift.seals[0]).toEqual({key:expect.any(String),ab:'NM'})
    advance(shift)
    choose(shift,more,false)
    const progress=shift.bags
    refile(shift,index,samples,more,[book[0]])
    expect(shift.carry).toBe(false)
    expect(shift.bags).toBe(progress)
    expect(shift.seals[0].ab).toBe('WA')
    expect(cargoFrom(index,samples,[],shift).ab).toBe('CA')
    expect(JSON.stringify(shift)).not.toMatch(/NM|2026|City 8|site|beats/)
  })
})

let leave
afterEach(()=>{
  leave?.()
  leave=null
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  document.body.replaceChildren()
})

function mount(paused=false) {
  const parsed=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...parsed.body.children)
  for(const id of ['harbor','wh-table']){
    const dialog=el(id,HTMLDialogElement)
    dialog.showModal=()=>{dialog.open=true}
    dialog.close=()=>{dialog.open=false}
  }
  Object.defineProperties(el('wh-view'),{clientWidth:{value:850},clientHeight:{value:355}})
  vi.spyOn(document,'hidden','get').mockReturnValue(false)
  vi.spyOn(controls,'drawing').mockReturnValue(/** @type {CanvasRenderingContext2D} */ (
    /** @type {unknown} */ ({canvas:el('wh-picture')})))
  vi.spyOn(stage,'engravings').mockReturnValue(new Map())
  const draw=vi.fn(), restamp=vi.fn()
  vi.spyOn(stage,'panorama').mockReturnValue({L:compose(2.4),draw,restamp})
  vi.stubGlobal('matchMedia',()=>Object.assign(new window.EventTarget(),{matches:paused}))
  const disconnected=vi.fn()
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect(){disconnected()}})
  let token=0
  const frames=new Map()
  vi.stubGlobal('requestAnimationFrame',fn=>{frames.set(++token,fn);return token})
  vi.stubGlobal('cancelAnimationFrame',key=>frames.delete(key))
  const exit=vi.fn(), depart=vi.fn()
  const session=harborSession()
  const port=harbor({session,index,samples,cards:()=>[card(7)],paused,depart,exit})
  leave=port.leave
  port.open()
  expect(el('harbor',HTMLDialogElement).open).toBe(true)
  return {port,session,exit,depart,frames,disconnected,draw}
}

const press=k=>control('wh-'+k).click()
describe('The harbour desk',()=>{
  it('keeps one loop, suspends under a destination and gives focus back',()=>{
    const {port,session,exit,frames,depart,disconnected}=mount()
    expect(frames.size).toBe(1)
    press('index')
    expect(frames.size).toBe(0)
    press('close')
    const plane=control('wh-to-air')
    plane.focus()
    plane.click()
    expect(depart).toHaveBeenCalledWith('air',expect.objectContaining({record:null,ab:'WA'}))
    const cover=el('starling',HTMLDialogElement)
    cover.open=true
    port.sync()
    expect(frames.size).toBe(0)
    cover.open=false
    port.sync()
    port.returnFocus()
    expect(document.activeElement).toBe(plane)
    expect(frames.size).toBe(1)
    window.dispatchEvent(new Event('pagehide'))
    expect(frames.size).toBe(0)
    window.dispatchEvent(new Event('pageshow'))
    expect(frames.size).toBe(1)
    press('motion')
    expect(session.paused).toBe(true)
    expect(frames.size).toBe(0)
    press('motion')
    press('exit')
    plane.click()
    port.sync()
    expect(frames.size).toBe(0)
    expect(disconnected).toHaveBeenCalledOnce()
    expect(depart).toHaveBeenCalledOnce()
    expect(exit).toHaveBeenCalledWith(false)
  })

  it('works from paused with hints, the signal, a chosen card and a final print button',()=>{
    const {session,frames}=mount(true)
    press('slip')
    expect(el('wh-five').childElementCount).toBe(5)
    expect(el('wh-place').textContent).toBe('City 1')
    press('choose')
    expect(el('wh-slip').textContent).toContain('City 7')
    for(let i=0;i<6;i++) {
      for(let guard=0;guard<6&&control('wh-ring').disabled;guard++){
        press('hint')
        const marked=el('wh-bags').querySelector('.wh-hint')
        expect(marked).toBeTruthy()
        expect(document.activeElement).toBe(marked)
        if(marked instanceof HTMLButtonElement)marked.click()
      }
      press('ring')
      expect(session.shift.seals).toHaveLength(i+1)
      expect(session.shift.seals[i].ab).toBe('IN')
      expect(control('wh-replay').disabled).toBe(true)
      expect(control('wh-print').hidden).toBe(i!==5)
      if(i!==5)press('next')
    }
    expect(document.activeElement).toBe(control('wh-print'))
    expect(frames.size).toBe(0)
    press('exit')
    expect(el('wh-place').textContent).toBe('')
    expect(el('wh-five').hasAttribute('aria-label')).toBe(false)
    expect(el('wh-slip').textContent.trim()).toBe('')
    expect(el('wh-picture',HTMLCanvasElement).width).toBe(1)
  })

  it('unwinds the harbour on canvas loss without dropping earned seals',()=>{
    const {exit,session,frames}=mount()
    press('hint')
    const marked=el('wh-bags').querySelector('.wh-hint')
    if(marked instanceof HTMLButtonElement)marked.click()
    press('ring')
    el('wh-picture').dispatchEvent(new Event('contextlost'))
    expect(session.shift.seals).toHaveLength(1)
    expect(exit).toHaveBeenCalledWith(true)
    expect(frames.size).toBe(0)
    expect(el('harbor',HTMLDialogElement).open).toBe(false)
  })
})
