import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/svelte'
import { get } from 'svelte/store'
import { tick } from 'svelte'
import { errors } from '$lib/stores/errors.js'
import { pipeline } from '$lib/stores/pipeline.js'
import { initStores } from '$lib/stores/init.js'
import HistoryDrawer from '$lib/components/constellation/HistoryDrawer.svelte'

const socket = vi.hoisted(() => ({ message: (event) => {}, connection: (value) => {} }))
vi.mock('$lib/ws.js', () => ({
  HubSocket: class {
    constructor(message, connection) { Object.assign(socket, { message, connection }) }
    connect() { socket.connection(false) }
    close() {}
  },
}))

const path = '/api/automation/pipeline'
const reply = (data, status = 200) => new Response(JSON.stringify(data), { status })
const entry = (mode, second) => ({
  timestamp: new Date(Date.UTC(2026, 10, 12, 15, 30, second)).toISOString(),
  resolution: { effective_mode: mode },
})
const old = entry('idle', 0)
const fresh = entry('working', 1)
const emit = data => socket.message({ type: 'pipeline_state', data })
const request = vi.fn()
let stop = () => {}
beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('fetch', (url, options) => url === path ? request(options) : Promise.resolve(reply({})))
  pipeline.set({ current: null, history: [] })
  errors.set([])
})
afterEach(() => {
  stop()
  request.mockReset()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})
async function mount() {
  stop = initStores()
  socket.connection(true)
  render(HistoryDrawer)
  await vi.advanceTimersByTimeAsync(0)
}

