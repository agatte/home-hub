import { beforeEach, expect, it, vi } from 'vitest'
import { render, fireEvent, screen, waitFor } from '@testing-library/svelte'
import { get } from 'svelte/store'
import { tick } from 'svelte'
import AmbientSettings from '$lib/components/AmbientSettings.svelte'
import { ambient } from '$lib/stores/ambient.js'
import { apiPost } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'

vi.mock('$lib/api.js', () => ({ apiPost: vi.fn() }))

const initial = get(ambient)
const state = {
  ...initial, sound: 'rain.mp3', sound_url: '/rain.mp3', sound_label: 'Rain', playing: true,
  available_sounds: [{ filename: 'rain.mp3', label: 'Rain' }],
  mode_sounds: { working: 'rain.mp3' }, sonos_mode_volume_overrides: { working: 8 },
}
const config = '/api/ambient/config'
const message = 'private diagnostic /api/ambient?owner=private'
const post = vi.mocked(apiPost)
const button = (name) => screen.getByRole('button', { name })

beforeEach(() => {
  post.mockReset()
  ambient.set(state)
})

it('distinguishes the initial or missing list from a full empty report without issuing requests', async () => {
  ambient.set(initial)
  render(AmbientSettings)
  for (const report of [
    initial, null, { status: 'error', detail: message }, { ...initial, available_sounds: [null] },
    { ...initial, available_sounds: [...state.available_sounds, ...state.available_sounds] },
  ]) {
    // Mirror the unvalidated REST payload accepted by the initial store read.
    ambient.set(/** @type {typeof initial} */ (report))
    await tick()
    expect(screen.getByRole('status')).toHaveTextContent(/sound list.*refresh/i)
    expect(document.body).not.toHaveTextContent(/installed|gitignored|private diagnostic|backend\/static/i)
    expect(screen.queryByRole('button')).toBeNull()
  }
  ambient.set({ ...initial, sound_url: null })
  await tick()
  expect(screen.getByRole('status')).toHaveTextContent(/no ambient sounds.*listed/i)
  ambient.set(state)
  await tick()
  expect(button('Pause ambient sound')).toBeEnabled()
  expect(post).not.toHaveBeenCalled()
})

it.each([
  ['pause', true, { status: 'error', detail: message }],
  ['resume', false, null],
  ['stop', true, { status: 'unknown' }],
])('shows an unconfirmed %s near the controls and keeps the reported selection', async (action, playing, reply) => {
  ambient.set({ ...state, playing })
  const { container } = render(AmbientSettings)
  post.mockResolvedValueOnce(reply).mockResolvedValueOnce({ status: 'ok' })
  const control = button(new RegExp(action + ' ambient sound', 'i'))
  await fireEvent.click(control)
  const alert = screen.getByRole('alert')
  expect(alert).toHaveTextContent(new RegExp(action + '.*unconfirmed.*Sonos', 'i'))
  expect(alert).not.toHaveTextContent(message)
  expect(container.querySelector('.settings-card')).toContainElement(alert)
  expect(post).toHaveBeenCalledExactlyOnceWith('/api/ambient/' + action, {})
  expect(control).toBeEnabled()
  await fireEvent.click(control)
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.queryByText(/Now playing on Sonos/)).toBeNull()
  expect(post).toHaveBeenCalledTimes(2)
  expect(get(ambient)).toEqual({ ...state, playing })
})

it('shows only safe request guidance, including typed access errors', async () => {
  const denied = requestFailure('POST', config, 403, message)
  const dismiss = vi.fn()
  denied.dismissToast = dismiss
  post.mockRejectedValueOnce(denied).mockRejectedValueOnce(new Error(message))
  render(AmbientSettings)
  const toggle = button('Play on Sonos')
  await fireEvent.click(toggle)
  expect(screen.getByRole('alert').textContent).toBe(denied.message)
  expect(dismiss).toHaveBeenCalledTimes(1)
  expect(toggle).toHaveAttribute('aria-pressed', 'true')
  expect(post).toHaveBeenCalledExactlyOnceWith(config, { sonos_enabled: false })
  await fireEvent.click(button('Stop ambient sound'))
  expect(screen.getByText(/Stop.*unconfirmed/i)).toBeVisible()
  expect(document.body).not.toHaveTextContent(message)
  expect(post).toHaveBeenLastCalledWith('/api/ambient/stop', {})
})

it('keeps the Stop failure toast when Settings closed before the response', async () => {
  const pending = Promise.withResolvers()
  const failure = requestFailure('POST', '/api/ambient/stop', 503, message)
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  post.mockReturnValueOnce(pending.promise)
  const view = render(AmbientSettings)
  await fireEvent.click(button('Stop ambient sound'))
  view.unmount()
  pending.reject(failure)
  await tick()
  expect(dismiss).not.toHaveBeenCalled()
  expect(post).toHaveBeenCalledExactlyOnceWith('/api/ambient/stop', {})
})

