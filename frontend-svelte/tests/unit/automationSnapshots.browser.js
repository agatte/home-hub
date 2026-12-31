import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { tick } from 'svelte'
import { get } from 'svelte/store'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { apiDelete, apiGet, apiPost } from '$lib/api.js'
import { socialMusicNotice } from '$lib/stores/sonos.js'
import { automation } from '$lib/stores/automation.js'
import { initStores, setManualMode } from '$lib/stores/init.js'
import { camera } from '$lib/stores/camera.js'
import AutomationSection from '../../src/routes/settings/sections/AutomationSection.svelte'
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
/** @type {PromiseWithResolvers<unknown>} */
let startupCamera

beforeEach(() => {
  vi.resetAllMocks()
  reads.length = 0
  camera.set(null)
  startupCamera = Promise.withResolvers()
  vi.mocked(apiGet).mockImplementation(path => {
    if (path === '/api/camera/status') return startupCamera.promise
    if (path !== '/api/automation/status?require_live=true') return Promise.resolve({})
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

it('a camera observation before either startup read settles can veto an older Couch report', async () => {
  // Both the layout and Settings request status on a direct page load.
  const stale = {
    status: 'ok', enabled: true, configured: true, paused: false,
    zone: 'couch', last_detection: 'present', calibrated: false, calibrating: false,
    presence: { sources: { latitude: { fresh: true, zone: 'couch', face_present: true, age_s: 2 } } },
  }
  const pending = Promise.withResolvers()
  vi.mocked(apiGet).mockImplementation(path => path === '/api/camera/status' ? pending.promise : Promise.resolve({}))
  render(AutomationSection)
  await tick()
  expect(get(camera)).toBeNull()
  expect(vi.mocked(apiGet).mock.calls.filter(([path]) => path === '/api/camera/status')).toHaveLength(2)
  socket.message({ type: 'camera_update', data: { detection: 'unknown', zone: null } })
  pending.resolve(stale)
  expect(await screen.findByText(/Latitude · Couch/)).toBeVisible()
  expect(tile('Calibrate')).toBeDisabled()
  startupCamera.resolve(stale)
  await tick()
  expect(tile('Calibrate')).toBeDisabled()
  vi.mocked(apiGet).mockResolvedValueOnce(stale)
  await fireEvent.click(tile('Refresh detection'))
  await waitFor(() => expect(tile('Calibrate')).toBeEnabled())
  expect(apiPost).not.toHaveBeenCalled()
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

it('checks DND after a missed socket report and keeps a more recent live cancellation', async () => {
  reads[0].resolve({ ...status, dnd_enabled: false })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', enabled: true })
  await fireEvent.click(await screen.findByText('6 hours'))
  await fireEvent.click(tile('Enable Do Not Disturb'))
  expect(apiPost).toHaveBeenCalledWith('/api/automation/dnd', { duration_minutes: 360 })
  await waitFor(() => expect(reads).toHaveLength(2))
  dnd({ enabled: false })
  reads[1].resolve(status)
  expect(await screen.findByRole('alert')).toHaveTextContent(/activation.*unconfirmed/i)
  expect(get(automation).dnd.enabled).toBe(false)
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it('can recover DND without a socket frame after clearing', async () => {
  reads[0].resolve(status)
  vi.mocked(apiDelete).mockResolvedValueOnce({ status: 'ok', enabled: false })
  await fireEvent.click(await screen.findByText('Clear Do Not Disturb'))
  await waitFor(() => expect(reads).toHaveLength(2))
  reads[1].resolve({ ...status, dnd_enabled: false })
  await screen.findByText('Inactive')
  expect(screen.queryByRole('alert')).toBeNull()
  expect(apiDelete).toHaveBeenCalledTimes(1)
})

it.each([new Error('untrusted detail'), { status: 'error', detail: 'untrusted detail' }])(
  'checks ambiguous DND responses without repeating commands or exposing details %#', async result => {
    reads[0].resolve(status)
    if (result instanceof Error) vi.mocked(apiDelete).mockRejectedValueOnce(result)
    else vi.mocked(apiDelete).mockResolvedValueOnce(result)
    await fireEvent.click(await screen.findByText('Clear Do Not Disturb'))
    await waitFor(() => expect(reads).toHaveLength(2))
    reads[1].reject(new Error('untrusted detail'))
    expect(await screen.findByRole('alert')).toHaveTextContent(/clearing.*unconfirmed/i)
    expect(document.body.textContent).not.toContain('untrusted detail')
    expect(apiDelete).toHaveBeenCalledTimes(1)
  }
)

it('accepts a live DND confirmation without a second status request', async () => {
  reads[0].resolve(status)
  vi.mocked(apiDelete).mockImplementationOnce(async () => {
    dnd({ enabled: false })
    return { status: 'ok', enabled: false }
  })
  await fireEvent.click(await screen.findByText('Clear Do Not Disturb'))
  await screen.findByText('Inactive')
  expect(screen.queryByRole('alert')).toBeNull()
  expect(reads).toHaveLength(1)
})

it('keeps a Social timeout uncertain until a matching success without requesting playback', () => {
  socket.message({ type: 'music_auto_play_failed', data: { mode: 'social', reason: 'start_timeout' } })
  const notice = get(socialMusicNotice)
  expect(notice).toMatch(/too long to confirm playback.*before retrying/i)
  socket.message({ type: 'music_auto_played', data: { mode: 'gaming' } })
  expect(get(socialMusicNotice)).toBe(notice)
  socket.message({ type: 'music_auto_played', data: { mode: 'social' } })
  expect(get(socialMusicNotice)).toBe('')
  socket.message({ type: 'music_auto_play_failed', data: { mode: 'social', reason: 'start_timeout' } })
  socket.connection(false)
  socket.connection(true)
  expect(get(socialMusicNotice)).toBe('')
  expect(apiPost).not.toHaveBeenCalled()
})
