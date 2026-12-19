import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/svelte'
import { get, writable } from 'svelte/store'
import { tick } from 'svelte'
import Room from '../../src/lib/components/QuietAtlasRoomControls.svelte'
import Discovery from '../../src/lib/components/HueDiscovery.svelte'
import { connected, deviceStatus } from '../../src/lib/stores/connection.js'
import { lights } from '../../src/lib/stores/lights.js'
import { setLight } from '../../src/lib/stores/init.js'
import { ownerLockEvent } from '../../src/lib/quietAtlas/ownerLockEvents.js'
import { bedroomGradient, hueFixtures, changeHueFixture, refreshHueFixtures, watchHueFixtures } from '../../src/lib/stores/hueFixtures.js'
import { homeRoomLightSummary } from '../../src/lib/quietAtlas/homeRoomLightSummary.js'
import { buildLightingOverview } from '../../src/lib/quietAtlas/lightingModel.js'

vi.mock('../../src/lib/stores/init.js', () => ({ setLight: vi.fn() }))

const route = pathname => ({ url: new URL(pathname, 'https://homehub.invalid') })
const inventory = '/api/lighting/fixtures'
const bind = inventory + '/bedroom-gradient'
const state = bind + '/state'
const device = {
  token: 'opaque-fixture', id: '42', name: 'Bedroom Gradient', role: 'bedroom_gradient',
  on: false, brightness: 16, color: null, points: ['#FF8F33','#A958BF','#665FD8'],
  mode: 'interpolated_palette', modes: ['interpolated_palette','segmented_palette'],
  max_points: 5, reachable: true, eligible: true, manual: false,
}
const report = f => ({ status: 'ready', secure: true, fixtures: [f], missing: false })
const result = (body, status = 200) => ({ ok: status === 200, status, json: async () => structuredClone(body) })
const success = () => result({ status:'acknowledged' })
const page = writable(route('/'))
let lamp, data, stop, owner, onPut, onRead
let writes
let hidden
const button = name => screen.getByRole('button', { name })
const click = name => fireEvent.click(button(name))
const settle = async (ms = 0) => { await vi.advanceTimersByTimeAsync(ms); await tick() }
const pointer = (target, name, pointerId = 1) =>
  fireEvent(target, Object.assign(new Event(name, { bubbles:true }), { pointerId, button:0 }))

async function start(path = '/quiet-atlas/lighting/bedroom') {
  page.set(route(path))
  stop = watchHueFixtures(page)
  await settle()
}

async function bedroom() {
  await start()
  render(Room, { room:'bedroom', id:'test-room', compact:true })
  await tick()
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.clearAllMocks()
  owner = true
  hidden = false
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => hidden ? 'hidden' : 'visible')
  connected.set(true)
  deviceStatus.set({ hue:true, sonos:false, light_command_results:true })
  lights.set(Object.fromEntries(['2','5'].map(id => [id, { light_id:id, reachable:true,
    on:true, bri:64, name:'Desk ' + id, hue:200, sat:100 }])))
  lamp = structuredClone(device)
  data = report(lamp)
  onRead = () => result(data)
  onPut = (path, body) => {
    const { token, ...action } = body
    if (path === bind) lamp.role = action.enabled ? 'bedroom_gradient' : null
    else if (action.resume) lamp.manual = false
    else {
      if (action.color) { lamp.points = []; lamp.mode = null }
      Object.assign(lamp, action, { manual:true })
    }
    return success()
  }
  writes = []
  vi.stubGlobal('fetch', vi.fn(async (path, init) => {
    if (path === '/api/owner/session') return result({authenticated:owner})
    if (path === inventory) return onRead()
    const body = JSON.parse(init.body)
    writes.push({path, body})
    return onPut(path, body)
  }))
})

