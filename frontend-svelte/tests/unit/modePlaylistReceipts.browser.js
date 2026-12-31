import { beforeEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte'
import MusicSection from '../../src/routes/settings/sections/MusicSection.svelte'
import { apiDelete, apiGet, apiPost } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiDelete: vi.fn() }))

const path = '/api/music/mode-playlists'
const refresh = '/api/sonos/favorites/refresh'
const favorite = { title: 'Morning', uri: 'synthetic', source: 'favorite', playback_supported: true }
const request = { mode: 'gaming', favorite_title: favorite.title, vibe: 'focus', auto_play: true }
const entry = { ...request, priority: 0, id: 3 }
const receipt = { status: 'ok', mode: 'gaming', favorite_title: favorite.title, vibe: 'focus', id: 3 }
/**
 * @param {unknown[]} [gaming]
 * @param {unknown[]} [favorites]
 */
const report = (gaming = [entry], favorites = [favorite]) => ({
  mappings: { gaming, working: [], watching: [], social: [], relax: [], cooking: [], pregameday: [] },
  favorites,
})
const gamingPicker = 'Add favorite for gaming mode'

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(apiGet).mockResolvedValue(report())
})

async function prepareAdd() {
  vi.mocked(apiGet).mockResolvedValueOnce(report([]))
  const view = render(MusicSection)
  const select = await screen.findByLabelText(gamingPicker)
  const row = select.closest('.mode-playlist-row')
  if (!(row instanceof HTMLElement)) throw new Error('Missing gaming row')
  await fireEvent.change(select, { target: { value: favorite.title } })
  await fireEvent.change(screen.getByLabelText('Vibe for gaming mode'), { target: { value: 'focus' } })
  await fireEvent.click(within(row).getByTitle('Manual play only'))
  return { view, select, row, add: within(row).getByTitle('Add mapping') }
}

/** @param {string} action */
async function playlistAction(action) {
  if (action === 'add') {
    const { view, add } = await prepareAdd()
    return { view, button: add }
  }
  const view = render(MusicSection)
  const button = await screen.findByTitle(action === 'remove' ? 'Remove' : 'Refresh Sonos favorites')
  return { view, button }
}

it.each([
  { action: 'add', previous: 'refresh' }, { action: 'remove', previous: 'add' }, { action: 'refresh', previous: 'remove' },
])('silences the late $action read but preserves the previous $previous write toast', async ({ action, previous }) => {
  const write = Promise.withResolvers()
  const read = Promise.withResolvers()
  const lost = previous === 'remove' ? requestFailure('DELETE', path + '/3', 503)
    : requestFailure('POST', previous === 'add' ? path : refresh, 503)
  const stale = requestFailure('GET', path, 503)
  const dismissWrite = vi.fn(), dismissRead = vi.fn()
  lost.dismissToast = dismissWrite
  stale.dismissToast = dismissRead
  const old = await playlistAction(previous)
  vi.mocked(previous === 'remove' ? apiDelete : apiPost).mockReturnValueOnce(write.promise)
  await fireEvent.click(old.button)
  old.view.unmount()
  const current = await playlistAction(action)
  // A mismatched removal receipt also triggers a verification read.
  if (action === 'remove') vi.mocked(apiDelete).mockResolvedValueOnce({ status: 'ok', id: 9 })
  else vi.mocked(apiPost).mockResolvedValueOnce(action === 'add' ? receipt : { status: 'ok', favorites: [] })
  vi.mocked(apiGet).mockReturnValueOnce(read.promise)
  await fireEvent.click(current.button)
  await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(3))
  write.reject(lost)
  await expect(write.promise).rejects.toBe(lost)
  current.view.unmount()
  read.reject(stale)
  await expect(read.promise).rejects.toBe(stale)
  expect(dismissWrite).not.toHaveBeenCalled()
  expect(dismissRead).toHaveBeenCalledTimes(1)
  expect(apiGet).toHaveBeenCalledTimes(3)
  expect(vi.mocked(apiPost).mock.calls.length + vi.mocked(apiDelete).mock.calls.length).toBe(2)
})

it.each([
  { action: 'add', close: 'outer' }, { action: 'remove', close: 'inner' }, { action: 'refresh', close: 'outer' },
  { action: 'add', close: '' }, { action: 'remove', close: '' }, { action: 'refresh', close: '' },
])('keeps one $action warning when the $close drawer closes or remains open', async ({ action, close }) => {
  const { button } = await playlistAction(action)
  const section = button.closest('.mode-playlist-mapper')
  if (!section) throw new Error('Missing assignments panel')
  const outer = document.createElement('details'), inner = document.createElement('details')
  outer.open = inner.open = true
  section.before(outer)
  outer.append(inner)
  inner.append(section)
  const pending = Promise.withResolvers()
  const failure = action === 'remove' ? requestFailure('DELETE', path + '/3', 503, 'private')
    : requestFailure('POST', action === 'add' ? path : refresh, 503, 'private')
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  const command = vi.mocked(action === 'remove' ? apiDelete : apiPost)
  command.mockReturnValueOnce(pending.promise)
  await fireEvent.click(button)
  if (close) (close === 'outer' ? outer : inner).open = false
  pending.reject(failure)
  await waitFor(() => expect(section).toHaveAttribute('aria-busy', 'false'))
  expect(dismiss).toHaveBeenCalledTimes(close ? 0 : 1)
  outer.open = inner.open = true
  expect(screen.getByRole('alert')).toHaveTextContent(/unconfirmed/i)
  if (!close) expect(screen.getByRole('alert')).toHaveTextContent(/503/)
  expect(screen.getByRole('alert')).not.toHaveTextContent('private')
  expect(command).toHaveBeenCalledTimes(1)
})

