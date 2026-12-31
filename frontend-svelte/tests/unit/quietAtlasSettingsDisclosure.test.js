import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/svelte'
import { get } from 'svelte/store'
import AudioSection from '../../src/routes/settings/sections/AudioSection.svelte'
import { ambient } from '../../src/lib/stores/ambient.js'
import SettingsRail from '../../src/lib/components/settings/SettingsRail.svelte'
import OverviewSection from '../../src/routes/settings/sections/OverviewSection.svelte'
import { connected, deviceStatus } from '../../src/lib/stores/connection.js'
import { apiGet, apiPost } from '../../src/lib/api.js'
import ErrorToast from '../../src/lib/components/ErrorToast.svelte'
import { errors } from '../../src/lib/stores/errors.js'
import ScheduleSection from '../../src/routes/settings/sections/ScheduleSection.svelte'
import RoutineCard from '../../src/lib/components/RoutineCard.svelte'

vi.mock('../../src/lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn() }))
const sections = [
  { id: 'overview', label: 'Overview', group: 'Systems & access', hint: 'Connections' },
  { id: 'automation', label: 'Automation', group: 'How HomeHub behaves', hint: 'Detection' },
  { id: 'audio', label: 'Audio', group: 'Listening & experiences', hint: 'Speaker preferences' },
]
beforeEach(() => {
  vi.clearAllMocks()
  connected.set(false)
  deviceStatus.set({ hue: false, sonos: false })
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
    ok: true, json: async () => ({ status: 'healthy', build_id: 'test', devices: { hue_bridge: true, sonos: true, pihole: true } }),
  }))
  vi.mocked(apiPost).mockResolvedValue({ status: 'ok' })
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

it('opens sections from the index, exposes the direct parent and follows restored URL state', async () => {
  const onSelect = vi.fn()
  const { rerender } = render(SettingsRail, { sections, activeId: 'overview', indexView: true, indexHref: '/settings?source=kiosk', onSelect })
  const nav = screen.getByRole('navigation', { name: 'Settings sections' })
  expect(screen.queryByRole('link', { name: 'Back to Settings sections' })).not.toBeInTheDocument()
  expect(within(nav).getByText('How HomeHub behaves')).toBeInTheDocument()
  expect(within(nav).getByRole('button', { name: /Overview/ })).not.toHaveAttribute('aria-current')
  expect(onSelect).not.toHaveBeenCalled()
  await fireEvent.click(within(nav).getByRole('button', { name: /Overview/ }))
  expect(onSelect).toHaveBeenCalledExactlyOnceWith('overview')
  await rerender({ activeId: 'overview', indexView: false })
  expect(screen.getByRole('link', { name: 'Back to Settings sections' })).toHaveAttribute('href', '/settings?source=kiosk')
  expect(within(nav).getByRole('button', { name: /Overview/ })).toHaveAttribute('aria-current', 'page')
  await fireEvent.click(within(nav).getByRole('button', { name: /Overview/ }))
  expect(onSelect).toHaveBeenCalledTimes(1)
  await rerender({ activeId: 'automation', indexView: false })
  expect(screen.getByRole('link', { name: 'Back to Settings sections' })).toHaveTextContent('Automation')
  await rerender({ activeId: 'overview', indexView: true })
  expect(screen.queryByRole('link', { name: 'Back to Settings sections' })).not.toBeInTheDocument()
  expect(within(nav).getByRole('button', { name: /Overview/ })).not.toHaveAttribute('aria-current')
})

