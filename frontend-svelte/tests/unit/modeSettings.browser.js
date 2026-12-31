import { beforeEach, expect, it, vi } from 'vitest'
import { render, fireEvent, screen, waitFor } from '@testing-library/svelte'
import ModesSection from '../../src/routes/settings/sections/ModesSection.svelte'
import { requestFailure } from '$lib/requestErrors.js'
import { apiGet, apiPost, apiPut, apiDelete } from '$lib/api.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiPut: vi.fn(), apiDelete: vi.fn() }))
const brightnessPath = '/api/automation/mode-brightness'
const liveBrightnessPath = '/api/automation/mode-brightness?require_live=true'
const volumePath = '/api/automation/mode-volume'
const brightness = { gaming: 1.2, working: 1, watching: 1, cooking: 1, social: 1, relax: 0.8 }
const curve = { day: 22, evening: 15, night: 6, fade_duration_s: 4 }
const volume = Object.fromEntries(
  [...Object.keys(brightness), 'gameday'].map(mode => [mode, { ...curve }])
)
let overrides
beforeEach(() => {
  vi.resetAllMocks()
  overrides = [{ mode: 'gaming', time_period: 'day', scene_name: 'Saved scene', scene_id: 'old', scene_source: 'bridge' }]
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === liveBrightnessPath) return brightness
    if (path === volumePath) return volume
    if (path.endsWith('/mode-scenes')) return { overrides }
    return { scenes: [{ id: 'new', source: 'preset', display_name: 'Another scene' }] }
  })
  vi.mocked(apiPut).mockResolvedValue({ status: 'ok' })
})
function first(selector, mode = 'gaming', root = document.body) {
  const element = root.querySelector('[data-mode=' + mode + '] ' + selector)
  if (!element) throw new Error('Missing control ' + selector)
  return element
}
const set = async (slider, value) => {
  await fireEvent.input(slider, { target: { value: String(value) } })
  await fireEvent.change(slider)
}

it('shows loaded and replaced scene labels and current values in the open accordion', async () => {
  vi.mocked(apiPut).mockImplementationOnce(async () => {
    overrides = [{ mode: 'gaming', time_period: 'day', scene_name: 'Another scene', scene_id: 'new', scene_source: 'preset' }]
    return { status: 'ok' }
  })
  vi.mocked(apiDelete).mockImplementationOnce(async () => { overrides = []; return { status: 'ok' } })
  render(ModesSection)
  await screen.findByText('Saved scene')
  expect(first('.mode-summary')).toHaveTextContent('120% bri')
  expect(first('.mode-summary')).toHaveTextContent('vol 22/15/6')
  await fireEvent.click(first('.picker-trigger'))
  await fireEvent.click(await screen.findByText('Another scene'))
  await waitFor(() => expect(first('.picker-label')).toHaveTextContent('Another scene'))
  await fireEvent.click(first('.picker-trigger'))
  await fireEvent.click(first('.picker-default'))
  await waitFor(() => expect(first('.picker-label')).toHaveTextContent('Default'))
})

it('merges edits from two open tabs without resending stale modes or periods', async () => {
  const tab = render(ModesSection).container
  const stale = render(ModesSection).container
  await waitFor(() => expect(screen.getAllByText('Saved scene')).toHaveLength(2))
  const brighter = { ...brightness, gaming: 1.4 }
  const louder = { ...volume, gaming: { ...curve, evening: 19 } }
  vi.mocked(apiPost)
    .mockResolvedValueOnce({ status: 'ok', config: brighter })
    .mockResolvedValueOnce({ status: 'ok', config: louder })
    .mockResolvedValueOnce({ status: 'ok', config: { ...brighter, working: 1.1 } })
    .mockResolvedValueOnce({
      status: 'ok',
      config: { ...louder, gaming: { ...louder.gaming, day: 42 }, working: { ...curve, night: 9 } },
    })

  await set(first('.brightness-row input', 'gaming', tab), 140)
  await set(first('.period-cell:nth-child(2) input', 'gaming', tab), 19)
  expect(first('.mode-summary', 'gaming', tab)).toHaveTextContent('140% bri')
  expect(first('.mode-summary', 'gaming', tab)).toHaveTextContent('vol 22/19/6')
  expect(first('.mode-summary', 'gaming', stale)).toHaveTextContent('120% bri')
  expect(first('.mode-summary', 'gaming', stale)).toHaveTextContent('vol 22/15/6')

  await fireEvent.click(first('.mode-head', 'working', stale))
  await set(first('.brightness-row input', 'working', stale), 110)
  await set(first('.period-cell input', 'gaming', stale), 42)
  expect(vi.mocked(apiPost).mock.calls).toEqual([
    [brightnessPath, { gaming: 1.4 }],
    [volumePath, { gaming: { evening: 19 } }],
    [brightnessPath, { working: 1.1 }],
    [volumePath, { gaming: { day: 42 } }],
  ])
  expect(first('.brightness-row input', 'gaming', stale)).toHaveValue('140')
  expect(first('.brightness-row input', 'working', stale)).toHaveValue('110')
  expect(first('.mode-summary', 'gaming', stale)).toHaveTextContent('vol 42/19/6')
  expect(first('.mode-summary', 'working', stale)).toHaveTextContent('vol 22/15/9')
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(apiPut).not.toHaveBeenCalled()
})

