import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { render, fireEvent, screen, waitFor } from '@testing-library/svelte'
import Modes from '../../src/routes/settings/sections/ModesSection.svelte'
import Schedule from '../../src/routes/settings/sections/ScheduleSection.svelte'
import { apiGet, apiPost, apiPut, apiDelete } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiPut: vi.fn(), apiDelete: vi.fn() }))

const overridesPath = '/api/automation/mode-scenes'
const slot = overridesPath + '/gaming/day'
const schedulePath = '/api/automation/schedule'
const liveSchedulePath = schedulePath + '?require_live=true'
const morningPath = '/api/routines/morning/config'
const date = {
  wake_hour: 5, wake_brightness: 40, ramp_start_hour: 6, ramp_duration_minutes: 60,
  evening_start_hour: 18, winddown_start_hour: 21, late_night_start_hour: 23,
}
const schedule = { weekday: date, weekend: { ...date, wake_hour: 8, ramp_start_hour: 8 } }
const morning = { name: 'morning_routine', time: '06:40', enabled: false, volume: 0 }
const config = { hour: 6, minute: 40, volume: 0, enabled: false }
const stored = { mode: 'gaming', time_period: 'day', scene_name: 'Saved', scene_id: 'old', scene_source: 'bridge' }
const local = { id: 'same', display_name: 'Local', source: 'preset' }
const bridge = { id: 'same', name: 'Hue', source: 'bridge' }
const brightness = { gaming: 1, working: 1, watching: 1, cooking: 1, relax: 1, social: 1 }
const volumes = Object.fromEntries([...Object.keys(brightness), 'gameday'].map(key => [
  key, { day: 20, evening: 13, night: 6, fade_duration_s: 3 },
]))
/** @type {Record<string, any>} */
let reports
beforeEach(() => {
  vi.resetAllMocks()
  reports = {
    [overridesPath]: { overrides: [stored] },
    '/api/scenes': { scenes: [local], hue_valid_for_ms: 60000 },
    '/api/automation/mode-brightness?require_live=true': brightness,
    '/api/automation/mode-volume': volumes,
    [liveSchedulePath]: schedule,
    '/api/routines': { routines: [morning] },
  }
  vi.mocked(apiGet).mockImplementation(async path => {
    const result = reports[path]
    if (result instanceof Error) throw result
    return result
  })
  vi.mocked(apiPut).mockResolvedValue({ status: 'ok' })
  vi.mocked(apiDelete).mockResolvedValue({ status: 'ok' })
})

it.each([null, {}, { overrides: [null] }, { overrides: [stored, stored] }])(
  'does not show Default when saved mode choices are unknown (%j)', async report => {
    reports[overridesPath] = report
    render(Modes)
    expect(await screen.findByRole('alert')).toHaveTextContent('Saved scene choices unavailable')
    expect(screen.queryByText('Default')).toBeNull()
    expect(screen.getByLabelText('Gaming fade duration seconds')).toBeEnabled()
    expect(apiDelete).not.toHaveBeenCalled()
  },
)

it('keeps verified default slots distinct from a failed scene library read', async () => {
  reports[overridesPath] = { overrides: [] }
  reports['/api/scenes'] = requestFailure('GET', '/api/scenes', 503, 'private')
  render(Modes)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Scene list unavailable.*503/)
  expect(screen.getAllByText('Default')).toHaveLength(3)
  expect(screen.queryByText(/private/)).toBeNull()
})

it('names every affected group once when all four Modes reads fail together', async () => {
  const paths = Object.keys(reports).filter(path => path !== liveSchedulePath && path !== '/api/routines')
  const dismiss = vi.fn()
  for (const path of paths) {
    const failure = requestFailure('GET', path, 503, 'private')
    failure.dismissToast = dismiss
    reports[path] = failure
  }
  render(Modes)
  const notice = await screen.findByText(/brightness settings.*volume settings.*saved scene choices.*scene list.*503/i)
  expect(notice).toBeVisible()
  expect(screen.getAllByRole('alert')).toHaveLength(1)
  expect(notice.textContent.match(/503/g)).toHaveLength(1)
  expect(dismiss).toHaveBeenCalledTimes(4)
  expect(screen.queryAllByRole('button', { expanded: true })).toHaveLength(0)
  expect(screen.queryAllByRole('button', { expanded: false })).toHaveLength(0)
  expect(screen.queryByText(/private/)).toBeNull()
  expect(apiGet).toHaveBeenCalledTimes(4)
  expect(apiPost).not.toHaveBeenCalled()
})