it.each(['Test speaker', 'Send test'].flatMap(label =>
  ['wide Back', 'narrow Back', 'collapsed Diagnostics', 'unmount'].map(view => ({ label, view }))
))('shows one $label failure after $view', async ({ label, view }) => {
  vi.useFakeTimers()
  const viewport = Object.assign(new EventTarget(), { matches: view === 'narrow Back' })
  vi.stubGlobal('matchMedia', vi.fn(() => viewport))
  /** @type {typeof import('../../src/lib/api.js')} */
  const api = await vi.importActual('../../src/lib/api.js')
  vi.mocked(apiPost).mockImplementationOnce(api.apiPost)
  render(ErrorToast)
  const { rerender, unmount } = render(OverviewSection)
  await fireEvent.click(screen.getByText('Diagnostics'))
  const pending = Promise.withResolvers()
  vi.mocked(fetch).mockReturnValueOnce(pending.promise)
  await fireEvent.click(screen.getByText(label))
  if (view === 'unmount') unmount()
  else if (view === 'collapsed Diagnostics') await fireEvent.click(screen.getByText('Diagnostics'))
  else await rerender({ indexView: true })

  pending.resolve(new Response('private', { status: 503 }))
  await vi.advanceTimersByTimeAsync(0)
  expect(matchMedia).toHaveBeenCalledWith('(max-width: 1120px)')
  const warning = screen.getByText(/503/)
  expect(warning.closest(view === 'wide Back' ? '.diagnostics[open]' : '.error-toast')).not.toBeNull()
  expect(warning).toBeVisible()
  expect(document.body.textContent).not.toContain('private')
  expect(apiPost).toHaveBeenCalledTimes(1)
  await vi.advanceTimersByTimeAsync(5000)
  expect(get(errors)).toHaveLength(0)
})

it('keeps diagnostic actions behind a disclosure and never sends merely by opening it', async () => {
  const { container } = render(OverviewSection)
  const details = container.querySelector('details.diagnostics')
  if (!details) throw new Error('Missing diagnostics')
  expect(details).not.toHaveAttribute('open')
  expect(apiPost).not.toHaveBeenCalled()
  const summary = details.querySelector('summary')
  if (!summary) throw new Error('Missing diagnostic summary')
  await fireEvent.click(summary)
  expect(details).toHaveAttribute('open')
  expect(apiPost).not.toHaveBeenCalled()
  await fireEvent.click(screen.getByRole('button', { name: 'Test speaker' }))
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/sonos/tts', { text: 'This is a HomeHub speaker test.', volume: 10 })
})

it('describes Sonos playback and keeps the General preference on its existing key', async () => {
  const initial = get(ambient)
  try {
    const sound = { filename: 'rain.mp3', label: 'Rain' }
    ambient.set({ ...initial, available_sounds: [sound], sound: sound.filename, playing: true })
    render(AudioSection)
    expect(screen.getByText(/ambient sounds and volume levels for Sonos/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Pause ambient sound' })).toBeInTheDocument()
    expect(screen.getByText(/playback unconfirmed/i)).toBeInTheDocument()
    expect(screen.queryByText(/Browser ambient|both surfaces|Now playing|\bIdle\b/i)).not.toBeInTheDocument()
    ambient.update(state => ({ ...state, sonos_ambient_active: true }))
    expect(await screen.findByText(/Now playing on Sonos/)).toBeInTheDocument()
    expect(apiPost).not.toHaveBeenCalled()
    const row = screen.getByText('General').closest('.ambient-mode-row')
    if (!(row instanceof HTMLElement)) throw new Error('Missing General audio preference')
    await fireEvent.click(within(row).getByRole('checkbox', { name: 'General auto-play' }))
    expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/ambient/config', { mode_auto_play: { idle: true } })
  } finally {
    ambient.set(initial)
  }
})

function connectionRow(label) {
  const row = screen.getByText(label, { exact: true }).closest('.settings-row')
  if (!(row instanceof HTMLElement)) throw new Error(`Missing connection row: ${label}`)
  return within(row)
}

it('separates reachable backend and healthy devices from a disconnected browser socket', async () => {
  render(OverviewSection)
  await waitFor(() => expect(connectionRow('Server').getByText('Reachable')).toBeInTheDocument())
  expect(connectionRow('Live updates').getByText('Disconnected')).toBeInTheDocument()
  expect(connectionRow('Hue Bridge').getByText('Connected')).toBeInTheDocument()
  expect(connectionRow('Sonos Era 100').getByText('Connected')).toBeInTheDocument()
  expect(connectionRow('Pi-hole').getByText('Connected')).toBeInTheDocument()
  expect(apiPost).not.toHaveBeenCalled()
})

it('uses explicit negative health evidence and never stale positive socket flags', async () => {
  connected.set(true)
  deviceStatus.set({ hue: true, sonos: true })
  vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({
    status: 'degraded', devices: { hue_bridge: false },
  })))
  render(OverviewSection)
  await waitFor(() => expect(connectionRow('Server').getByText('Degraded')).toBeInTheDocument())
  expect(connectionRow('Live updates').getByText('Connected')).toBeInTheDocument()
  expect(connectionRow('Hue Bridge').getByText('Offline')).toHaveClass('offline')
  expect(connectionRow('Sonos Era 100').getByText('Unknown')).not.toHaveClass('offline')
  expect(connectionRow('Pi-hole').getByText('Unknown')).not.toHaveClass('offline')
})