it('dismisses a stale assignment read toast after leaving Settings', async () => {
  const pending = Promise.withResolvers()
  const failure = requestFailure('GET', path, 503, 'private')
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  vi.mocked(apiGet).mockReturnValueOnce(pending.promise)
  const view = render(MusicSection)
  expect(apiGet).toHaveBeenCalledExactlyOnceWith(path, { cache: 'no-store' })
  view.unmount()
  pending.reject(failure)
  await expect(pending.promise).rejects.toBe(failure)
  expect(dismiss).toHaveBeenCalledTimes(1)
  expect(apiPost).not.toHaveBeenCalled()
  expect(apiDelete).not.toHaveBeenCalled()
})

it('distinguishes a failed read from no reported favorites and rechecks without a command', async () => {
  const failure = requestFailure('GET', path, 503, 'private')
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  vi.mocked(apiGet).mockRejectedValueOnce(failure)
    .mockResolvedValueOnce(report([], []))
  render(MusicSection)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Playlist assignments unavailable.*503/)
  expect(dismiss).toHaveBeenCalledTimes(1)
  expect(screen.queryByText(/No .*favorites|private|bandit/i)).toBeNull()
  await fireEvent.click(screen.getByRole('button', { name: 'Check assignments again' }))
  expect(await screen.findByText(/No favorites were reported/)).toBeVisible()
  expect(apiGet).toHaveBeenCalledTimes(2)
  expect(apiPost).not.toHaveBeenCalled()
  expect(apiDelete).not.toHaveBeenCalled()
})

it('checks the reported auto-play setting before accepting a successful add response', async () => {
  const { select, row, add } = await prepareAdd()
  vi.mocked(apiPost).mockResolvedValueOnce(receipt)
  vi.mocked(apiGet).mockResolvedValueOnce(report([{ ...entry, auto_play: false }]))
  await fireEvent.click(add)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Playlist save unconfirmed/)
  expect(row.querySelector('.entry-auto')).toHaveTextContent('Manual')
  expect(select).toHaveValue(favorite.title)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(path, request)
})

it('does not drop a mapping on an unrelated delete response', async () => {
  render(MusicSection)
  const button = await screen.findByTitle('Remove')
  vi.mocked(apiDelete).mockResolvedValueOnce({ status: 'ok', id: 5 })
  await fireEvent.click(button)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Removal unconfirmed/)
  expect(screen.getByTitle('Remove')).toBeEnabled()
  expect(apiDelete).toHaveBeenCalledExactlyOnceWith(path + '/3')
})

it.each([
  ['missing mode', { mappings: { gaming: [] }, favorites: [favorite] }],
  ['contradictory status', { ...report(), status: 'error', detail: 'private' }],
  ['duplicate ID', report([entry, entry])],
  ['wrong mode', report([{ ...entry, mode: 'working' }])],
  ['invalid ID', report([{ ...entry, id: -2 }])],
  ['ambiguous Auto', report([{ ...entry, auto_play: 'false' }])],
])('blocks edits on invalid assignments (%s)', async (_case, data) => {
  vi.mocked(apiGet).mockResolvedValueOnce(data)
  render(MusicSection)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Playlist assignments unavailable.*incomplete or inconsistent/i)
  expect(screen.queryByText(/private/)).toBeNull()
  expect(screen.queryByTitle('Remove')).toBeNull()
  expect(screen.queryByLabelText(gamingPicker)).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
  expect(apiDelete).not.toHaveBeenCalled()
})

it('keeps edits locked until Auto is reported and clears the confirmed draft', async () => {
  const { select, add } = await prepareAdd()
  const read = Promise.withResolvers()
  vi.mocked(apiPost).mockResolvedValueOnce(receipt)
  vi.mocked(apiGet).mockReturnValueOnce(read.promise)
  await fireEvent.click(add)
  await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(2))
  expect(apiGet).toHaveBeenLastCalledWith(path, { cache: 'no-store' })
  expect(add).toBeDisabled()
  expect(screen.getByTitle('Refresh Sonos favorites')).toBeDisabled()
  expect(screen.getByLabelText('Add favorite for working mode')).toBeDisabled()
  expect(screen.queryByTitle('Remove')).toBeNull()
  read.resolve(report())
  await waitFor(() => expect(select).toBeEnabled())
  expect(select).toHaveValue('')
  expect(screen.getByTitle('Remove')).toBeEnabled()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(path, request)
})