it('omits the volume-only card when volume fails but keeps the other available controls', async () => {
  const volume = '/api/automation/mode-volume'
  reports[volume] = requestFailure('GET', volume, 503)
  render(Modes)
  expect(await screen.findByText(/Volume settings unavailable.*503/)).toBeVisible()
  expect(screen.queryByRole('button', { name: /Game Day/ })).toBeNull()
  expect(screen.getByRole('button', { name: /Gaming/ })).toHaveAttribute('aria-expanded', 'true')
  expect(document.querySelector('[data-mode=gaming] .brightness-row input')).toBeEnabled()
  expect(screen.getByRole('button', { name: /Social/ })).toBeEnabled()
})

it('omits Social if only scene choices loaded and no legacy choice can be removed', async () => {
  for (const path of ['/api/automation/mode-brightness?require_live=true', '/api/automation/mode-volume']) {
    reports[path] = requestFailure('GET', path, 503)
  }
  render(Modes)
  expect(await screen.findByText('Saved')).toBeVisible()
  expect(screen.queryByRole('button', { name: /Social/ })).toBeNull()
  expect(screen.queryByRole('button', { name: /Game Day/ })).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it('retains scene cleanup and explicit saved choices if they are all that loaded', async () => {
  for (const path of ['/api/automation/mode-brightness?require_live=true', '/api/automation/mode-volume']) {
    reports[path] = requestFailure('GET', path, 503)
  }
  reports[overridesPath] = { overrides: [stored, { ...stored, mode: 'social' }] }
  render(Modes)
  expect(await screen.findByText('Saved')).toBeVisible()
  await fireEvent.click(screen.getByRole('button', { name: /Social/ }))
  expect(await screen.findByRole('button', { name: 'Remove Social Day scene' })).toBeEnabled()
  expect(screen.queryByRole('button', { name: /Game Day/ })).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
  expect(apiDelete).not.toHaveBeenCalled()
})

it('separates different causes and protects an unrelated save warning', async () => {
  const failed = '/api/automation/mode-brightness?require_live=true'
  reports[failed] = requestFailure('GET', failed, 403)
  reports[overridesPath] = requestFailure('GET', overridesPath, 503)
  reports['/api/scenes'] = requestFailure('GET', '/api/scenes', 503)
  render(Modes)
  expect(await screen.findByText(/saved scene choices.*scene list.*503/i)).toBeVisible()
  expect(screen.getByText(/Brightness settings unavailable.*403/)).toBeVisible()
  expect(screen.getAllByRole('alert')).toHaveLength(2)
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST', '/api/automation/mode-volume', 503))
  await fireEvent.change(screen.getByLabelText('Gaming fade duration seconds'), { target: { value: '7' } })
  expect(await screen.findByText(/Volume save unconfirmed.*503/)).toBeVisible()
  expect(screen.getAllByRole('alert')).toHaveLength(3)
  expect(apiPost).toHaveBeenCalledOnce()
})

it('shows one sign-in step for the two Schedule reads without enabling edits', async () => {
  for (const path of [liveSchedulePath, '/api/routines']) reports[path] = requestFailure('GET', path, 401)
  render(Schedule)
  expect(await screen.findByText(/light schedule.*morning routine.*sign in.*401/i)).toBeVisible()
  expect(screen.getAllByText(/sign in/i)).toHaveLength(1)
  expect(screen.queryByRole('tab', { name: 'Weekdays' })).toBeNull()
  expect(screen.queryByLabelText('Morning routine time')).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it('restores the weekday warning and current time after a committed edit loses its reply', async () => {
  render(Schedule)
  const wake = await screen.findByLabelText('weekday wake-up time')
  vi.mocked(apiPost).mockImplementationOnce(async () => {
    reports[liveSchedulePath] = { ...schedule, weekday: { ...date, wake_hour: 6 } }
    throw requestFailure('POST', schedulePath + '/weekday', 'timeout', 'private')
  })
  await fireEvent.change(wake, { target: { value: '06:00' } })
  expect(await screen.findByText(/Light schedule save unconfirmed/)).toBeVisible()
  await fireEvent.click(screen.getByRole('tab', { name: 'Weekends' }))
  expect(screen.queryByText(/Light schedule save unconfirmed/)).toBeNull()
  expect(screen.getByLabelText('weekend wake-up time')).toHaveValue('08:00')
  await fireEvent.click(screen.getByRole('tab', { name: 'Weekdays' }))
  expect(screen.getByLabelText('weekday wake-up time')).toHaveValue('06:00')
  expect(screen.getByText(/Light schedule save unconfirmed.*timed out/)).toBeVisible()
  expect(screen.queryByText(/private/)).toBeNull()
  expect(apiGet).toHaveBeenLastCalledWith(liveSchedulePath, { cache: 'no-store' })
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(schedulePath + '/weekday', { wake_hour: 6 })
})

it('withholds lighting edits while the engine is absent and keeps the morning routine usable', async () => {
  reports[liveSchedulePath] = requestFailure('GET', liveSchedulePath, 503, 'private')
  render(Schedule)
  expect(await screen.findByLabelText('Morning routine time')).toBeEnabled()
  expect(screen.queryByRole('tab', { name: 'Weekdays' })).toBeNull()
  expect(screen.getByText(/Light schedule unavailable.*503/)).toBeVisible()
  expect(screen.queryByText(/Lighting schedule ·/)).toBeNull()
  expect(screen.queryByText(/private/)).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it('locks the pending day through readback and drops stale controls when that check fails', async () => {
  render(Schedule)
  const wake = await screen.findByLabelText('weekday wake-up time')
  const check = Promise.withResolvers()
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('private write'))
  vi.mocked(apiGet).mockReturnValueOnce(check.promise)
  await fireEvent.change(wake, { target: { value: '06:00' } })
  expect(wake).toBeDisabled()
  expect(screen.getByRole('tab', { name: 'Weekends' })).toBeDisabled()
  check.reject(requestFailure('GET', liveSchedulePath, 503, 'private read'))
  expect(await screen.findByText(/Light schedule save unconfirmed.*503/)).toBeVisible()
  expect(screen.queryByLabelText('weekday wake-up time')).toBeNull()
  expect(screen.getByLabelText('Morning routine time')).toBeEnabled()
  expect(screen.queryByText(/private/)).toBeNull()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(schedulePath + '/weekday', { wake_hour: 6 })
})

it('never treats a mismatched weekday or an incomplete weekend as a successful schedule save', async () => {
  render(Schedule)
  const wake = await screen.findByLabelText('weekday wake-up time')
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config: schedule })
    .mockResolvedValueOnce({ status: 'ok', config: { weekday: { ...date, wake_hour: 6 }, weekend: {} } })
  for (const attempt of [1, 2]) {
    await fireEvent.change(wake, { target: { value: '06:00' } })
    expect(await screen.findByText(/Light schedule save unconfirmed/)).toBeVisible()
    expect(wake).toHaveValue('05:00')
    expect(apiPost).toHaveBeenCalledTimes(attempt)
  }
  expect(vi.mocked(apiGet).mock.calls.filter(([path]) => path === liveSchedulePath)).toHaveLength(3)
})

it('keeps an unconfirmed morning change separate from the last known zero volume', async () => {
  render(Schedule)
  const toggle = await screen.findByRole('button', { name: 'Morning routine enabled' })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config })
  await fireEvent.click(toggle)
  expect(await screen.findByText(/Morning routine save unconfirmed/)).toBeVisible()
  expect(toggle).toHaveAttribute('aria-pressed', 'false')
  expect(screen.getByRole('slider')).toHaveValue('0')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(morningPath, { enabled: true })
})


const openDay = async () => {
  const label = await screen.findByText('Saved')
  await fireEvent.click(label)
}

afterEach(() => { vi.restoreAllMocks() })

const freshHue = '/api/scenes?refresh_hue=true'
const refreshed = () => vi.mocked(apiGet).mock.calls.filter(([path]) => path === freshHue)

it('explains the Social Gradient and manual step limits', async () => {
  reports['/api/automation/mode-brightness?require_live=true'] = { ...brightness, social: 1.2 }
  render(Modes)
  await screen.findByText('Saved')
  const social = screen.getByRole('button', { name: /Social/ })
  await fireEvent.click(social)
  expect(social).toHaveTextContent('120% Gradient')
  expect(screen.getByText('Bedroom Gradient brightness')).toBeVisible()
  expect(screen.getByText(/bedroom Gradient.*main Social palette.*Alexa and guest brightness steps/i)).toBeVisible()
  expect(document.querySelector('[data-mode=social] .brightness-row input')).toHaveValue('120')
  expect(apiPost).not.toHaveBeenCalled()
})

it('explains a saved volume above the slider limit without raising or silently lowering it', async () => {
  const path = '/api/automation/mode-volume'
  const high = { ...volumes.gaming, day: 82 }
  reports[path] = { ...volumes, gaming: high }
  render(Modes)
  await screen.findByText('Saved')
  const [day, evening] = document.querySelectorAll('[data-mode=gaming] .period-cell input')
  expect(day).toHaveAttribute('max', '60')
  expect(day).toHaveValue('60')
  expect(document.querySelector('[data-mode=gaming] .period-value')).toHaveTextContent('82')
  const note = /Day 82.*slider limit of 60/
  expect(screen.getByText(note)).toBeVisible()
  expect(apiPost).not.toHaveBeenCalled()
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config: { ...volumes, gaming: { ...high, evening: 16 } } })
  await fireEvent.input(evening, { target: { value: '16' } })
  await fireEvent.change(evening)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(path, { gaming: { evening: 16 } })
  expect(screen.getByText(note)).toBeVisible()
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config: { ...volumes, gaming: { ...high, day: 54, evening: 16 } } })
  await fireEvent.input(day, { target: { value: '54' } })
  await fireEvent.change(day)
  await waitFor(() => expect(screen.queryByText(note)).toBeNull())
  expect(apiPost).toHaveBeenLastCalledWith(path, { gaming: { day: 54 } })
  expect(day).toHaveValue('54')
})