it('invalidates a previous health snapshot on resume and recovers with fresh evidence', async () => {
  render(OverviewSection)
  await waitFor(() => expect(connectionRow('Hue Bridge').getByText('Connected')).toBeInTheDocument())
  vi.mocked(fetch).mockRejectedValueOnce(new Error('network'))
  await fireEvent(document, new Event('visibilitychange'))
  await waitFor(() => expect(connectionRow('Server').getByText('Unverified')).toBeInTheDocument())
  expect(connectionRow('Hue Bridge').getByText('Unknown')).toBeInTheDocument()
  expect(connectionRow('Sonos Era 100').getByText('Unknown')).toBeInTheDocument()
  await fireEvent(document, new Event('visibilitychange'))
  await waitFor(() => expect(connectionRow('Server').getByText('Reachable')).toBeInTheDocument())
  expect(connectionRow('Hue Bridge').getByText('Connected')).toBeInTheDocument()
})

it('refreshes immediately, keeps keyboard focus and shares the scheduled health request', async () => {
  vi.useFakeTimers()
  const start = new Date('2026-12-12T14:00:00Z')
  vi.setSystemTime(start)
  render(OverviewSection)
  const refresh = screen.getByRole('button', { name: 'Refresh connections' })
  const status = screen.getByRole('status')
  expect(refresh).toHaveAttribute('aria-disabled', 'true')
  expect(status).toHaveTextContent('Checking connections')
  expect(status.querySelector('time')).toBeNull()
  await vi.advanceTimersByTimeAsync(0)
  expect(status).toHaveTextContent('Last successful check')
  expect(status).toHaveTextContent(start.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' }))
  expect(status.querySelector('time')).toHaveAttribute('datetime', start.toISOString())

  await vi.advanceTimersByTimeAsync(29000)
  vi.mocked(fetch).mockImplementationOnce(() => new Promise(() => {}))
  refresh.focus()
  await fireEvent.click(refresh)
  expect(fetch).toHaveBeenCalledTimes(2)
  expect(fetch).toHaveBeenLastCalledWith('/health', {
    credentials: 'same-origin', cache: 'no-store', signal: expect.any(AbortSignal),
  })
  expect(refresh).toHaveFocus()
  expect(refresh).toHaveAttribute('aria-disabled', 'true')
  expect(status).toHaveTextContent('Checking connections')
  expect(status).toHaveTextContent('Previous successful check')
  expect(connectionRow('Hue Bridge').getByText('Unknown')).not.toHaveClass('ok')
  await fireEvent.click(refresh)
  await vi.advanceTimersByTimeAsync(1000)
  expect(fetch).toHaveBeenCalledTimes(2)

  const signal = vi.mocked(fetch).mock.lastCall?.[1]?.signal
  if (!signal) throw new Error('Missing health request abort signal')
  await vi.advanceTimersByTimeAsync(6999)
  expect(signal.aborted).toBe(false)
  await vi.advanceTimersByTimeAsync(1)
  expect(signal.aborted).toBe(true)
  expect(connectionRow('Server').getByText('Unverified')).not.toHaveClass('ok')
  expect(status).toHaveTextContent('Connection check unverified')
  expect(status.querySelector('time')).toHaveAttribute('datetime', start.toISOString())
  expect(refresh).toHaveAttribute('aria-disabled', 'false')

  await vi.advanceTimersByTimeAsync(23000)
  expect(fetch).toHaveBeenCalledTimes(3)
  expect(status).toHaveTextContent('Last successful check')
  expect(status.querySelector('time')).toHaveAttribute('datetime', new Date(Date.now()).toISOString())
  expect(connectionRow('Server').getByText('Reachable')).toHaveClass('ok')
  expect(apiPost).not.toHaveBeenCalled()
})

it('keeps only historical freshness while hidden or after an invalid read, even if the aborted read resolves', async () => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-12T14:00:00Z'))
  const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  render(OverviewSection)
  await vi.advanceTimersByTimeAsync(0)
  const refresh = screen.getByRole('button', { name: 'Refresh connections' })
  const status = screen.getByRole('status')
  const observedAt = new Date(Date.now()).toISOString()
  /** @type {((response: Response) => void) | undefined} */
  let resolveAborted
  vi.mocked(fetch).mockImplementationOnce(() => new Promise(resolve => { resolveAborted = resolve }))
  await fireEvent.click(refresh)
  const signal = vi.mocked(fetch).mock.lastCall?.[1]?.signal
  if (!signal) throw new Error('Missing health request abort signal')

  visibility.mockReturnValue('hidden')
  await fireEvent(document, new Event('visibilitychange'))
  expect(signal.aborted).toBe(true)
  await fireEvent.click(refresh)
  await vi.advanceTimersByTimeAsync(30000)
  expect(fetch).toHaveBeenCalledTimes(2)
  expect(status).toHaveTextContent('Previous successful check')
  expect(connectionRow('Server').getByText('Unverified')).not.toHaveClass('ok')

  visibility.mockReturnValue('visible')
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ status: 'invalid' })))
  await fireEvent(document, new Event('visibilitychange'))
  if (!resolveAborted) throw new Error('Missing pending health request')
  resolveAborted(new Response(JSON.stringify({ status: 'healthy', devices: { hue_bridge: true } })))
  await vi.advanceTimersByTimeAsync(0)
  expect(fetch).toHaveBeenCalledTimes(3)
  expect(status).toHaveTextContent('Connection check unverified')
  expect(status).toHaveTextContent('Previous successful check')
  expect(status.querySelector('time')).toHaveAttribute('datetime', observedAt)
  expect(connectionRow('Hue Bridge').getByText('Unknown')).not.toHaveClass('ok')
  expect(apiPost).not.toHaveBeenCalled()
})

