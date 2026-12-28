import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { control, el } from '../../static/night-mail/post/controls.js'
import { byJourney } from '../../static/night-mail/post/directory.js'
import { project, route, world } from '../../static/night-mail/flight/country.js'
import { jib } from '../../static/night-mail/flight/dispatch.js'
import { advance, aligned, depart, distance, flight, guide, hook, letter, lit, options, post, rig, send,
  sky, stars, steer, step, stopAt, thread, wind } from '../../static/night-mail/flight/mail.js'
import { board, flightSize } from '../../static/night-mail/flight/pilot.js'
import * as art from '../../static/night-mail/flight/panorama.js'
import * as tickets from '../../static/night-mail/flight/ticket.js'
import { handleAt, lineX } from '../../static/night-mail/flight/wind.js'

const first=Object.freeze({kind:'rail',site:12345,date:'2026-12-22',tapped:true,beats:'--..-.'})
const other=Object.freeze({...first,site:12346,date:'2026-12-20',beats:'-'})
const trip=Object.freeze([first,other])

describe('Mail by air',()=>{
  it('offers all four skies on every route with the same seed on a replay',()=>{
    const orders=new Set()
    for(let site=1;site<=60;site++){
      const card=Object.freeze({...first,site})
      const initial=letter(card)
      const sequence=initial.posts.join('')
      if(orders.has(sequence))continue
      orders.add(sequence)
      for(const a of [0,1])for(const b of [0,1]){
        const r=flight(card)
        expect(r.letter).toEqual(initial)
        expect(r.letter.posts.slice().sort()).toEqual([0,1,2,3])
        depart(r)
        for(let n=0;n<4;n++){
          const choices=options(r).filter(o=>o!==null)
          const next=r.choices.length?b:a
          const pick=choices.length===1?choices[0]:choices.find(o=>o.slack===next)
          if(!pick)throw Error('No route through the chosen sky')
          steer(r,pick.h)
          expect(aligned(r)).toBe(true)
          expect(sky(r.height)+310+128*r.winch).toBe(hook(post(r)))
          advance(r)
        }
        expect(r.stage).toBe('wind')
        expect(r.choices).toEqual([a,b])
        expect(r.inStride).toBe(0)
        expect(distance(r)).toBe(1)
        send(r,true)
        expect(r.stage).toBe('wind')
        guide(r)
        send(r,true)
        expect(r.stage).toBe('arrival')
      }
    }
    expect(orders.size).toBe(6)
  })

  it('keeps the crane clear of the bow while waiting and checks the actual line length',()=>{
    const r=flight(first,true)
    depart(r)
    rig(r,true)
    r.winch=1
    steer(r,0)
    for(let i=0;i<500;i++)step(r,.1)
    expect(r.elapsed).toBe(stopAt)
    expect(r.waiting).toBe(true)
    expect(r.mail).toHaveLength(0)
    expect(jib(920,r)).toBeGreaterThan(432)
    rig(r,false)
    for(let i=0;i<9;i++)step(r,.1)
    expect(r.stage).toBe('exchange')
    expect(r.inStride).toBe(0)
    step(r,300)
    expect(r.stage).toBe('exchange')
    advance(r)
    expect(r.selected).toBe(false)
    steer(r,1)
    for(let i=0;i<45;i++)step(r,.1)
    expect(r.inStride).toBe(1)
    expect(r.mail).toHaveLength(2)
  })

  it('solves each wind with the arrow buttons alone and handles a near miss',()=>{
    for(let site=1;site<=100;site++){
      const r=flight({...first,site})
      r.stage='wind'
      wind(r,0,Infinity)
      wind(r,0,-1200)
      wind(r,1,1000)
      expect(r.gust).toEqual([112,690])
      for(const i of [0,1]){
        const goal=r.letter.goal[i]
        while(Math.abs(r.gust[i]-goal)>18)wind(r,i,r.gust[i]+36*Math.sign(goal-r.gust[i]))
        expect(handleAt(r,920,lineX(920,(i+1)/3),r.gust[i])).toBe(i)
        expect(thread((i+1)/3,r.gust)).toBeCloseTo(r.gust[i])
      }
      expect(lit(r)).toEqual([true,true,true])
      expect(handleAt(r,920,0,0)).toBe(-1)
      expect(stars.every(u=>thread(u,r.gust)>90&&thread(u,r.gust)<745)).toBe(true)
      send(r)
      expect(r.stage).toBe('send')
      advance(r)
      expect(r.stage).toBe('arrival')
    }
  })

  it('lets Fig deliver either a trip or one card without editing the book',()=>{
    const cards=byJourney(trip)
    expect(cards).toEqual([other,first])
    for(const card of cards){
      const r=flight(card)
      depart(r,true)
      let last=0
      for(let i=0;i<1000&&r.stage!=='arrival';i++){
        step(r,.05)
        const d=distance(r)
        if(d<last||d>1)throw Error('Lost ground')
        last=d
      }
      expect(r).toMatchObject({stage:'arrival',inStride:0})
      expect(r.mail).toHaveLength(4)
      expect(lit(r).every(Boolean)).toBe(true)
    }
    expect(trip).toEqual([first,other])
  })

  it('flies the short arc over the date line and keeps the inset maps separate',()=>{
    const a={lat:52,lon:179},b={lat:52,lon:-179}
    expect(Math.abs(route(a,b).at(.5).lon)).toBeCloseTo(180)
    expect(route(a,a).km).toBe(0)
    expect(project(52,179).id).toBe('AK')
    expect(project(21,-157).id).toBe('HI')
    expect(project(33,-96).id).toBe('main')
    const atlas=world({places:[]},()=>null)
    const start={...a,region:true},finish={lat:21,lon:-157,region:true}
    expect(atlas.leg(start,start)).toHaveLength(2)
    const cross=atlas.leg(start,finish)
    expect(cross.some(p=>p.water==='sea')).toBe(true)
    expect(cross.at(-1)?.ground).toBe('volcano')
    expect(cross.length).toBeLessThanOrEqual(65)
  })

  it('bounds the drawing surface on high density phones, small laptops and wide screens',()=>{
    for(const [width,height] of [[320,300],[390,595],[535,390],[1080,420],[1280,700],[3830,2020]]){
      const s=flightSize(width,height,3)
      expect(s.width).toBeLessThanOrEqual(width+.001)
      expect(s.height).toBeLessThanOrEqual(height+.001)
      expect(s.x*s.y).toBeLessThan(1930000)
      expect(s.width/s.height).toBeCloseTo(s.w/900)
    }
  })
})

