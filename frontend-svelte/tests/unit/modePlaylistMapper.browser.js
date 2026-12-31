import { beforeEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte'
import ModePlaylistMapper from '$lib/components/ModePlaylistMapper.svelte'
import { apiGet, apiPost } from '$lib/api.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiDelete: vi.fn() }))

beforeEach(() => { vi.resetAllMocks() })

const old = { title: 'Old', uri: 'old', source: 'favorite', playback_supported: true }
const newer = { title: 'New', uri: 'new', source: 'playlist', playback_supported: true }
const entry = { id: 3, mode: 'gaming', favorite_title: 'Old', auto_play: false, vibe: null, priority: 0 }
const report = (gaming, favorites = [old, newer]) => ({
  mappings: { gaming, working: [], watching: [], social: [], relax: [], cooking: [], pregameday: [] },
  favorites,
})
const receipt = (id, favorite_title) => ({ status: 'ok', id, mode: 'gaming', favorite_title, vibe: null })

it('keeps refresh disabled through the request and favorites reload', async () => {
  const refresh = Promise.withResolvers()
  const reload = Promise.withResolvers()
  vi.mocked(apiGet).mockResolvedValueOnce(report([], [old]))
    .mockReturnValueOnce(reload.promise)
  vi.mocked(apiPost).mockReturnValueOnce(refresh.promise)
  render(ModePlaylistMapper)
  const select = await screen.findByLabelText('Add favorite for gaming mode')
  const button = screen.getByTitle('Refresh Sonos favorites')
  expect(button).toBeEnabled()
  await fireEvent.click(button)
  expect(button).toBeDisabled()
  expect(button).toHaveTextContent('↻ Refresh favorites')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/sonos/favorites/refresh')
  refresh.resolve({ status: 'ok', favorites: [newer] })
  await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(2))
  expect(button).toBeDisabled()
  reload.resolve(report([], [newer]))
  await waitFor(() => expect(button).toBeEnabled())
  expect(within(select).getByRole('option', { name: 'New' })).toBeInTheDocument()
})

it('replaces a saved ID in place, using the submitted selection, and appends a new ID', async () => {
  const updated = { ...entry, auto_play: true }
  vi.mocked(apiGet).mockResolvedValueOnce(report([entry]))
    .mockResolvedValueOnce(report([updated]))
    .mockResolvedValueOnce(report([updated, { ...entry, id: 5, favorite_title: 'New' }]))
  const save = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(save.promise)
  render(ModePlaylistMapper)
  const select = await screen.findByLabelText('Add favorite for gaming mode')
  const row = select.closest('.mode-playlist-row')
  if (!(row instanceof HTMLElement)) throw new Error('Missing playlist row')
  const add = within(row).getByTitle('Add mapping')
  await fireEvent.change(select, { target: { value: 'Old' } })
  await fireEvent.click(within(row).getByTitle('Manual play only'))
  await fireEvent.click(add)
  expect(select).toBeDisabled()
  expect(apiPost).toHaveBeenCalledWith('/api/music/mode-playlists', {
    mode: 'gaming', favorite_title: 'Old', auto_play: true, vibe: null,
  })
  await fireEvent.change(select, { target: { value: 'New' } })
  save.resolve(receipt(3, 'Old'))
  await waitFor(() => expect(row.querySelector('.entry-auto')).toHaveTextContent('Auto'))
  const titles = () => Array.from(row.querySelectorAll('.entry-title'), el => el.textContent)
  expect(titles()).toEqual(['Old'])
  vi.mocked(apiPost).mockResolvedValueOnce(receipt(5, 'New'))
  await fireEvent.change(select, { target: { value: 'New' } })
  await fireEvent.click(add)
  await waitFor(() => expect(titles()).toEqual(['Old', 'New']))
})