it('sends one deliberate brightness edit and excludes rejected values from other modes', async () => {
  const save = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(save.promise)
  render(ModesSection)
  await screen.findByText('Saved scene')
  const slider = first('.brightness-row input')
  await fireEvent.input(slider, { target: { value: '140' } })
  expect(apiPost).not.toHaveBeenCalled()
  await fireEvent.change(slider)
  expect(screen.getByRole('status')).toHaveTextContent('gaming brightness')
  expect(slider).toBeDisabled()
  save.reject(new Error('Rejected'))
  expect(await screen.findByRole('alert')).toHaveTextContent('Brightness save unconfirmed')
  expect(slider).toHaveValue('120')
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config: { ...brightness, working: 1.15 } })
  await fireEvent.click(first('.mode-head', 'working'))
  await set(first('.brightness-row input', 'working'), 115)
  expect(vi.mocked(apiPost).mock.calls).toEqual([
    [brightnessPath, { gaming: 1.4 }],
    [brightnessPath, { working: 1.15 }],
  ])
  expect(apiPut).not.toHaveBeenCalled()
})

it('reconciles an uncertain complete volume curve before the next period edit', async () => {
  render(ModesSection)
  await screen.findByText('Saved scene')
  const latest = { ...volume, gaming: { ...curve, fade_duration_s: 7 } }
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('Timed out'))
  vi.mocked(apiGet).mockResolvedValueOnce(latest)
  const sliders = document.querySelectorAll('[data-mode=gaming] .period-sliders input')
  await set(sliders[0], 42)
  expect(await screen.findByRole('alert')).toHaveTextContent('Volume save unconfirmed')
  expect(first('.fade-input')).toHaveValue(7)
  expect(sliders[0]).toHaveValue('22')
  vi.mocked(apiPost).mockResolvedValueOnce({
    status: 'ok', config: { ...latest, gaming: { ...latest.gaming, evening: 19 } },
  })
  await set(sliders[1], 19)
  expect(vi.mocked(apiPost).mock.calls).toEqual([
    [volumePath, { gaming: { day: 42 } }],
    [volumePath, { gaming: { evening: 19 } }],
  ])
  expect(first('.fade-input')).toHaveValue(7)
  expect(apiPut).not.toHaveBeenCalled()
})

it.each([
  { status: 'ok', config: brightness },
  { status: 'ok', config: { gaming: 1.4 } },
  { status: 'error', config: { ...brightness, gaming: 1.4 } },
])('rereads unconfirmed brightness without retrying the save %#', async response => {
  render(ModesSection)
  await screen.findByText('Saved scene')
  vi.mocked(apiPost).mockResolvedValueOnce(response)
  vi.mocked(apiGet).mockResolvedValueOnce({ ...brightness, gaming: 0.9 })
  const slider = first('.brightness-row input')
  await set(slider, 140)
  expect(await screen.findByRole('alert')).toHaveTextContent('Brightness save unconfirmed')
  expect(slider).toHaveValue('90')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(brightnessPath, { gaming: 1.4 })
  expect(apiGet).toHaveBeenLastCalledWith(liveBrightnessPath)
  expect(apiPut).not.toHaveBeenCalled()
})

