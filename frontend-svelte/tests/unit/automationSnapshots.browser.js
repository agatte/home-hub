import { cleanup, render, screen } from '@testing-library/svelte'
import { tick } from 'svelte'
import { get } from 'svelte/store'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { apiGet, apiPost } from '$lib/api.js'
import { automation } from '$lib/stores/automation.js'
import { initStores, setManualMode } from '$lib/stores/init.js'
import HomeModes from '$lib/components/QuietAtlasHomeModeControls.svelte'
import DndSection from '../../src/routes/settings/sections/DndSection.svelte'

const socket = vi.hoisted(() => ({
  connection: (connected) => { throw new Error('Socket not initialized') },
  message: (event) => { throw new Error('Socket not initialized') },
}))
vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiDelete: vi.fn() }))
vi.mock('$lib/ws.js', () => ({
  HubSocket: class {
    constructor(message, connection) { Object.assign(socket, { message, connection }) }
    connect() { socket.connection(false) }
    close() {}
  },
}))

const status = {
  current_mode: 'working', mode_source: 'manual', house_state: 'home', activity: 'working',
  manual_override: true, override_source: 'guest', override_user_owned: true,
  dnd_enabled: true, dnd_minutes_remaining: 31, dnd_expiry_utc: null,
}
const mode = data => socket.message({ type: 'mode_update', data })
const dnd = data => socket.message({ type: 'dnd_update', data })
const tile = name => screen.getByRole('button', { name })
/** @type {Array<PromiseWithResolvers<unknown>>} */
const reads = []
let stop = () => {}

beforeEach(() => {
  vi.resetAllMocks()
  reads.length = 0
  vi.mocked(apiGet).mockImplementation(path => {
    if (path !== '/api/automation/status') return Promise.resolve({})
    const request = Promise.withResolvers()
    reads.push(request)
    return request.promise
  })
  stop = initStores()
  render(HomeModes)
  render(DndSection)
})
afterEach(() => {
  stop()
  cleanup()
})

it.each(['status first', 'socket first'])('keeps newer individual fields with %s', async order => {
  if (order === 'status first') {
    reads[0].resolve(status)
    await tick()
  }
  socket.connection(true)
  mode({ mode: 'gaming', source: 'process', manual_override: true, house_state: 'home' })
  mode({ activity: 'gaming' })
  dnd({ minutes_remaining: 18 })
  if (order === 'socket first') {
    await tick()
    expect(screen.getByText('Mode owner unknown')).toBeInTheDocument()
    expect(tile('Return to Auto')).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByText('Status unavailable')).toBeInTheDocument()
    expect(screen.queryByText('Enable Do Not Disturb')).toBeNull()
    reads[0].resolve(status)
  }
  await screen.findByText('Active · 18m left')
  expect(get(automation)).toMatchObject({
    mode: 'gaming', activity: 'gaming', source: 'process', manual_override: true,
    override_source: 'guest', override_user_owned: true, dnd: { enabled: true },
  })
  expect(tile('Gaming')).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByText('Manual override')).toBeInTheDocument()
  expect(reads).toHaveLength(1)
  expect(apiPost).not.toHaveBeenCalled()
})

it('uses complete live snapshots without REST, and does not restore stale state across reconnects', async () => {
  socket.connection(true)
  mode({ ...status, override_user_owned: false, override_source: 'physical_context_relax' })
  await screen.findByText('Auto (Couch context)')
  expect(screen.getByText('Active · 31m left')).toBeInTheDocument()
  socket.connection(false)
  socket.connection(false)
  socket.connection(true)
  mode({ house_state: 'home', mode: 'working', manual_override: true })
  reads[0].resolve(status)
  await screen.findByText('Status unavailable')
  expect(screen.getByText('Mode owner unknown')).toBeInTheDocument()
  expect(tile('Return to Auto')).toHaveAttribute('aria-pressed', 'false')
  dnd({ enabled: false })
  mode({ manual_override: false })
  reads[1].resolve(status)
  await screen.findByText('Inactive')
  expect(screen.getByText('Enable Do Not Disturb')).toBeInTheDocument()
  expect(tile('Return to Auto')).toHaveAttribute('aria-pressed', 'true')
  expect(get(automation)).toMatchObject({
    override_source: null, override_user_owned: false,
    dnd: { enabled: false, expiry_utc: null, minutes_remaining: 0 },
  })
  expect(reads).toHaveLength(2)
})

it('does not replace a live DND cancellation or a newer owner with delayed post-write status', async () => {
  socket.connection(true)
  vi.mocked(apiPost).mockResolvedValue({ status: 'ok' })
  const request = setManualMode('gaming')
  await tick()
  dnd({ enabled: false })
  mode({ mode: 'relax', manual_override: true, override_source: 'internal', override_user_owned: false })
  reads[1].resolve(status)
  expect(await request).toBe('acknowledged')
  reads[0].resolve(status)
  await screen.findByText('Auto (Automation)')
  expect(screen.getByText('Inactive')).toBeInTheDocument()
  expect(get(automation)).toMatchObject({ mode: 'relax', house_state: 'home', override_user_owned: false })
})

it('keeps missing ownership unknown even on a latched status and ignores late responses after teardown', async () => {
  socket.connection(true)
  reads[0].resolve({ manual_override: true, house_state: 'home', dnd_enabled: true })
  await screen.findByText('Mode owner unknown')
  expect(screen.getByText('Active')).toBeInTheDocument()
  expect(tile('Return to Auto')).toHaveAttribute('aria-pressed', 'false')
  socket.connection(false)
  socket.connection(true)
  stop()
  reads[1].resolve(status)
  await tick()
  expect(get(automation)).toMatchObject({ house_state: null, override_user_owned: null, dnd: { enabled: null } })
})