afterEach(() => {
  stop?.()
  stop = null
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Hue discovery and binding', () => {
  it('shares one direct-owner read and never sends light commands for discovery or linking', async () => {
    lamp.role = null
    await start('/quiet-atlas/control')
    render(Discovery)
    expect(button('Add Bedroom Gradient to Bedroom')).toBeEnabled()
    expect(vi.mocked(fetch).mock.calls.map(([url]) => url)).toEqual(['/api/owner/session', inventory])
    page.set(route('/'))
    expect(fetch).toHaveBeenCalledTimes(2)
    expect(writes).toHaveLength(0)
    await click('Add Bedroom Gradient to Bedroom')
    await settle()
    expect(writes).toEqual([{ path:bind, body:{ token:lamp.token, enabled:true } }])
    expect(vi.mocked(fetch).mock.calls.at(-1)?.[0]).toBe(inventory)
    for (const [,init] of vi.mocked(fetch).mock.calls) expect(init).toMatchObject({
      mode:'same-origin', credentials:'same-origin', cache:'no-store', redirect:'error'
    })
    expect(get(hueFixtures).lamp?.id).toBe('42')
    expect(setLight).not.toHaveBeenCalled()
  })

  it('uses only the selected renamed capable light and never offers unsupported or offline writes', async () => {
    lamp.role = null
    lamp.name = 'Cabinet light'
    data.fixtures.push({ ...lamp, id:'44', token:'unsupported', eligible:false, max_points:0, name:'Porch' },
      { ...lamp, id:'45', token:'asleep', reachable:false, name:'Offline strip' })
    await start('/quiet-atlas/control')
    render(Discovery)
    expect(screen.getByText('Porch')).toBeVisible()
    expect(screen.queryByRole('button', {name:/Add Porch/})).toBeNull()
    expect(button('Add Offline strip to Bedroom')).toBeDisabled()
    await click('Add Cabinet light to Bedroom')
    expect(writes).toEqual([{path:bind, body:{token:lamp.token,enabled:true}}])
  })

  it('keeps a missing binding separate from a reused v1 ID, and confirms unlink in Settings', async () => {
    data.missing = true
    Object.assign(lamp,{ reachable:false, eligible:false, on:null })
    data.fixtures.push({ ...device, role:null, token:'replacement', name:'New lamp' })
    await start('/quiet-atlas/settings')
    render(Discovery, {place:'settings'})
    expect(screen.getByText(/didn’t appear/)).toBeVisible()
    expect(screen.queryByRole('button',{name:/Add New/})).toBeNull()
    await click('Unlink')
    await click('Cancel')
    expect(writes).toEqual([])
    await click('Unlink')
    await click('Confirm unlink')
    expect(writes).toEqual([{path:bind, body:{token:device.token,enabled:false}}])
  })

  it('distinguishes same-name lamps and never follows ordering or the display ID to bind', async () => {
    lamp.role = null
    const other = { ...lamp, id:'27', token:'other-token' }
    data.fixtures.unshift(other)
    onPut = () => { other.role = 'bedroom_gradient'; return success() }
    await start('/quiet-atlas/control')
    render(Discovery)
    expect(button(/Hue light 42/)).toBeEnabled()
    data.fixtures.reverse()
    await refreshHueFixtures()
    await tick()
    await click(/Hue light 27/)
    await settle()
    expect(writes).toEqual([{path:bind, body:{token:'other-token',enabled:true}}])
    expect(get(hueFixtures).lamp?.id).toBe('27')
  })

  it('never inherits an open unlink confirmation when the selected identity changes', async () => {
    await start('/quiet-atlas/settings')
    render(Discovery, {place:'settings'})
    await click('Unlink')
    lamp.token = 'another-lamp'
    await refreshHueFixtures()
    await tick()
    expect(screen.queryByText('Confirm unlink')).toBeNull()
    expect(writes).toEqual([])
  })

  it.each(['/guest', '/guest/vibe', '/quiet-atlas', '/quiet-atlas/music/artist-review', '/gameday'])('never starts on %s', async path => {
    await start(path)
    expect(fetch).not.toHaveBeenCalled()
  })

  it('requires authentication and scrubs identity on cross-route lock or guest navigation', async () => {
    owner = false
    await start('/')
    expect(fetch).toHaveBeenCalledOnce()
    expect(get(hueFixtures).fixtures).toEqual([])
    page.set(route('/guest'))
    owner = true
    page.set(route('/'))
    await settle()
    expect(get(hueFixtures).lamp?.token).toBe(lamp.token)
    window.dispatchEvent(new Event(ownerLockEvent))
    expect(get(hueFixtures).fixtures).toEqual([])
    const count = vi.mocked(fetch).mock.calls.length
    await settle(40000)
    expect(fetch).toHaveBeenCalledTimes(count)
    page.set(route('/guest/vibe'))
    expect(get(hueFixtures).phase).toBe('inactive')
  })
})

