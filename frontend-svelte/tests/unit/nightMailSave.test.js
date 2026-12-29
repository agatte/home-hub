import { afterEach, describe, expect, it, vi } from 'vitest'
import { ownerSlot, homeRequest } from '../../static/night-mail/owner-slot.js'
import { atlas } from '../../static/night-mail/post/directory.js'
import { pack, trackId } from '../../static/night-mail/post/satchel.js'
import { current, post, shift } from '../../static/night-mail/sort/mail.js'
import { homeBook } from '../../static/night-mail/owner-book.js'
import { ownerLockChannelName, ownerLockEvent } from '../../src/lib/quietAtlas/ownerLockEvents.js'

const { readFileSync } =
  /** @type {{readFileSync(path:string):Uint8Array}} */ (await vi.importActual('node:fs'))
const { gunzipSync } =
  /** @type {{gunzipSync(data:Uint8Array):Uint8Array}} */ (await vi.importActual('node:zlib'))
const db = JSON.parse(new TextDecoder().decode(gunzipSync(readFileSync('static/night-mail/post/chart.gz'))))
const index = atlas(db)
const cards = Array.from({length:501}, (_,i) => index.tune(index.places[i*64].site,'station','2026-10-01'))
const samples = cards.slice(0,6)
const sky=trackId(db.orbit)

/** @param {typeof cards} [list] */
function session(list=[]) {
  return {
    cards:list, samples,
    change(next) { this.cards=next },
    progress:{
      stars:{samples:new Map(),visits:new Map()},
      finds:new Set(), sorting:shift()
    }
  }
}

const set=(desk,i)=>{desk.cards=[...desk.cards,cards[i]]}

function saved(){
  const keeper=session(cards.slice(0,2))
  const {stars,finds,sorting}=keeper.progress
  finds.add('ME')
  const run=sorting.log[1]
  post(run,current(run),run.pile[0])
  stars.visits.set(cards[0].site,sky)
  stars.samples.set(samples[3].site,sky)
  return pack(keeper)
}

function pending(){
  let release
  const promise=new Promise(resolve=>{release=resolve})
  return {promise,resolve:value=>release(value)}
}

const empty={revision:0,bag:null}
const full={revision:7,bag:saved()}
const settle=async()=>{for(let i=0;i<8;i++)await Promise.resolve()}
const json=(body,status=200)=>new Response(JSON.stringify(body),{status})

function deskWith(request,desk=session()){
  const render=vi.fn(),lock=vi.fn()
  const slot=ownerSlot({request,desk,index,render,lock})
  return {slot,desk,lock,last:()=>render.mock.lastCall?.[0]}
}
afterEach(()=>{
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
  document.documentElement.removeAttribute('data-private-cover')
})