it('keeps the last reported mode choices after rejected replies', async () => {
  post.mockResolvedValue({ status: 'error', detail: message })
  render(AmbientSettings)
  const sound = screen.getByRole('combobox', { name: 'Working sound' })
  const auto = screen.getByRole('checkbox', { name: 'Working auto-play' })
  await fireEvent.change(sound, { target: { value: '' } })
  expect(post).toHaveBeenLastCalledWith(config, { mode_sounds: { working: null } })
  expect(sound).toHaveValue('rain.mp3')
  expect(screen.getByRole('alert')).toHaveTextContent(/Working sound.*unconfirmed.*refresh/i)
  await fireEvent.click(auto)
  expect(post).toHaveBeenLastCalledWith(config, { mode_auto_play: { working: true } })
  expect(auto).not.toBeChecked()
  expect(screen.getByText(/Working auto-play.*unconfirmed/i)).toBeVisible()
  await fireEvent.click(button('Use default Sonos volume for Working'))
  expect(post).toHaveBeenLastCalledWith(config, { sonos_mode_volume_overrides: { working: null } })
  expect(screen.getByText(/Working volume.*unconfirmed/i)).toBeVisible()
  expect(screen.getAllByRole('alert')).toHaveLength(3)
  expect(post).toHaveBeenCalledTimes(3)
  expect(get(ambient)).toEqual(state)
})

it('keeps volume requests independent and ignores a late reply for a replaced value', async () => {
  const request = Promise.withResolvers()
  post.mockReturnValueOnce(request.promise)
    .mockResolvedValueOnce(null).mockResolvedValueOnce({ status: 'ok' }).mockResolvedValueOnce({})
  render(AmbientSettings)
  const [present, away, working] = screen.getAllByRole('slider')
  await fireEvent.change(present, { target: { value: '10' } })
  await fireEvent.change(away, { target: { value: '24' } })
  expect(screen.getByRole('alert')).toHaveTextContent(/Away volume.*unconfirmed/i)
  await fireEvent.change(present, { target: { value: '13' } })
  request.resolve({ status: 'error' })
  await waitFor(() => expect(button('Play on Sonos')).toBeEnabled())
  expect(screen.getByRole('alert')).toHaveTextContent(/Away volume.*unconfirmed/i)
  await fireEvent.change(working, { target: { value: '15' } })
  expect(screen.getByText(/Working volume.*unconfirmed/i)).toBeVisible()
  expect(post.mock.calls).toEqual([
    [config, { sonos_present_volume: 10 }], [config, { sonos_away_volume: 24 }],
    [config, { sonos_present_volume: 13 }], [config, { sonos_mode_volume_overrides: { working: 15 } }],
  ])
})

it('requires a consistent Sonos report before showing that a sound is playing', async () => {
  render(AmbientSettings)
  for (const report of [
    { sonos_ambient_pending: true },
    // Pause and stop may clear the selection before Sonos releases playback.
    { playing: false, sonos_ambient_active: true },
    { playing: false, sound: null, sound_label: null, sonos_ambient_active: true },
  ]) {
    ambient.set({ ...state, ...report })
    await tick()
    expect(screen.getByText(/playback unconfirmed/i)).toBeVisible()
    expect(screen.queryByText(/Now playing on Sonos|^Paused$/)).toBeNull()
  }
  ambient.set({ ...state, sonos_ambient_active: true })
  await tick()
  expect(screen.getByText(/Now playing on Sonos.*Rain/)).toBeVisible()
  expect(post).not.toHaveBeenCalled()
})

it('keeps an unconfirmed stop visible when the sound list disappears during the request', async () => {
  const request = Promise.withResolvers()
  post.mockReturnValueOnce(request.promise)
  render(AmbientSettings)
  await fireEvent.click(button('Stop ambient sound'))
  expect(button('Stop ambient sound')).toBeDisabled()
  ambient.set({ ...initial, sound_url: null })
  await tick()
  request.resolve(null)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Stop unconfirmed.*Sonos/i)
  expect(post).toHaveBeenCalledExactlyOnceWith('/api/ambient/stop', {})
})

it('shows confirmed mode changes only when the state arrives', async () => {
  post.mockResolvedValue({ status: 'ok' })
  render(AmbientSettings)
  const auto = screen.getByRole('checkbox', { name: 'Working auto-play' })
  await fireEvent.click(auto)
  expect(auto).not.toBeChecked()
  ambient.set({ ...state, mode_auto_play: { working: true } })
  await tick()
  expect(auto).toBeChecked()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(post).toHaveBeenCalledExactlyOnceWith(config, { mode_auto_play: { working: true } })
})

