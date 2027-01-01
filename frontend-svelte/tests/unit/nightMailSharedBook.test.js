import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../static/night-mail/travels/index.html?raw'

// The browser project does not load Node ambient types. Describe the four
// host adapters the synthetic browser needs, as in the other Night Mail tests.
const { readFileSync } = /** @type {{readFileSync(path:string, encoding:string):string}} */ (await vi.importActual('node:fs'))
const { Blob } = /** @type {{Blob: typeof globalThis.Blob}} */ (await vi.importActual('node:buffer'))
const { createContext, runInContext } = /** @type {{createContext(data:object):object, runInContext(source:string, context:object):any}} */ (await vi.importActual('node:vm'))
const { gzipSync } = /** @type {{gzipSync(data:string|Uint8Array):{toString(format:string):string}}} */ (await vi.importActual('node:zlib'))
const pack = value => gzipSync(value).toString('base64')
const atlas = {
  placeData: pack(JSON.stringify({
    states: { OR: { name: 'Oregon', fips: 41 } },
    places: [[4159000, 'Portland', 45500, -122670, 0, 0]],
    zones: [['America/Los_Angeles'], [0]], radio: []
  })),
  trackData: pack(new Uint8Array(6 * (182 * 1440 + 1)))
}
const scan = {
  files: 1, held: [], warnings: [],
  stays: [{ city: 'Portland, OR', a: '2023-01-01', z: '2023-01-04', source: 'a'.repeat(24) }]
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  document.body.replaceChildren()
})

// Execute the shipped classic scripts, in document order, with inert canvas and radio.
function game(handler, protocol = 'https:', confirm = () => false) {
  document.body.innerHTML = new DOMParser().parseFromString(page, 'text/html').body.innerHTML
  for (const dialog of document.querySelectorAll('dialog')) {
    dialog.showModal = () => { dialog.open = true }
    dialog.close = () => { dialog.open = false }
  }
  /** @typedef {HTMLElement & {open:boolean, disabled:boolean, value:string, showModal():void, close():void, onclick:()=>unknown, onchange:()=>unknown}} Control */
  const $ = id => {
    const element = document.getElementById(id)
    if (!element) throw Error('Missing control ' + id)
    return /** @type {Control} */ (element)
  }
  /** @type {CanvasRenderingContext2D} */
  const paint = new Proxy(/** @type {CanvasRenderingContext2D} */ ({}), { get: () => () => paint })
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => paint)
  vi.stubGlobal('Path2D', class {})
  Object.defineProperties($('view'), { clientWidth: { value: 375 }, clientHeight: { value: 301 } })
  const context = createContext({
    document, window, crypto, Option, Blob, Response, DecompressionStream, TextDecoder, TextEncoder, atob, Path2D, performance,
    location: { protocol, hostname: 'hub.test' }, devicePixelRatio: 2,
    addEventListener() {}, requestAnimationFrame() {}, matchMedia: () => ({ matches: true }),
    setInterval() {}, setTimeout() {}, clearTimeout() {},
    load: file => import('../../static/night-mail/' + file.slice(3)),
    fetch: handler, confirm,
  })
  const run = source => runInContext(source, context)
  let ready
  for (const script of document.querySelectorAll('script[src]')) {
    const name = script.getAttribute('src')
    const code = readFileSync('static/night-mail/travels/' + name, 'utf8')
    ready = run(code.replaceAll('import(', 'load('))
  }
  // Opening a new book queues its first save. Wait for it before another
  // synthetic page can replace this one's controls or teardown can run.
  return { $, run, ready: Promise.resolve(ready).then(() => run('inFlight')) }
}

function stub() {
  const state = { scan, rev: 0, version: 'v1', signals: [], sky: '', syncedAt: /** @type {number|null} */ (1000) }
  const calls = []
  const send = async (url, options) => {
    const route = url.split('/').at(-1)
    const body = options.body && JSON.parse(options.body)
    calls.push({ url, options, route, body })
    const reply = (data, status = 200) => Response.json(data, { status })
    switch (route) {
      case 'atlas': return reply(atlas)
      case 'open': return reply(state)
      case 'save':
        if (body.rev !== state.rev) return reply({}, 409)
        state.doc = body.doc
        return reply({ rev: ++state.rev })
      case 'check': return reply({ rev: state.rev, syncedAt: state.syncedAt })
      case 'health': return reply({ usb: 'detected', available: { air: true } })
      case 'report': return reply({ status: 'idle' })
      case 'listen': return reply({ ...body, generation: 8, status: 'listening', elapsed: 0, count: 0 })
      case 'stop': return reply({})
      default: throw Error(route)
    }
  }
  return { state, calls, send }
}

