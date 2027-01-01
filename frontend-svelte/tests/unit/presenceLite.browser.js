import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/svelte'
import { tick } from 'svelte'
import PresenceLite from '$lib/components/settings/PresenceLite.svelte'
import { ownerLockChannelName, ownerLockEvent } from '$lib/quietAtlas/ownerLockEvents.js'

const snapshot = {
  status: 'ok', occupied: true, assumed: false, lux: 42, firmware: '1.2.3',
  targets: [{ slot: 2, x_mm: -900, y_mm: 2400 }, { slot: 1, x_mm: 1600, y_mm: 600 }],
  zones: [true, false, null, null],
}
/** @param {unknown} [data] */
const reply = (data = snapshot, status = 200) => ({ status, ok: status === 200, json: async () => data })
const tap = () => fireEvent.click(screen.getByRole('button', { name: /^(View sensor|Stop viewing)$/ }))
const readout = () => screen.queryByRole('region', { name: 'Live sensor readings' })
const request = vi.fn()
const brightness = vi.fn()
const brightnessPath = '/api/owner/presence-lite/brightness'
const off = { enabled: false, status: 'off', lux: null, age_s: null, band: null, eligible: false }
const dark = { enabled: true, status: 'ready', lux: 0, age_s: 2, band: 'dark', eligible: true }
let channel