it('keeps saved Social choices removable without offering new period overrides', async () => {
  const social = { ...stored, mode: 'social', time_period: 'night', scene_name: 'Old social' }
  reports[overridesPath] = { overrides: [stored, social] }
  render(Modes)
  await screen.findByText('Saved')
  await fireEvent.click(screen.getByRole('button', { name: /Social/ }))
  expect(screen.getByText('Old social')).toBeVisible()
  expect(screen.getByText(/Social uses its own lighting/)).toBeVisible()
  expect(document.querySelector('[data-mode=social] .picker-trigger')).toBeNull()
  expect(screen.getByLabelText('Social fade duration seconds')).toBeEnabled()
  reports[overridesPath] = { overrides: [stored] }
  await fireEvent.click(screen.getByRole('button', { name: 'Remove Social Night scene' }))
  await waitFor(() => expect(screen.queryByText('Old social')).toBeNull())
  expect(screen.getByText('Saved')).toBeVisible()
  expect(document.querySelector('[data-mode=social] .picker-trigger')).toBeNull()
  expect(apiDelete).toHaveBeenCalledExactlyOnceWith(overridesPath + '/social/night')
  expect(apiPut).not.toHaveBeenCalled()
})

it.each([undefined, -1, 0, 300001, '60000'])('excludes Hue with an invalid lifetime (%s) but keeps presets', async lifetime => {
  reports['/api/scenes'] = { scenes: [local, bridge], hue_valid_for_ms: lifetime }
  render(Modes)
  await openDay()
  expect(await screen.findByText('Local')).toBeVisible()
  expect(screen.queryByText('Hue')).toBeNull()
  expect(screen.getByText(/Hue scenes were unavailable/)).toBeVisible()
  expect(apiPut).not.toHaveBeenCalled()
})

