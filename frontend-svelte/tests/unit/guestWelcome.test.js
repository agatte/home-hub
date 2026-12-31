import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, fireEvent } from '@testing-library/svelte'
import GuestWelcome from '../../src/routes/guest/+page.svelte'
import GuestBar from '../../src/routes/guest/bar/+page.svelte'
import layout from '../../src/routes/guest/+layout@.svelte?raw'
import navigation from '../../src/lib/components/GuestBottomNav.svelte?raw'
import wifi from '../../src/routes/guest/wifi/+page.svelte?raw'
import vibe from '../../src/routes/guest/vibe/+page.svelte?raw'

const key = 'homehub.guest.welcome.v1'
const state = { status: 'ok', sonos: { state: 'disconnected' } }
const reply = body => new Response(JSON.stringify(body))
let api

beforeEach(() => {
  localStorage.clear()
  api = vi.fn(async path => path.endsWith('/scenes')
    ? reply({ scenes: [{ name: 'sunset', display_name: 'Sunset Strip' }, {name: 'extra', display_name: 'Other'}] })
    : reply(state))
  vi.stubGlobal('fetch', api)
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('shows the illustration on the first accepted visit and controls on remount', async () => {
  const first = render(GuestWelcome)
  expect(await screen.findByRole('heading', { name: /In good/ })).toBeInTheDocument()
  for (const [name, path] of [['Connect to Wi-Fi','wifi'],['The bar','bar'],['The plants','plants'],['Skip to lights & music','vibe']]) {
    expect(screen.getByRole('link', { name })).toHaveAttribute('href', '/guest/' + path)
  }
  expect(screen.getByText('Music status unavailable')).toBeInTheDocument()
  expect(screen.getAllByRole('listitem')).toHaveLength(4)
  expect(localStorage.getItem(key)).toBe('1')
  expect(api).toHaveBeenCalledTimes(1)
  expect(document.querySelector('video')).toBeNull()
  first.unmount()
  render(GuestWelcome)
  const scene = await screen.findByRole('button', { name: 'Sunset Strip' })
  expect(screen.queryByText('Other')).toBeNull()
  expect(screen.queryByRole('button', {name:'Play'})).toBeNull()
  expect(screen.getByRole('button', {name:/Play welcome/})).toBeInTheDocument()
  expect(api.mock.calls.some(([,o]) => o.method === 'POST')).toBe(false)
  await fireEvent.click(scene)
  expect(api).toHaveBeenCalledWith('/api/guest/scene/sunset', expect.objectContaining({method:'POST'}))
  expect(await screen.findByText('Lights set to Sunset Strip')).toBeInTheDocument()
  expect(scene).toBeDisabled()
})

it.each([null,'1'])('checks access before trusting a preference (%s)', async seen => {
  if (seen) localStorage.setItem(key, seen)
  api.mockResolvedValueOnce(new Response('', {status:401}))
  render(GuestWelcome)
  expect(await screen.findByText(/Guest access unavailable/)).toBeInTheDocument()
  expect(screen.queryByRole('button')).toBeNull()
  expect(localStorage.getItem(key)).toBe(seen)
  expect(api).toHaveBeenCalledTimes(1)
})

it('waits for a visible first visit', async () => {
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  render(GuestWelcome)
  expect(api).not.toHaveBeenCalled()
  expect(localStorage.getItem(key)).toBeNull()
  hidden.mockReturnValue(false)
  await fireEvent(document, new Event('visibilitychange'))
  await screen.findByText(/Skip to lights/)
  expect(localStorage.getItem(key)).toBe('1')
})

it('works without browser storage', async () => {
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error() })
  render(GuestWelcome)
  expect(await screen.findByText(/Skip to lights/)).toBeInTheDocument()
})

it('shows current music and passes only a deliberate pause to the guest API', async () => {
  localStorage.setItem(key,'1')
  api.mockResolvedValueOnce(reply({status:'ok',sonos:{state:'PLAYING',track:'A & B',artist:'Artist',has_art:true}}))
  render(GuestWelcome)
  await screen.findByText('Artist')
  expect(screen.getByAltText('Album artwork')).toHaveAttribute('src','/api/guest/art?track=A%20%26%20B')
  api.mockResolvedValueOnce(new Response('', {status:401}))
  await fireEvent.click(screen.getByRole('button',{name:'Pause'}))
  expect(api).toHaveBeenCalledWith('/api/guest/sonos/pause', expect.objectContaining({method:'POST'}))
  await screen.findByText(/Guest access unavailable/)
  expect(screen.queryByText('Artist')).toBeNull()
})