beforeEach(() => {
  vi.useFakeTimers()
  request.mockReset().mockResolvedValue(reply())
  brightness.mockReset().mockResolvedValue(reply(off))
  vi.stubGlobal('fetch', (path, options) => (path === brightnessPath ? brightness : request)(path, options))
  vi.stubGlobal('BroadcastChannel', class {
    constructor(name) {
      expect(name).toBe(ownerLockChannelName)
      channel = this
    }
    close = vi.fn()
  })
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('allows a slow initial connection but ignores any response after stop and restart', async () => {
  const initial = Promise.withResolvers()
  request.mockReturnValueOnce(initial.promise)
  render(PresenceLite)
  await tap()
  await vi.advanceTimersByTimeAsync(4100)
  expect(request).toHaveBeenCalledTimes(1)
  expect(request.mock.calls[0][1].signal.aborted).toBe(false)
  await tap()
  await tap()
  await tick()
  initial.resolve(reply({ ...snapshot, lux: 999 }))
  await vi.advanceTimersByTimeAsync(0)
  expect(readout()).toHaveTextContent('42 lx')
  expect(readout()).not.toHaveTextContent('999 lx')
})

it('reads only by request, plots reported coordinates and clears without resuming automatically', async () => {
  render(PresenceLite)
  expect(request).not.toHaveBeenCalled()
  expect(readout()).toBeNull()
  await tap()
  await tick()
  expect(request).toHaveBeenCalledExactlyOnceWith('/api/owner/presence-lite', expect.objectContaining({
    mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
  }))
  expect(request.mock.calls[0][1].method).toBeUndefined()
  expect(readout()).toHaveTextContent('42 lx')
  expect(readout()).toHaveTextContent('Firmware 1.2.3')
  expect(readout()).toHaveTextContent('0.90 m left · 2.40 m ahead')
  expect(readout()).toHaveTextContent('1.60 m right · 0.60 m ahead')
  expect(readout()?.querySelector('g[transform]')).toHaveAttribute('transform', 'translate(-45 -120)')
  expect(screen.getByText('Zone 1').parentNode).toHaveTextContent('Occupied')
  expect(screen.getByText('Zone 2').parentNode).toHaveTextContent('Clear')
  expect(screen.getByText('Zone 3').parentNode).toHaveTextContent('Unknown')
  request.mockResolvedValue(reply({ ...snapshot, assumed: true, lux: 0, targets: [] }))
  await vi.advanceTimersByTimeAsync(500)
  expect(readout()).toHaveTextContent('Assumed present')
  expect(readout()).toHaveTextContent('0 lx')
  expect(readout()).toHaveTextContent('No positions reported')
  expect(readout()?.querySelector('g[transform]')).toBeNull()
  await tap()
  await vi.advanceTimersByTimeAsync(6000)
  expect(readout()).toBeNull()
  expect(request).toHaveBeenCalledTimes(2)
})

it.each(['lock', 'other tab', 'hidden', 'offline', 'pagehide', 'unmount', 'timeout'])(
  'revokes in-flight access on %s even when a late response ignores abort', async reason => {
    const view = render(PresenceLite)
    await tap()
    await tick()
    expect(readout()).toBeInTheDocument()
    const late = Promise.withResolvers()
    request.mockReturnValueOnce(late.promise)
    await vi.advanceTimersByTimeAsync(1800)
    expect(request).toHaveBeenCalledTimes(2)
    if (reason === 'lock') window.dispatchEvent(new Event(ownerLockEvent))
    else if (reason === 'other tab') channel.onmessage({ data: 'locked' })
    else if (reason === 'hidden') {
      vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
      document.dispatchEvent(new Event('visibilitychange'))
    } else if (reason === 'timeout') await vi.advanceTimersByTimeAsync(800)
    else if (reason === 'unmount') {
      view.unmount()
      expect(channel.close).toHaveBeenCalledOnce()
    } else window.dispatchEvent(new Event(reason))
    expect(request.mock.calls[1][1].signal.aborted).toBe(true)
    late.resolve(reply())
    await vi.advanceTimersByTimeAsync(6000)
    expect(readout()).toBeNull()
    expect(request).toHaveBeenCalledTimes(2)
  },
)

it.each([
  reply(snapshot, 401), reply(snapshot, 403), reply(snapshot, 404), reply(snapshot, 503),
  reply({ status: 'disabled' }), reply({ status: 'offline' }), reply({ status: 'paused' }),
  reply({ ...snapshot, targets: [{ slot: 1, x_mm: null, y_mm: 20 }] }),
  reply({ ...snapshot, targets: [snapshot.targets[0], snapshot.targets[0]] }),
  reply({ ...snapshot, targets: [{ slot: 1, x_mm: 300, y_mm: -1000 }] }),
])('clears previous positions and stops after denied, unavailable or invalid readings %#', async next => {
  render(PresenceLite)
  await tap()
  request.mockResolvedValueOnce(next)
  await vi.advanceTimersByTimeAsync(6000)
  expect(readout()).toBeNull()
  expect(request).toHaveBeenCalledTimes(2)
  expect(screen.getByRole('button', { name: /^(View sensor|Stop viewing)$/ })).toHaveTextContent('View sensor')
})

it('separates unconfigured zones from clear zones and missing firmware features', async () => {
  request.mockResolvedValue(reply({
    ...snapshot, assumed: null, zone_configured: [false, true, null, false],
  }))
  render(PresenceLite)
  await tap()
  await tick()
  expect(screen.getByText('Zone 1').parentNode).toHaveTextContent('Not set')
  expect(screen.getByText('Zone 1').parentNode).not.toHaveClass('active')
  expect(screen.getByText('Zone 2').parentNode).toHaveTextContent('Clear')
  expect(screen.getByText('Zone 3').parentNode).toHaveTextContent('Setup unknown')
  expect(readout()).toHaveTextContent('Assumed presence not reported')
})

it('explains a hold without implying a location and clears the explanation on the next report', async () => {
  const held = { ...snapshot, firmware: '1.6.0', assumed: true, targets: [] }
  request.mockResolvedValueOnce(reply(held))
  render(PresenceLite)
  await tap()
  await tick()
  expect(readout()).toHaveTextContent('The sensor is holding occupancy')
  expect(readout()?.querySelector('g[transform]')).toBeNull()
  request.mockResolvedValueOnce(reply({ ...held, assumed: null }))
  await vi.advanceTimersByTimeAsync(500)
  expect(readout()).toHaveTextContent('Assumed presence not reported')
  expect(readout()).not.toHaveTextContent('holding occupancy')
  await vi.advanceTimersByTimeAsync(500)
  expect(readout()).toHaveTextContent('Assumed presence inactive')
})

it('clears and waits through missing samples without inventing an empty room', async () => {
  render(PresenceLite)
  await tap()
  request.mockResolvedValueOnce(reply({ status: 'waiting' }))
  await vi.advanceTimersByTimeAsync(500)
  expect(readout()).toBeNull()
  expect(screen.getByRole('status')).toHaveTextContent('Waiting')
  request.mockResolvedValueOnce(reply({ ...snapshot, occupied: null, lux: null }))
  await vi.advanceTimersByTimeAsync(500)
  expect(screen.getByText('Room').parentNode).toHaveTextContent('Unknown')
  expect(screen.getByText('Illuminance').parentNode).toHaveTextContent('Unknown')
})

const firmware = { ...snapshot, firmware: '1.6.0' }
const layout = {
  revision: 'a'.repeat(64),
  outlines: { zone_1: [], zone_2: [], zone_3: [], zone_4: [], entry_1: [], entry_2: [] },
}
const button = name => screen.getByRole('button', { name })

const light = () => screen.getByRole('region', { name: 'Lite brightness' })
const refresh = () => fireEvent.click(button('Refresh brightness'))

it('checks brightness once without opening radar and reports eligibility as a snapshot', async () => {
  brightness.mockResolvedValue(reply(dark))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(60000)
  expect(request).not.toHaveBeenCalled()
  expect(brightness).toHaveBeenCalledExactlyOnceWith(brightnessPath, expect.objectContaining({
    cache: 'no-store', mode: 'same-origin', credentials: 'same-origin', redirect: 'error',
  }))
  expect(brightness.mock.calls[0][1].method).toBeUndefined()
  expect(light()).toHaveTextContent(/Last reported 0 lx.*2 s old at check/)
  expect(light()).toHaveTextContent(/could brighten/i)
  expect(light()).not.toHaveTextContent(/lights changed/i)
  brightness.mockResolvedValueOnce(reply({ ...dark, band: 'bright', lux: 280, eligible: false }))
  await refresh()
  await vi.advanceTimersByTimeAsync(0)
  expect(light()).toHaveTextContent(/280 lx/)
  expect(light()).not.toHaveTextContent(/could brighten|could dim/i)
  expect(brightness).toHaveBeenCalledTimes(2)
})

it.each([
  ['paused', /Paused/], ['waiting', /waiting for a change/i], ['stale', /Stale/],
  ['connecting', /Connecting/], ['offline', /Offline/], ['settling', /Settling/],
  ['not_configured', /not set up/i],
])('shows %s without saying the lights changed', async (status, message) => {
  brightness.mockResolvedValue(reply({ ...dark, status, eligible: false, band: null, lux: 117, age_s: 42 }))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  expect(light()).toHaveTextContent(/** @type {RegExp} */ (message))
  expect(light()).not.toHaveTextContent(/could brighten|could dim|lights changed/i)
  if (status === 'waiting' || status === 'stale') expect(light()).toHaveTextContent(/Last reported 117 lx.*42 s old/)
})

it.each([true, false])('changes Lite brightness to %s only on confirmation', async enabled => {
  brightness.mockResolvedValueOnce(reply(enabled ? off : dark)).mockResolvedValueOnce(reply(enabled ? dark : off))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  const action = enabled ? 'on' : 'off'
  await fireEvent.click(button('Turn ' + action))
  expect(light()).toHaveTextContent(/10%/)
  await fireEvent.click(button('Cancel'))
  expect(brightness).toHaveBeenCalledTimes(1)
  await fireEvent.click(button('Turn ' + action))
  const confirm = button('Confirm ' + action)
  await Promise.all([fireEvent.click(confirm), fireEvent.click(confirm)])
  await vi.advanceTimersByTimeAsync(0)
  expect(brightness).toHaveBeenCalledTimes(2)
  expect(brightness).toHaveBeenLastCalledWith(brightnessPath, expect.objectContaining({
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled, confirmed: true }),
    cache: 'no-store', credentials: 'same-origin', mode: 'same-origin', redirect: 'error',
  }))
  expect(button(enabled ? 'Turn off' : 'Turn on')).toBeEnabled()
  expect(request).not.toHaveBeenCalled()
})

