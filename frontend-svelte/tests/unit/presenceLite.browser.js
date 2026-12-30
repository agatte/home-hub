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
const tap = () => fireEvent.click(screen.getByRole('button'))
const readout = () => screen.queryByRole('region', { name: 'Live sensor readings' })
const request = vi.fn()
let channel

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('fetch', request.mockReset().mockResolvedValue(reply()))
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
  expect(screen.getByRole('button')).toHaveTextContent('View sensor')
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