afterEach(()=>{
  document.body.replaceChildren()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function launch(still=false,cards=trip.slice(0,1)){
  // A detached DOMParser page has no browsing context for keyboard focus.
  const doc=document
  const parsed=new DOMParser().parseFromString(page,'text/html')
  doc.body.replaceChildren(...parsed.body.children)
  const air=el('st-air',HTMLCanvasElement)
  class Ctx {canvas=air; setTransform(){} clearRect(){} scale(){} }
  vi.stubGlobal('CanvasRenderingContext2D',Ctx)
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(
    /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */(new Ctx())))
  for(const id of ['starling','st-log']){
    const dialog=el(id,HTMLDialogElement)
    dialog.showModal=()=>{dialog.open=true}
    dialog.close=()=>{dialog.open=false}
  }
  const theatre=el('st-theatre')
  Object.defineProperties(theatre,{clientHeight:{value:680},clientWidth:{value:390}})
  let hidden=false,serial=0,now=1450
  vi.spyOn(doc,'hidden','get').mockImplementation(()=>hidden)
  const frames=new Map()
  vi.stubGlobal('requestAnimationFrame',fn=>{frames.set(++serial,fn);return serial})
  vi.stubGlobal('cancelAnimationFrame',token=>frames.delete(token))
  vi.stubGlobal('matchMedia',()=>({matches:still,addEventListener(){}}))
  const disconnect=vi.fn()
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect=disconnect})
  const draw=vi.fn()
  vi.spyOn(art,'scenery').mockReturnValue({ship:vi.fn(),tower:vi.fn()})
  vi.spyOn(art,'panorama').mockReturnValue(draw)
  vi.spyOn(tickets,'homeTicket').mockImplementation(()=>{})
  const index={get:site=>({label:'Town '+site,region:true,lat:30,lon:-93}),places:[]}
  const chart={paint:vi.fn(),stateAt:()=>null}
  const change=vi.fn()
  const open=()=>board(index,chart,[first],cards,false,change)
  open()
  const visible=value=>{hidden=!value;doc.dispatchEvent(new Event('visibilitychange'))}
  function tick(n){
    for(let i=0;i<n;i++){
      const todo=[...frames.values()]
      frames.clear()
      now+=100
      for(const fn of todo)fn(now)
    }
  }
  return {open,frames,draw,tick,change,disconnect,visible,doc}
}