it.each([true, false])('rereads one uncertain change to %s and never repeats the write', async enabled => {
  const previous = enabled ? off : dark
  brightness.mockResolvedValueOnce(reply(previous))
    .mockResolvedValueOnce(enabled ? reply({ detail: 'private' }, 503) : reply(previous))
    .mockResolvedValueOnce(reply(previous))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  const action = enabled ? 'on' : 'off'
  await fireEvent.click(button('Turn ' + action))
  await fireEvent.click(button('Confirm ' + action))
  await vi.advanceTimersByTimeAsync(20000)
  expect(light()).toHaveTextContent(/change unconfirmed/i)
  expect(light()).not.toHaveTextContent(/private/i)
  expect(button('Turn ' + action)).toBeEnabled()
  expect(brightness.mock.calls.map(([,opts]) => opts.method ?? 'GET')).toEqual(['GET', 'POST', 'GET'])
})

it('keeps control unknown on a lost write and failed readback, and allows only a new check', async () => {
  brightness.mockResolvedValueOnce(reply(dark)).mockRejectedValueOnce(new Error('private'))
    .mockResolvedValueOnce(reply({ ...dark, status: 'private' }))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  await fireEvent.click(button('Turn off'))
  await fireEvent.click(button('Confirm off'))
  await vi.advanceTimersByTimeAsync(20000)
  expect(light()).toHaveTextContent(/change unconfirmed.*unknown/i)
  expect(light()).not.toHaveTextContent(/private|0 lx|turn off|turn on/i)
  await refresh()
  await vi.advanceTimersByTimeAsync(0)
  expect(button('Turn on')).toBeEnabled()
  expect(brightness.mock.calls.filter(([,opts]) => opts.method)).toHaveLength(1)
})

it.each(['hidden', 'lock', 'other tab', 'pagehide', 'offline', 'denied'])(
  'clears Lite readings and ignores late replies on %s', async event => {
    brightness.mockResolvedValueOnce(reply(dark))
    render(PresenceLite)
    await vi.advanceTimersByTimeAsync(0)
    expect(light()).toHaveTextContent('0 lx')
    const late = Promise.withResolvers()
    brightness.mockReturnValueOnce(late.promise)
    await refresh()
    if (event === 'denied') {
      request.mockResolvedValueOnce(reply({}, 403))
      await tap()
    } else if (event === 'hidden') {
      vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
      document.dispatchEvent(new Event('visibilitychange'))
    } else if (event === 'other tab') channel.onmessage({ data: 'locked' })
    else window.dispatchEvent(new Event(event === 'lock' ? ownerLockEvent : event))
    await vi.advanceTimersByTimeAsync(0)
    expect(brightness.mock.calls[1][1].signal.aborted).toBe(true)
    late.resolve(reply({ ...dark, lux: 1234 }))
    await vi.advanceTimersByTimeAsync(10000)
    expect(document.body).not.toHaveTextContent(/0 lx|1,?234 lx|Turn off/)
    expect(brightness).toHaveBeenCalledTimes(2)
  },
)

it('preserves an uncertain preference across checks and lets the owner confirm Off without enabling first', async () => {
  brightness.mockResolvedValueOnce(reply({ ...off, preference_confirmed: false }))
    .mockResolvedValueOnce(reply({ ...off, preference_confirmed: false }))
    .mockResolvedValueOnce(reply({ ...off, preference_confirmed: true }))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  expect(light()).toHaveTextContent(/change unconfirmed.*restart/i)
  await refresh()
  expect(light()).toHaveTextContent(/change unconfirmed.*restart/i)
  await fireEvent.click(button('Save off'))
  expect(brightness).toHaveBeenCalledTimes(2)
  await fireEvent.click(button('Confirm off'))
  await vi.advanceTimersByTimeAsync(0)
  expect(JSON.parse(brightness.mock.calls[2][1].body)).toEqual({ enabled: false, confirmed: true })
  expect(light()).not.toHaveTextContent(/unconfirmed|save off/i)
})

it('times out an unanswered save, rechecks once and ignores a late success', async () => {
  const late = Promise.withResolvers()
  brightness.mockResolvedValueOnce(reply(off)).mockReturnValueOnce(late.promise).mockResolvedValueOnce(reply(off))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  await fireEvent.click(button('Turn on'))
  await fireEvent.click(button('Confirm on'))
  await vi.advanceTimersByTimeAsync(9000)
  expect(brightness.mock.calls[1][1].signal.aborted).toBe(true)
  late.resolve(reply(dark))
  await vi.advanceTimersByTimeAsync(10000)
  expect(button('Turn on')).toBeEnabled()
  expect(light()).toHaveTextContent(/change unconfirmed/i)
  expect(brightness.mock.calls.map(([,opts]) => opts.method ?? 'GET')).toEqual(['GET', 'POST', 'GET'])
})

it('clears a pending confirmation on hide and requires a new check before any write', async () => {
  brightness.mockResolvedValue(reply(dark))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  await fireEvent.click(button('Turn off'))
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  document.dispatchEvent(new Event('visibilitychange'))
  await tick()
  hidden.mockReturnValue(false)
  document.dispatchEvent(new Event('visibilitychange'))
  expect(light()).not.toHaveTextContent(/0 lx|Confirm off|Turn off/)
  expect(brightness).toHaveBeenCalledOnce()
})

it('rejects a malformed status and exposes no private reading', async () => {
  brightness.mockResolvedValueOnce(reply({ ...dark, lux: 567, status: 'constructor', detail: 'private' }))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  expect(light()).toHaveTextContent(/unknown/i)
  expect(light()).not.toHaveTextContent(/567|private|turn off|turn on/i)
  expect(request).not.toHaveBeenCalled()
})

it('does not request owner data on a hidden mount or resume a viewer on return', async () => {
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  expect(brightness).not.toHaveBeenCalled()
  hidden.mockReturnValue(false)
  document.dispatchEvent(new Event('visibilitychange'))
  await refresh()
  await vi.advanceTimersByTimeAsync(0)
  expect(brightness).toHaveBeenCalledOnce()
  expect(request).not.toHaveBeenCalled()
})