describe('One owner travel bag',()=>{
  it('stays offline until opened, then restores a whole record without echoing it',async()=>{
    const io=vi.fn().mockResolvedValue(full)
    const {slot,desk,last}=deskWith(io)
    slot.changed()
    slot.visibility(true)
    slot.visibility(false)
    await settle()
    expect(io).not.toHaveBeenCalled()
    slot.verify()
    await settle()
    expect(io).toHaveBeenCalledTimes(1)
    expect(pack(desk)).toEqual(full.bag)
    expect(last()).toMatchObject({stage:'saved',dirty:false,active:true})
  })

  it('appends the explicitly combined tab after existing mail without duplicating old cards',async()=>{
    const io=vi.fn().mockResolvedValueOnce(full).mockResolvedValueOnce({revision:8})
    const {slot,desk}=deskWith(io,session([cards[2],cards[1]]))
    slot.verify()
    await settle()
    expect(desk.cards).toEqual(cards.slice(0,3))
    expect(io.mock.calls[1][0]).toEqual({revision:7,bag:pack(desk)})
    expect(slot.dirty()).toBe(false)
  })

  it('serializes rapid changes and confirms only the exact sent version',async()=>{
    const first=pending(),second=pending()
    const io=vi.fn().mockResolvedValueOnce(empty)
      .mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const {slot,desk,last}=deskWith(io)
    slot.verify()
    await settle()
    set(desk,1)
    slot.changed()
    slot.changed()
    await settle()
    const snapshot=pack(desk)
    set(desk,2)
    desk.progress.finds.add('IL')
    slot.changed()
    await settle()
    expect(io).toHaveBeenCalledTimes(2)
    expect(io.mock.calls[1][0]).toEqual({revision:0,bag:snapshot})
    first.resolve({revision:1})
    await settle()
    expect(slot.dirty()).toBe(true)
    expect(last().stage).toBe('saving')
    expect(io.mock.calls[2][0]).toEqual({revision:1,bag:pack(desk)})
    second.resolve({revision:2})
    await settle()
    expect(last()).toMatchObject({stage:'saved',dirty:false})
  })

  it('counts a pending write even when a quick undo returns to the last saved book',async()=>{
    const first=pending()
    const io=vi.fn().mockResolvedValueOnce(empty).mockReturnValueOnce(first.promise)
      .mockResolvedValueOnce({revision:2})
    const {slot,desk,last}=deskWith(io)
    slot.verify()
    await settle()
    set(desk,1)
    slot.changed()
    await settle()
    desk.cards=[]
    slot.changed()
    await settle()
    expect(slot.dirty()).toBe(true)
    first.resolve({revision:1})
    await settle()
    expect(io.mock.calls[2][0]).toEqual({revision:1,bag:pack(session())})
    expect(last()).toMatchObject({stage:'saved',dirty:false})
  })
  it('does not replay a lost write after the other screen has saved and undone it',async()=>{
    const io=vi.fn().mockResolvedValueOnce(empty).mockRejectedValueOnce(Error())
      .mockResolvedValue({revision:2,bag:pack(session())})
    const {slot,desk,last}=deskWith(io)
    slot.verify()
    await settle()
    set(desk,1)
    slot.changed()
    await settle()
    slot.verify()
    await settle()
    expect(last()).toMatchObject({stage:'changed',dirty:true})
    expect(io.mock.calls.map(([data])=>data===null)).toEqual([true,false,true])
  })
  it('keeps the ordinary unsaved tab if a lock beats the first response',async()=>{
    const first=pending()
    const {slot,desk,lock,last}=deskWith(()=>first.promise,session([cards[3]]))
    slot.verify()
    slot.retire()
    first.resolve(full)
    await settle()
    expect(desk.cards).toEqual([cards[3]])
    expect(lock).not.toHaveBeenCalled()
    expect(slot.closed).toBe(false)
    expect(last()).toMatchObject({stage:'denied',active:false})
  })
  it('distinguishes a lost acknowledgement from a failed write before resuming',async()=>{
    for(const applied of [true,false]){
      const io=vi.fn().mockResolvedValueOnce(empty).mockRejectedValueOnce(Error())
      const {slot,desk,last}=deskWith(io)
      slot.verify()
      await settle()
      set(desk,0)
      slot.changed()
      await settle()
      expect(last()).toMatchObject({stage:'paused',dirty:true})
      io.mockResolvedValueOnce(applied?{revision:1,bag:pack(desk)}:empty)
        .mockResolvedValueOnce({revision:applied?2:1})
      set(desk,1)
      slot.changed()
      await settle()
      expect(io).toHaveBeenCalledTimes(2)
      slot.verify()
      await settle()
      expect(io.mock.calls[2][0]).toBeNull()
      expect(io.mock.calls[3][0]).toEqual({revision:applied?1:0,bag:pack(desk)})
      expect(last().dirty).toBe(false)
    }
  })
  it('never resurrects a card removed by the other screen, even on retries',async()=>{
    const other={revision:8,bag:pack(session([cards[0]]))}
    const io=vi.fn().mockResolvedValueOnce(full).mockResolvedValue(other)
    const {slot,desk,last}=deskWith(io)
    slot.verify()
    await settle()
    slot.visibility(true)
    slot.visibility(false)
    await settle()
    expect(last()).toMatchObject({stage:'changed',dirty:false})
    slot.verify(true)
    await settle()
    expect(pack(desk)).toEqual(other.bag)
    expect(io.mock.calls.every(([data])=>data===null)).toBe(true)
  })
  it('keeps both copies on conflicting writes from two active devices',async()=>{
    const api=vi.fn().mockResolvedValueOnce(json(full)).mockResolvedValueOnce(json({},409))
      .mockImplementation(()=>Promise.resolve(json({revision:8,bag:pack(session([cards[1]]))})))
    vi.stubGlobal('fetch',api)
    const {desk,slot,last}=deskWith(homeRequest)
    slot.verify()
    await vi.waitFor(()=>expect(slot.active()).toBe(true))
    set(desk,4)
    const local=pack(desk)
    slot.changed()
    await vi.waitFor(()=>expect(last().stage).toBe('changed'))
    slot.verify(true)
    await vi.waitFor(()=>expect(api).toHaveBeenCalledTimes(3))
    await settle()
    expect(pack(desk)).toEqual(local)
    expect(last()).toMatchObject({stage:'changed',dirty:true})
    expect(api.mock.calls.map(([,opts])=>opts.method)).toEqual(['GET','PUT','GET'])
  })

  it.each(['first open','open latest'])('closes a partially drawn private book on a failed %s',async mode=>{
    const io=vi.fn().mockResolvedValue(full)
    if(mode==='open latest')io.mockResolvedValueOnce(empty)
    const {slot,desk,lock,last}=deskWith(io)
    if(mode==='open latest'){
      slot.verify()
      await settle()
      slot.verify()
      await settle()
      expect(last()).toMatchObject({stage:'changed',dirty:false})
    }
    // The real desk swaps cards before it paints the new illustration.
    // A browser can refuse a canvas context after that swap.
    desk.change=next=>{
      desk.cards=next
      slot.changed()
      throw Error('canvas unavailable')
    }
    slot.verify(mode==='open latest')
    await settle()
    expect(pack(desk)).toEqual(full.bag)
    expect(lock).toHaveBeenCalledOnce()
    expect(slot.closed).toBe(true)
    // A previously bound "Back to book" callback can fire before the
    // replacement document loads. It must not uncover the old page.
    slot.refresh()
    expect(last().stage).toBe('opening')
    slot.visibility(true)
    slot.visibility(false)
    slot.verify()
    await settle()
    expect(io).toHaveBeenCalledTimes(mode==='first open'?1:3)
  })

  it('blocks corrupt, overfull or interrupted reads without changing either copy',async()=>{
    for(const saved of [
      {revision:7,bag:null}, {revision:0,bag:full.bag},
      {revision:1,bag:{...full.bag,check:'bad'}},
      {revision:1,bag:pack(session(cards.slice(0,500)))}
    ]){
      const io=vi.fn().mockResolvedValue(saved)
      const {desk,slot,last}=deskWith(io,session([cards[500]]))
      const before=pack(desk)
      slot.verify()
      await settle()
      expect(last().stage).toBe('paused')
      expect(pack(desk)).toEqual(before)
      expect(slot.active()).toBe(false)
      slot.changed()
      await settle()
      expect(io).toHaveBeenCalledTimes(1)
    }
  })

  it('does not reveal a late restore after hiding or locking, and rechecks on return',async()=>{
    const first=pending()
    const io=vi.fn().mockReturnValueOnce(first.promise).mockResolvedValueOnce(empty)
    const {desk,slot}=deskWith(io)
    slot.verify()
    slot.visibility(true)
    first.resolve(full)
    await settle()
    expect(desk.cards).toEqual([])
    slot.visibility(false)
    await settle()
    expect(io).toHaveBeenCalledTimes(2)
    expect(desk.cards).toEqual([])
    expect(slot.active()).toBe(true)
  })
  it('covers approved data through a disconnected return and drops a revoked session',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(json(full))
      .mockRejectedValueOnce(Error()).mockResolvedValueOnce(json({},403)))
    const {slot,last,lock}=deskWith(homeRequest)
    slot.verify()
    await vi.waitFor(()=>expect(slot.active()).toBe(true))
    slot.visibility(true)
    expect(last().concealed).toBe(true)
    slot.visibility(false)
    await vi.waitFor(()=>expect(last().stage).toBe('paused'))
    expect(last().concealed).toBe(true)
    slot.verify()
    await vi.waitFor(()=>expect(lock).toHaveBeenCalledOnce())
    expect(slot.active()).toBe(false)
  })
  it('retires all queued changes during a write and ignores a late reply',async()=>{
    const posted=pending()
    const io=vi.fn().mockResolvedValueOnce(empty).mockReturnValueOnce(posted.promise)
    const {desk,slot,lock}=deskWith(io)
    slot.verify()
    await settle()
    set(desk,0)
    slot.changed()
    await settle()
    set(desk,1)
    slot.changed()
    slot.retire()
    posted.resolve({revision:1})
    await settle()
    expect(lock).toHaveBeenCalledOnce()
    expect(io.mock.calls[1][1].aborted).toBe(true)
    expect(io).toHaveBeenCalledTimes(2)
  })
})

