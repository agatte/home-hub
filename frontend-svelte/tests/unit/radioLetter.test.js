import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/post/index.html?raw'
import * as mail from '../../static/night-mail/home/airmail.js'
import { address, openLetter, story, tune } from '../../static/night-mail/home/postbag.js'
import * as stage from '../../static/night-mail/home/stage.js'
import { atlas } from '../../static/night-mail/post/directory.js'
import {
  decode, decodeLetter, encode, letterCode, paintLetter, paintThread, paintWindows,
  readAddress, readThread, readWindows
} from '../../static/night-mail/post/code.js'
import { control, el, panels } from '../../static/night-mail/post/controls.js'
import { postOffice } from '../../static/night-mail/post/postoffice.js'
import { receive36 } from '../../static/night-mail/post/radio.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(bytes:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const bytes=gunzipSync(readFileSync('static/night-mail/post/chart.gz'))
const index=atlas(JSON.parse(new TextDecoder().decode(bytes)))
const [from,to]=['Seattle, WA','Portland, ME'].map(q=>index.search(q)[0])
const record=index.tune(from.site,'station')
const card=encode(record)
const sample='LH1-2HTMW-00002-CTV7Z-H1KF4-G2E2W-X3'

function picture() {
  const data=new Uint8ClampedArray(320*240*4)
  const brush={
    fillStyle:'',
    fillRect(x,y,w,h) {
      const level=['#afffed','#ffe7a6'].includes(this.fillStyle)?236:41
      for(let j=y;j<y+h;j++)for(let i=x;i<x+w;i++)data.fill(level,4*(i+320*j),4*(i+320*j+1))
    }
  }
  paintLetter(brush,card,to.site)
  return {data,brush}
}

describe('Two extra rows in a radio letter',()=>{
  it('recovers a known letter code and never treats the two code formats as interchangeable',()=>{
    expect(letterCode(card,to.site)).toBe(sample)
    expect(decodeLetter(sample.toLowerCase().replaceAll('-',' '))).toEqual({record,site:to.site})
    expect(()=>decodeLetter(card)).toThrow()
    expect(()=>decode(sample)).toThrow()
    for(const bad of [sample.slice(0,-1),sample+'0',sample.replace('MW','NA'),sample.slice(0,-1)+'R','LH1',' '.repeat(61)+sample])
      expect(()=>decodeLetter(bad)).toThrow()
  })

  it('keeps the first postcard when the address is damaged, missing or belongs to another signal',()=>{
    const {data,brush}=picture()
    expect(readAddress(data,card)).toBe(to.site)
    const other=encode(index.tune(from.site,'station','2000-02-29'))
    paintWindows(brush,other)
    expect(readAddress(data,other)).toBeNull()
    expect(readWindows(data)).toEqual(decode(other))
    paintLetter(brush,card,to.site)
    // Break just one lit pane in the header.
    brush.fillStyle='#0d2033'
    brush.fillRect(26,178,7,6)
    expect(readAddress(data,card)).toBeNull()
    expect(readWindows(data)).toEqual(record)
    expect(readAddress(data.slice(4),card)).toBeNull()
    for(const id of [0,1,242]) {
      paintThread(brush,card,id)
      expect(readAddress(data,card)).toBeNull()
      expect(readThread(data,card)).toBe(id)
    }
  })

  it('round trips a real Robot36 file with a readable LP1 and no ferry commands',()=>{
    const {data}=picture()
    const letter=address(index,record,to)
    const {wav}=mail.signalFor(letter,{data})
    const pixels=receive36(wav.buffer)
    expect(readWindows(pixels)).toEqual(record)
    expect(readAddress(pixels,card)).toBe(to.site)
    expect(readThread(pixels,card)).toBeNull()
    expect(()=>mail.signalFor(address(index,record,index.search('Miami, FL')[0]),{data})).toThrow()
  })

  it('reconstructs the exact postcard, star route and destination frequency in a fresh session',()=>{
    const replies=new Set()
    const day='2000-02-29'
    for(const r of [record,index.tune(from.site,'rail',day,'.-.--'),index.tune(from.state.site,'rail'),
      index.tune(from.site,'sun',day),index.tune(from.site,'orbit'),index.tune(from.site,'air'),index.tune(from.site,'water')]){
      const original=address(index,r,to,'book')
      const code=letterCode(original.code,to.site)
      expect(code.length).toBeLessThanOrEqual(60)
      const entry=decodeLetter(code)
      const copy=mail.receiveLetter(index,entry.record,entry.site)
      expect(copy.record).toEqual(r)
      expect(copy.plan.threads).toEqual(original.plan.threads)
      expect(copy.plan.time).toBe(original.plan.time)
      expect(copy.station).toEqual(original.station)
      expect(copy.progress).toBe(3)
      expect(openLetter(copy)).toBe(false)
      tune(copy,copy.station.channel)
      expect(openLetter(copy)).toBe(true)
      expect(original.progress).toBe(0)
      expect(original.opened).toBe(false)
      expect(copy.session).not.toBe(original.session)
      expect(story(copy)).toEqual(story({...original,opened:true}))
      replies.add(story(copy)[0])
    }
    expect(replies.size).toBe(6)
  })

  it('rejects same-town, missing, whole-state and invalid addresses and unlisted station combinations',()=>{
    for(const site of [0,1,from.site,to.state.site,2**23])
      expect(()=>mail.receiveLetter(index,record,site)).toThrow()
    for(const site of [0,-1,1.5,2**23,NaN])
      expect(()=>letterCode(card,site)).toThrow()
    expect(()=>mail.receiveLetter(index,{...record,channel:(record.channel+1)%7},to.site)).toThrow()
  })
})