it('suspends hidden index checks, then refreshes on Overview, Back and resize without resetting controls', async () => {
  vi.useFakeTimers()
  const narrow = Object.assign(new EventTarget(), { matches: true })
  const off = vi.spyOn(narrow, 'removeEventListener')
  vi.stubGlobal('matchMedia', vi.fn(() => narrow))
  const { rerender, unmount } = render(OverviewSection, { indexView: true })
  await vi.advanceTimersByTimeAsync(300000)
  expect(fetch).not.toHaveBeenCalled()
  expect(matchMedia).toHaveBeenCalledWith('(max-width: 1120px)')

  // Opening just before the old tick should start a fresh 30-second cadence.
  await vi.advanceTimersByTimeAsync(29999)
  await rerender({ indexView: false })
  expect(fetch).toHaveBeenCalledTimes(1)
  await vi.advanceTimersByTimeAsync(1)
  expect(fetch).toHaveBeenCalledTimes(1)
  const action = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(action.promise)
  await fireEvent.click(screen.getByText('Diagnostics'))
  const test = screen.getByRole('button', { name: 'Test speaker' })
  await fireEvent.click(test)

  const late = Promise.withResolvers()
  vi.mocked(fetch).mockReturnValueOnce(late.promise)
  await vi.advanceTimersByTimeAsync(29999)
  expect(fetch).toHaveBeenCalledTimes(2)
  const signal = vi.mocked(fetch).mock.lastCall?.[1]?.signal
  await rerender({ indexView: true })
  expect(signal?.aborted).toBe(true)
  expect(connectionRow('Hue Bridge').getByText('Unknown')).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(30000)
  expect(fetch).toHaveBeenCalledTimes(2)

  narrow.matches = false
  narrow.dispatchEvent(new Event('change'))
  await vi.advanceTimersByTimeAsync(0)
  expect(fetch).toHaveBeenCalledTimes(3)
  late.resolve(new Response(JSON.stringify({ status: 'degraded' })))
  await vi.advanceTimersByTimeAsync(0)
  expect(connectionRow('Server').getByText('Reachable')).toBeInTheDocument()
  expect(test).toBeDisabled()
  action.resolve({ status: 'ok' })
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText('Sonos accepted the announcement. Check that you heard it.')).toBeInTheDocument()
  expect(apiPost).toHaveBeenCalledTimes(1)

  narrow.matches = true
  narrow.dispatchEvent(new Event('change'))
  await vi.advanceTimersByTimeAsync(30000)
  expect(fetch).toHaveBeenCalledTimes(3)
  unmount()
  expect(off).toHaveBeenCalledWith('change', expect.any(Function))
})

