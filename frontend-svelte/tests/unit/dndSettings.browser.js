import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/svelte'
import { get } from 'svelte/store'
import { automation } from '$lib/stores/automation.js'
import { errors } from '$lib/stores/errors.js'
import { initStores } from '$lib/stores/init.js'
import BarHosting from '$lib/components/BarHosting.svelte'
import DndSection from '../../src/routes/settings/sections/DndSection.svelte'

const socket = vi.hoisted(() => ({ message: (event) => {}, connection: (value) => {} }))
vi.mock('$lib/ws.js', () => ({
  HubSocket: class {
    constructor(message, connection) { Object.assign(socket, { message, connection }) }
    connect() { socket.connection(false) }
    close() {}
  },
}))

const request = vi.fn()
const emit = data => socket.message({ type: 'dnd_update', data })
const writes = () => request.mock.calls.filter(([, options]) => options.method)
const now = Date.parse('2026-12-31T12:00:00Z')
const active = { enabled: true, expiry_utc: new Date(now + 65 * 60000).toISOString(), minutes_remaining: 65 }
const reply = (data, status = 200) => new Response(JSON.stringify(data), { status })
let stop = () => {}

beforeEach(() => {
  vi.useFakeTimers({ now })
  vi.stubGlobal('fetch', request.mockReset())
  errors.set([])
})
afterEach(() => {
  socket.connection(false)
  stop()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it.each(['before', 'after'])('does not re-enable hosting from a bootstrap fetch finishing %s a failed save', async order => {
  const bootstrap = Promise.withResolvers()
  const save = Promise.withResolvers()
  let first = true
  request.mockImplementation(async (path, options) => {
    if (options.method) return save.promise
    if (path !== '/api/automation/status?require_live=true') return reply({})
    if (!first) return reply({}, 503)
    first = false
    return bootstrap.promise
  })
  stop = initStores()
  socket.connection(true)
  socket.message({ type: 'mode_update', data: { house_state: 'home', dnd_enabled: false } })
  render(BarHosting)
  render(DndSection)
  const host = screen.getByText('Start Social & open bar')
  expect(host).toBeEnabled()
  await fireEvent.click(screen.getByText('Enable Do Not Disturb'))
  expect(host).toBeDisabled()
  const read = () => bootstrap.resolve(reply({ house_state: 'home', dnd_enabled: false }))
  if (order === 'before') read()
  await vi.advanceTimersByTimeAsync(0)
  expect(host).toBeDisabled()
  save.resolve(reply({}, 500))
  await vi.advanceTimersByTimeAsync(0)
  if (order === 'after') read()
  await vi.advanceTimersByTimeAsync(0)
  expect(host).toBeDisabled()
  expect(screen.getByText('Status unavailable')).toBeVisible()
  emit({ enabled: false })
  await vi.advanceTimersByTimeAsync(0)
  expect(host).toBeEnabled()
  expect(writes()).toHaveLength(1)
})

async function open(status, recheck = () => reply({ detail: 'private' }, 503), failure = 500) {
  let initial = true
  request.mockImplementation(async (path, options) => {
    if (options.method) return reply({ detail: 'private' }, failure)
    if (path !== '/api/automation/status?require_live=true') return reply({})
    if (!initial) return recheck()
    initial = false
    return reply({})
  })
  stop = initStores()
  const view = render(DndSection)
  await vi.advanceTimersByTimeAsync(0)
  emit(status)
  await vi.advanceTimersByTimeAsync(0)
  return view
}

it.each([true, false])('withholds stale DND controls after a failed write and failed readback (enabled=%s)', async enabled => {
  const view = await open(enabled ? active : { enabled: false })
  expect(screen.getByText(enabled ? 'Active · 1h 5m left' : 'Inactive')).toBeVisible()
  await fireEvent.click(screen.getByText(enabled ? 'Clear Do Not Disturb' : 'Enable Do Not Disturb'))
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByRole('alert')).toHaveTextContent(enabled ? /clearing.*unconfirmed/i : /activation.*unconfirmed/i)
  expect(document.body.textContent).not.toContain('private')
  expect(get(errors).some(e => e.message.includes('500'))).toBe(false)
  expect(screen.getByText('Status unavailable')).toBeVisible()
  expect(screen.queryByRole('button')).toBeNull()
  expect(get(automation).dnd.enabled).toBeNull()
  view.unmount()
  render(DndSection)
  socket.message({ type: 'mode_update', data: { mode: 'gaming' } })
  emit({ minutes_remaining: 12 })
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText('Status unavailable')).toBeVisible()
  expect(screen.queryByRole('button')).toBeNull()
  emit(enabled ? { enabled: false } : active)
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText(enabled ? 'Inactive' : 'Active · 1h 5m left')).toBeVisible()
  expect(writes()).toHaveLength(1)
  expect(writes()[0]).toEqual(['/api/automation/dnd', expect.objectContaining({ method: enabled ? 'DELETE' : 'POST' })])
  expect(request.mock.calls.filter(([path]) => path === '/api/automation/status?require_live=true')).toHaveLength(2)
})

