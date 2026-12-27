import { beforeEach, expect, it, vi } from 'vitest'
import { render, fireEvent, screen, waitFor } from '@testing-library/svelte'
import ModesSection from '../../src/routes/settings/sections/ModesSection.svelte'
import { apiGet, apiPut, apiDelete } from '$lib/api.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPut: vi.fn(), apiDelete: vi.fn() }))
const brightness = { gaming: 1.2, working: 1, watching: 1, cooking: 1, social: 1, relax: 0.8 }
const curve = { day: 22, evening: 15, night: 6, fade_duration_s: 4 }
let overrides
beforeEach(() => {
  vi.resetAllMocks()
  overrides = [{ mode: 'gaming', time_period: 'day', scene_name: 'Saved scene' }]
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path.endsWith('/mode-brightness')) return brightness
    if (path.endsWith('/mode-volume')) return { gaming: curve }
    if (path.endsWith('/mode-scenes')) return { overrides }
    return { scenes: [{ id: 'new', source: 'preset', display_name: 'Another scene' }] }
  })
  vi.mocked(apiPut).mockResolvedValue({ status: 'ok' })
})
function first(selector, mode = 'gaming') {
  const element = document.querySelector('[data-mode=' + mode + '] ' + selector)
  if (!element) throw new Error('Missing control ' + selector)
  return element
}
const set = async (slider, value) => {
  await fireEvent.input(slider, { target: { value: String(value) } })
  await fireEvent.change(slider)
}

it('shows loaded and replaced scene labels and current values in the open accordion', async () => {
  vi.mocked(apiPut).mockImplementationOnce(async () => {
    overrides = [{ mode: 'gaming', time_period: 'day', scene_name: 'Another scene' }]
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

it('sends one deliberate brightness edit and excludes rejected values from other modes', async () => {
  const save = Promise.withResolvers()
  vi.mocked(apiPut).mockReturnValueOnce(save.promise)
  render(ModesSection)
  await screen.findByText('Saved scene')
  const slider = first('.brightness-row input')
  await fireEvent.input(slider, { target: { value: '140' } })
  expect(apiPut).not.toHaveBeenCalled()
  await fireEvent.change(slider)
  expect(screen.getByRole('status')).toHaveTextContent('gaming brightness')
  expect(slider).toBeDisabled()
  save.reject(new Error('Rejected'))
  await screen.findByRole('alert')
  expect(slider).toHaveValue('120')
  await fireEvent.click(first('.mode-head', 'working'))
  await set(first('.brightness-row input', 'working'), 115)
  expect(apiPut).toHaveBeenLastCalledWith('/api/automation/mode-brightness', { ...brightness, working: 1.15 })
})

it('reconciles an uncertain complete volume curve before the next period edit', async () => {
  render(ModesSection)
  await screen.findByText('Saved scene')
  vi.mocked(apiPut).mockRejectedValueOnce(new Error('Timed out'))
  vi.mocked(apiGet).mockResolvedValueOnce({ gaming: { ...curve, fade_duration_s: 7 } })
  const sliders = document.querySelectorAll('[data-mode=gaming] .period-sliders input')
  await set(sliders[0], 42)
  await screen.findByRole('alert')
  await set(sliders[1], 19)
  expect(apiPut).toHaveBeenLastCalledWith('/api/automation/mode-volume', {
    gaming: { ...curve, evening: 19, fade_duration_s: 7 },
  })
})