async function openExpiredHue() {
  const now = vi.spyOn(Date, 'now').mockReturnValue(1000)
  reports['/api/scenes'] = { scenes: [local, bridge], hue_valid_for_ms: 1000 }
  const view = render(Modes)
  await openDay()
  const item = await screen.findByText('Hue')
  now.mockReturnValue(2000)
  return { item, now, view }
}

it('blocks an expired Hue choice if only a matching preset ID and another bridge ID remain', async () => {
  const { item } = await openExpiredHue()
  reports[freshHue] = { scenes: [local, { ...bridge, id: 'other' }], hue_valid_for_ms: 60000 }
  await fireEvent.click(item)
  expect(apiPut).not.toHaveBeenCalled()
  expect(refreshed()).toHaveLength(1)
  expect(await screen.findByRole('alert')).toHaveTextContent('Hue scene not saved')
  expect(screen.getByText('Saved')).toBeVisible()
  expect(apiDelete).not.toHaveBeenCalled()
})

it('uses one fresh Hue list and the current name before one write for the same source and ID', async () => {
  const { item } = await openExpiredHue()
  const check = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(check.promise)
  await fireEvent.click(item)
  expect(refreshed()).toHaveLength(1)
  expect(apiPut).not.toHaveBeenCalled()
  expect(screen.getByLabelText('Gaming fade duration seconds')).toBeDisabled()
  reports[overridesPath] = { overrides: [{ ...stored, scene_id: bridge.id, scene_name: 'Renamed' }] }
  check.resolve({ scenes: [local, { ...bridge, name: 'Renamed' }], hue_valid_for_ms: 60000 })
  expect(await screen.findByText('Renamed')).toBeVisible()
  expect(apiPut).toHaveBeenCalledExactlyOnceWith(slot, { scene_id: bridge.id, scene_source: 'bridge', scene_name: 'Renamed' })
  expect(screen.queryByRole('alert')).toBeNull()
})