it('shows a matching report without claiming an unrelated write succeeded', async () => {
  const { select, add } = await prepareAdd()
  vi.mocked(apiPost).mockResolvedValueOnce({ ...receipt, favorite_title: 'private' })
  await fireEvent.click(add)
  expect(await screen.findByRole('alert')).toHaveTextContent('Playlist save unconfirmed')
  expect(screen.queryByText(/private/)).toBeNull()
  expect(select).toHaveValue(favorite.title)
  expect(screen.getByTitle('Remove')).toBeEnabled()
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it('recovers a lost write and unavailable readback with a read alone', async () => {
  const { add } = await prepareAdd()
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST', path, 'timeout'))
  vi.mocked(apiGet).mockRejectedValueOnce(new Error('private'))
  await fireEvent.click(add)
  const recheck = await screen.findByRole('button', { name: 'Check assignments again' })
  expect(screen.getByRole('alert')).toHaveTextContent(/Playlist save unconfirmed.*timed out.*assignments unavailable/)
  expect(screen.queryByText(/private/)).toBeNull()
  expect(screen.queryByLabelText(gamingPicker)).toBeNull()
  await fireEvent.click(recheck)
  expect(await screen.findByTitle('Remove')).toBeEnabled()
  expect(apiGet).toHaveBeenCalledTimes(3)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(path, request)
})

it('removes the acknowledged ID without a second read', async () => {
  render(MusicSection)
  vi.mocked(apiDelete).mockResolvedValueOnce({ status: 'ok', id: entry.id })
  await fireEvent.click(await screen.findByTitle('Remove'))
  await waitFor(() => expect(screen.queryByTitle('Remove')).toBeNull())
  expect(screen.queryByRole('alert')).toBeNull()
  expect(apiGet).toHaveBeenCalledTimes(1)
  expect(apiDelete).toHaveBeenCalledExactlyOnceWith(path + '/3')
})

it('shows the latest report after a lost removal reply without repeating it', async () => {
  render(MusicSection)
  const remove = await screen.findByTitle('Remove')
  vi.mocked(apiGet).mockResolvedValueOnce(report([]))
  vi.mocked(apiDelete).mockRejectedValueOnce(new Error('private'))
  await fireEvent.click(remove)
  await waitFor(() => expect(screen.queryByTitle('Remove')).toBeNull())
  expect(screen.getByRole('alert')).toHaveTextContent(/Removal unconfirmed/)
  expect(screen.queryByText(/private/)).toBeNull()
  expect(apiGet).toHaveBeenCalledTimes(2)
  expect(apiDelete).toHaveBeenCalledExactlyOnceWith(path + '/3')
})

it('preserves assignments and explains a failed favorites refresh', async () => {
  render(MusicSection)
  const refreshButton = await screen.findByTitle('Refresh Sonos favorites')
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST', refresh, 403, 'private'))
  await fireEvent.click(refreshButton)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Favorites refresh unconfirmed.*owner session.*403/i)
  expect(screen.queryByText(/private|No favorites/)).toBeNull()
  expect(screen.getByTitle('Remove')).toBeEnabled()
  expect(screen.queryByLabelText(gamingPicker)).toBeNull()
  expect(refreshButton).toBeEnabled()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(refresh)
})

it('respects Sonos playback support and resolves duplicate names as playlists first', async () => {
  const shortcut = { ...favorite, playback_supported: false }
  const playlist = { ...favorite, title: 'MORNING', source: 'playlist', uri: '' }
  vi.mocked(apiGet).mockResolvedValueOnce(report([entry], [
    shortcut, shortcut, playlist, { ...shortcut, title: 'Shortcut' },
    { title: 'Cloud link', source: 'favorite', uri: 'synthetic' },
  ]))
  render(MusicSection)
  const select = await screen.findByLabelText(gamingPicker)
  expect(within(select).getAllByRole('option', { name: /morning/i })).toHaveLength(1)
  expect(within(select).getByRole('option', { name: 'MORNING' })).toBeEnabled()
  expect(within(select).getByRole('option', { name: /Shortcut.*unsupported/ })).toBeDisabled()
  expect(within(select).getByRole('option', { name: /Cloud link.*unsupported/ })).toBeDisabled()
  expect(screen.queryByText('⚠ unsupported')).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it('does not start a follow-up read after leaving the section', async () => {
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  const { unmount } = render(MusicSection)
  await fireEvent.click(await screen.findByTitle('Refresh Sonos favorites'))
  unmount()
  pending.resolve({ status: 'ok', favorites: [] })
  await pending.promise
  expect(apiGet).toHaveBeenCalledTimes(1)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(refresh)
})