const tap=k=>control(k).click()
function receiver() {
  const doc=new DOMParser().parseFromString(page,'text/html')
  document.body.replaceChildren(...doc.body.children)
  for(const id of ['homebound','lh-slip','window']){
    const dialog=el(id,HTMLDialogElement)
    dialog.showModal=()=>{dialog.open=true}
    dialog.close=()=>{dialog.open=false}
  }
  vi.spyOn(document,'hidden','get').mockReturnValue(false)
  vi.spyOn(stage,'illustration').mockReturnValue({
    mount:vi.fn(),sync:vi.fn(),unload:vi.fn(),paintOnce:vi.fn(),stop:vi.fn(),paused:()=>true
  })
  vi.spyOn(stage,'marks').mockImplementation(()=>{})
  class View { putImageData(){} }
  vi.stubGlobal('CanvasRenderingContext2D',View)
  vi.stubGlobal('ImageData',class {})
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(
    /** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (new View()))
  )
  vi.spyOn(mail,'dialPicture').mockImplementation(()=>(
    /** @type {ImageData} */ (/** @type {unknown} */ (picture()))
  ))
  const panel=panels(()=>{})
  const cards=Object.freeze([record])
  const post=postOffice(index,panel,{cards,moving:()=>false})
  post.receive()
  const submit=code=>{
    el('entry',HTMLInputElement).value=code
    el('postmark').dispatchEvent(new Event('submit',{cancelable:true}))
  }
  const open=()=>{
    const tune=el('content').querySelector('button.main-btn')
    if(!(tune instanceof HTMLButtonElement))throw new Error('Radio letter missing')
    tune.focus()
    tune.click()
    return tune
  }
  return {submit,open,panel}
}

afterEach(()=>{
  if(document.getElementById('homebound')?.hasAttribute('open'))tap('lh-exit')
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('A visitor to the receiver',()=>{
  it('keeps the code form on bad input and requires an explicit choice to tune or keep a card',()=>{
    const {submit,open}=receiver()
    submit(sample+'Z')
    expect(el('notice').textContent).toContain('LH1')
    submit(sample)
    expect(el('homebound',HTMLDialogElement).open).toBe(false)
    expect(el('progress-label').textContent).toContain(to.label)
    expect(control('reveal').textContent).toBe('Open postcard')
    const caller=open()
    expect(el('lh-tag').textContent).toContain('Received')
    for(const id of ['lh-trips','lh-card','lh-towns','lh-seal']){
      expect(control(id).hidden).toBe(true)
      tap(id)
    }
    expect(control('lh-next').disabled).toBe(true)
    tap('lh-find')
    tap('lh-next')
    expect(el('lh-next').textContent).toBe('Preview my print')
    tap('lh-exit')
    expect(document.activeElement).toBe(caller)
    expect(el('lh-route').textContent).toBe('')
    expect(el('lh-back').textContent).toBe('Map')
    expect(control('lh-card').hidden).toBe(false)
    open()
    expect(control('lh-next').disabled).toBe(true)
  })

  it('releases the received copy on page hide and on replacing the receiver',()=>{
    const {submit,open,panel}=receiver()
    submit(sample)
    open()
    window.dispatchEvent(new Event('pagehide'))
    expect(el('homebound',HTMLDialogElement).open).toBe(false)
    open()
    panel.hide()
    expect(el('homebound',HTMLDialogElement).open).toBe(false)
    expect(el('lh-copy').childElementCount).toBe(0)
    expect(el('content').childElementCount).toBe(0)
  })
})