it('closes an optional film when the next state check fails', async () => {
  vi.useFakeTimers()
  const pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  const release = vi.spyOn(HTMLMediaElement.prototype, 'load').mockImplementation(() => {})
  render(GuestWelcome)
  await vi.advanceTimersByTimeAsync(1)
  await fireEvent.click(screen.getByRole('button',{name:/Play welcome/}))
  expect(document.querySelector('video')).toHaveAttribute('src','/guest/welcome/welcome.mp4')
  api.mockResolvedValueOnce(new Response('', {status:401}))
  await vi.advanceTimersByTimeAsync(2000)
  expect(document.querySelector('dialog')).toBeNull()
  expect(pause).toHaveBeenCalled()
  expect(release).toHaveBeenCalled()
  expect(screen.getByText(/Guest access unavailable/)).toBeInTheDocument()
})

it('keeps the established guest routes and guarded controls', () => {
  expect(layout).toContain('<GuestBottomNav />')
  for (const href of ['/guest', '/guest/wifi', '/guest/bar', '/guest/plants', '/guest/vibe']) expect(navigation).toContain("href: '" + href + "'")
  expect(navigation).toContain('aria-current=')
  expect(wifi).toContain('<GuestWifiWidget quietAtlas />')
  for (const handler of ['activateScene(scene.name)', 'activateVibe(vibe.name)', 'togglePlayPause', 'skipNext', 'handBack', 'sendToast']) expect(vibe).toContain(handler)
})

it('shows reported guest plant health and the service watering fields', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ plant_summary: { total: 3, healthy: 1, needs_attention: 1, needs_water: 1, overdue: 0, next_watering: { plant: 'Fern', label: 'today' } } }) }))
  const { default: GuestPlants } = await import('../../src/routes/guest/plants/+page.svelte')
  render(GuestPlants)
  expect(await screen.findByText('Fern — today')).toBeInTheDocument()
  expect(screen.getByText('1 thirsty')).toBeInTheDocument()
  vi.unstubAllGlobals()
})

it('does not invent missing guest health and rejects inconsistent counts', async () => {
  const { default: GuestPlants } = await import('../../src/routes/guest/plants/+page.svelte')
  const fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ plant_summary: { total: 2, needs_attention: 0 } }) })
  vi.stubGlobal('fetch', fetcher)
  const view = render(GuestPlants)
  expect(await screen.findByText('—')).toBeInTheDocument()
  view.unmount()
  fetcher.mockResolvedValue({ ok: true, json: async () => ({ plant_summary: { total: 1, needs_water: 0, overdue: 1 } }) })
  render(GuestPlants)
  expect(await screen.findByText('Plant information is unavailable right now.')).toBeInTheDocument()
  vi.unstubAllGlobals()
})

it.each([
  [401, /new invitation/], [403, /new invitation/], [503, /hasn’t provided a report/],
])('gives guests safe plant guidance for %i', async (status, message) => {
  const { default: GuestPlants } = await import('../../src/routes/guest/plants/+page.svelte')
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status, json: async () => ({ detail: 'private' }) }))
  render(GuestPlants)
  expect(await screen.findByRole('status')).toHaveTextContent(message)
  expect(screen.queryByText(/private/)).toBeNull()
})

it('labels old plant totals without presenting old watering advice as current', async () => {
  const { default: GuestPlants } = await import('../../src/routes/guest/plants/+page.svelte')
  const plant_summary = {
    total: 5, healthy: 2, needs_water: 1, overdue: 0,
    next_watering: { plant: 'Fern', label: 'today' }, stale: true,
  }
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ plant_summary }) }))
  render(GuestPlants)
  expect(await screen.findByText('5')).toBeVisible()
  expect(screen.getByText(/Last plant report/)).toBeVisible()
  expect(screen.queryByText(/today|thirsty|healthy/i)).toBeNull()
})

it('labels old bar counts without a fresh suggestion or claim of availability', async () => {
  const bar_summary = { total_bottles: 5, makeable_count: 3, suggested: { name: 'Old pick' }, stale: true }
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ bar_summary }) }))
  render(GuestBar)
  expect(await screen.findByText('5')).toBeVisible()
  expect(screen.getByText(/Last bar report/)).toBeVisible()
  expect(screen.queryByText(/Old pick|drinks you can make/i)).toBeNull()
})

it('renders only valid guest bar counts and boolean party status', async () => {
  const fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ bar_summary: { total_bottles: 0, makeable_count: '5', party_mode: 'false' } }) })
  vi.stubGlobal('fetch', fetcher)
  render(GuestBar)
  expect(await screen.findByText('0')).toBeInTheDocument()
  expect(screen.getByText('—')).toBeInTheDocument()
  expect(screen.queryByText('Party mode')).toBeNull()
})

it('keeps the cooldown and reports the lights separately from a refused hold', async () => {
  localStorage.setItem(key, '1')
  render(GuestWelcome)
  const button = await screen.findByRole('button', { name: 'Sunset Strip' })
  api.mockResolvedValueOnce(reply({ status: 'partial', hold_applied: false }))
  await fireEvent.click(button)
  await screen.findByText(/Lights set to Sunset Strip.*hold was declined/)
  expect(button).toBeDisabled()
  expect(api.mock.calls.filter(([, o]) => o.method === 'POST')).toHaveLength(1)
})
