import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { control, el, panels } from '../../static/night-mail/post/controls.js'
import { midnightLocal } from '../../static/night-mail/post/local.js'
import * as art from '../../static/night-mail/post/railway.js'
import * as board from '../../static/night-mail/post/signal-board.js'
import { nextHandle, route, switchbox } from '../../static/night-mail/post/switchbox.js'

const card = {kind:'rail', site:12345, date:'2026-12-22', tapped:true, beats:'--..-.'}
const second = {...card,site:12346,date:'2026-12-23',beats:'-'}
const index = {get: site=>({label:'Town '+site,x:site-12345,y:3*(site-12345)})}

describe('A puzzle from a postcard',()=>{
  it('routes each envelope through the numbered switches in order',()=>{
    expect(route([0,2,1],0)).toEqual([0,1,2,3])
    expect(route([0,2,1],1)).toEqual([1,0,2,3])
    expect(route([0,2,1],5)).toEqual([1,2,0,3])
    expect(route([0,2,1],7)).toEqual([1,3,0,2])
  })

  it('offers a shortest repair from every position, including detours',()=>{
    for(let round=0;round<15;round++){
      const puzzle=switchbox(card,round)
      const {goal,start,lines}=puzzle
      expect(switchbox({...card},round)).toEqual(puzzle)
      expect(route(lines,start).filter((v,i)=>v===goal[i])).toEqual([])
      const masks=Array.from({length:1<<lines.length},(_,i)=>i)
      // Independently walk outward from every working routing.
      const distance=masks.map(()=>Infinity)
      const queue=masks.filter(m=>route(lines,m).join('')===goal.join(''))
      for(const m of queue)distance[m]=0
      for(const m of queue)for(let i=0;i<lines.length;i++){
        const next=m^(1<<i)
        if(distance[next]===Infinity){
          distance[next]=distance[m]+1
          queue.push(next)
        }
      }
      expect(distance[start]).toBe([2,3,3,4,4,5,4,5,6,4,5,4,5,6,4][round])
      for(const m of masks) {
        const {lever,remaining}=nextHandle(puzzle,m)
        expect(remaining).toBe(distance[m])
        if(!remaining)expect(lever).toBe(-1)
        else expect(distance[m^(1<<lever)]).toBe(remaining-1)
      }
    }
  })

  it('fits a single point, repeats and a full route into the sky',()=>{
    expect(art.constellation(index,[card])).toEqual([[809,167]])
    expect(art.constellation(index,[card,card])).toEqual([[809,167],[809,167]])
    const route=Array.from({length:500},(_,i)=>({...card,site:card.site+i}))
    const pts=art.constellation(index,route)
    expect(pts).toHaveLength(500)
    expect(pts.every(([x,y])=>x>=319&&x<=1299&&y>=58&&y<=276)).toBe(true)
    expect(art.constellation(index,route.reverse())).toEqual([...pts].reverse())
  })
})

afterEach(()=>{
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function boardTrain(moving=false) {
  const doc=new DOMParser().parseFromString(page,'text/html')
  vi.stubGlobal('document',doc)
  const dialog=el('window',HTMLDialogElement)
  dialog.showModal=()=>{dialog.open=true}
  dialog.close=()=>{dialog.open=false}
  let hidden=false
  Object.defineProperty(doc,'hidden',{get:()=>hidden})
  let serial=0
  const frames=new Map()
  vi.stubGlobal('requestAnimationFrame',fn=>{frames.set(++serial,fn);return serial})
  vi.stubGlobal('cancelAnimationFrame',id=>frames.delete(id))
  const media={matches:!moving,addEventListener:vi.fn(),removeEventListener:vi.fn()}
  vi.stubGlobal('matchMedia',()=>media)
  const disconnect=vi.fn()
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect=disconnect})
  class Ctx {canvas=doc.createElement('canvas')}
  vi.stubGlobal('CanvasRenderingContext2D',Ctx)
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(
    /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */(new Ctx()))
  )
  const draw=vi.fn()
  vi.spyOn(art,'railway').mockReturnValue(draw)
  vi.spyOn(board,'signalBoard').mockImplementation(()=>{})
  const panel=panels(()=>{})
  const back=vi.fn()
  const cards=Object.freeze([second,card])
  midnightLocal(index,panel,{cards,moving:()=>moving},cards,card,back)
  const visibility=off=>{
    hidden=off
    doc.dispatchEvent(new Event('visibilitychange'))
  }
  function tick(count){
    for(let i=0;i<count;i++){
      const todo=[...frames.values()]
      frames.clear()
      for(const fn of todo)fn(1200+125*i)
    }
  }
  return {panel,frames,media,back,disconnect,visibility,tick,draw}
}