it('a denied brightness request clears the active radar and the last reading', async () => {
  brightness.mockResolvedValueOnce(reply(dark)).mockResolvedValueOnce(reply({ ...dark, detail: 'private' }, 401))
  render(PresenceLite)
  await tap()
  await vi.advanceTimersByTimeAsync(0)
  expect(readout()).toHaveTextContent('42 lx')
  await refresh()
  await vi.advanceTimersByTimeAsync(5000)
  expect(readout()).toBeNull()
  expect(document.body).not.toHaveTextContent(/0 lx|42 lx|private|Turn off/)
  expect(document.body).toHaveTextContent(/unlock owner controls/)
  expect(brightness).toHaveBeenCalledTimes(2)
  await refresh()
  await vi.advanceTimersByTimeAsync(0)
  expect(button('Turn on')).toBeEnabled()
  expect(document.body).not.toHaveTextContent(/unlock owner controls/)
  expect(readout()).toBeNull()
})

it('shows that a bright reading could dim the room and a balanced one needs no adjustment', async () => {
  brightness.mockResolvedValueOnce(reply({ ...dark, lux: 80, band: 'bright' }))
    .mockResolvedValueOnce(reply({ ...dark, lux: 25, band: 'balanced' }))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  expect(light()).toHaveTextContent(/Bright.*could dim/i)
  await refresh()
  await vi.advanceTimersByTimeAsync(0)
  expect(light()).toHaveTextContent(/Balanced.*no adjustment needed/i)
  expect(light()).not.toHaveTextContent(/could dim|could brighten/i)
  expect(request).not.toHaveBeenCalled()
})

it.each([401, 403, 404])('stops on denied change %s without replaying a write or reading private data', async code => {
  brightness.mockResolvedValueOnce(reply(dark)).mockResolvedValueOnce(reply({ ...dark, detail: 'private' }, code))
  render(PresenceLite)
  await vi.advanceTimersByTimeAsync(0)
  await fireEvent.click(button('Turn off'))
  await fireEvent.click(button('Confirm off'))
  await vi.advanceTimersByTimeAsync(10000)
  expect(light()).not.toHaveTextContent(/0 lx|private|turn off|turn on/i)
  expect(document.body).toHaveTextContent(/unlock owner controls/)
  expect(brightness.mock.calls.map(([,opts]) => opts.method ?? 'GET')).toEqual(['GET', 'POST'])
})

it('labels older radar lux without replacing a new zero or keeping history when fields disappear', async () => {
  request.mockResolvedValueOnce(reply({ ...snapshot, lux: null, last_lux: 73, lux_age_s: 24 }))
    .mockResolvedValueOnce(reply({ ...snapshot, lux: 0, last_lux: 73, lux_age_s: 0 }))
    .mockResolvedValueOnce(reply({ ...snapshot, lux: null }))
  render(PresenceLite)
  await tap()
  await vi.advanceTimersByTimeAsync(0)
  expect(readout()).toHaveTextContent(/Last reported.*73 lx.*24 s old/)
  await vi.advanceTimersByTimeAsync(500)
  expect(readout()).toHaveTextContent('0 lx')
  expect(readout()).not.toHaveTextContent('73 lx')
  await vi.advanceTimersByTimeAsync(500)
  expect(screen.getByText('Illuminance').parentNode).toHaveTextContent('Unknown')
})

async function openLayout(post, config = /** @type {unknown} */ (layout)) {
  request.mockImplementation(async (path, opts) => {
    if (path.endsWith('/layout')) return reply(config)
    if (path.endsWith('/zone')) return post(opts)
    return reply(firmware)
  })
  render(PresenceLite)
  await tap()
  await tick()
  expect(request).toHaveBeenCalledTimes(1)
  await fireEvent.click(button('Edit zones'))
  await tick()
}

async function previewTriangle() {
  const map = button('Place corner on radar')
  vi.spyOn(map, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 1280, 680))
  for (const [clientX, clientY] of [[540,540],[740,540],[640,340]]) {
    await fireEvent.click(map, { detail: 1, clientX, clientY })
  }
  await fireEvent.click(button('Review'))
}