const hit=id=>control('st-'+id).click()
const read=id=>el('st-'+id).textContent
function finish(){
  for(let i=0;i<4;i++)el('st-levels').getElementsByClassName('st-lit')[0].dispatchEvent(new MouseEvent('click'))
  expect(control('st-send').disabled).toBe(true)
  hit('guide')
  expect(control('st-send').disabled).toBe(false)
  hit('send')
}

describe('The Starling',()=>{
  it('pauses with a dialog, a hidden document or Still turns and clears the route on exit',()=>{
    const {open,frames,draw,tick,change,disconnect,visible}=launch()
    hit('begin')
    tick(61)
    expect(read('station')).toContain('Letter 1')
    hit('plan')
    const n=draw.mock.calls.length
    visible(false)
    visible(true)
    tick(4)
    expect(draw).toHaveBeenCalledTimes(n)
    hit('close')
    expect(frames.size).toBe(1)
    visible(false)
    expect(frames.size).toBe(0)
    visible(true)
    hit('motion')
    expect(frames.size).toBe(0)
    hit('exit')
    expect(change).toHaveBeenLastCalledWith(false)
    expect(disconnect).toHaveBeenCalledOnce()
    expect(el('st-air',HTMLCanvasElement).width).toBe(2)
    for(const id of ['insert','station','note','reading','channel'])expect(read(id)).toBe('')
    expect(el('st-air').getAttribute('aria-label')).toBe('The Starling')
    open()
    hit('ride')
    tick(302)
    expect(read('station')).toMatch(/Whale|Owl/)
    tick(120)
    expect(read('next')).toBe('Your ticket')
    hit('exit')
    expect(frames.size).toBe(0)
    expect(disconnect).toHaveBeenCalledTimes(2)
  })

  it('keeps a flight log, including when stops are completed out of order in still mode',()=>{
    const {doc,frames}=launch(true,[first,other])
    expect(el('st-ride').hidden).toBe(true)
    expect(frames.size).toBe(0)
    hit('plan')
    const stops=el('st-stops').getElementsByTagName('button')
    stops[1].click()
    expect(read('station')).toContain('Town 12346')
    finish()
    expect(read('next')).toBe('Flight log')
    hit('next')
    expect(read('insert')).toContain('1 of 2 delivered')
    el('st-stops').getElementsByTagName('button')[0].click()
    finish()
    expect(read('next')).toBe('Your ticket')
    hit('next')
    expect(tickets.homeTicket).toHaveBeenCalledOnce()
    expect(read('insert')).toContain('2 of 2 delivered')
    expect(read('insert')).not.toContain('LP1-')
    hit('close')
    hit('plan')
    expect(doc.querySelectorAll('.st-letters details')).toHaveLength(2)
    hit('close')
    hit('exit')
    expect(read('insert')).toBe('')
    expect(frames.size).toBe(0)
  })

  it('keeps arrow keys working at either knot limit and when Send becomes unavailable',()=>{
    const {doc}=launch(true)
    hit('begin')
    for(let i=0;i<4;i++)el('st-levels').getElementsByClassName('st-lit')[0].dispatchEvent(new MouseEvent('click'))
    const left=control('st-left-up'),right=control('st-right-down')
    const arrows=(key,n=1)=>{
      for(let i=0;i<n;i++)doc.activeElement?.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true}))
    }
    left.focus()
    expect(doc.activeElement).toBe(left)
    arrows('ArrowUp',10)
    expect(left.disabled).toBe(true)
    expect(doc.activeElement).toBe(left.parentElement)
    arrows('ArrowRight')
    expect(doc.activeElement).toBe(right.parentElement)
    arrows('ArrowDown',11)
    expect(right.disabled).toBe(true)
    arrows('ArrowUp')
    expect(right.disabled).toBe(false)
    hit('guide')
    expect(doc.activeElement).toBe(control('st-send'))
    arrows('ArrowUp',4)
    expect(control('st-send').disabled).toBe(true)
    expect(doc.activeElement).toBe(right.parentElement)
    arrows('ArrowLeft')
    expect(doc.activeElement).toBe(left.parentElement)
    hit('exit')
  })

  it('abandons a broken drawing without running a hidden flight',()=>{
    const {draw,tick,frames,change,open}=launch()
    draw.mockImplementationOnce(()=>{throw Error('Lost drawing surface')})
    tick(3)
    expect(change).toHaveBeenLastCalledWith(true)
    expect(frames.size).toBe(0)
    expect(el('starling',HTMLDialogElement).open).toBe(false)
    open()
    hit('motion')
    hit('begin')
    finish()
    expect(read('next')).toBe('Your ticket')
    hit('exit')
  })
})