it.each([
  { support: 'missing', media: undefined },
  { support: 'partial', media: () => ({ matches: true }) },
])('keeps index polling with $support matchMedia support and respects hidden tabs', async ({ media }) => {
  vi.useFakeTimers()
  vi.stubGlobal('matchMedia', media)
  const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  render(OverviewSection, { indexView: true })
  await vi.advanceTimersByTimeAsync(300000)
  expect(fetch).toHaveBeenCalledTimes(11)
  visibility.mockReturnValue('hidden')
  await fireEvent(document, new Event('visibilitychange'))
  await vi.advanceTimersByTimeAsync(30000)
  expect(fetch).toHaveBeenCalledTimes(11)
})

it('aborts a pending health read when the section is unmounted', async () => {
  vi.mocked(fetch).mockImplementation(() => new Promise(() => {}))
  const { unmount } = render(OverviewSection)
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1))
  const signal = vi.mocked(fetch).mock.calls[0]?.[1]?.signal
  if (!signal) throw new Error('Missing health request abort signal')
  expect(signal.aborted).toBe(false)
  unmount()
  expect(signal.aborted).toBe(true)
})

it.each([{ status: 'error' }, {}])('requires a positive TTS result from Sonos (%j)', async result => {
  vi.mocked(apiPost).mockResolvedValueOnce(result)
  render(OverviewSection)
  await fireEvent.click(screen.getByText('Diagnostics'))
  await fireEvent.click(screen.getByRole('button', { name: 'Test speaker' }))
  expect(await screen.findByText('Sonos did not confirm speech. Check the speaker connection and volume.')).toBeInTheDocument()
  expect(screen.queryByText('Sonos accepted the announcement. Check that you heard it.')).not.toBeInTheDocument()
  expect(apiPost).toHaveBeenCalledTimes(1)
})

function morningSettings(rampMinutes = 60) {
  const weekday = {
    wake_hour: 5, wake_brightness: 40, ramp_start_hour: 6, ramp_duration_minutes: rampMinutes,
    evening_start_hour: 18, winddown_start_hour: 21, late_night_start_hour: 23,
  }
  const schedule = { weekday, weekend: { ...weekday, wake_hour: 8, ramp_start_hour: 8 } }
  const morning = { name: 'morning_routine', time: '06:40', enabled: false, weekdays: [0,1,2,3,4], volume: 0 }
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === '/api/routines') return { routines: [morning] }
    if (path === '/api/automation/schedule?require_live=true') return schedule
    throw new Error('Unexpected request')
  })
  return schedule
}