it('accounts for time in transit before a Hue write and still allows clearing a saved choice', async () => {
  const { item, now } = await openExpiredHue()
  const check = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(check.promise)
  await fireEvent.click(item)
  now.mockReturnValue(2500)
  check.resolve({ scenes: [local, bridge], hue_valid_for_ms: 500 })
  expect(await screen.findByRole('alert')).toHaveTextContent('Hue scene not saved')
  await openDay()
  expect(screen.queryByText('Hue')).toBeNull()
  reports[overridesPath] = { overrides: [] }
  await fireEvent.click(screen.getByRole('button', { name: 'Default' }))
  await waitFor(() => expect(screen.queryByText('Saved')).toBeNull())
  expect(refreshed()).toHaveLength(1)
  expect(apiDelete).toHaveBeenCalledExactlyOnceWith(slot)
  expect(apiPut).not.toHaveBeenCalled()
})

it('keeps presets available after a failed Hue recheck without trying another bridge read', async () => {
  const { item } = await openExpiredHue()
  reports[freshHue] = requestFailure('GET', freshHue, 503, 'private')
  await fireEvent.click(item)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Hue scene not saved.*503/)
  expect(screen.queryByText(/private/)).toBeNull()
  expect(apiPut).not.toHaveBeenCalled()
  await openDay()
  expect(screen.queryByText('Hue')).toBeNull()
  reports[overridesPath] = { overrides: [{ ...stored, scene_id: local.id, scene_source: local.source, scene_name: 'Local' }] }
  await fireEvent.click(screen.getByText('Local'))
  expect(apiPut).toHaveBeenCalledExactlyOnceWith(slot, { scene_id: local.id, scene_source: 'preset', scene_name: 'Local' })
  expect(refreshed()).toHaveLength(1)
})

it('never sends a delayed Hue write if the section was closed during its recheck', async () => {
  const { item, view } = await openExpiredHue()
  const check = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(check.promise)
  await fireEvent.click(item)
  expect(refreshed()).toHaveLength(1)
  view.unmount()
  check.resolve({ scenes: [local, bridge], hue_valid_for_ms: 60000 })
  await check.promise
  await Promise.resolve()
  expect(apiPut).not.toHaveBeenCalled()
})

it.each([
  ['Local', 'preset'],
  ['Hue', 'bridge'],
])('preserves the source for %s when a bridge and a preset share an ID', async (name, source) => {
  reports['/api/scenes'] = { scenes: [local, bridge], hue_valid_for_ms: 60000 }
  render(Modes)
  await openDay()
  expect(await screen.findByText('Local')).toBeVisible()
  expect(screen.getByText('Hue')).toBeVisible()
  reports[overridesPath] = { overrides: [{ ...stored, scene_id: 'same', scene_source: source, scene_name: name }] }
  await fireEvent.click(screen.getByText(name))
  await waitFor(() => expect(screen.queryByText(/Saving gaming/)).toBeNull())
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByText(name)).toBeVisible()
  expect(apiPut).toHaveBeenCalledExactlyOnceWith(slot, { scene_id: 'same', scene_name: name, scene_source: source })
  expect(refreshed()).toHaveLength(0)
})

