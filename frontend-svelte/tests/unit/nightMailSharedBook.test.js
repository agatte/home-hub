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
    document, window, crypto, Option, Blob, Response, DecompressionStream, TextDecoder, atob, Path2D, performance,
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
  return { $, run, ready }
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