it.each(['auto-play', 'sound'])('keeps a delayed Working %s failure after a volume success', async field => {
  const request = Promise.withResolvers()
  post.mockReturnValueOnce(request.promise).mockResolvedValueOnce({ status: 'ok' })
  render(AmbientSettings)
  if (field === 'auto-play') {
    await fireEvent.click(screen.getByRole('checkbox', { name: 'Working auto-play' }))
  } else {
    await fireEvent.change(screen.getByRole('combobox', { name: 'Working sound' }), { target: { value: '' } })
  }
  await fireEvent.change(screen.getAllByRole('slider')[2], { target: { value: '20' } })
  expect(post).toHaveBeenLastCalledWith(config, { sonos_mode_volume_overrides: { working: 20 } })
  request.resolve({ status: 'error', detail: message })
  await waitFor(() => expect(button('Play on Sonos')).toBeEnabled())
  expect(screen.getByRole('alert')).toHaveTextContent(new RegExp('Working ' + field + '.*unconfirmed', 'i'))
  expect(post).toHaveBeenCalledTimes(2)
})

it.each(['Pause', 'Stop'])('retires the old playing label after %s until a fresh speaker report', async action => {
  post.mockResolvedValue({ status: 'ok' })
  ambient.set({ ...state, sonos_ambient_active: true })
  render(AmbientSettings)
  expect(screen.getByText(/Now playing on Sonos/)).toBeVisible()
  await fireEvent.click(button(action + ' ambient sound'))
  expect(screen.queryByText(/Now playing on Sonos/)).toBeNull()
  expect(screen.getByText(/playback unconfirmed.*refresh/i)).toBeVisible()
  expect(button('Stop ambient sound')).toBeEnabled()
  expect(post).toHaveBeenCalledExactlyOnceWith('/api/ambient/' + action.toLowerCase(), {})
  ambient.set({ ...state, playing: false, sound: null, sound_label: null })
  await tick()
  expect(screen.queryByText(/playback unconfirmed/i)).toBeNull()
  expect(screen.queryByRole('button', { name: 'Stop ambient sound' })).toBeNull()
  ambient.set({ ...state, sonos_ambient_active: true })
  await tick()
  expect(screen.getByText(/Now playing on Sonos/)).toBeVisible()
  expect(post).toHaveBeenCalledTimes(1)
})

it('accepts a fresh state that arrives before the command reply', async () => {
  const request = Promise.withResolvers()
  post.mockReturnValueOnce(request.promise)
  ambient.set({ ...state, playing: false })
  render(AmbientSettings)
  await fireEvent.click(button('Resume ambient sound'))
  expect(screen.queryByText(/^Paused$/)).toBeNull()
  ambient.set({ ...state, sonos_ambient_active: true })
  await tick()
  request.resolve({ status: 'ok' })
  await waitFor(() => expect(button('Pause ambient sound')).toBeEnabled())
  expect(screen.getByText(/Now playing on Sonos/)).toBeVisible()
  expect(post).toHaveBeenCalledExactlyOnceWith('/api/ambient/resume', {})
})

it('does not turn a partial report into default settings or make up a speaker state', async () => {
  const listOnly = { available_sounds: state.available_sounds }
  ambient.set(/** @type {typeof initial} */ (listOnly))
  render(AmbientSettings)
  expect(screen.getByRole('status')).toHaveTextContent(/ambient settings.*refresh/i)
  expect(screen.queryByRole('button')).toBeNull()
  expect(screen.queryByRole('slider')).toBeNull()
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect(screen.queryByText(/^OFF$|Sonos disabled|Now playing on Sonos/)).toBeNull()
  expect(post).not.toHaveBeenCalled()
  ambient.set(state)
  await tick()
  expect(button('Play on Sonos')).toBeEnabled()
})

it.each([
  { sonos_ambient_active: true },
  { playing: true, sound: 'rain.mp3' },
  { ...state, sonos_present_volume: null },
  { ...state, mode_auto_play: null },
  { ...state, available_sounds: [] },
])('keeps explicit Stop available on incomplete playback reports %#', async report => {
  post.mockResolvedValueOnce({ status: 'ok' })
  ambient.set(/** @type {typeof initial} */ ({ available_sounds: state.available_sounds, ...report }))
  render(AmbientSettings)
  expect(screen.getByRole('status')).toHaveTextContent(/refresh/i)
  expect(screen.getAllByRole('button')).toEqual([button('Stop ambient sound')])
  expect(screen.queryByRole('slider')).toBeNull()
  expect(post).not.toHaveBeenCalled()
  await fireEvent.click(button('Stop ambient sound'))
  expect(post).toHaveBeenCalledExactlyOnceWith('/api/ambient/stop', {})
})