it.each([
  { ...stored, scene_id: 'same', scene_source: 'bridge' },
  { ...stored, scene_id: 'same', scene_source: 'preset', time_period: 'night' },
  { ...stored, scene_id: 'different', scene_source: 'preset' },
])('does not confirm the same scene name under a different identity or period (%j)', async row => {
  render(Modes)
  await openDay()
  reports[overridesPath] = { overrides: [{ ...row, scene_name: 'Local' }] }
  await fireEvent.click(await screen.findByText('Local'))
  expect(await screen.findByRole('alert')).toHaveTextContent('Scene change unconfirmed')
  expect(apiPut).toHaveBeenCalledTimes(1)
  expect(apiGet).toHaveBeenLastCalledWith(overridesPath, { cache: 'no-store' })
})

it('leaves a saved custom scene visible and removable without offering unsupported new assignments', async () => {
  reports[overridesPath] = { overrides: [{ ...stored, scene_id: 'custom_1', scene_source: 'custom' }] }
  reports['/api/scenes'] = { scenes: [local, { id: 'custom_2', name: 'Other custom', source: 'custom' }], hue_valid_for_ms: 0 }
  render(Modes)
  await openDay()
  expect(await screen.findByText(/Modes cannot apply custom scenes/)).toBeVisible()
  expect(screen.getByText(/Hue scenes were unavailable/)).toBeVisible()
  expect(screen.queryByText('Other custom')).toBeNull()
  expect(screen.getByText('Local')).toBeVisible()
  reports[overridesPath] = { overrides: [] }
  await fireEvent.click(screen.getByRole('button', { name: 'Default' }))
  await waitFor(() => expect(screen.queryByText('Saved')).toBeNull())
  expect(screen.queryByText(/Modes cannot apply custom scenes/)).toBeNull()
  expect(apiDelete).toHaveBeenCalledExactlyOnceWith(slot)
  expect(apiPut).not.toHaveBeenCalled()
})