const hit=id=>control(id).click()
const read=id=>el(id).textContent
const lever=n=>el('levers').getElementsByTagName('button')[n+4]

describe('The Midnight Local',()=>{
  it('keeps the train and ferry hints independent',()=>{
    const {panel}=boardTrain()
    const ids=Array.from(document.querySelectorAll('[id]'),node=>node.id)
    expect(ids.filter((id,i)=>ids.indexOf(id)!==i)).toEqual([])
    const ferry=control('ask-fig')
    expect(el('on-the-line').contains(ferry)).toBe(false)
    panel.hide()
    expect(control('ask-fig')).toBe(ferry)
  })

  it.each([true,false])('pauses after a lost landscape and retries the right stop (timer %s)',timer=>{
    const {panel,tick,frames,draw}=boardTrain(timer)
    hit('take-seat')
    let failed=false
    draw.mockImplementation((_ctx,letter)=>{
      if(!failed&&letter.site===second.site){
        failed=true
        throw new Error('Canvas unavailable')
      }
    })
    if(timer)tick(120)
    else hit('depart')
    expect(failed).toBe(true)
    expect(read('next-town')).toBe('Town 12346')
    expect(read('notice')).toContain('Resume')
    expect(el('panorama').hidden).toBe(true)
    expect(control('capture-line').disabled).toBe(true)
    expect(frames.size).toBe(0)
    hit('rail-motion')
    expect(frames.size).toBe(1)
    expect(draw.mock.calls.at(-1)?.[1]).toBe(second)
    expect(read('notice')).toBe('')
    expect(el('panorama').hidden).toBe(false)
    expect(control('capture-line').disabled).toBe(false)
    panel.hide()
  })

  it('plays in either direction through the controls with motion off',()=>{
    const {frames,back,panel}=boardTrain()
    expect(read('next-town')).toBe('Town 12345')
    expect(control('depart').disabled).toBe(true)
    const first=lever(0)
    const before=first.getAttribute('aria-pressed')
    first.click()
    hit('take-seat')
    expect(read('from-fig')).toContain('wedding ring')
    hit('take-seat')
    expect(lever(0).getAttribute('aria-pressed')).not.toBe(before)
    for(let i=0;i<6&&control('depart').disabled;i++){
      hit('switch-hint')
      const index=Number(read('route-advice')?.match(/switch (\d)/)?.[1])
      lever(index-1).click()
    }
    expect(read('right-count')).toBe('4 / 4')
    hit('depart')
    expect(control('take-seat').hidden).toBe(true)
    hit('depart')
    expect(read('next-town')).toBe('Town 12346')
    hit('take-seat')
    hit('depart')
    expect(read('station-date')).toBe('4 letters routed')
    expect(control('capture-line').hidden).toBe(false)
    hit('print-return')
    expect(back).toHaveBeenCalledExactlyOnceWith(0)
    expect(frames.size).toBe(0)
    panel.hide()
  })

  it('parks a moving train on hide, pauses on preference change and releases the loop',()=>{
    const {frames,media,disconnect,visibility,tick,draw,panel}=boardTrain(true)
    hit('take-seat')
    tick(50)
    expect(draw.mock.calls.at(-1)?.[3]).toBeGreaterThan(.5)
    visibility(true)
    tick(160)
    expect(frames.size).toBe(0)
    expect(read('next-town')).toBe('Town 12345')
    visibility(false)
    tick(45)
    expect(read('next-town')).toBe('Town 12346')
    expect(frames.size).toBe(1)
    media.matches=true
    media.addEventListener.mock.calls[0][1]()
    expect(frames.size).toBe(0)
    hit('rail-motion')
    expect(frames.size).toBe(1)
    panel.hide()
    visibility(false)
    expect(frames.size).toBe(0)
    expect(disconnect).toHaveBeenCalledOnce()
    expect(media.removeEventListener).toHaveBeenCalledExactlyOnceWith('change',media.addEventListener.mock.calls[0][1])
  })

  it('reaches the sky from the window seat and restarts at the first stop',()=>{
    const {panel,tick}=boardTrain(true)
    hit('take-seat')
    tick(185)
    expect(read('next-town')).toBe('End of the line')
    expect(read('station-date')).toContain('Fig')
    expect(read('line-stamp')).toBe('2 stops in the night sky')
    hit('depart')
    expect(read('next-town')).toBe('Town 12345')
    expect(read('right-count')).toBe('0 / 4')
    panel.hide()
  })
})