it.each(['denied', 'timeout', 'invalid'])('localizes a %s history read and recovers on a live report', async failure => {
  if (failure === 'timeout') request.mockImplementationOnce(({ signal }) =>
    new Promise((_, reject) => signal.addEventListener('abort', () => reject(new Error('private timeout')))))
  else if (failure === 'denied') request.mockResolvedValueOnce(reply({ detail: 'private denial' }, 403))
  else request.mockResolvedValueOnce(reply({ current: old, history: 'private bad rows' }))
  await mount()
  await vi.advanceTimersByTimeAsync(8001)
  expect(get(errors)).toEqual([])
  expect(screen.getByText('History unavailable')).toBeVisible()
  await fireEvent.click(screen.getByRole('button', { name: /History/ }))
  const status = screen.getByRole('status')
  expect(status).toHaveTextContent(failure === 'timeout' ? /timed out/ : failure === 'denied' ? /Access denied.*403/ : /incomplete/i)
  expect(document.body.textContent).not.toMatch(/private|\/api\//)
  emit(fresh)
  await tick()
  expect(screen.getByText('Working')).toBeVisible()
  expect(screen.queryByRole('status')).toBeNull()
  expect(get(pipeline)).toEqual({ current: fresh, history: [fresh] })
})

it('keeps fresh socket data and fills only the older, nonoverlapping history up to 30 rows', async () => {
  const read = Promise.withResolvers()
  request.mockReturnValueOnce(read.promise)
  await mount()
  emit(fresh)
  const previous = Array.from({ length: 29 }, (_, i) => entry('idle', i - 28))
  read.resolve(reply({ current: old, history: [...previous, fresh] }))
  await vi.advanceTimersByTimeAsync(0)
  expect(get(pipeline)).toEqual({ current: fresh, history: [...previous, fresh] })
  const next = entry('watching', 2)
  emit(next)
  expect(get(pipeline)).toEqual({ current: next, history: [...previous.slice(1), fresh, next] })
})

it('keeps a genuinely empty history distinct from a failed read', async () => {
  request.mockResolvedValueOnce(reply({ current: old, history: [] }))
  await mount()
  expect(screen.getByText('No history reported')).toBeVisible()
  expect(get(pipeline).current).toEqual(old)
})

it('ignores a late failure after an update without dismissing an unrelated warning', async () => {
  const read = Promise.withResolvers()
  request.mockReturnValueOnce(read.promise)
  await mount()
  emit(fresh)
  const other = [{ id: -1, message: 'Kitchen connection lost' }]
  errors.set(other)
  read.resolve(reply({ detail: 'private' }, 503))
  await vi.advanceTimersByTimeAsync(0)
  expect(get(errors)).toEqual(other)
  expect(get(pipeline)).toEqual({ current: fresh, history: [fresh] })
})

it.each(['reconnect', 'stop'])('ignores an earlier session after %s', async transition => {
  const read = Promise.withResolvers()
  request.mockReturnValueOnce(read.promise).mockResolvedValueOnce(reply({ current: fresh, history: [fresh] }))
  await mount()
  if (transition === 'stop') {
    stop()
    stop = () => {}
  } else {
    socket.connection(false)
    socket.connection(true)
  }
  read.resolve(reply({ current: old, history: [old] }))
  await vi.advanceTimersByTimeAsync(0)
  expect(get(pipeline)).toEqual(transition === 'stop'
    ? { current: null, history: [] } : { current: fresh, history: [fresh] })
  expect(request).toHaveBeenCalledTimes(transition === 'stop' ? 1 : 2)
})

it('does not replay a socket report the read already included or roll back a newer decision', async () => {
  const watching = entry('watching', 2)
  const later = entry('relax', 3)
  request.mockResolvedValueOnce(reply({ current: later, history: [fresh, watching] }))
  await mount()
  emit(watching)
  emit(fresh)
  await tick()
  expect(screen.getByText('Working → Watching')).toBeVisible()
  expect(get(pipeline)).toEqual({ current: later, history: [fresh, watching] })
  const next = entry('cooking', 4)
  emit(next)
  emit(next)
  expect(get(pipeline)).toEqual({ current: next, history: [fresh, watching, next] })
})

it('backfills missing rows when a later snapshot overtakes live messages', async () => {
  const read = Promise.withResolvers()
  request.mockReturnValueOnce(read.promise)
  await mount()
  emit(fresh)
  const watching = entry('watching', 2)
  const later = entry('relax', 3)
  read.resolve(reply({ current: later, history: [old, fresh, watching] }))
  await vi.advanceTimersByTimeAsync(0)
  expect(get(pipeline)).toEqual({ current: later, history: [old, fresh, watching] })
  emit(watching)
  await tick()
  expect(screen.getByText('Working → Watching')).toBeVisible()
})

it.each([{}, {timestamp: 'invalid', resolution: {effective_mode: 'working'}},
  {timestamp: fresh.timestamp}, { timestamp: fresh.timestamp, output: {mode: '  '} },
])('keeps a malformed snapshot separate from both empty and valid reports (%j)', async data => {
  request.mockResolvedValueOnce(reply({ current: data, history: [] }))
  await mount()
  expect(screen.getByText('History unavailable')).toBeVisible()
  emit(fresh)
  emit(data)
  await tick()
  expect(get(pipeline)).toEqual({ current: fresh, history: [fresh] })
})

it('distinguishes a pending snapshot from a verified empty list', async () => {
  const read = Promise.withResolvers()
  request.mockReturnValueOnce(read.promise)
  await mount()
  expect(screen.queryByText('No history reported')).toBeNull()
  read.resolve(reply({ current: old, history: [] }))
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText('No history reported')).toBeVisible()
})

it.each(['current','reconnected','closed'])('dismisses only a superseded automation read warning (%s)',async state=>{
  const pending = Promise.withResolvers()
  const status = vi.fn().mockReturnValueOnce(pending.promise).mockResolvedValueOnce(reply({dnd_enabled:true}))
  vi.stubGlobal('fetch', url=>url==='/api/automation/status?require_live=true' ? status() :
    Promise.resolve(reply(url === path ? { current: old, history: [] } : {})))
  await mount()
  const unrelated = {id:-1,message:'Schedule change unconfirmed'}
  errors.set([unrelated])
  if (state === 'reconnected') {
    socket.connection(false)
    socket.connection(true)
  } else if (state === 'closed') {
    stop()
    stop = () => {}
  }
  await vi.advanceTimersByTimeAsync(0)
  pending.resolve(reply({detail:'private status'},403))
  await vi.advanceTimersByTimeAsync(0)
  const remaining = get(errors)
  expect(remaining[0]).toEqual(unrelated)
  if (state === 'current') {
    expect(remaining).toHaveLength(2)
    expect(remaining[1].message).toMatch(/Current mode.*403/)
    expect(remaining[1].message).not.toMatch(/private/)
  } else expect(remaining).toEqual([unrelated])
  expect(status).toHaveBeenCalledTimes(state === 'reconnected' ? 2 : 1)
})