describe('Settings recovery while Hue is unavailable', () => {
  const token = 'ac'.repeat(32)
  const outage = { status:'unavailable',secure:false,fixtures:[],missing:false,unlink_token:token }
  const settings = '/quiet-atlas/settings'
  async function openSettings() {
    await start(settings)
    render(Discovery, {place:'settings'})
    await tick()
  }

  it.each([true,false])('allows only a confirmed unlink with bridge secure=%s', async secure => {
    data = {...outage,secure}
    deviceStatus.set({ hue:false,sonos:false,light_command_results:true })
    onPut = () => {
      data = {status:'unavailable',secure,fixtures:[],missing:false}
      return success()
    }
    await openSettings()
    expect(get(bedroomGradient)).toBe('unverified')
    expect(get(hueFixtures).fixtures).toEqual([])
    expect(get(hueFixtures).lamp).toBeNull()
    expect(document.body.textContent).not.toContain(token)
    expect(screen.queryByText(/Verified HTTPS|Open Bedroom controls|Add to Bedroom/)).toBeNull()
    await click('Unlink')
    await click('Cancel')
    expect(writes).toEqual([])
    await click('Unlink')
    await click('Confirm unlink')
    await settle()
    expect(writes).toEqual([{path:bind,body:{token,enabled:false}}])
    expect(get(hueFixtures).phase).toBe('unavailable')
    expect(get(bedroomGradient)).toBe('unverified')
    expect(screen.getByText(/accepted the unlink request/)).toBeVisible()
    expect(screen.queryByText('Unlink')).toBeNull()
    expect(setLight).not.toHaveBeenCalled()
  })

  it.each([{unlink_token:'a'.repeat(63)}, {unlink_token:'A'.repeat(64)}, {unlink_token:'g'.repeat(64)},
    {unlink_token:null}, {secure:null}, {status:'ready'}, {missing:true}, {fixtures:[device]}])(
    'ignores malformed or mixed recovery reports %j', async change => {
      data = {...outage,...change}
      await openSettings()
      expect(screen.queryByText('Unlink')).toBeNull()
      expect(writes).toEqual([])
    })

  it.each([403,409,503])('never accepts a recovery hint on HTTP %s', async code => {
    onRead = () => result(outage,code)
    await openSettings()
    expect(screen.queryByText('Unlink')).toBeNull()
    expect(JSON.stringify(get(hueFixtures))).not.toContain(token)
  })

  it.each(['lock','hide','leave','disconnect','guest','replace','restore','stale'])(
    'revokes the original confirmation after %s', async event => {
      data = {...outage}
      await openSettings()
      await click('Unlink')
      const old = button('Confirm unlink')
      if (event === 'hide') { hidden = true; document.dispatchEvent(new Event('visibilitychange')) }
      if (event === 'lock') window.dispatchEvent(new Event(ownerLockEvent))
      if (event === 'leave') page.set(route('/quiet-atlas/control'))
      if (event === 'guest') page.set(route('/guest'))
      if (event === 'disconnect') connected.set(false)
      if (event === 'replace') { data.unlink_token = 'bd'.repeat(32); await refreshHueFixtures() }
      if (event === 'restore') { data = report(lamp); await refreshHueFixtures() }
      if (event === 'stale') vi.setSystemTime(Date.now()+30001)
      await tick()
      await fireEvent.click(old)
      await settle()
      expect(writes).toEqual([])
      expect(screen.queryByText('Confirm unlink')).toBeNull()
      if (event !== 'stale') expect(JSON.stringify(get(hueFixtures))).not.toContain(token)
    })

  it('never exposes the offline link in Control and requests fresh evidence on entering Settings', async () => {
    data = {...outage}
    await start('/quiet-atlas/control')
    const control = render(Discovery)
    expect(screen.queryByText('Unlink')).toBeNull()
    expect(screen.queryByText('Bedroom Gradient')).toBeNull()
    expect(JSON.stringify(get(hueFixtures))).not.toContain(token)
    control.unmount()
    page.set(route(settings))
    render(Discovery,{place:'settings'})
    await settle()
    expect(button('Unlink')).toBeEnabled()
    expect(vi.mocked(fetch).mock.calls.filter(([url]) => url === inventory)).toHaveLength(2)
  })

  it('requires a fresh confirmation after an uncertain response and never retries', async () => {
    data = {...outage}
    onPut = () => result({detail:'unconfirmed'},409)
    await openSettings()
    await click('Unlink')
    await click('Confirm unlink')
    await settle()
    expect(screen.getByText(/uncertain/)).toBeVisible()
    expect(screen.queryByText('Confirm unlink')).toBeNull()
    await settle(31000)
    expect(writes).toEqual([{path:bind,body:{token,enabled:false}}])
  })

  it('never uses an offline unlink receipt for state, opt-in, copied or superseded requests', async () => {
    data = {...outage}
    await openSettings()
    const recovery = get(hueFixtures).recovery
    if (!recovery) throw new Error('Expected recovery permission')
    for (const action of [{on:true},{on:false},{resume:true},{brightness:18},{color:'#AB8733'},
      {enabled:true},{enabled:false,on:false}]) await changeHueFixture(recovery,action)
    await changeHueFixture(recovery,Object.assign(Object.create({enabled:false}),{on:true}))
    await changeHueFixture({...recovery},{enabled:false})
    await refreshHueFixtures()
    await changeHueFixture(recovery,{enabled:false})
    expect(writes).toEqual([])
  })
})