it('keeps zero volume and rejects an empty wake time before saving a complete midnight time', async () => {
  morningSettings()
  render(ScheduleSection)
  const input = await screen.findByLabelText('Morning routine time')
  await fireEvent.change(input, { target: { value: '' } })
  expect(input).toHaveValue('06:40')
  expect(apiPost).not.toHaveBeenCalled()
  expect(screen.getByText('Choose a complete morning routine time.')).toBeVisible()
  expect(screen.getByRole('slider')).toHaveValue('0')
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  await fireEvent.change(input, { target: { value: '00:15' } })
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/routines/morning/config', { hour: 0, minute: 15 })
  expect(input).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Morning routine enabled' })).toBeDisabled()
  expect(screen.getByRole('slider')).toBeDisabled()
  pending.resolve({ status: 'ok', config: { hour: 0, minute: 15, volume: 0, enabled: false } })
  await waitFor(() => expect(input).toHaveValue('00:15'))
  expect(input).toBeEnabled()
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'error' })
  vi.mocked(apiGet).mockResolvedValueOnce({ routines: [
    { name: 'morning_routine', enabled: false, time: '00:15', volume: 0 },
  ] })
  await fireEvent.change(input, { target: { value: '08:15' } })
  expect(await screen.findByText(/Morning routine save unconfirmed/)).toBeVisible()
  expect(input).toHaveValue('00:15')
})

it('keeps lighting hours ordered and excludes rejected weekday edits from a weekend save', async () => {
  const schedule = morningSettings()
  render(ScheduleSection)
  const wake = await screen.findByLabelText('weekday wake-up time')
  await fireEvent.change(wake, { target: { value: '07:30' } })
  expect(screen.getByText(/Choose a whole hour/)).toBeVisible()
  await fireEvent.change(wake, { target: { value: '07:00' } })
  expect(screen.getByText(/Ramp start must/)).toBeVisible()
  expect(wake).toHaveValue('05:00')
  await fireEvent.change(screen.getByLabelText('weekday ramp start time'), { target: { value: '18:00' } })
  expect(screen.getByText(/Ramp start must be before evening/)).toBeVisible()
  await fireEvent.change(screen.getByLabelText('weekday wind-down start time'), { target: { value: '18:00' } })
  expect(screen.getByText(/Wind-down must follow/)).toBeVisible()
  await fireEvent.click(screen.getByRole('tab', { name: 'Weekends' }))
  expect(screen.queryByText(/Wind-down must follow/)).not.toBeInTheDocument()
  await fireEvent.click(screen.getByRole('tab', { name: 'Weekdays' }))
  expect(apiPost).not.toHaveBeenCalled()

  const ramp = screen.getByLabelText('weekday ramp start time')
  const changed = { ...schedule, weekday: { ...schedule.weekday, ramp_start_hour: 7 } }
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config: changed })
  await fireEvent.change(ramp, { target: { value: '07:00' } })
  await waitFor(() => expect(ramp).toHaveValue('07:00'))
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/automation/schedule/weekday', { ramp_start_hour: 7 })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('Rejected'))
  await fireEvent.change(wake, { target: { value: '07:00' } })
  expect(await screen.findByText(/Light schedule save unconfirmed/)).toBeVisible()
  expect(wake).toHaveValue('05:00')
  await fireEvent.click(screen.getByRole('tab', { name: 'Weekends' }))
  expect(screen.queryByText(/Light schedule save unconfirmed/)).not.toBeInTheDocument()
  vi.mocked(apiPost).mockResolvedValueOnce({
    status: 'ok', config: {
      weekday: { ...changed.weekday, wake_hour: 7 },
      weekend: { ...changed.weekend, evening_start_hour: 17 },
    },
  })
  await fireEvent.change(screen.getByLabelText('weekend evening start time'), { target: { value: '17:00' } })
  expect(apiPost).toHaveBeenLastCalledWith('/api/automation/schedule/weekend', { evening_start_hour: 17 })
  await fireEvent.click(screen.getByRole('tab', { name: 'Weekdays' }))
  expect(screen.getByLabelText('weekday wake-up time')).toHaveValue('07:00')
})

