import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import { openParcel } from '../../static/night-mail/home/parcel.js'
import * as artwork from '../../static/night-mail/home/parcel-art.js'
import * as ui from '../../static/night-mail/post/controls.js'

const tap = id => ui.control('parcel-'+id).click()

afterEach(() => {
  if (document.getElementById('window')?.hasAttribute('open')) ui.control('close').click()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function delivery({reduced=false, moving=true, realArt=false, fail=false}={}) {
  const doc = new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...doc.body.children)
  const dialog = ui.el('window', HTMLDialogElement)
  dialog.showModal = () => { dialog.open = true }
  dialog.close = () => { dialog.open = false }
  const media = Object.assign(new window.EventTarget(), {matches:reduced})
  vi.stubGlobal('matchMedia', () => media)
  const hidden = vi.spyOn(document,'hidden','get').mockReturnValue(false)
  const frames = new Map()
  let serial = 0
  vi.stubGlobal('requestAnimationFrame', fn => { frames.set(++serial,fn); return serial })
  vi.stubGlobal('cancelAnimationFrame', id => { frames.delete(id) })
  vi.stubGlobal('Path2D', class { moveTo(){} lineTo(){} closePath(){} })
  class Ink {
    constructor(canvas) { this.canvas = canvas }
  }
  vi.stubGlobal('CanvasRenderingContext2D', Ink)
  const blank = () => ({addColorStop(){}})
  /** @this {HTMLCanvasElement} */
  function getContext() {
    const ctx = new Proxy(new Ink(this),{get:(target,k)=>k in target?target[k]:blank})
    return /** @type {CanvasRenderingContext2D} */ (ctx)
  }
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockImplementation(getContext)
  const paint = vi.fn()
  const print = vi.spyOn(ui,'saveImage').mockImplementation(()=>{})
  if (fail) vi.spyOn(artwork,'parcelArt').mockImplementation(()=>{ throw Error('Unavailable') })
  else if (!realArt) vi.spyOn(artwork,'parcelArt').mockReturnValue(paint)
  const panel = ui.panels(()=>{})
  openParcel(panel, moving)
  const pose = () => paint.mock.calls.at(-1)?.[1]
  const tick = ms => {
    for(const [id,fn] of [...frames]) {
      frames.delete(id)
      fn(ms)
    }
  }
  return {dialog, panel, media, hidden, tick, frames, paint, pose, print}
}

describe('A parcel from home', () => {
  it.each([{reduced:true},{moving:false}])('turns the note, moves the yarn and rewraps without animation %s',options=>{
    const {dialog,frames,pose} = delivery(options)
    expect(dialog.open).toBe(true)
    expect(ui.control('parcel-print').hidden).toBe(true)
    expect(pose()).toMatchObject({open:0,lean:0,roll:0})
    tap('picture')
    expect(pose()).toMatchObject({open:1,lean:0})
    expect(ui.control('parcel-action').textContent).toBe('Pet Fig')
    tap('action')
    expect(pose()).toMatchObject({lean:1,pet:1})
    expect(ui.el('parcel-story').textContent).toContain('I’ll take the box')
    tap('yarn')
    expect(pose().roll).toBe(1)
    tap('yarn')
    expect(pose().roll).toBe(0)
    tap('wrap')
    expect(pose()).toMatchObject({open:0,lean:0,roll:0})
    expect(document.activeElement).toBe(ui.control('parcel-action'))
    expect(ui.control('parcel-yarn').hidden).toBe(true)
    expect(frames.size).toBe(0)
  })

  it('prints the chosen pose without capturing a partial turn or waiting for a frame',()=>{
    const {print,pose,frames,tick} = delivery()
    tap('action')
    tick(100)
    tick(200)
    expect(pose().open).toBeGreaterThan(0)
    expect(pose().open).toBeLessThan(1)
    tap('action')
    tap('yarn')
    tick(300)
    expect(pose().lean).toBeLessThan(1)
    tap('print')
    expect(pose()).toEqual({open:1,lean:1,roll:1})
    const [canvas,name]=print.mock.calls[0]
    expect([canvas.width,canvas.height,name]).toEqual([1680,1400,'Night Mail - A parcel from home'])
    tick(400)
    expect(pose().roll).toBeLessThan(1)
    expect(frames.size).toBe(1)
  })

  it('distinguishes the moving yarn from a tap on the cat, at half scale',()=>{
    const {pose}=delivery({moving:false})
    tap('picture')
    const picture = ui.el('parcel-picture')
    vi.spyOn(ui.el('parcel-scene'),'getBoundingClientRect').mockReturnValue(new DOMRect(50,40,420,350))
    const at = (x,y) => picture.dispatchEvent(new MouseEvent('click',{detail:1,clientX:x,clientY:y}))
    at(417,337)
    expect(pose()).toMatchObject({lean:0,roll:1})
    at(103,337)
    expect(pose()).toMatchObject({lean:0,roll:0})
    at(260,145)
    expect(pose()).toMatchObject({lean:1,roll:0})
  })

  it('keeps one clock, suspends it while hidden and releases it on panel replacement',()=>{
    const {frames,hidden,tick,media,panel,paint} = delivery()
    tick(100)
    expect(frames.size).toBe(1)
    hidden.mockReturnValue(true)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(frames.size).toBe(0)
    hidden.mockReturnValue(false)
    document.dispatchEvent(new Event('visibilitychange'))
    tap('motion')
    expect(frames.size).toBe(0)
    tap('motion')
    expect(frames.size).toBe(1)
    media.matches=true
    media.dispatchEvent(new Event('change'))
    expect(frames.size).toBe(0)
    tap('motion')
    const stale = [...frames.values()][0]
    panel.open('Travel book','book-page')
    paint.mockClear()
    document.dispatchEvent(new Event('visibilitychange'))
    media.dispatchEvent(new Event('change'))
    stale(200)
    expect(paint).not.toHaveBeenCalled()
    expect(frames.size).toBe(0)
  })

  it('survives loss of the drawing surface without losing the desk',()=>{
    const {frames,panel}=delivery({fail:true})
    expect(ui.el('notice').textContent).toContain('picture couldn’t open')
    expect(frames.size).toBe(0)
    panel.open('Travel book','book-page')
    expect(ui.el('notice').textContent).toBe('')
    expect(ui.control('load').textContent).toContain('Open')
  })

  it('exercises the actual illustration through the blink, batting paw and both endpoints',()=>{
    const {tick,print}=delivery({realArt:true})
    tap('action')
    for(let t=100;t<=2000;t+=100)tick(t)
    tap('action')
    tap('yarn')
    for(let t=2100;t<=3400;t+=100)tick(t)
    tap('print')
    expect(print).toHaveBeenCalledOnce()
    expect(ui.el('notice').textContent).toBe('')
    expect(ui.el('parcel-picture').hidden).toBe(false)
  })
})