describe('Independent lamp and gradient controls', () => {
  it.each([true,false].flatMap(on => ['pointer','keyboard'].flatMap(input =>
    ['stable','inverted','returned'].map(update => ({on,input,update})))))(
    'power activation follows the pressed direction only ($on, $input, $update)', async ({on,input,update}) => {
      lamp.on = on
      await bedroom()
      const target = button(on ? 'Turn off Bedroom Gradient' : 'Turn on Bedroom Gradient')
      if (input === 'pointer') await pointer(target,'pointerdown')
      else { target.focus(); await fireEvent.keyDown(target,{key:' '}) }
      if (update !== 'stable') lamp.on = !on
      await refreshHueFixtures()
      await tick()
      if (update === 'returned') {
        lamp.on = on
        await refreshHueFixtures()
        await tick()
      }
      if (input === 'pointer') await pointer(target,'pointerup')
      else await fireEvent.keyUp(target,{key:' '})
      await fireEvent.click(target)
      expect(writes).toEqual(update === 'stable' ? [{path:state,body:{token:lamp.token,on:!on}}] : [])
      if (update !== 'stable') {
        const fresh = button(lamp.on ? 'Turn off Bedroom Gradient' : 'Turn on Bedroom Gradient')
        expect(fresh).not.toBe(target)
        const direction = !lamp.on
        await fireEvent.click(fresh)
        expect(writes).toEqual([{path:state,body:{token:lamp.token,on:direction}}])
      }
    })

  it('stages precise edits including add, remove, reverse and advertised blend with a single Apply', async () => {
    await bedroom()
    await click(/Colors/)
    await click('Add color')
    await click('Add color')
    expect(button('Add color')).toBeDisabled()
    await click('Remove selected color')
    await click('Reverse')
    await click(/Edit color 1,/)
    const hex = screen.getByLabelText('Color 1 hex')
    for (const value of ['#000000', '#FF00', '#1g3456']) {
      await fireEvent.input(hex, {target:{ value }})
      expect(button('Apply gradient')).toBeDisabled()
    }
    await fireEvent.input(hex, {target:{ value:'#a4e78c' }})
    const blend = screen.getByRole('combobox', {name:'Blend'})
    expect(within(blend).getAllByRole('option')).toHaveLength(2)
    await fireEvent.change(blend, {target:{value:'segmented_palette'}})
    expect(writes).toHaveLength(0)
    await click('Apply gradient')
    expect(writes).toEqual([{path:state,body:{token:lamp.token,mode:'segmented_palette',
      points:['#A4E78C','#665FD8','#A958BF','#FF8F33']}}])
    expect(button('Apply gradient')).toBeDisabled()
    await settle(601)
    expect(get(hueFixtures).lamp?.on).toBe(false)
    expect(setLight).not.toHaveBeenCalled()
  })

  it('respects the paired point limit, supports local palette ideas, and sends solid separately', async () => {
    lamp.max_points = 2
    lamp.points = lamp.points.slice(0,2)
    await bedroom()
    await click(/Colors/)
    for (const name of ['Warm','Relax','Dusk']) await click(name)
    expect(button('Add color')).toBeDisabled()
    expect(button('Remove selected color')).toBeDisabled()
    await click('Cancel')
    expect(writes).toHaveLength(0)
    await click(/Colors/)
    await click('Solid')
    await fireEvent.input(screen.getByLabelText('Pick solid color'),{target:{value:'#FE91AF'}})
    await click('Apply color')
    expect(writes).toEqual([{path:state,body:{token:lamp.token,color:'#FE91AF'}}])
  })

  it('previews one drag and sends exactly one brightness field on release, even while off', async () => {
    await bedroom()
    const range = screen.getByRole('slider', {name:'Bedroom Gradient brightness'})
    await pointer(range,'pointerdown')
    await fireEvent.input(range,{target:{value:'50'}})
    await fireEvent.input(range,{target:{value:'8'}})
    expect(writes).toHaveLength(0)
    await pointer(range,'pointerup')
    expect(writes).toEqual([{path:state, body:{token:lamp.token, brightness:8}}])
    await settle(601)
    expect(button('Turn on Bedroom Gradient')).toBeEnabled()
    expect(screen.getByRole('spinbutton')).toHaveValue(8)
    await fireEvent.input(screen.getByRole('spinbutton'),{target:{value:'27'}})
    await click('Set')
    await settle(601)
    expect(writes.at(-1).body).toEqual({token:lamp.token,brightness:27})
    await click('Turn on Bedroom Gradient')
    await settle(601)
    await click('Turn off Bedroom Gradient')
    await settle(601)
    await click('Resume Auto')
    await settle()
    expect(writes.slice(2).map(w=>w.body)).toEqual([{token:lamp.token,on:true},{token:lamp.token,on:false},{token:lamp.token,resume:true}])
    expect(screen.queryByText('Resume Auto')).toBeNull()
    expect(screen.getByText(/Auto resumed/)).toBeVisible()
  })

  it.each(['pointercancel','lostpointercapture','power','replaced','disconnect','hide','lock'])('cancels dim on %s without retrying', async event => {
    await bedroom()
    const range = screen.getByRole('slider', {name:'Bedroom Gradient brightness'})
    await pointer(range,'pointerdown')
    await fireEvent.input(range,{target:{value:'70'}})
    if (event === 'power') { lamp.on = true; await refreshHueFixtures() }
    else if (event === 'replaced') { lamp.token = 'new-token'; await refreshHueFixtures() }
    else if (event === 'disconnect') connected.set(false)
    else if (event === 'hide') { hidden = true; document.dispatchEvent(new Event('visibilitychange')) }
    else if (event === 'lock') window.dispatchEvent(new Event(ownerLockEvent))
    else await pointer(range,event)
    await tick()
    await pointer(range,'pointerup')
    await settle(31000)
    expect(writes).toEqual([])
  })

  it('keeps an unchanged draft and cancels a changed-capability or replaced lamp before Apply', async () => {
    await bedroom()
    await click(/Colors/)
    await click('Reverse')
    await refreshHueFixtures()
    await tick()
    expect(screen.getByLabelText('Color 3 hex')).toHaveValue(device.points[0])
    lamp.max_points = 3
    await refreshHueFixtures()
    await tick()
    expect(screen.queryByText('Apply gradient')).toBeNull()
    expect(screen.getByText(/Colors changed/)).toBeVisible()
    await click(/Colors/)
    lamp.token = 'replacement'
    await refreshHueFixtures()
    await tick()
    expect(screen.queryByText('Apply gradient')).toBeNull()
    expect(writes).toEqual([])
  })

  it('supports keyboard brightness without sending repeats while the key is held', async () => {
    await bedroom()
    const range = screen.getByRole('slider', {name:'Bedroom Gradient brightness'})
    for (const amount of [17,18,19]) {
      await fireEvent.keyDown(range, {key:'ArrowRight'})
      await fireEvent.input(range,{target:{value:String(amount)}})
    }
    expect(writes).toHaveLength(0)
    await fireEvent.keyUp(range, {key:'ArrowRight'})
    expect(writes).toEqual([{path:state,body:{token:lamp.token,brightness:19}}])
  })
})