it('keeps a rejected fade at its confirmed value when the reread is unchanged', async () => {
  render(ModesSection)
  await screen.findByText('Saved scene')
  const fade = first('.fade-input')
  expect(fade).toHaveValue(4)
  const save = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(save.promise)
  await fireEvent.change(fade, { target: { value: '6' } })
  expect(fade).toBeDisabled()
  expect(fade).toHaveValue(4)
  save.reject(new Error('Rejected'))
  expect(await screen.findByRole('alert')).toHaveTextContent('Volume save unconfirmed')
  expect(fade).toBeEnabled()
  expect(fade).toHaveValue(4)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(volumePath, { gaming: { fade_duration_s: 6 } })
  expect(apiGet).toHaveBeenLastCalledWith(volumePath)
  expect(apiPut).not.toHaveBeenCalled()
})

it('keeps the missing live brightness warning during a successful volume edit', async () => {
  vi.mocked(apiGet).mockRejectedValueOnce(new Error('Engine unavailable'))
  render(ModesSection)
  await screen.findByText('Saved scene')
  expect(apiGet).toHaveBeenNthCalledWith(1, liveBrightnessPath)
  expect(document.querySelector('.brightness-row')).toBeNull()
  vi.mocked(apiPost).mockResolvedValueOnce({
    status: 'ok', config: { ...volume, gaming: { ...curve, day: 42 } },
  })
  await set(first('.period-cell input'), 42)
  expect(first('.mode-summary')).toHaveTextContent('vol 42/15/6')
  expect(screen.getByRole('alert')).toHaveTextContent('Brightness settings unavailable')
})

it('rereads a mismatched fade and shows the complete saved curve', async () => {
  render(ModesSection)
  await screen.findByText('Saved scene')
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config: volume })
  vi.mocked(apiGet).mockResolvedValueOnce({
    ...volume, gaming: { ...curve, night: 10, fade_duration_s: 8 },
  })
  await fireEvent.change(first('.fade-input'), { target: { value: '6' } })
  expect(await screen.findByRole('alert')).toHaveTextContent('Volume save unconfirmed')
  expect(first('.fade-input')).toHaveValue(8)
  expect(first('.mode-summary')).toHaveTextContent('vol 22/15/10')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(volumePath, { gaming: { fade_duration_s: 6 } })
  expect(apiGet).toHaveBeenLastCalledWith(volumePath)
  expect(apiPut).not.toHaveBeenCalled()
})

it('withholds volume controls if neither response supplies complete valid curves', async () => {
  render(ModesSection)
  await screen.findByText('Saved scene')
  vi.mocked(apiPost).mockResolvedValueOnce({
    status: 'ok', config: { ...volume, gaming: { ...curve, day: 42 }, working: { ...curve, night: 101 } },
  })
  vi.mocked(apiGet).mockResolvedValueOnce({ gaming: curve })
  await set(first('.period-cell input'), 42)
  expect(await screen.findByRole('alert')).toHaveTextContent('Could not verify volume')
  expect(document.querySelector('.period-sliders')).toBeNull()
  expect(first('.brightness-row input')).toBeEnabled()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(volumePath, { gaming: { day: 42 } })
  expect(apiGet).toHaveBeenLastCalledWith(volumePath)
  expect(apiPut).not.toHaveBeenCalled()

  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config: { ...brightness, gaming: 1.4 } })
  await set(first('.brightness-row input'), 140)
  expect(first('.mode-summary')).toHaveTextContent('140% bri')
  expect(screen.getByRole('alert')).toHaveTextContent('Could not verify volume')
})

it.each(['volume', 'brightness'])('explains a denied %s edit while checking the result, even when the check fails', async field => {
  render(ModesSection)
  await screen.findByText('Saved scene')
  const readback = Promise.withResolvers()
  const failure = requestFailure('POST', field === 'volume' ? volumePath : brightnessPath, 403, 'private')
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  vi.mocked(apiPost).mockRejectedValueOnce(failure)
  vi.mocked(apiGet).mockReturnValueOnce(readback.promise)
  if (field === 'volume') await fireEvent.change(first('.fade-input'), { target: { value: '8' } })
  else await set(first('.brightness-row input'), 145)
  await waitFor(() => expect(dismiss).toHaveBeenCalledTimes(1))
  expect(screen.getByText(/Access denied.*403/)).toBeVisible()
  readback.reject(requestFailure('GET', field === 'volume' ? volumePath : liveBrightnessPath, 503, 'private'))
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/Access denied.*403.*Could not verify.*503/))
  expect(document.body.textContent).not.toMatch(/private|\/api\//)
  expect(apiPost).toHaveBeenCalledTimes(1)
})