it.each([false, true])('keeps the safe DND failure visible after unmount=%s', async closed => {
  const view = await open(active)
  const pending = Promise.withResolvers()
  request.mockReturnValueOnce(pending.promise).mockResolvedValueOnce(reply({ dnd_enabled: true }))
  await fireEvent.click(screen.getByText('Clear Do Not Disturb'))
  if (closed) view.unmount()
  pending.resolve(reply({ detail: 'private' }, 500))
  await vi.advanceTimersByTimeAsync(0)
  expect(writes()).toHaveLength(1)
  expect(get(errors)).toHaveLength(closed ? 1 : 0)
  if (closed) expect(get(errors)[0].message).toMatch(/500/)
  else expect(screen.getByRole('alert')).toHaveTextContent(/clearing.*unconfirmed.*500/i)
  expect(JSON.stringify(get(errors)) + document.body.textContent).not.toContain('private')
})

it('keeps DND uncertainty and describes the transport failure without browser details', async () => {
  await open({ enabled: false })
  request.mockRejectedValueOnce(new Error('private')).mockResolvedValueOnce(reply({}))
  await fireEvent.click(screen.getByText('Enable Do Not Disturb'))
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByRole('alert')).toHaveTextContent(/activation.*unconfirmed.*connection/i)
  expect(document.body.textContent).not.toContain('private')
  expect(get(errors)).toHaveLength(0)
  expect(writes()).toHaveLength(1)
})

it('keeps a fresh readback when the write receipt failed, then accepts a live cancellation', async () => {
  await open(active, () => reply({ dnd_enabled: true, dnd_minutes_remaining: 21 }))
  await fireEvent.click(screen.getByText('Clear Do Not Disturb'))
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText('Active · 21m left')).toBeVisible()
  expect(screen.getByRole('alert')).toHaveTextContent(/clearing.*unconfirmed/i)
  emit({ enabled: false })
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText('Inactive')).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(writes()).toHaveLength(1)
})

it('preserves a safe access error and does not infer success from an unreadable check', async () => {
  await open(active, () => reply({}), 403)
  await fireEvent.click(screen.getByText('Clear Do Not Disturb'))
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByRole('alert')).toHaveTextContent(/access denied/i)
  expect(screen.getByText('Status unavailable')).toBeVisible()
  expect(writes()).toHaveLength(1)
})

it('withholds both actions at the exact expiry until fresh status arrives', async () => {
  await open({ ...active, expiry_utc: new Date(now + 10000).toISOString(), minutes_remaining: 0 })
  expect(screen.queryByText('Active · 0m left')).toBeNull()
  expect(screen.getByText('Clear Do Not Disturb')).toBeEnabled()
  await vi.advanceTimersByTimeAsync(9999)
  expect(screen.getByText('Clear Do Not Disturb')).toBeEnabled()
  await vi.advanceTimersByTimeAsync(1)
  expect(screen.getByText('Status unavailable')).toBeVisible()
  expect(screen.queryByRole('button')).toBeNull()
  emit({ enabled: false })
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText('Enable Do Not Disturb')).toBeEnabled()
  expect(writes()).toHaveLength(0)
})

it('rejects an expired snapshot even when rounded remaining minutes still look positive', async () => {
  await open({ ...active, expiry_utc: new Date(now - 1000).toISOString() })
  expect(screen.getByText('Status unavailable')).toBeVisible()
  expect(screen.queryByRole('button')).toBeNull()
  emit(active)
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText('Active · 1h 5m left')).toBeVisible()
  expect(writes()).toHaveLength(0)
})
