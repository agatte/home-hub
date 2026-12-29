import { afterEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/svelte'
import { connected } from '$lib/stores/connection.js'
import LightingExperience from '$lib/components/QuietAtlasLightingExperience.svelte'

const api = vi.hoisted(() => ({ apiGet: vi.fn(), apiPost: vi.fn() }))
vi.mock('$lib/api.js', () => api)
const preset = { source: 'preset', id: 'tea', name: 'Tea time', category: 'cozy' }
const native = { source: 'bridge', id: 'dawn', name: 'Morning mist' }
const saved = { source: 'custom', id: 'custom_3', name: 'Reading' }
const inventory = ms => ({ scenes: [preset, native, saved], hue_valid_for_ms: ms })

function sceneButton(heading) {
  const button = heading.closest('article')?.querySelector('button.scene-review')
  if (!(button instanceof HTMLButtonElement)) throw new Error('Scene has no review button')
  return button
}

const originalScroll = HTMLElement.prototype.scrollIntoView
function open(functional = false) {
  vi.useFakeTimers()
  // jsdom has no layout or native scrolling.
  HTMLElement.prototype.scrollIntoView = vi.fn()
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => [] })))
  connected.set(true)
  return render(LightingExperience, { routeIntent: 'scenes', functional })
}

afterEach(() => {
  HTMLElement.prototype.scrollIntoView = originalScroll
  connected.set(false)
  expect(api.apiPost).not.toHaveBeenCalled()
  vi.resetAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('removes expired Hue scenes and their review without hiding custom scenes or presets', async () => {
  api.apiGet.mockResolvedValueOnce(inventory(1000))
  const { unmount } = open()
  await vi.advanceTimersByTimeAsync(0)
  const hue = screen.getByRole('heading', { name: native.name })
  await fireEvent.click(sceneButton(hue))
  expect(screen.getByText(/A Hue bridge scene/)).toBeTruthy()
  await vi.advanceTimersByTimeAsync(999)
  expect(hue.isConnected).toBe(true)
  await vi.advanceTimersByTimeAsync(1)
  expect(screen.queryByRole('heading', { name: native.name })).toBeNull()
  expect(screen.queryByText(/A Hue bridge scene/)).toBeNull()
  expect(screen.getByText('Tea time')).toBeTruthy()
  expect(screen.getByText('Reading')).toBeTruthy()
  expect(api.apiGet).toHaveBeenCalledTimes(1)
  expect(screen.getByRole('button', { name: 'Refresh Hue scenes' })).toBeTruthy()
  unmount()
})

it('distinguishes an offline bridge from a successful empty response and can recover', async () => {
  api.apiGet.mockResolvedValueOnce({ scenes: [preset, saved], hue_valid_for_ms: 0 })
    .mockResolvedValueOnce({ scenes: [preset, saved], hue_valid_for_ms: 300000 })
  const { unmount } = open()
  await vi.advanceTimersByTimeAsync(1)
  await fireEvent.click(screen.getByRole('button', { name: 'Hue' }))
  expect(screen.getByText(/Hue scenes are unavailable/)).toBeTruthy()
  expect(screen.queryByText('No scenes match this selection.')).toBeNull()
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh Hue scenes' }))
  await vi.advanceTimersByTimeAsync(1)
  expect(screen.getByText('No Hue scenes for these lights.')).toBeTruthy()
  expect(screen.queryByText(/Hue scenes are unavailable/)).toBeNull()
  expect(api.apiGet.mock.calls).toEqual([['/api/scenes'], ['/api/scenes?refresh_hue=true']])
  unmount()
})

it('counts time in flight and never borrows the previous connection’s expiration', async () => {
  api.apiGet.mockImplementationOnce(() => new Promise(resolve => setTimeout(() => resolve(inventory(500)), 600)))
    .mockResolvedValueOnce(inventory(1500))
  const { unmount } = open()
  await vi.advanceTimersByTimeAsync(600)
  expect(screen.queryByText(native.name)).toBeNull()
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh Hue scenes' }))
  await vi.advanceTimersByTimeAsync(400)
  expect(screen.getByRole('heading', { name: native.name })).toBeTruthy()
  connected.set(false)
  api.apiGet.mockResolvedValueOnce(inventory(4000))
  connected.set(true)
  await vi.advanceTimersByTimeAsync(1500)
  expect(screen.getByRole('heading', { name: native.name })).toBeTruthy()
  await vi.advanceTimersByTimeAsync(2500)
  expect(screen.queryByText(native.name)).toBeNull()
  unmount()
})

const actions = [['Apply scene', 'activate'], ['Try for 30 seconds', 'try']]

async function beginReview(row, button) {
  /** @type {(value: unknown) => void} */
  let finish = () => { throw new Error('Missing review request') }
  const pending = new Promise(resolve => { finish = resolve })
  let initial = true
  api.apiGet.mockImplementation(async path => {
    if (path === '/api/scenes/effects') return { available: true, effects: [] }
    if (initial) {
      initial = false
      return inventory(1000)
    }
    return pending
  })
  api.apiPost.mockResolvedValue({ status: 'ok', revert_after: 30, snapshot_id: 'saved' })
  const { unmount } = open(true)
  await vi.advanceTimersByTimeAsync(1)
  const heading = screen.getByRole('heading', { name: row.name })
  await fireEvent.click(sceneButton(heading))
  await fireEvent.click(screen.getByRole('button', { name: button }))
  return { unmount, finish }
}

it.each(actions)('%s keeps the exact preset or custom review through an unrelated Hue expiry', async (button, suffix) => {
  for (const local of [preset, saved]) {
    const { unmount, finish } = await beginReview(local, button)
    await vi.advanceTimersByTimeAsync(1000)
    finish(inventory(300000))
    await vi.advanceTimersByTimeAsync(1)
    expect(api.apiPost).toHaveBeenCalledExactlyOnceWith(`/api/scenes/${local.id}/${suffix}`, {})
    api.apiPost.mockClear()
    unmount()
  }
})

it.each(actions)('%s cancels an expired Hue review with no lingering checking message', async button => {
  const { unmount, finish } = await beginReview(native, button)
  await vi.advanceTimersByTimeAsync(1000)
  finish(inventory(300000))
  await vi.advanceTimersByTimeAsync(1)
  expect(screen.queryByText(/Checking scene/)).toBeNull()
  expect(screen.queryByRole('heading', { name: native.name })).toBeNull()
  unmount()
})

it.each(actions)('%s rechecks Hue at the bridge and drops a renamed choice', async button => {
  const { unmount, finish } = await beginReview(native, button)
  finish({ scenes: [{ ...native, name: 'Renamed' }], hue_valid_for_ms: 300000 })
  await vi.advanceTimersByTimeAsync(1)
  expect(api.apiGet).toHaveBeenCalledWith('/api/scenes?refresh_hue=true')
  expect(screen.queryByRole('heading', { name: native.name })).toBeNull()
  expect(screen.getByRole('button', { name: 'Refresh Hue scenes' })).toBeTruthy()
  unmount()
})

it.each(actions)('%s honors a confirmed Hue choice once before expiry', async (button, suffix) => {
  const { unmount, finish } = await beginReview(native, button)
  finish(inventory(300000))
  await vi.advanceTimersByTimeAsync(1)
  expect(api.apiPost).toHaveBeenCalledExactlyOnceWith(`/api/scenes/${native.id}/${suffix}`, {})
  api.apiPost.mockClear()
  unmount()
})