it('opens a separate map only on request and submits exactly the reviewed slot once', async () => {
  const post = vi.fn((_opts) => reply({status:'confirmed'}))
  await openLayout(post)
  await previewTriangle()
  await vi.advanceTimersByTimeAsync(1000)
  expect(post).not.toHaveBeenCalled()
  expect(request.mock.calls.filter(([path]) => path.endsWith('/layout'))).toHaveLength(1)
  await fireEvent.click(button('Confirm on sensor'))
  await tick()
  expect(post).toHaveBeenCalledTimes(1)
  const options = post.mock.calls[0][0]
  expect(options).toMatchObject({ method: 'POST', cache: 'no-store', mode: 'same-origin',
    redirect: 'error', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' } })
  expect(JSON.parse(options.body)).toEqual({ slot:'zone_1', revision:layout.revision, confirmed:true,
    points:[[-1000,1000],[1000,1000],[0,3000]] })
  expect(readout()).toHaveTextContent('Sensor confirmed')
  expect(button('Edit zones')).toBeEnabled()
})

it.each(['stale', 'unconfirmed', 'unavailable'])('disables retries on %s until a new preview', async status => {
  const post = vi.fn(() => reply({status}))
  await openLayout(post)
  await previewTriangle()
  await fireEvent.click(button('Confirm on sensor'))
  await vi.advanceTimersByTimeAsync(1600)
  expect(post).toHaveBeenCalledTimes(1)
  expect(button('Review')).toBeDisabled()
  expect(readout()).toHaveTextContent(/reopen/i)
})

it('discards late private outlines when the owner locks during loading', async () => {
  const pending = Promise.withResolvers()
  request.mockResolvedValueOnce(reply(firmware)).mockReturnValueOnce(pending.promise)
  render(PresenceLite)
  await tap()
  await tick()
  await fireEvent.click(button('Edit zones'))
  window.dispatchEvent(new Event(ownerLockEvent))
  expect(request.mock.calls[1][1].signal.aborted).toBe(true)
  pending.resolve(reply(layout))
  await vi.advanceTimersByTimeAsync(1200)
  expect(readout()).toBeNull()
  expect(request).toHaveBeenCalledTimes(2)
})

it('withholds a malformed layout', async () => {
  await openLayout(vi.fn(), { ...layout, outlines: { ...layout.outlines, zone_2: [[0,0]] } })
  expect(readout()).toHaveTextContent('Could not read')
  expect(screen.queryByLabelText('Zone editor')).toBeNull()
})

const activeTrack = { slot: 1, x_mm: 200, y_mm: 1400, state: 'active', updated_axis: 'both', age_ms: 300 }
const sampleWith = (track, targets = []) => reply({ ...snapshot, targets, tracks: [track] })

it('keeps last-known slots distinct from fresh positions and clears on loss', async () => {
  render(PresenceLite)
  request.mockResolvedValue(sampleWith({ ...activeTrack, updated_axis: 'x' }))
  await tap()
  await tick()
  expect(readout()).toHaveTextContent('Last known')
  expect(readout()?.querySelector('circle[stroke-dasharray]')).toBeTruthy()
  await fireEvent.click(screen.getByText('Show diagnostics'))
  expect(readout()).toHaveTextContent('X only')
  expect(readout()?.querySelectorAll('.trail')).toHaveLength(0)
  request.mockResolvedValue(sampleWith(activeTrack, [activeTrack]))
  await vi.advanceTimersByTimeAsync(1500)
  expect(readout()).not.toHaveTextContent('Last known')
  expect(readout()?.querySelectorAll('.trail')).toHaveLength(1)
  request.mockResolvedValue(sampleWith({ ...activeTrack, state: 'inactive', updated_axis: 'none',
    age_ms: null, x_mm: null, y_mm: null }))
  await vi.advanceTimersByTimeAsync(500)
  expect(readout()?.querySelector('circle')).toBeNull()
  expect(readout()).toHaveTextContent('No positions reported')
})

it('forgets the trail and closes diagnostics when the page is hidden', async () => {
  render(PresenceLite)
  request.mockResolvedValue(sampleWith(activeTrack, [activeTrack]))
  await tap()
  await tick()
  await fireEvent.click(screen.getByText('Show diagnostics'))
  expect(readout()?.querySelector('.trail')).toBeTruthy()
  window.dispatchEvent(new Event('pagehide'))
  await tick()
  expect(readout()).toBeNull()
  await tap()
  await tick()
  expect(screen.getByText('Show diagnostics')).toBeInTheDocument()
  expect(readout()?.querySelector('.trail')).toBeNull()
})

it('expires trail points without renewing them on repeated polls and clears on close', async () => {
  render(PresenceLite)
  request.mockResolvedValue(sampleWith(activeTrack, [activeTrack]))
  await tap()
  await tick()
  await fireEvent.click(screen.getByText('Show diagnostics'))
  const moved = { ...activeTrack, x_mm: 500 }
  request.mockResolvedValue(sampleWith(moved, [moved]))
  await vi.advanceTimersByTimeAsync(500)
  expect(readout()?.querySelectorAll('.trail')).toHaveLength(2)
  request.mockResolvedValue(sampleWith({ ...moved, updated_axis: 'none', age_ms: 4000 }))
  await vi.advanceTimersByTimeAsync(20500)
  expect(readout()?.querySelector('.trail')).toBeNull()
  expect(readout()).toHaveTextContent('Last known')
  request.mockResolvedValue(sampleWith(activeTrack, [activeTrack]))
  await vi.advanceTimersByTimeAsync(500)
  expect(readout()?.querySelector('.trail')).toBeTruthy()
  await fireEvent.click(screen.getByText('Close diagnostics'))
  expect(readout()?.querySelector('.trail')).toBeNull()
})

const trialPath = '/api/owner/presence-lite/shadow'
const activeTrial = {
  status: 'running', remaining_s: 890, room: 'hold_couch', couch_s: 7, kitchen_s: 0, unknown_s: 3,
}
const comparison = {
  room: 'hold_bed', camera: 'desk', mode: 'watching', light: 'mid',
  confirmed_s: 5, conflict_s: 1, unknown_s: 4,
}
const combinedTrial = { ...activeTrial, comparison }

it('starts only with two different configured zones and keeps stop available without radar viewing', async () => {
  const posts = []
  let running = false
  request.mockImplementation(async (path, options) => {
    if (path !== trialPath) return reply({ ...firmware, zone_configured: [true, false, null, true] })
    expect(options).toMatchObject({ mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error' })
    if (options.method === 'POST') {
      const body = JSON.parse(options.body)
      posts.push(body)
      running = body.action === 'start'
    }
    return reply(running ? activeTrial : { status: 'idle' })
  })
  render(PresenceLite)
  await tap()
  await fireEvent.click(button('Room trial'))
  await tick()
  const start = button('Start 15-minute trial')
  expect(screen.getByRole('checkbox', { name: 'Combined comparison' })).not.toBeChecked()
  expect(start).toBeDisabled()
  const kitchen = screen.getByLabelText('Kitchen')
  expect(kitchen.querySelectorAll('option')).toHaveLength(3)
  await fireEvent.change(screen.getByLabelText('Couch'), { target: { value: 'zone_1' } })
  expect(kitchen.querySelector('[value="zone_1"]')).toBeDisabled()
  expect(start).toBeDisabled()
  await fireEvent.change(kitchen, { target: { value: 'zone_4' } })
  await fireEvent.click(start)
  await tick()
  expect(posts).toEqual([{ action: 'start', couch: 'zone_1', kitchen: 'zone_4' }])
  expect(screen.getByText(/Unknown · last seen at couch/)).toHaveTextContent('14:50 left')
  expect(screen.getByText('Unknown 0:03')).toBeInTheDocument()
  await tap()
  expect(readout()).toBeNull()
  await fireEvent.click(button('Close panel'))
  await fireEvent.click(button('Room trial'))
  await tick()
  await fireEvent.click(button('Stop trial'))
  await tick()
  expect(posts[1]).toEqual({ action: 'stop' })
  expect(screen.queryByText('Unknown 0:03')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Start 15-minute trial' })).toBeNull()
})

it('opts into comparison for one start only and shows the current results after reopening', async () => {
  const calls = []
  let running = false
  request.mockImplementation(async (path, options) => {
    if (path !== trialPath) return reply({ ...firmware, zone_configured: [true, true, false, false] })
    const body = options.body && JSON.parse(options.body)
    calls.push([options.method || 'GET', body])
    if (body) running = body.action === 'start'
    return reply(running ? combinedTrial : { status: 'idle' })
  })
  render(PresenceLite)
  await tap()
  await fireEvent.click(button('Room trial'))
  await tick()
  await fireEvent.click(screen.getByRole('checkbox', { name: 'Combined comparison' }))
  await fireEvent.change(screen.getByLabelText('Couch'), { target: { value: 'zone_1' } })
  await fireEvent.change(screen.getByLabelText('Kitchen'), { target: { value: 'zone_2' } })
  await fireEvent.click(button('Start 15-minute trial'))
  await vi.advanceTimersByTimeAsync(1000)
  expect(screen.getByText('Radar')).toBeInTheDocument()
  expect(screen.getByText('Unknown · last seen at couch')).toBeInTheDocument()
  expect(screen.getByText('Desk')).toBeInTheDocument()
  expect(screen.getByText('Unknown · last seen in bed')).toBeInTheDocument()
  expect(screen.getByText('Confirmed 0:05')).toBeInTheDocument()
  expect(screen.getByText('Conflict 0:01')).toBeInTheDocument()
  expect(screen.getByText('Unknown 0:04')).toBeInTheDocument()
  expect(screen.getByText(/Watching/)).toBeInTheDocument()
  expect(screen.getByText(/Mid/)).toBeInTheDocument()
  await fireEvent.click(button('Close panel'))
  expect(screen.queryByText('Confirmed 0:05')).toBeNull()
  await fireEvent.click(button('Room trial'))
  await tick()
  expect(screen.getByText('Confirmed 0:05')).toBeInTheDocument()
  await fireEvent.click(button('Stop trial'))
  await tick()
  expect(screen.queryByText('Confirmed 0:05')).toBeNull()
  expect(screen.getByRole('checkbox', { name: 'Combined comparison' })).not.toBeChecked()
  expect(calls).toEqual([
    ['GET', undefined],
    ['POST', { action: 'start', couch: 'zone_1', kitchen: 'zone_2', combined: true }],
    ['GET', undefined], ['GET', undefined], ['POST', { action: 'stop' }],
  ])
})

it('labels a radar-only response and never carries opt-in into the next trial', async () => {
  const starts = []
  request.mockImplementation(async (path, options) => {
    if (path !== trialPath) return reply({ ...firmware, zone_configured: [true, true, false, false] })
    if (options.method === 'POST') {
      starts.push(JSON.parse(options.body))
      return reply(activeTrial)
    }
    return reply({ status: 'idle' })
  })
  render(PresenceLite)
  await tap()
  await fireEvent.click(button('Room trial'))
  await tick()
  await fireEvent.change(screen.getByLabelText('Couch'), { target: { value: 'zone_1' } })
  await fireEvent.change(screen.getByLabelText('Kitchen'), { target: { value: 'zone_2' } })
  await fireEvent.click(screen.getByRole('checkbox', { name: 'Combined comparison' }))
  await fireEvent.click(button('Start 15-minute trial'))
  await tick()
  expect(screen.getByText(/Radar only/)).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(1000)
  expect(screen.getByRole('checkbox', { name: 'Combined comparison' })).not.toBeChecked()
  await fireEvent.click(button('Start 15-minute trial'))
  expect(starts).toEqual([
    { action: 'start', couch: 'zone_1', kitchen: 'zone_2', combined: true },
    { action: 'start', couch: 'zone_1', kitchen: 'zone_2' },
  ])
})

it('keeps camera, radar, mode and combined estimates separate across polls', async () => {
  request.mockResolvedValueOnce(reply({ ...activeTrial, comparison: {
    ...comparison, room: 'conflict', camera: 'bed', mode: 'idle', light: 'unknown',
    confirmed_s: 0, conflict_s: 900, unknown_s: 0,
  } })).mockResolvedValueOnce(reply({ ...activeTrial, comparison: {
    ...comparison, room: 'hold_desk', camera: 'unknown', mode: 'working', light: 'low',
  } })).mockResolvedValueOnce(reply(activeTrial))
  render(PresenceLite)
  await fireEvent.click(button('Room trial'))
  await tick()
  expect(screen.getByText('Conflict 15:00')).toBeInTheDocument()
  expect(screen.getByText('Conflict')).toBeInTheDocument()
  expect(screen.getByText('Bed')).toBeInTheDocument()
  expect(screen.getByText(/No activity/)).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(1000)
  expect(screen.queryByText('Conflict 15:00')).toBeNull()
  expect(screen.queryByText('Bed')).toBeNull()
  expect(screen.getByText('Unknown · last seen at desk')).toBeInTheDocument()
  expect(screen.getByText(/Current mode · Working/)).toBeInTheDocument()
  expect(screen.getByText(/Experimental light band · Low/)).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(1000)
  expect(screen.queryByText('Unknown · last seen at desk')).toBeNull()
  expect(screen.getByText('Couch 0:07')).toBeInTheDocument()
})

it.each([
  null, [], { ...comparison, room: 'hold_conflict' }, { ...comparison, camera: 'kitchen' },
  { ...comparison, camera: ['desk'] }, { ...comparison, mode: 'constructor' },
  { ...comparison, light: 'day' }, { ...comparison, confirmed_s: -1 },
  { ...comparison, conflict_s: 900.1 }, { ...comparison, unknown_s: 901 },
  { ...comparison, unknown_s: '0' }, { ...comparison, extra: 'private' },
])('clears comparison on invalid reply %# and can check again without restarting', async malformed => {
  request.mockResolvedValueOnce(reply(combinedTrial))
    .mockResolvedValueOnce(reply({ ...activeTrial, comparison: malformed }))
    .mockResolvedValueOnce(reply(activeTrial))
  render(PresenceLite)
  await fireEvent.click(button('Room trial'))
  await tick()
  expect(screen.getByText('Confirmed 0:05')).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(1000)
  expect(screen.queryByText('Confirmed 0:05')).toBeNull()
  expect(screen.queryByText('Couch 0:07')).toBeNull()
  expect(button('Stop trial')).toBeEnabled()
  await fireEvent.click(button('Check again'))
  await tick()
  expect(screen.getByText('Couch 0:07')).toBeInTheDocument()
  expect(screen.queryByText('Confirmed 0:05')).toBeNull()
  expect(request.mock.calls.every(([path, options]) => path === trialPath && !options.method)).toBe(true)
})

it.each(['lock', 'hidden'])('clears trial totals on %s and ignores delayed status', async reason => {
  const late = Promise.withResolvers()
  request.mockResolvedValueOnce(reply(combinedTrial)).mockReturnValueOnce(late.promise)
  render(PresenceLite)
  await fireEvent.click(button('Room trial'))
  await vi.advanceTimersByTimeAsync(1000)
  expect(screen.getByText('Couch 0:07')).toBeInTheDocument()
  if (reason === 'lock') window.dispatchEvent(new Event(ownerLockEvent))
  else {
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
    document.dispatchEvent(new Event('visibilitychange'))
  }
  await tick()
  expect(request.mock.calls[1][1].signal.aborted).toBe(true)
  late.resolve(reply(combinedTrial))
  await vi.advanceTimersByTimeAsync(6000)
  expect(request).toHaveBeenCalledTimes(2)
  expect(screen.queryByText('Couch 0:07')).toBeNull()
  expect(screen.queryByText('Confirmed 0:05')).toBeNull()
})

it('clears stale trial totals on bad data and allows a status check without restarting', async () => {
  request.mockResolvedValueOnce(reply(activeTrial)).mockResolvedValueOnce(reply({ ...activeTrial, room: 'bad' }))
    .mockResolvedValueOnce(reply({ status: 'idle' }))
  render(PresenceLite)
  await fireEvent.click(button('Room trial'))
  await vi.advanceTimersByTimeAsync(1000)
  expect(screen.queryByText('Couch 0:07')).toBeNull()
  expect(button('Stop trial')).toBeEnabled()
  await fireEvent.click(button('Check again'))
  await vi.advanceTimersByTimeAsync(3000)
  expect(screen.getByText(/No trial running/)).toBeInTheDocument()
  expect(request.mock.calls.every(([path, options]) => path === trialPath && !options.method)).toBe(true)
})

it.each([
  [503, /Radar.*503/],
  [429, /Radar.*429/],
  [200, /invalid radar reading/i],
])('explains why the viewer closed without echoing data for status %s', async (status, reason) => {
  request.mockResolvedValueOnce(reply({status: 'ok', targets: 'private message'}, Number(status)))
  render(PresenceLite)
  await tap()
  await vi.advanceTimersByTimeAsync(10)
  expect(readout()).toBeNull()
  expect(screen.getByRole('status')).toHaveTextContent(/** @type {RegExp} */(reason))
  expect(document.body).not.toHaveTextContent('private message')
  expect(request).toHaveBeenCalledTimes(1)
})

it('distinguishes a dropped connection from stale readings', async () => {
  request.mockRejectedValueOnce(new Error('private connection path'))
  render(PresenceLite)
  await tap()
  await tick()
  expect(screen.getByRole('status')).toHaveTextContent(/connection to HomeHub/i)
  expect(document.body).not.toHaveTextContent('private connection path')
  request.mockReturnValueOnce(new Promise(() => {}))
  await tap()
  await vi.advanceTimersByTimeAsync(5500)
  expect(screen.getByRole('status')).toHaveTextContent(/timed out/i)
  expect(request.mock.calls[1][1].signal.aborted).toBe(true)
})

it('directs a refused outline read to the trial and live viewer first', async () => {
  await openLayout(vi.fn(), { status: 'unavailable', detail: 'private' })
  expect(readout()).toHaveTextContent(/Room trial/)
  expect(readout()).toHaveTextContent(/viewer/i)
  expect(readout()).not.toHaveTextContent('private')
  expect(screen.queryByLabelText('Zone editor')).toBeNull()
})

it('keeps the zone write uncertain on HTTP failure and requires a fresh read', async () => {
  const post = vi.fn(() => reply({detail: 'private'}, 503))
  await openLayout(post)
  await previewTriangle()
  await fireEvent.click(button('Confirm on sensor'))
  await vi.advanceTimersByTimeAsync(1100)
  expect(readout()).toHaveTextContent(/503/)
  expect(readout()).toHaveTextContent(/unconfirmed/i)
  expect(readout()).toHaveTextContent(/reopen/i)
  expect(readout()).not.toHaveTextContent('private')
  expect(button('Review')).toBeDisabled()
  expect(post).toHaveBeenCalledTimes(1)
})

it('never tells an owner to recreate existing zones while the viewer is closed', async () => {
  request.mockResolvedValueOnce(reply({ status: 'idle' }))
  render(PresenceLite)
  await fireEvent.click(button('Room trial'))
  await tick()
  expect(screen.getByText(/No trial running/)).toHaveTextContent(/View sensor/)
  expect(screen.getByText(/No trial running/)).not.toHaveTextContent(/configure|Edit zones/)
  expect(request).toHaveBeenCalledTimes(1)
})

it.each([
  {device: snapshot, reason: /firmware 1\.6\.0/i},
  {device: firmware, reason: /zone setup.*unknown/i},
  {device: {...firmware, zone_configured: [true, false, false, false]}, reason: /Edit zones/},
])('explains a missing trial prerequisite %# without assuming a sensor failure', async ({device, reason}) => {
  request.mockResolvedValueOnce(reply(device)).mockResolvedValueOnce(reply({status: 'idle'}))
  render(PresenceLite)
  await tap()
  await fireEvent.click(button('Room trial'))
  await tick()
  expect(screen.getByText(/No trial running/)).toHaveTextContent(reason)
  expect(screen.queryByRole('button', { name: 'Start 15-minute trial' })).toBeNull()
  expect(request).toHaveBeenCalledTimes(2)
})

it('distinguishes an unconfirmed start from a failed stop without replaying either write', async () => {
  const writes = []
  request.mockImplementation(async (path, options) => {
    if (path !== trialPath) return reply({ ...firmware, zone_configured: [true, true, false, false] })
    if (options.method !== 'POST') return reply({ status: 'idle' })
    const {action} = JSON.parse(options.body)
    writes.push(action)
    if (action === 'start') return reply({status:'unavailable', detail:'private'})
    return reply({ detail:'private' }, 503)
  })
  render(PresenceLite)
  await tap()
  await fireEvent.click(button('Room trial'))
  await tick()
  await fireEvent.change(screen.getByLabelText('Couch'), { target: { value: 'zone_1' } })
  await fireEvent.change(screen.getByLabelText('Kitchen'), { target: { value: 'zone_2' } })
  await fireEvent.click(screen.getByRole('checkbox', { name: 'Combined comparison' }))
  await fireEvent.click(button('Start 15-minute trial'))
  await tick()
  expect(screen.getByRole('alert')).toHaveTextContent(/start.*unconfirmed/i)
  expect(screen.getByRole('alert')).not.toHaveTextContent('private')
  await fireEvent.click(button('Stop trial'))
  await vi.advanceTimersByTimeAsync(3000)
  expect(screen.getByRole('alert')).toHaveTextContent(/stop.*unconfirmed/i)
  expect(screen.getByRole('alert')).toHaveTextContent(/503/)
  expect(screen.getByRole('alert')).not.toHaveTextContent('private')
  await fireEvent.click(button('Check again'))
  await tick()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByRole('checkbox', { name: 'Combined comparison' })).not.toBeChecked()
  expect(writes).toEqual(['start', 'stop'])
})

it('flags a mismatched stop acknowledgement and leaves a read-only check', async () => {
  request.mockResolvedValueOnce(reply(activeTrial)).mockResolvedValueOnce(reply(combinedTrial))
    .mockResolvedValueOnce(reply({ status: 'idle' }))
  render(PresenceLite)
  await fireEvent.click(button('Room trial'))
  await tick()
  await fireEvent.click(button('Stop trial'))
  await tick()
  expect(screen.getByRole('alert')).toHaveTextContent(/stop.*unconfirmed/i)
  expect(screen.queryByText('Confirmed 0:05')).toBeNull()
  await fireEvent.click(button('Check again'))
  await tick()
  expect(screen.getByText(/No trial running/)).toBeInTheDocument()
  expect(request.mock.calls.filter(([,o]) => o.method === 'POST')).toHaveLength(1)
})

it('explains a lost trial update and dismisses the notice after a valid poll', async () => {
  request.mockResolvedValueOnce(reply(activeTrial)).mockResolvedValueOnce(reply({status:'running', room:'private'}))
    .mockResolvedValueOnce(reply(activeTrial))
  render(PresenceLite)
  await fireEvent.click(button('Room trial'))
  await vi.advanceTimersByTimeAsync(1000)
  expect(screen.getByRole('alert')).toHaveTextContent(/trial.*invalid/i)
  expect(document.body).not.toHaveTextContent('private')
  expect(button('Stop trial')).toBeEnabled()
  await fireEvent.click(button('Check again'))
  await tick()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByText('Couch 0:07')).toBeInTheDocument()
})

const configuredLite = { ...firmware, zone_configured: [true, true, false, false] }

async function prepareTrial(onStart) {
  request.mockImplementation(async (path, options) => {
    if (path !== trialPath) return reply(configuredLite)
    if (options.method === 'POST') return onStart(JSON.parse(options.body))
    return reply({ status: 'idle' })
  })
  render(PresenceLite)
  await tap()
  await fireEvent.click(button('Room trial'))
  await tick()
  await choosePair()
}

async function choosePair() {
  await fireEvent.change(screen.getByLabelText('Couch'), { target: { value: 'zone_1' } })
  await fireEvent.change(screen.getByLabelText('Kitchen'), { target: { value: 'zone_2' } })
}

it('does not ask to reopen an already active viewer while its first reading is pending', async () => {
  request.mockResolvedValueOnce(reply({status:'idle'})).mockResolvedValueOnce(reply({status:'waiting'}))
  render(PresenceLite)
  await fireEvent.click(button('Room trial'))
  await tick()
  await tap()
  await tick()
  expect(button('Stop viewing')).toBeEnabled()
  expect(screen.getByText(/No trial running/)).toHaveTextContent(/waiting/i)
  expect(screen.getByText(/No trial running/)).not.toHaveTextContent(/open view sensor/i)
})

it('withholds an idle claim when radar goes offline midway through a start request', async () => {
  const started = Promise.withResolvers()
  const post = vi.fn(() => started.promise)
  await prepareTrial(post)
  await fireEvent.click(button('Start 15-minute trial'))
  request.mockResolvedValueOnce(reply({status:'offline'}))
  await vi.advanceTimersByTimeAsync(550)
  expect(readout()).toBeNull()
  expect(screen.queryByText(/No trial running/)).toBeNull()
  expect(screen.getByText(/Starting trial/)).toBeInTheDocument()
  started.resolve(reply({ status: 'unavailable' }))
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByRole('alert')).toHaveTextContent(/start unconfirmed.*check again.*view sensor/i)
  expect(screen.getByRole('alert')).not.toHaveTextContent(/keep view sensor open/i)
  expect(button('Stop trial')).toBeEnabled()
  expect(post).toHaveBeenCalledTimes(1)
})

it.each([
  {status:'offline'},
  {status:'waiting'},
  {...configuredLite, zone_configured:[true, null, true, true]},
])('clears unsent comparison consent when the selected zones disappear %#', async lost => {
  const post = vi.fn((_body) => reply(activeTrial))
  await prepareTrial(post)
  await fireEvent.click(screen.getByRole('checkbox', { name: 'Combined comparison' }))
  request.mockResolvedValueOnce(reply(lost))
  await vi.advanceTimersByTimeAsync(510)
  if (lost.status === 'offline') await tap()
  await vi.advanceTimersByTimeAsync(510)
  await choosePair()
  expect(screen.getByRole('checkbox', { name: 'Combined comparison' })).not.toBeChecked()
  await fireEvent.click(button('Start 15-minute trial'))
  await tick()
  expect(post).toHaveBeenCalledExactlyOnceWith({action:'start',couch:'zone_1',kitchen:'zone_2'})
})

it.each([combinedTrial, {status:'idle'}])('does not treat an unexpected response as a confirmed radar-only start %#', async data => {
  const post = vi.fn(() => reply(data))
  await prepareTrial(post)
  await fireEvent.click(button('Start 15-minute trial'))
  await vi.advanceTimersByTimeAsync(1600)
  expect(screen.queryByText('Confirmed 0:05')).toBeNull()
  expect(screen.getByRole('alert')).toHaveTextContent(/start unconfirmed/i)
  expect(button('Stop trial')).toBeEnabled()
  expect(post).toHaveBeenCalledTimes(1)
  expect(request.mock.calls.filter(([path]) => path === trialPath)).toHaveLength(2)
})