it('steps a custom ramp in either direction and keeps a pending save on its own day', async () => {
  const schedule = morningSettings(45)
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  render(ScheduleSection)
  const shorter = await screen.findByTitle('Shorten morning ramp')
  const longer = screen.getByTitle('Lengthen morning ramp')
  const weekends = screen.getByRole('tab', { name: 'Weekends' })
  expect(screen.getByText('45m')).toBeVisible()
  expect(apiPost).not.toHaveBeenCalled()
  await fireEvent.click(longer)
  expect(longer).toBeDisabled()
  expect(shorter).toBeDisabled()
  expect(weekends).toBeDisabled()
  await fireEvent.click(shorter)
  await fireEvent.click(weekends)
  expect(weekends).toHaveAttribute('aria-selected', 'false')
  expect(screen.getByText('45m')).toBeVisible()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/automation/schedule/weekday', { ramp_duration_minutes: 60 })

  const changed = { ...schedule, weekday: { ...schedule.weekday, ramp_duration_minutes: 60 } }
  pending.resolve({ status: 'ok', config: changed })
  expect(await screen.findByText('60m')).toBeVisible()
  expect(screen.getByText('Light schedule saved.')).toBeVisible()
  await fireEvent.click(weekends)
  expect(screen.queryByText('Light schedule saved.')).not.toBeInTheDocument()
  expect(screen.getByText('45m')).toBeVisible()
  vi.mocked(apiPost).mockResolvedValueOnce({
    status: 'ok', config: { ...changed, weekend: { ...changed.weekend, ramp_duration_minutes: 30 } },
  })
  await fireEvent.click(shorter)
  expect(apiPost).toHaveBeenLastCalledWith('/api/automation/schedule/weekend', { ramp_duration_minutes: 30 })
  expect(await screen.findByText('30m')).toBeVisible()
  expect(shorter).toBeDisabled()
  await fireEvent.click(screen.getByRole('tab', { name: 'Weekdays' }))
  expect(screen.getByText('60m')).toBeVisible()
  expect(shorter).toBeEnabled()
  expect(apiPost).toHaveBeenCalledTimes(2)
})

it.each([[10, 30], [30, 60], [120, 90], [240, 120]])(
  'offers only the inward step from %i to %i minutes at the preset and API limits',
  async (from, to) => {
    morningSettings(from)
    render(ScheduleSection)
    const shorter = await screen.findByTitle('Shorten morning ramp')
    const longer = screen.getByTitle('Lengthen morning ramp')
    const inward = from < to ? longer : shorter
    expect(from < to ? shorter : longer).toBeDisabled()
    vi.mocked(apiPost).mockRejectedValueOnce(new Error('Rejected'))
    await fireEvent.click(inward)
    expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/automation/schedule/weekday', { ramp_duration_minutes: to })
    expect(await screen.findByText(/Light schedule save unconfirmed/)).toBeVisible()
    expect(screen.getByText(`${from}m`)).toBeVisible()
    expect(inward).toBeEnabled()
  },
)

it('displays a partial routine result without retrying either effect and accepts only confirmed toggles', async () => {
  morningSettings()
  render(RoutineCard)
  const test = await screen.findByRole('button', { name: 'Test' })
  const toggle = screen.getByRole('button', { name: 'OFF' })
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  await fireEvent.click(test)
  expect(test).toBeDisabled()
  expect(toggle).toBeDisabled()
  pending.resolve({ status: 'partial_failure' })
  expect(await screen.findByText(/routine did not fully complete/)).toBeVisible()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/routines/morning/test')
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'error', enabled: true })
  await fireEvent.click(toggle)
  expect(await screen.findByText(/Change unconfirmed/)).toBeVisible()
  expect(toggle).toHaveTextContent('OFF')
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config: { enabled: true }, routine: {
    name: 'morning_routine', time: '00:15', weekdays: [0,1,2,3,4],
    enabled: true, next_run: '2026-12-01T00:15:00-05:00',
  } })
  await fireEvent.click(toggle)
  expect(await screen.findByText(/Reported next run: Dec 1, 2026/)).toBeVisible()
  expect(apiPost).toHaveBeenLastCalledWith('/api/routines/morning/config', { enabled: true })
  expect(screen.getByText(/00:15 Indianapolis time/)).toBeVisible()
  expect(toggle).toHaveTextContent('ON')
  expect(apiPost).toHaveBeenCalledTimes(3)
})