describe('Truthful owner readback', () => {
  it.each([[403,'denied'], [503,'unavailable'], [409,'conflict'], [409,'unconfirmed'], [409,'changed'], [422,'invalid']])(
    'does not replay or invent success on %s %s', async (status,detail) => {
      onPut = () => result({detail},status)
      await bedroom()
      await click('Turn on Bedroom Gradient')
      await settle()
      if (status === 403) expect(screen.queryByText('Bedroom Gradient')).toBeNull()
      else {
        expect(button('Turn on Bedroom Gradient')).toBeEnabled()
        expect(get(hueFixtures).note).not.toMatch(/acknowledged/)
        expect(get(hueFixtures).note).toBeTruthy()
      }
      await settle(31000)
      expect(writes).toHaveLength(1)
    })

  it('never treats a positive reply as state and ignores double taps while waiting for readback', async () => {
    onPut = success
    await bedroom()
    const original = get(hueFixtures).lamp
    if (!original) throw new Error('No test lamp')
    await click('Turn on Bedroom Gradient')
    await changeHueFixture(original, {on:true})
    expect(get(hueFixtures).lamp?.on).toBe(false)
    expect(get(hueFixtures).pending).toBe(true)
    await settle(601)
    expect(button('Turn on Bedroom Gradient')).toBeEnabled()
    expect(get(hueFixtures).note).toMatch(/report differs/)
    expect(writes).toHaveLength(1)
  })

  it('does not replay a lost reply and explicitly marks its outcome uncertain', async () => {
    onPut = () => Promise.reject(new TypeError('Network error'))
    await bedroom()
    await click('Turn on Bedroom Gradient')
    await settle()
    expect(get(hueFixtures).note).toMatch(/uncertain/)
    await settle(31000)
    expect(writes).toHaveLength(1)
  })

  it('ignores late writes after suspension even when the connection comes back first', async () => {
    /** @type {(value:object)=>void} */
    let answer = () => { throw new Error('The request did not start') }
    onPut = () => new Promise(resolve => { answer = resolve })
    await bedroom()
    await click('Turn on Bedroom Gradient')
    connected.set(false)
    expect(get(hueFixtures).fixtures).toEqual([])
    connected.set(true)
    await settle()
    answer(success())
    await settle(700)
    expect(get(hueFixtures).note).toMatch(/interrupted/)
    expect(get(hueFixtures).lamp?.on).toBe(false)
    expect(writes).toHaveLength(1)
  })

  it('erases all fixture data on expired access, even following a delivered PUT', async () => {
    await bedroom()
    onRead = () => result({detail:'denied'},403)
    await click('Turn on Bedroom Gradient')
    await settle(601)
    expect(get(hueFixtures).phase).toBe('denied')
    expect(get(hueFixtures).fixtures).toEqual([])
    expect(get(bedroomGradient)).toBeNull()
    expect(screen.queryByText('Bedroom Gradient')).toBeNull()
  })

  it.each(['refresh','hide','reconnect'])('withholds room totals throughout an owner read failure after %s', async cause => {
    lamp.on = true
    await bedroom()
    const desks = { 2:{on:false,reachable:true}, 5:{on:false,reachable:true} }
    const room = () => buildLightingOverview(desks,true,get(bedroomGradient)).find(g => g.id === 'bedroom')
    expect(room()).toMatchObject({total:3, onCount:1})
    if (cause === 'hide') { hidden = true; document.dispatchEvent(new Event('visibilitychange')) }
    if (cause === 'reconnect') connected.set(false)
    onRead = () => result({detail:'unavailable'},503)
    if (cause === 'hide') { hidden = false; document.dispatchEvent(new Event('visibilitychange')) }
    if (cause === 'reconnect') connected.set(true)
    if (cause === 'refresh') await refreshHueFixtures()
    else expect(room()?.status).toBe('unknown')
    await settle(15100)
    expect(get(hueFixtures).fixtures).toEqual([])
    expect(screen.queryByRole('button',{name:'Turn off Bedroom Gradient'})).toBeNull()
    expect(room()?.status).toBe('unknown')
    expect(get(bedroomGradient)).toBe('unverified')
    expect(homeRoomLightSummary(['2','5'],desks,true,get(bedroomGradient) === 'unverified'))
      .toEqual({label:'Checking lights',tone:'unknown'})
    expect(JSON.stringify(get(hueFixtures))).not.toMatch(/opaque-fixture|42"|Bedroom Gradient/)
    onRead = () => result(data)
    await refreshHueFixtures()
    expect(room()).toMatchObject({total:3, onCount:1})
    window.dispatchEvent(new Event(ownerLockEvent))
    expect(get(bedroomGradient)).toBeNull()
    expect(room()).toMatchObject({total:2, onCount:0, status:'off'})
  })

  it('uses the newly enrolled token after Add and never the original candidate token', async () => {
    lamp.role = null
    await bedroom()
    onPut = () => { lamp.role = 'bedroom_gradient'; lamp.token = 'new-link'; return success() }
    await click('Add Bedroom Gradient to Bedroom')
    await settle()
    await click('Turn on Bedroom Gradient')
    expect(writes).toEqual([
      {path:bind, body:{token:device.token,enabled:true}},
      {path:state, body:{token:'new-link',on:true}},
    ])
  })

  it('holds controls back when verified HTTPS is unavailable, preserving the desk pair', async () => {
    data.secure = false
    await bedroom()
    expect(screen.queryByText('Bedroom Gradient')).toBeNull()
    expect(screen.getByText(/secure Hue connection/)).toBeVisible()
    expect(screen.getByText('Desk 2')).toBeVisible()
    expect(screen.getByText('Desk 5')).toBeVisible()
  })

  it('revokes a stale receipt synchronously, including if the tab timer has not fired', async () => {
    await bedroom()
    vi.setSystemTime(Date.now()+30001)
    await click('Turn on Bedroom Gradient')
    expect(writes).toHaveLength(0)
  })

  it('drops responses from hidden pages and refreshes only on visible return', async () => {
    /** @type {(value:object)=>void} */
    let resolve = () => { throw new Error('The request did not start') }
    onRead = () => new Promise(done => { resolve = done })
    await start()
    hidden = true
    document.dispatchEvent(new Event('visibilitychange'))
    resolve(result(data))
    await settle(31000)
    expect(get(hueFixtures).fixtures).toEqual([])
    expect(fetch).toHaveBeenCalledTimes(2)
    hidden = false
    onRead = () => result(data)
    document.dispatchEvent(new Event('visibilitychange'))
    await settle()
    expect(get(hueFixtures).lamp?.token).toBe(device.token)
  })
})