describe('Hosted save boundary',()=>{
  it('uses only the direct private route with an explicit revision and the approved travel bag',async()=>{
    const fetch=vi.fn().mockResolvedValueOnce(json(full)).mockResolvedValueOnce(json({revision:8}))
    vi.stubGlobal('fetch',fetch)
    const controller=new AbortController()
    await homeRequest(null,controller.signal)
    const update={revision:7,bag:full.bag}
    await homeRequest(update,controller.signal)
    for(const [url,args] of fetch.mock.calls){
      expect(url).toBe('/api/owner/night-mail')
      expect(args).toMatchObject({signal:controller.signal,cache:'no-store',credentials:'same-origin',
        mode:'same-origin',redirect:'error',referrerPolicy:'same-origin'})
    }
    expect(fetch.mock.calls[0][1].body).toBeUndefined()
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual(update)
    expect(fetch.mock.calls[1][1].headers).toEqual({'Content-Type':'application/json'})
  })
  it('only joins the save on request, listens for the same lock as HomeHub and never saves a denied load',async()=>{
    vi.useFakeTimers()
    const channels=[]
    class Channel { constructor(name){channels.push(name)} }
    vi.stubGlobal('BroadcastChannel',Channel)
    const get=vi.fn().mockResolvedValue(json({},403))
    vi.stubGlobal('fetch',get)
    document.body.innerHTML='<section data-owner-book hidden></section>'
    const listeners=vi.spyOn(window,'addEventListener')
    const slot=homeBook(index,session(),vi.fn())
    const veil=document.querySelector('#owner-veil')
    expect(veil).toBeInstanceOf(HTMLDialogElement)
    if(!(veil instanceof HTMLDialogElement))throw Error('No privacy cover')
    veil.showModal=()=>{veil.open=true}
    veil.close=()=>{veil.open=false}
    slot?.refresh()
    await vi.advanceTimersByTimeAsync(120000)
    expect(get).not.toHaveBeenCalled()
    expect(channels).toEqual([ownerLockChannelName])
    expect(listeners).toHaveBeenCalledWith(ownerLockEvent,expect.any(Function))
    const open=document.querySelector('[data-owner-book] button')
    expect(open?.textContent).toContain('Open')
    if(open instanceof HTMLButtonElement)open.click()
    await vi.advanceTimersByTimeAsync(10)
    expect(get).toHaveBeenCalledTimes(1)
    expect(document.body.textContent).toContain('Unlock owner controls')
    expect(slot?.active()).toBe(false)
    expect(document.documentElement.hasAttribute('data-private-cover')).toBe(false)
  })
})