it('preserves a newer time on another tab when only the volume changes', async () => {
  morningSettings()
  render(ScheduleSection)
  const slider = await screen.findByRole('slider')
  vi.mocked(apiPost).mockResolvedValueOnce({
    status: 'ok', config: { hour: 0, minute: 15, volume: 25, enabled: true },
  })
  await fireEvent.input(slider, { target: { value: '25' } })
  expect(apiPost).not.toHaveBeenCalled()
  await fireEvent.change(slider, { target: { value: '25' } })
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/routines/morning/config', { volume: 25 })
  await waitFor(() => expect(screen.getByLabelText('Morning routine time')).toHaveValue('00:15'))
  expect(screen.getByRole('button', { name: 'Morning routine enabled' })).toHaveAttribute('aria-pressed', 'true')
})

it('rereads an ambiguous toggle and hides controls if the saved state becomes unknown', async () => {
  morningSettings()
  render(RoutineCard)
  const toggle = await screen.findByRole('button', { name: 'OFF' })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('lost response'))
  vi.mocked(apiGet).mockResolvedValueOnce({ routines: [
    { name: 'morning_routine', enabled: true, time: '07:27', weekdays: [0] },
  ] })
  await fireEvent.click(toggle)
  expect(await screen.findByRole('button', { name: 'ON' })).toBeEnabled()
  expect(screen.getByText(/07:27 Indianapolis time/)).toBeVisible()
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('lost response'))
  vi.mocked(apiGet).mockRejectedValueOnce(new Error('offline'))
  await fireEvent.click(toggle)
  expect(await screen.findByText('Routine report unavailable.')).toBeVisible()
  expect(screen.queryByRole('button')).not.toBeInTheDocument()
  expect(apiPost).toHaveBeenLastCalledWith('/api/routines/morning/config', { enabled: false })
})

it('shows the affected services even on a successful health request, keeping raw details private', async () => {
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({
    status: 'degraded', details: { camera: 'private' }, tasks_stale: ['camera', 'private'],
    circuit_breakers: { hue: { state: 'open' } }, sources_untrusted: ['private'],
    ml: { audio_classifier: { status: 'unhealthy', last_failure: 'private' } },
    living_room_decision_gate: { status: 'degraded' }, gameday_provider: { degraded: true },
  })))
  render(OverviewSection)
  await screen.findByText('Degraded')
  expect(screen.getByText(/Check the Latitude camera/)).toHaveTextContent(/service stopped.*Hue requests.*unreliable.*audio reporting.*living room.*game day/)
  expect(screen.queryByText(/private/)).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each([
  [new Response('private', { status: 503 }), /503/],
  [new Response('private'), /unreadable/],
  [new Response('{}'), /incomplete/],
])('explains health failures without displaying the raw response', async (reply, expected) => {
  vi.mocked(fetch).mockResolvedValueOnce(reply)
  render(OverviewSection)
  expect(await screen.findByText(/Connection check unverified/)).toHaveTextContent(/** @type {RegExp} */ (expected))
  expect(screen.queryByText(/private/)).toBeNull()
})

it.each([
  [null, /couldn’t confirm/],
  [{ status: 'error', detail: 'private' }, /couldn’t confirm/],
  [{ status: 'ok' }, /couldn’t confirm/],
  [{ status: 'ok', payload: { kind: 'suggestion' } }, /accepted.*Check your device/],
])('waits for a test receipt and never assumes delivery', async (reply, text) => {
  vi.mocked(apiPost).mockResolvedValueOnce(reply)
  const { container } = render(OverviewSection)
  const summary = container.querySelector('details.diagnostics summary')
  if (!summary) throw new Error('Missing diagnostics')
  await fireEvent.click(summary)
  await fireEvent.click(screen.getByRole('button', { name: 'Send test' }))
  await screen.findByText(/** @type {RegExp} */ (text))
  expect(screen.queryByText(/Notification dispatched|private/)).toBeNull()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/notification/test', { kind: 'suggestion' })
})