it('distinguishes a retained mapping from a failed readback and never retries the clear', async () => {
  render(Modes)
  await openDay()
  await fireEvent.click(screen.getByRole('button', { name: 'Default' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Scene change unconfirmed/)
  await openDay()
  reports[overridesPath] = requestFailure('GET', overridesPath, 503, 'private')
  await fireEvent.click(screen.getByRole('button', { name: 'Default' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Scene change unconfirmed.*503/)
  expect(screen.queryByText('Saved')).toBeNull()
  expect(screen.queryByText('Default')).toBeNull()
  expect(screen.queryByText(/private/)).toBeNull()
  expect(apiDelete).toHaveBeenCalledTimes(2)
})

it('shows an uncertain save even if the same scene is now stored', async () => {
  render(Modes)
  await openDay()
  vi.mocked(apiPut).mockRejectedValueOnce(requestFailure('PUT', slot, 'timeout', 'private'))
  reports[overridesPath] = { overrides: [{ ...stored, scene_id: 'same', scene_source: 'preset', scene_name: 'Local' }] }
  await fireEvent.click(await screen.findByText('Local'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Scene change unconfirmed.*timed out/)
  expect(screen.getByText('Local')).toBeVisible()
  expect(apiPut).toHaveBeenCalledTimes(1)
  expect(apiPost).not.toHaveBeenCalled()
})

it('shows a safe reason for mode request failures without losing unrelated settings', async () => {
  const brightnessPath = '/api/automation/mode-brightness?require_live=true'
  reports[brightnessPath] = requestFailure('GET', brightnessPath, 503)
  render(Modes)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Brightness settings unavailable.*503/)
  expect(screen.getByRole('alert')).not.toHaveTextContent('Mode brightness ·')
  const fade = await screen.findByLabelText('Gaming fade duration seconds')
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST', '/api/automation/mode-volume', 403, 'private'))
  await fireEvent.change(fade, { target: { value: '8' } })
  expect(await screen.findByText(/Volume save unconfirmed.*Access denied/)).toBeVisible()
  expect(fade).toHaveValue(3)
  expect(screen.queryByText(/private/)).toBeNull()
})

it('keeps a broken lighting report separate from a valid routine and rejects conflicting scheduler data', async () => {
  reports[liveSchedulePath] = { ...schedule, weekend: { ...date, wake_hour: 12 } }
  render(Schedule)
  expect(await screen.findByText(/Light schedule unavailable/)).toBeVisible()
  expect(screen.queryByRole('tab')).toBeNull()
  const input = await screen.findByLabelText('Morning routine time')
  vi.mocked(apiPost).mockResolvedValueOnce({
    status: 'ok', config: { ...config, hour: 7, minute: 20 }, routine: morning,
  })
  await fireEvent.change(input, { target: { value: '07:20' } })
  expect(await screen.findByText(/Morning routine save unconfirmed/)).toBeVisible()
  expect(input).toHaveValue('06:40')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(morningPath, { hour: 7, minute: 20 })
})

it('shows typed schedule errors and keeps raw failures private without a retry', async () => {
  reports['/api/routines'] = new Error('private failure')
  render(Schedule)
  expect(await screen.findByText(/Morning routine unavailable.*Reload/)).toBeVisible()
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST', schedulePath + '/weekday', 422, 'private'))
  await fireEvent.click(screen.getByTitle('Lengthen morning ramp'))
  expect(await screen.findByText(/Light schedule save unconfirmed.*422/)).toBeVisible()
  expect(screen.queryByText(/private/)).toBeNull()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(schedulePath + '/weekday', { ramp_duration_minutes: 90 })
})

it('accepts a matching midnight routine with zero volume and preserves independent changes', async () => {
  render(Schedule)
  const time = await screen.findByLabelText('Morning routine time')
  vi.mocked(apiPost).mockResolvedValueOnce({
    status: 'ok', config: { ...config, hour: 0, minute: 0, enabled: true },
    routine: { name: 'morning_routine', time: '00:00', enabled: true },
  })
  await fireEvent.change(time, { target: { value: '00:00' } })
  expect(await screen.findByText('Morning routine saved.')).toBeVisible()
  expect(time).toHaveValue('00:00')
  expect(screen.getByRole('slider')).toHaveValue('0')
  expect(screen.getByRole('button', { name: 'Morning routine enabled' })).toHaveAttribute('aria-pressed', 'true')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(morningPath, { hour: 0, minute: 0 })
})

it('keeps both the denied edit and the schedule read failure visible without replay', async () => {
  render(Schedule)
  const wake = await screen.findByLabelText('weekday wake-up time')
  await screen.findByLabelText('Morning routine time')
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST', schedulePath + '/weekday', 403))
  vi.mocked(apiGet).mockRejectedValueOnce(requestFailure('GET', liveSchedulePath, 503))
  await fireEvent.change(wake, { target: { value: '06:00' } })
  expect(await screen.findByText(/Light schedule save unconfirmed.*403.*503/)).toBeVisible()
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it.each([true, false])('rechecks a lost morning save once, even if the next read succeeds (%s)', async available => {
  render(Schedule)
  const input = await screen.findByLabelText('Morning routine time')
  vi.mocked(apiPost).mockImplementationOnce(async () => {
    reports['/api/routines'] = available ? { routines: [{ ...morning, time: '08:15' }] }
      : requestFailure('GET', '/api/routines', 503, 'private')
    throw requestFailure('POST', morningPath, 'timeout', 'private')
  })
  await fireEvent.change(input, { target: { value: '08:15' } })
  const receipt = await screen.findByText(/Morning routine save unconfirmed.*timed out/)
  if (available) {
    expect(receipt).toHaveTextContent('latest reported')
    expect(screen.getByLabelText('Morning routine time')).toHaveValue('08:15')
  } else {
    expect(receipt).toHaveTextContent('503')
    expect(screen.queryByLabelText('Morning routine time')).toBeNull()
  }
  expect(screen.getByLabelText('weekday wake-up time')).toBeEnabled()
  expect(vi.mocked(apiGet).mock.calls.filter(([url]) => url === '/api/routines')).toHaveLength(2)
  expect(document.body.textContent).not.toMatch(/private|\/api\//)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(morningPath, { hour: 8, minute: 15 })
})

it.each(['brightness','volume','scene','weekday','morning'])('retains a late HTTP warning when leaving during a %s save',async kind=>{
  const pending = Promise.withResolvers()
  const failure = requestFailure(kind==='scene'?'PUT':'POST',kind==='scene'?slot:schedulePath,503)
  const dismiss = vi.fn()
  failure.dismissToast=dismiss
  const write = vi.mocked(kind==='scene'?apiPut:apiPost)
  write.mockReturnValueOnce(pending.promise)
  const {unmount}=render(kind==='morning'||kind==='weekday'?Schedule:Modes)
  if(kind==='scene'){
    await openDay()
    await fireEvent.click(await screen.findByText('Local'))
  }else if(kind==='weekday'){
    await fireEvent.change(await screen.findByLabelText('weekday wake-up time'),{target:{value:'06:00'}})
  }else if(kind==='morning'){
    await fireEvent.click(await screen.findByRole('button',{name:'Morning routine enabled'}))
  }else {
    const fade = await screen.findByLabelText('Gaming fade duration seconds')
    if(kind==='volume') await fireEvent.change(fade,{target:{value:'8'}})
    else {
      const slider=/** @type {HTMLInputElement} */(document.querySelector('[data-mode=gaming] .brightness-row input'))
      await fireEvent.change(slider,{target:{value:'110'}})
    }
  }
  expect(write).toHaveBeenCalledTimes(1)
  const readCount=vi.mocked(apiGet).mock.calls.length
  unmount()
  pending.reject(failure)
  await new Promise(resolve=>setTimeout(resolve,0))
  expect(dismiss).not.toHaveBeenCalled()
  expect(write).toHaveBeenCalledTimes(1)
  expect(vi.mocked(apiGet).mock.calls.length).toBe(readCount)
})

it.each(['morning', 'scene', 'volume'])('keeps the %s write warning if closed during the recheck', async kind => {
  const read = Promise.withResolvers()
  const writeError = requestFailure(kind === 'scene' ? 'PUT' : 'POST', kind === 'scene' ? slot : schedulePath, 503)
  const readError = requestFailure('GET', liveSchedulePath, 403)
  writeError.dismissToast = vi.fn()
  const dismissedWrite = writeError.dismissToast
  readError.dismissToast = vi.fn()
  const dismissedRead = readError.dismissToast
  const write = vi.mocked(kind === 'scene' ? apiPut : apiPost)
  write.mockRejectedValueOnce(writeError)
  const {unmount} = render(kind === 'morning' ? Schedule : Modes)
  const control = kind === 'scene' ? (await openDay(), await screen.findByText('Local'))
    : kind === 'morning' ? await screen.findByRole('button', {name:'Morning routine enabled'})
      : await screen.findByLabelText('Gaming fade duration seconds')
  const reads = vi.mocked(apiGet).mock.calls.length
  vi.mocked(apiGet).mockReturnValueOnce(read.promise)
  if (kind === 'volume') await fireEvent.change(control,{target:{value:'8'}})
  else await fireEvent.click(control)
  await waitFor(() => expect(vi.mocked(apiGet)).toHaveBeenCalledTimes(reads+1))
  unmount()
  read.reject(readError)
  await new Promise(resolve=>setTimeout(resolve,0))
  expect(dismissedRead).toHaveBeenCalledTimes(1)
  expect(dismissedWrite).not.toHaveBeenCalled()
  expect(write).toHaveBeenCalledTimes(1)
})

it.each(['scene', 'weekday', 'morning'])('explains a refused %s change during a delayed readback', async kind => {
  render(kind === 'scene' ? Modes : Schedule)
  const control = kind === 'scene' ? (await openDay(), await screen.findByText('Local'))
    : kind === 'morning' ? await screen.findByRole('button', { name: 'Morning routine enabled' })
      : await screen.findByLabelText('weekday wake-up time')
  const read = Promise.withResolvers()
  const write = vi.mocked(kind === 'scene' ? apiPut : apiPost)
  const denied = requestFailure(kind === 'scene' ? 'PUT' : 'POST', kind === 'scene' ? slot : schedulePath, 401)
  const dismiss = vi.fn()
  denied.dismissToast = dismiss
  write.mockRejectedValueOnce(denied)
  vi.mocked(apiGet).mockReturnValueOnce(read.promise)
  if (kind === 'weekday') await fireEvent.change(control, { target: { value: '06:00' } })
  else await fireEvent.click(control)
  expect(await screen.findByText(/Sign in to HomeHub again.*401/)).toBeVisible()
  expect(dismiss).toHaveBeenCalledTimes(1)
  expect(screen.getByText(/Checking /)).toBeVisible()
  read.reject(requestFailure('GET', liveSchedulePath, 503, 'private'))
  expect(await screen.findByText(/Sign in to HomeHub again.*401.*503/)).toBeVisible()
  expect(screen.queryByText(/private/)).toBeNull()
  expect(write).toHaveBeenCalledTimes(1)
  expect(dismiss).toHaveBeenCalledTimes(1)
})
