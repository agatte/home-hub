import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/svelte'
import Vibe from '../../src/routes/guest/vibe/+page.svelte'
import { refreshGuestState } from '$lib/stores/guest.js'

const key = 'guest-vibe-tuning-v1'
const state = { status: 'ok', manual_override: true, source: 'guest', sonos: { volume: 12 } }
const reply = body => new Response(JSON.stringify(body))
const saved = () => JSON.parse(sessionStorage.getItem(key) ?? 'null')
const posts = () => vi.mocked(fetch).mock.calls.filter(([, o]) => o?.method === 'POST').map(([url]) => url)

beforeEach(() => {
  sessionStorage.setItem(key, JSON.stringify({ activeScene: 'aurora', brightnessLevel: 0 }))
  vi.stubGlobal('fetch', vi.fn(async path => {
    if (path.endsWith('/scenes')) return reply({ scenes: [{ name: 'sunset', display_name: 'Sunset', lights: {} }] })
    if (path.endsWith('/vibes')) return reply({ vibes: [{ name: 'rock', label: 'Rock', available: true }] })
    return reply(state)
  }))
})
afterEach(() => {
  cleanup()
  sessionStorage.removeItem(key)
  vi.unstubAllGlobals()
})

it('preserves restored tuning until a confirmed handback', async () => {
  vi.mocked(fetch).mockResolvedValueOnce(reply({ status: 'ok' }))
  render(Vibe)
  await screen.findByText('Sunset')
  expect(saved().activeScene).toBe('aurora')
  expect(screen.queryByRole('slider')).toBeNull()
  await refreshGuestState()
  await screen.findByRole('slider')
  await fireEvent.click(screen.getByText('Hand it back to the host'))
  await waitFor(() => expect(saved()).toBeNull())
  expect(screen.queryByRole('slider')).toBeNull()
})

it('ignores a stale poll during activation and clears on the next confirmed release', async () => {
  /** @type {PromiseWithResolvers<Response>} */
  const poll = Promise.withResolvers()
  vi.mocked(fetch).mockReturnValueOnce(poll.promise)
  render(Vibe)
  await fireEvent.click(await screen.findByText('Sunset'))
  await screen.findByText('Lights set to sunset')
  poll.resolve(reply({ manual_override: false }))
  await refreshGuestState()
  expect(await screen.findByRole('slider')).toHaveAttribute('aria-valuenow', '0')
  expect(saved().activeScene).toBe('sunset')
  vi.mocked(fetch).mockResolvedValueOnce(reply({ manual_override: false }))
  await refreshGuestState()
  await waitFor(() => expect(saved()).toBeNull())
})

it('distinguishes a refused hold from an uncertain one without retrying either action', async () => {
  render(Vibe)
  const button = await screen.findByText('Sunset')
  vi.mocked(fetch).mockResolvedValueOnce(reply({ status: 'partial', scene: 'Sunset', hold_applied: false }))
  await fireEvent.click(button)
  await screen.findByText(/Lights set to Sunset.*hold was declined/)
  expect(button.closest('button')).toBeDisabled()
  expect(saved()).toBeNull()
  vi.mocked(fetch).mockResolvedValueOnce(reply({ status: 'partial', playlist: 'Hits', hold_applied: null }))
  await fireEvent.click(screen.getByText('Rock'))
  await screen.findByText(/Now playing: Hits.*Could not confirm/)
  expect(posts()).toEqual(['/api/guest/scene/sunset', '/api/guest/vibe/rock'])
})

function pointerFor(card) {
  card.setPointerCapture = vi.fn()
  card.getBoundingClientRect = () => new DOMRect(0, 0, 200, 30)
  return (type, x) => fireEvent(card, Object.assign(new MouseEvent(type, { clientX: x }), { pointerId: 1 }))
}

it('retires scene tuning when the host takes over even if a guest starts music later', async () => {
  render(Vibe)
  await screen.findByRole('slider')
  vi.mocked(fetch).mockResolvedValueOnce(reply({ ...state, source: 'host' }))
  await refreshGuestState()
  await screen.findByText('Manually set')
  expect(saved()).toBeNull()
  vi.mocked(fetch).mockResolvedValueOnce(reply({ playlist: 'Hype', hold_applied: true }))
  await fireEvent.click(screen.getByText('Rock'))
  await screen.findByText('Now playing: Hype')
  await refreshGuestState()
  await screen.findByText(/Set by a guest/)
  expect(screen.queryByText('Reset')).toBeNull()
  expect(screen.queryByRole('slider')).toBeNull()
  expect(posts()).toEqual(['/api/guest/vibe/rock'])
})

it('discards a drag preview when ownership is unconfirmed without forgetting the saved level', async () => {
  render(Vibe)
  const card = await screen.findByRole('slider')
  const pointer = pointerFor(card)
  await pointer('pointerdown', 100)
  await pointer('pointermove', 180)
  expect(card).toHaveAttribute('aria-valuenow', '2')
  vi.mocked(fetch).mockResolvedValueOnce(reply({ manual_override: null }))
  await refreshGuestState()
  await waitFor(() => expect(screen.queryByRole('slider')).toBeNull())
  await refreshGuestState()
  expect(await screen.findByRole('slider')).toHaveAttribute('aria-valuenow', '0')
  expect(saved().brightnessLevel).toBe(0)
  expect(posts()).toEqual([])
})

it('rolls back pointer cancellation but commits a subsequent release once', async () => {
  render(Vibe)
  const card = await screen.findByRole('slider')
  const pointer = pointerFor(card)
  for (const end of ['pointercancel', 'pointerup']) {
    await pointer('pointerdown', 100)
    await pointer('pointermove', 180)
    expect(card).toHaveAttribute('aria-valuenow', '2')
    await pointer(end, 180)
    if (end === 'pointercancel') {
      expect(card).toHaveAttribute('aria-valuenow', '0')
      expect(saved().brightnessLevel).toBe(0)
      expect(posts()).toEqual([])
    }
  }
  await waitFor(() => expect(saved().brightnessLevel).toBe(2))
  expect(posts()).toEqual(['/api/guest/brightness/step/2'])
})

it.each([[[1]], [[]]])('does not claim full brightness on a partial update (%j)', async updated => {
  render(Vibe)
  const slider = await screen.findByRole('slider')
  vi.mocked(fetch).mockResolvedValueOnce(reply({ status: 'partial', failed: [2], updated }))
  await fireEvent.keyDown(slider, { key: 'End' })
  await screen.findByText(/could not be updated on all lights/)
  expect(slider).toHaveAttribute('aria-valuenow', '0')
  expect(saved().brightnessLevel).toBe(0)
  expect(posts()).toEqual(['/api/guest/brightness/step/3'])
})

it.each([[null, false, false], [0, false, false], [3, true, false], [12, true, true],
  [32, false, true], [33, false, false]])('only offers valid volume steps from %s', async (volume, up, down) => {
  vi.mocked(fetch).mockResolvedValueOnce(reply({ ...state, sonos: { volume } }))
  render(Vibe)
  await screen.findByRole('slider')
  expect(screen.getByLabelText('Volume up').hasAttribute('disabled')).toBe(!up)
  expect(screen.getByLabelText('Volume down').hasAttribute('disabled')).toBe(!down)
})