describe('HomeHub travel book', () => {
  it('sails by sight alone, finds an optional ticket and resumes the same puzzle', async () => {
    const { state, send } = stub()
    Object.assign(state, { companion: 'Pip' })
    const { $, run, ready } = game(send)
    await ready
    await run('inFlight')
    expect($('next').textContent).toBe('Board Moth')
    $('hint').onclick()
    expect(run('[stage,sound,deck.v.step]')).toEqual(['sail',false,'dial'])
    expect($('help').textContent).toBe('Ask Pip')
    $('next').onclick()
    expect($('tip').textContent).toContain('right')
    run('deck.v.dial=passageDial(deck.v,deck.seed)')
    $('next').onclick()
    expect($('prompt').textContent).toContain('train calls twice')
    $('next').onclick()
    expect(run('deck.quay.kind')).toBe('post')
    run('steer(1)')
    expect($('prompt').textContent).toContain('one high')
    $('next').onclick()
    expect($('tip').textContent).toContain('Train ticket')
    run('turnBoat(-1)')
    expect($('next').textContent).toBe('Look around')
    $('bell').onclick()
    expect($('prompt').textContent).toContain('Compare the gaps')
    expect($('echo').getAttribute('aria-label')).toContain('0.27 seconds')
    $('next').onclick()
    expect(run('deck.v.step')).toBe('river')
    run('lane(2);ringBell()')
    expect($('echo').getAttribute('aria-label')).toContain('no echo')
    run('lane(1)')
    expect($('echo').hidden).toBe(true)
    $('bell').onclick()
    await run('inFlight')
    await run("api('open').then(applyBook)")
    expect(run('[deck.v.x,deck.v.lane,deck.lamps]')).toEqual([56,1,1])
    $('next').onclick()
    expect(run('deck.v.step')).toBe('works')
    run('workLever(0)')
    const press=run('deck.v.press')
    await run('inFlight')
    await run("api('open').then(applyBook)")
    expect(run('deck.v.press')).toBe(press)
    run('nudgeMachine(deck.v.port,deck.v.press,deck.goal).forEach(workLever)')
    $('next').onclick()
    expect(run('[deck.v.step,deck.stars.length]')).toEqual(['sky',3])
    $('next').onclick()
    expect(run('deck.v.step')).toBe('sky')
    run('turnWheel(1-paperGap(deck.v,deck.seed))')
    expect($('reading').textContent).not.toContain('aligned')
    run('turnWheel(-1)')
    expect($('reading').textContent).toContain('aligned')
    $('next').onclick()
    expect(run('deck.v.step')).toBe('paper')
    $('hint').onclick()
    run('steer(2);switchLight();arrive(true);boatFrame(performance.now(),true)')
    expect(run('deck.v.flags&25')).toBe(25)
    await run('inFlight')
    await run("api('open').then(applyBook)")
    expect($('mail').hidden).toBe(false)
    $('mail').onclick()
    expect(run('deck.v.step')).toBe('paper')
    $('next').onclick()
    await run('inFlight')
    const letter=$('letter').textContent
    expect(letter).toContain('when you cut the motor')
    expect(run('souvenirs(printOf(voyageAt(trip,night))).map(v=>v.find)')).toContain('Train ticket')
    expect(letter).toContain('Keep the envelope')
    expect(letter).toContain('— Pip')
    expect(run('trip.signed')).toEqual(['2023-01-01'])
    expect(run('paperTrail(trip)[0].stamped')).toBe(true)
    run('board();finish(false)')
    expect($('letter').textContent).toBe(letter)
    expect(run('paperTrail(trip)[0].stamped')).toBe(true)
    await run('inFlight')
    expect(run("restoreBackup({edition:'window-2',stays:stays.map(({voyages,...row})=>row)},true);!!stays[0].voyages")).toBe(true)
  })

  it('keeps every landing solvable and varies the sky notch', async () => {
    const { run, ready }=game(stub().send)
    await ready
    await run('inFlight')
    const result=run(`(()=>{
      const bearings=new Set()
      for(let seed=0;seed<90;seed++){
        const n=(seed*1597334677)>>>0
        bearings.add(northNotch(n))
        for(const port of [0,1,2,4,5,6]){
          const k=startMachine(port,n),goal=machineGoal(port,n)
          const hint=nudgeMachine(port,k,goal)
          if(!hint?.length||hint.reduce((s,b)=>wind(port,s,b),k)!==goal)return {port,n,k,goal,hint}
        }
      }
      return bearings.size
    })()`)
    expect(result).toBeGreaterThan(12)
  })

  it('previews the travel week locally and never starts a watch or opens the future chapter', async () => {
    const {state,send,calls}=stub()
    state.scan={...scan,stays:[...scan.stays,{...scan.stays[0],a:'2098-01-02',z:'2098-01-03',source:'b'.repeat(24)}]}
    const now=Date.parse('2098-01-01T12:00Z')
    const sample=(stamp,h)=>{
      const peak=Date.parse(stamp)
      return {start:peak-105000,peak,end:peak+105000,frequency:437550000,elevation:h,announced:true}
    }
    const plan={site:4159000,now,weather:[162400000],forecast:{through:now+7*86400000},passes:[
      sample('2098-01-02T05:00Z',80),sample('2098-01-02T23:00Z',88),
      sample('2098-01-03T05:00Z',52),sample('2098-01-04T09:00Z',89)]}
    const preview=vi.fn(async (url,options)=>url.endsWith('/outlook')?Response.json(plan):send(url,options))
    const {run,$,ready}=game(preview)
    await ready
    await run('inFlight')
    run("renderBook();$('book').showModal()")
    const see=$('itins').querySelector('button.plan')
    expect(see).toBeTruthy()
    await run('tripOutlook(stays[1])')
    const note=$('logBody').textContent
    expect(note).toContain('52° high')
    expect(note).toContain('Other announced passes (1)')
    expect(note).toContain('long black whip')
    expect(note).not.toContain('80°')
    expect(note).not.toContain('89°')
    expect(preview.mock.calls.filter(([url])=>url.endsWith('/outlook')).map(([,options])=>JSON.parse(options.body))).toEqual([{site:4159000,preview:true}])
    expect(run('[trip.a,stage,eligible(stays[1],0)]')).toEqual(['2023-01-01','cover',false])
    expect(calls.some(x=>x.route==='watch'||x.route==='listen')).toBe(false)
  })

  it('reopens the exact second recording and retains its print when another voyage begins',async()=>{
    const {state,send}=stub()
    const reel={site:4159000,mode:'air',start:Date.parse('2023-01-02T04:00:00Z'),frequency:1090000000,seconds:3,bins:[1,1,1],count:3,altitudes:[0,0,0,3,0,0]}
    Object.assign(state,{signals:[{...reel,id:50},{...reel,id:51,start:reel.start+50000,bins:[1,9,2],count:12}]})
    const {run,$,ready}=game(send)
    await ready
    run('bookMarks.push(50);board(true,signalsFor(trip,0).find(s=>s.id===51));deck.v.step="paper";nextAboard()')
    await run('inFlight')
    await run("api('open').then(applyBook)")
    expect(run('letterSignal().id')).toBe(51)
    expect($('signalStamp').textContent).toContain('12 aircraft broadcasts')
    run('board(true,signalsFor(trip,0).find(s=>s.id===50));finish(false)')
    expect(run('letterSignal().id')).toBe(51)
    expect($('signalStamp').textContent).toContain('12 aircraft broadcasts')
    const merged=run(`(()=>{
      const a=voyageAt(trip,night)
      a.visits=2
      const backup={...a,visits:64,sealed:{...a.sealed,record:0}}
      return mergeLog({day:a},{day:backup},true).day
    })()`)
    expect(merged.visits).toBe(66)
    expect(merged.sealed.record).toBe(51)
    await run('inFlight')
  })

  it('calculates a same-night or next-morning stop in town time within the eight-hour cap',async()=>{
    const {send}=stub()
    const {run,$,ready}=game(send)
    await ready
    $('duration').value='until'
    const minutes=(date,time)=>{
      $('untilClock').value=time
      return run("watchLength(Date.parse('"+date+"'),'America/New_York')")
    }
    expect(minutes('2026-12-03T04:25Z','06:45')).toBe(440)
    expect(minutes('2026-12-03T04:25Z','07:26')).toBe(0)
    expect(minutes('2026-12-03T04:25Z','23:29')).toBe(0)
    expect(minutes('2026-03-08T06:25Z','02:25')).toBe(0)
    expect(minutes('2026-11-01T04:40Z','01:15')).toBe(35)
    await run('inFlight')
  })

  it('sails into an already-read stop, carrying its ticket, without skipping or overwriting the classic letter',async()=>{
    const {state,send}=stub()
    state.scan={...scan,stays:[...scan.stays,{...scan.stays[0],a:'2023-01-04',z:'2023-01-05'},
      {...scan.stays[0],a:'2023-01-05',z:'2023-01-06'}]}
    const {run,ready,$}=game(send)
    await ready
    run(`stays[1].signed=[stays[1].a];board();deck.v.visits=2;deck.v.step='paper';nextAboard()`)
    expect(run('nextTrip().a')).toBe('2023-01-04')
    $('next').onclick()
    expect(run('[stage,trip.a,deck.ticket,deck.v.step]')).toEqual(['sail','2023-01-04','Portland','dial'])
    expect(run('trip.signed')).toEqual(['2023-01-04'])
    await run('inFlight')
    await run("api('open').then(applyBook)")
    expect(run('deck.v.port')).toBe(1)
    expect(run('trip.signed')).toEqual(['2023-01-04'])
    expect(run('paperTrail(trip).map(r=>r.stamped)')).toEqual([true,false,false])
    await run('inFlight')
  })

  it('never replaces a missing reel or loses the selection during a partial catch-up',async()=>{
    const {state,send}=stub()
    const reel={site:4159000,mode:'air',start:Date.parse('2023-01-02T04:00:00Z'),frequency:1090000000,seconds:3,bins:[1,1,1],count:3,altitudes:[0,0,0,3,0,0]}
    const first={...reel,id:18},second={...reel,start:reel.start+50000,id:19}
    Object.assign(state,{signals:[first,second]})
    const {run,$,ready}=game(send)
    await ready
    run("board(true,signalsFor(trip,0).find(a=>a.id===19));deck.v.flags|=2;stageBoat('river')")
    await run('inFlight')
    Object.assign(state,{signals:[first]})
    await run("api('open').then(applyBook)")
    expect(run('deck.v.record')).toBe(19)
    expect(run('deck.record')).toBeFalsy()
    expect($('source').textContent).toContain('unavailable')
    await run('inFlight')
    Object.assign(state,{signals:[first,second]})
    await run("api('open').then(applyBook)")
    expect(run('deck.record.id')).toBe(19)
    expect(run('deck.v.step')).toBe('river')
    await run('inFlight')
  })

  it('boards an explicitly attached reel even when another recording is first on the same unsigned night',async()=>{
    const {state,send}=stub()
    const reel={site:4159000,mode:'air',start:Date.parse('2023-01-02T04:00:00Z'),frequency:1090000000,seconds:3,bins:[1,1,1],count:3,altitudes:[0,0,0,3,0,0]}
    Object.assign(state,{signals:[{...reel,start:reel.start+50000,id:19},{...reel,site:0,id:18}]})
    const {run,ready}=game(send)
    await ready
    run("attachTo(channels.find(r=>r.id===18),trip)")
    expect(run('[stage,deck.record.id]')).toEqual(['sail',18])
    await run('inFlight')
    await run("api('open').then(applyBook)")
    expect(run('deck.record.id')).toBe(18)
    await run('inFlight')
  })

  it('maps recorded peaks faithfully into the art across short and long reels',async()=>{
    const {send}=stub()
    const {run,ready}=game(send)
    await ready
    expect(run("lightPrint({mode:'air',bins:[2,0,4,4]})")).toEqual({mode:'air',peak:2,bars:[.5,0,1,1]})
    expect(run("lightPrint({mode:'fm',bins:Array(149).fill(1).concat(10)}).peak")).toBe(35)
    expect(run("lightPrint({mode:'sea',bins:[]})")).toBeNull()
    await run('inFlight')
  })

  it('uses the selected local receiver item, keeps the same town and isolates other nights', async () => {
    const {state,send}=stub()
    const r={id:32,site:4159000,mode:'air',start:Date.parse('2023-01-02T04:00:00Z'),frequency:1090000000,
      seconds:6,bins:[0,1,1,2,4,0],count:8,altitudes:[0,2,5,1,0,0]}
    Object.assign(state,{signals:[r,{...r,id:33,start:r.start+86400000}]})
    const {run,$,ready}=game(send)
    await ready
    expect(run('signalsFor(trip,0).map(r=>r.id)')).toEqual([32])
    $('hint').onclick()
    expect(run('[deck.record.id,deck.v.port,deck.v.berth]')).toEqual([32,1,2])
    expect(run("['picture','weather','air','sea','fm'].map(mode=>signalRoute({...deck.record,mode}).port)")).toEqual([6,5,1,4,2])
    run('deck.v.dial=passageDial(deck.v,deck.seed);nextAboard()')
    expect($('title').textContent).toBe('8 aircraft broadcasts')
    expect($('prompt').textContent).toContain('second 5 of 6')
    run('nextAboard();steer(1);lane(2);ringBell();dock()')
    expect(run('deck.v.step')).toBe('works')
    run('nudgeMachine(deck.v.port,deck.v.press,deck.goal).forEach(workLever);nextAboard();turnWheel(-paperGap(deck.v,deck.seed));nextAboard();nextAboard()')
    await run('inFlight')
    expect(run('bookMarks')).toEqual([32])
    expect($('signalStamp').textContent).toContain('8 aircraft broadcasts')
    expect(run("const snapshot=docState();snapshot.stays[0].voyages[trip.a].record=0;trip.voyages[trip.a].record")).toBe(32)
    run('trip.night=1;openTrip(trip);board()')
    expect(run('deck.record.id')).toBe(33)
    run("const early=edited(trip,trip.a,'2023-01-02',trip.tz);stays=[early];openTrip(early)")
    expect(run('signalsFor(early).map(r=>r.id)')).toEqual([32])
    expect(run('Object.keys(early.voyages).length')).toBe(2)
    await run('inFlight')
  })

  it('sails the first signed stay separately, narrows the archive and closes on owner lock', async () => {
    const {state,send,calls}=stub()
    state.scan={...scan,stays:[...scan.stays,{...scan.stays[0],a:'2023-02-01',z:'2023-02-02',source:'b'.repeat(24)}]}
    const row={site:4159000,mode:'weather',start:Date.parse('2023-01-02T04:00:00Z'),frequency:162400000,seconds:15,bins:[1,3]}
    Object.assign(state,{companion:'Pip',signals:[{...row,id:1},{...row,id:2,start:row.start+86400000},{...row,id:3,site:0},{...row,id:4,mode:'air',count:4,frequency:1090000000}]})
    const {$,run,ready}=game(send)
    await ready
    await run('inFlight')
    run(`finish();switchTo(stays[1]);renderBook()`)
    await run('inFlight')
    const before=run('JSON.stringify(docState())')
    expect($('play3d').hidden).toBe(false)
    expect($('first3d').textContent).toContain('Portland')
    run(`
      let voyage, disposed=0
      load=async()=>({mount:(el,renderer,data)=>{voyage=data;return {dispose(){disposed++}}}})
    `)
    await $('first3d').onclick()
    expect($('voyage3d').open).toBe(true)
    expect(run('voyage.slot')).toMatch(/^[a-f0-9]{64}$/)
    expect(run('voyage.cat')).toBe('Pip')
    expect(run('voyage.shortDate')).toContain('Jan')
    expect(run('voyage.recordings.map(r=>r.id)')).toEqual([1,4])
    expect(run('voyage.recordings[1].evidence')).toContain('ADS-B')
    for(const id of [2,3,4,101])await expect(run('voyage.media('+id+')')).rejects.toThrow('Unavailable')
    expect(calls.filter(c=>c.route==='media')).toHaveLength(0)
    run('lockBook()')
    expect($('owner').open).toBe(true)
    expect($('voyage3d').open).toBe(false)
    expect(run('disposed')).toBe(1)
    await expect(run('voyage.media(1)')).rejects.toThrow('Unavailable')
    expect(run('JSON.stringify(docState())')).toBe(before)
    expect(run('trip.a')).toBe('2023-02-01')
  })

  it('discards an out-of-date 3D load and keeps the book usable on renderer failure', async()=>{
    const {$,run,ready}=game(stub().send)
    await ready
    run(`
      let settle, mounted=false
      const pending=new Promise(ok=>settle=ok)
      load=async()=>{await pending;return {mount(){mounted=true}}}
    `)
    const loading=$('play3d').onclick()
    run('held.add(trip.source);wheelhouse.sync();settle()')
    await loading
    expect(run('mounted')).toBe(false)
    expect($('play3d').hidden).toBe(true)
    expect($('voyage3d').open).toBe(false)
    run('held.clear();wheelhouse.sync();load=async()=>{throw Error()}')
    await $('play3d').onclick()
    expect($('voyage3d').textContent).toContain('WebGL 2')
    $('voyage3d').querySelector('button')?.click()
    expect($('voyage3d').open).toBe(false)
    expect($('trips').disabled).toBe(false)
  })

  it.each(['3D voyage','owner lock'])('drops a pending illustrated forecast after %s',async boundary=>{
    const {run,$,ready}=game(stub().send)
    await ready
    await run('inFlight')
    run(`
      let finishMedia, plays=0
      const priorApi=api
      api=(route,...args)=>route==='media'?new Promise(ok=>finishMedia=ok):priorApi(route,...args)
      stage='reply'
      currentSignal={id:7,mode:'weather'}
      audioReady=()=>true
      playClip=async()=>{plays++;return false}
      load=async()=>({mount(){return{dispose(){}}}})
    `)
    const clip=run('playWeather()')
    if(boundary==='owner lock')run('lockBook()')
    else await $('play3d').onclick()
    run('finishMedia(new ArrayBuffer(32))')
    await clip
    expect(run('plays')).toBe(0)
  })

  it('offers no 3D voyage in travel mode or for a planned first stay',async()=>{
    const {state,send}=stub()
    Object.assign(state,{fieldMode:true})
    const travel=game(send)
    await travel.ready
    expect(travel.run('inFlight')).toBeNull()
    expect(travel.$('play3d').hidden).toBe(true)
    expect(travel.$('first3d').hidden).toBe(true)
    const future=stub()
    future.state.scan={...scan,stays:[{...scan.stays[0],a:'2098-03-01',z:'2098-03-04'}]}
    const book=game(future.send)
    await book.ready
    expect(book.$('play3d').hidden).toBe(true)
    await book.$('play3d').onclick()
    expect(book.$('voyage3d').open).toBe(false)
  })

  it('keeps future stays locked and reopens signed pre-boat nights without wiping letters', async () => {
    const {state,send}=stub()
    state.scan={...scan,stays:[...scan.stays,{...scan.stays[0],a:'2098-01-01',z:'2098-01-03',source:'b'.repeat(24)}]}
    const {run,$,ready}=game(send)
    await ready
    run('finish();renderBook()')
    await run('inFlight')
    expect($('itins').textContent).toContain('Sail the first crossing')
    expect(run('eligible(stays[1],0)')).toBe(false)
    run('switchTo(stays[1])')
    expect(run("trip.a")).toBe("2023-01-01")
    run('board();steer(2);saveNow()')
    await run('inFlight')
    expect(state.doc.stays[0].signed).toEqual(['2023-01-01'])
    expect(state.doc.resume.phase).toBe('sail')
    expect(run("(()=>{try{checkedLog({'2023-01-02':{...deck.v,port:3}});return false}catch{return true}})()")).toBe(true)
  })

  it('starts on the first night, lists trips oldest first and resumes a later stop after sync', async () => {
    const { state, send } = stub()
    const stay = (month, letter) => ({
      ...scan.stays[0], a: '2023-' + month + '-01', z: '2023-' + month + '-04', source: letter.repeat(24)
    })
    state.scan = { ...scan, stays: [stay('03', 'c'), stay('01', 'a'), stay('02', 'b')] }
    const { $, run, ready } = game(send)
    await ready
    await run('inFlight')
    expect(run('trip.a')).toBe('2023-01-01')
    expect(run('trip.night')).toBe(0)
    run('renderBook()')
    expect([...$('itins').querySelectorAll('.kicker')].map(x => x.textContent?.slice(0, 6)))
      .toEqual(['Trip 1', 'Trip 2', 'Trip 3'])
    run('finish();')
    await run('inFlight')
    await $('next').onclick()
    await run('inFlight')
    expect(run('trip.a')).toBe('2023-02-01')
    expect(run('trip.night')).toBe(0)
    run('trip.night=1;openTrip(trip);start(false);playhead=.415')
    await run('saveNow()')
    state.scan.stays.unshift(stay('04', 'd'))
    await run("api('open').then(applyBook)")
    await run('inFlight')
    expect(run('[trip.a,trip.night,stage,playhead,stays.length]'))
      .toEqual(['2023-02-01',1,'tune',.415,4])
    expect(run('stays[0].signed')).toEqual(['2023-01-01'])
    expect($('play').textContent).toBe('Resume')
    await $('play').onclick()
    expect(run('playhead')).toBe(.415)
    run('cycle(startTime + 8201)') // Step past the floating-point end boundary.
    await run('inFlight')
    expect(state.doc.resume.u).toBe(1)
  })

  it('repairs an untouched last cover once but keeps mid-play and earned progress', async () => {
    const { state, send, calls } = stub()
    state.scan = { ...scan, stays: Array.from('7fedcba', (key, i) => ({
      ...scan.stays[0], source: key.repeat(24), a: `2023-0${7-i}-01`, z: `2023-0${7-i}-04`
    })) }
    const { $, run, ready } = game(send)
    await ready
    await run('inFlight')
    const reopen = async () => {
      await run("api('open').then(applyBook)")
      await run('inFlight')
    }
    const last = state.doc.stays[6].id
    state.doc.resume = { id: last, phase: 'cover', u: 0 }
    state.doc.stays[6].night = 1
    await reopen()
    expect($('kind').textContent).toMatch(/^Trip 1 of 7/i)
    expect(run('[trip.a,trip.night]')).toEqual(['2023-01-01', 0])
    expect(state.doc.resume.id).toBe(state.doc.stays[0].id)
    const writes = calls.length
    await reopen()
    expect(calls.slice(writes).map(c => c.route)).toEqual(['open'])
    state.doc.marks = ['f'.repeat(24)]
    state.doc.resume = { id: last, phase: 'cover', u: 0 }
    await reopen()
    expect(run('trip.id')).toBe(last)
    state.doc.marks = []
    state.doc.resume = { id: last, phase: 'tune', u: 0.32 }
    await reopen()
    expect(run('[trip.id,trip.night,stage,playhead]')).toEqual([last, 1, 'tune', 0.32])
    run('finish()')
    await run('inFlight')
    await reopen()
    expect(run('[trip.id,stage]')).toEqual([last, 'letter'])
    run('switchTo(stays[2])')
    await run('inFlight')
    await reopen()
    expect(run('trip.a')).toBe('2023-03-01')
  })

  it('ignores unavailable stops when a saved place is no longer playable', async () => {
    const { state, send } = stub()
    const { run, ready } = game(send)
    await ready
    await run('inFlight')
    state.doc.stays[0].skip = true
    state.scan = { ...scan, stays: [scan.stays[0],
      { ...scan.stays[0], a: '2023-03-01', z: '2023-03-03', source: 'c'.repeat(24) },
      { ...scan.stays[0], a: '2023-02-01', z: '2023-02-03', source: 'b'.repeat(24) },
      { ...scan.stays[0], a: '2099-01-01', z: '2099-01-02', source: 'd'.repeat(24) }] }
    await run("api('open').then(applyBook)")
    await run('inFlight')
    expect(run('trip.a')).toBe('2023-02-01')
    expect(state.doc.resume.id).toBe(run('trip.id'))
  })
  it('loads the atlas privately, saves an imported trip and follows newer progress when idle', async () => {
    const { state, calls, send } = stub()
    const { $, run, ready } = game(send)
    await ready
    await run('inFlight')
    expect($('name').textContent, $('prompt').textContent).toBe('Portland')
    expect($('saved').textContent).toBe('Saved to HomeHub')
    expect(calls.map(c => c.route)).toEqual(['open', 'atlas', 'save'])
    for (const { route, url, options } of calls) {
      expect(url).toBe('/api/night-mail/' + route)
      expect(options).toMatchObject({
        credentials: 'same-origin', mode: 'same-origin', referrerPolicy: 'same-origin', cache: 'no-store', redirect: 'error',
        method: route === 'atlas' ? 'GET' : 'POST', headers: { 'X-Night-Mail': 'window-2' }
      })
    }
    expect(state.doc.stays).toHaveLength(1)
    expect($('home').getAttribute('href')).toBe('/quiet-atlas/household')
    state.rev++
    state.doc.stays[0].night = 1
    state.doc.stays[0].z = '2023-01-03'
    state.doc.stays[0].manual = true
    $('edit').showModal()
    await run('refresh()')
    expect(run('version')).toBe(1)
    $('edit').close()
    await run('refresh()')
    expect(run('version')).toBe(2)
    expect(run('trip.z')).toBe('2023-01-03')
    expect(calls.filter(c => c.route === 'save')).toHaveLength(1)
    // Invalid concurrent edit must never advance the revision used for writes.
    state.rev++
    state.doc.stays[0].night = 5
    await run('refresh()')
    expect(run('version')).toBe(2)
    await run('saveNow()')
    expect($('fixSave').hidden).toBe(false)
    expect($('saveWarning').textContent).toContain('Another window')
  })

  it('offers a single watch and recovers the host session without another start', async () => {
    const { send, calls, state } = stub()
    const now = Date.now()
    const day = n => new Date(now + n*86400000).toISOString().slice(0,10)
    state.scan = { ...scan, stays:[{...scan.stays[0], a:day(-2), z:day(1)}] }
    const watch = {
      whip:'scope', water:false, until:now+300000, attempts:{ weather:2 }, saved:[], reviews:0,
      nextPass:now+60000, outcome:'listening',
    }
    let report = { status:'idle', generation:1 }
    const mock = async (url, opts) => {
      const action = url.split('/').at(-1)
      const body = opts.body && JSON.parse(opts.body)
      if (action === 'health') return Response.json({ usb:'detected', available:{ weather:true, picture:true, air:true, fm:true } })
      if (action === 'outlook') return Response.json({ site:body.site, weather:[162450000],
        forecast:{ updated:now, through:now+86400000 },
        passes:[{ start:now+60000, end:now+270000, peak:now+165000, elevation:69, frequency:437550000, announced:true }] })
      if (action === 'watch') {
        calls.push({ route:action, body })
        report = { status:'listening', generation:20, site:body.site, mode:'weather', frequency:162450000, seconds:15, elapsed:2, bins:[4,9], watch }
      }
      if (action === 'stop') {
        expect(body.generation).toBe(20)
        report = { status:'finished', generation:21, site:0, watch:{ ...watch, outcome:'stopped' } }
      }
      if (['watch','stop','report'].includes(action)) return Response.json(report)
      return send(url, opts)
    }
    const first = game(mock)
    await first.ready
    await first.$('radioMenu').onclick()
    expect(first.$('startWatch').hidden).toBe(false)
    expect(first.$('listen').hidden).toBe(true)
    expect(first.$('watchIdea').textContent).toContain('ARISS')
    expect(calls.some(c => c.route === 'watch')).toBe(false)
    await first.$('startWatch').onclick()
    expect(first.$('watchSummary').textContent).toContain('On watch')
    expect(first.$('stop').hidden).toBe(false)
    first.$('receiver').close()
    const next = game(mock)
    await next.ready
    await next.$('radioMenu').onclick()
    expect(next.$('stop').hidden).toBe(false)
    expect(next.$('startWatch').hidden).toBe(true)
    await next.$('stop').onclick()
    await next.run('pollRx()')
    expect(next.$('watchSummary').textContent).toContain('Watch stopped')
    expect(calls.filter(c => c.route === 'watch').map(c => c.body)).toEqual([{site:4159000,minutes:5,whip:'scope',water:false,requestId:expect.stringMatching(/^[0-9a-f]{32}$/)}])
  })

  it('recovers a lost response and stops only the watch this page started', async () => {
    const { send } = stub()
    let report = { status:'idle', generation:0 }
    const stopped = []
    /** @type {(reason: Error) => void} */
    let rejectStart = error => { throw error }
    const { $, ready, run } = game(async (url, opts) => {
      const body = opts.body && JSON.parse(opts.body)
      if (url.endsWith('/watch')) {
        report = { status:'listening', generation:31, site:0, watch:{
          requestId:body.requestId, until:Date.now()+300000, attempts:{}, whip:'scope', water:false, saved:[], reviews:0,
        }}
        return new Promise((resolve,reject) => { rejectStart = reject })
      }
      if (url.endsWith('/stop')) {
        stopped.push(body.generation||body.requestId)
        return Response.json(report)
      }
      if (url.endsWith('/report')) return Response.json(report)
      if (url.endsWith('/outlook')) return Response.json({ site:0, passes:[], forecast:{}, weather:[] })
      return send(url, opts)
    })
    await ready
    await $('radioMenu').onclick()
    expect($('nextPicture').textContent).toContain('Choose your work town')
    const start = $('startWatch').onclick()
    await $('stop').onclick()
    $('receiver').close()
    rejectStart(new Error('No response'))
    await start
    expect(stopped).toEqual([report.watch.requestId,31])
    report = { ...report, generation:32, watch:{...report.watch, requestId:'unrelated'} }
    await run('pollRx()')
    expect(stopped).toHaveLength(2)
    await run("receiveUpdate({status:'idle',generation:0})")
    expect($('startWatch').hidden).toBe(false)
    expect($('autoTab').disabled).toBe(false)
    expect($('watchSummary').hidden).toBe(true)
  })

  it('moves past an unconfirmed weather clip without losing a different review', async () => {
    const { send } = stub()
    const watch = { outcome:'complete', saved:[], attempts:{weather:7}, whip:'scope', water:false, reviews:2 }
    const report = { status:'review', mode:'weather', frequency:162425000, start:Date.now()-300000, generation:42, watch }
    const { $, ready, run } = game(async (url, opts) => {
      if (url.endsWith('/report')) return Response.json(report)
      if (url.endsWith('/review')) return new Response(new ArrayBuffer(10))
      if (url.endsWith('/skip')) {
        expect(JSON.parse(opts.body).generation).toBe(42)
        return Response.json({ ...report, generation:43, frequency:162550000, watch:{...watch, reviews:1} })
      }
      return send(url, opts)
    })
    await ready
    await $('radioMenu').onclick()
    expect($('playPending').hidden).toBe(false)
    expect($('keep').hidden).toBe(true)
    expect($('startWatch').hidden).toBe(true)
    await $('skipReview').onclick()
    expect($('watchSummary').textContent).toContain('1 to review')
    expect($('watchSummary').textContent).toContain('162.550')
    expect($('playPending').hidden).toBe(false)
    await run("receiveUpdate({status:'idle',generation:0})")
    expect($('skipReview').hidden).toBe(true)
    expect($('watchSummary').hidden).toBe(true)
    expect($('startWatch').hidden).toBe(false)
    expect($('manualTab').disabled).toBe(false)
  })

  it('controls one server receiver by generation, with no recording transfers', async () => {
    const { state, calls, send } = stub()
    state.fieldMode = true
    const { $, run, ready } = game(send)
    await ready
    await run('inFlight')
    expect($('home').hasAttribute('href')).toBe(false)
    expect($('earlier').hidden).toBe(true)
    await $('radioMenu').onclick()
    $('manualTab').onclick()
    expect($('listen').hidden).toBe(false)
    expect($('listen').disabled, $('portName').textContent).toBe(false)
    await $('listen').onclick()
    expect($('stop').hidden).toBe(false)
    expect($('listen').disabled).toBe(true)
    expect(calls.at(-1).body).toEqual({ mode: 'air', frequency: 1090000000, seconds: 30, site: 0 })
    await $('stop').onclick()
    expect(calls.at(-1)).toMatchObject({ route: 'stop', body: { generation: 8 } })
    expect(document.querySelector('#receiver input[type=file]')).toBeNull()
  })

  it('imports a PC snapshot into an initially empty book without requiring a reload', async () => {
    const { state, send } = stub()
    state.scan = { files: 0, held: [], warnings: [], stays: [] }
    state.syncedAt = null
    const { $, run, ready } = game(async (url, opts) => {
      if (url.endsWith('/check')) return Response.json({ rev: state.rev, version: 'v2', syncedAt: 2000, scan })
      return send(url, opts)
    })
    await ready
    await run('inFlight')
    expect($('next').textContent).toBe('Open receiver')
    await run('refresh()')
    await run('inFlight')
    expect($('name').textContent, $('prompt').textContent).toBe('Portland')
    expect(state.doc.stays).toHaveLength(1)
    await run('refresh()')
    expect(state.doc.stays).toHaveLength(1)
  })

  it('retries a lost review and only replaces the exact recording after confirmation', async () => {
    const { send } = stub()
    const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true)
    const commands = []
    let downloads = 0
    const { $, run, ready } = game(async (url, options) => {
      if (url.endsWith('/report')) return Response.json({
        status: 'review', generation: 7, mode: 'weather', frequency: 162400000, site: 0
      })
      if (url.endsWith('/review')) {
        if (++downloads === 1) return Response.json({}, { status: 503 })
        return new Response(new Uint8Array([1, 2, 3]))
      }
      if (url.endsWith('/listen')) {
        commands.push(JSON.parse(options.body))
        if (commands.length === 1) return Response.json({}, { status: 409 })
      }
      return send(url, options)
    }, 'https:', confirm)
    await ready
    await run('inFlight')
    await $('radioMenu').onclick()
    expect($('playPending').hidden).toBe(true)
    await run('checkListening()')
    expect($('playPending').hidden).toBe(false)
    $('band').value = 'air'
    $('band').onchange()
    await $('listen').onclick()
    expect(commands).toHaveLength(0)
    await $('listen').onclick()
    expect(commands[0].replaceGeneration).toBe(7)
    expect($('playPending').hidden).toBe(false)
    expect(downloads).toBe(2)
    await $('listen').onclick()
    expect(commands[1].replaceGeneration).toBe(7)
    expect($('playPending').hidden).toBe(true)
    expect($('stop').hidden).toBe(false)
  })

  it('preserves the phone origin on unlock and distinguishes connection rejection', async () => {
    const submit = vi.fn(async (_url, _options) => Response.json({}, { status: 403 }))
    const { $, run, ready } = game(submit)
    await ready
    const unlock = () => run("$('login').onsubmit({preventDefault(){}})")
    $('password').value = 'fixture'
    await unlock()
    expect(submit).toHaveBeenLastCalledWith('/api/owner/session', expect.objectContaining({
      mode: 'same-origin', referrerPolicy: 'same-origin', credentials: 'same-origin',
      method: 'POST', redirect: 'error',
    }))
    expect($('password').value).toBe('')
    expect($('loginError').textContent).toContain('connection')
    expect($('loginError').textContent).not.toContain('password')
    submit.mockResolvedValueOnce(Response.json({}, { status: 401 }))
    await unlock()
    expect($('loginError').textContent).toContain('owner password')
    submit.mockResolvedValueOnce(Response.json({}, { status: 429 }))
    await unlock()
    expect($('loginError').textContent).toContain('Too many')
    const reload = vi.fn()
    run('location').reload = reload
    submit.mockResolvedValueOnce(Response.json({ authenticated: true }))
    await unlock()
    expect(reload).toHaveBeenCalledOnce()
  })

  it('asks for owner unlock only over a secure connection', async () => {
    const forbidden = vi.fn(async () => Response.json({}, { status: 403 }))
    const locked = game(forbidden)
    await locked.ready
    expect(locked.$('owner').open).toBe(true)
    expect(locked.$('login').hidden).toBe(false)
    forbidden.mockClear()
    const insecure = game(forbidden, 'http:')
    await insecure.ready
    expect(insecure.$('login').hidden).toBe(true)
    expect(forbidden).not.toHaveBeenCalled()
  })
})
