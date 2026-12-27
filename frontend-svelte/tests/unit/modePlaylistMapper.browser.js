import { expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte'
import ModePlaylistMapper from '$lib/components/ModePlaylistMapper.svelte'
import { apiGet, apiPost } from '$lib/api.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiDelete: vi.fn() }))

it('replaces a saved ID in place, using the submitted selection, and appends a new ID', async () => {
  vi.mocked(apiGet).mockResolvedValue({
    mappings: { gaming: [{ id: 3, favorite_title: 'Old' }] },
    favorites: [{ title: 'Old', uri: 'old' }, { title: 'New', uri: 'new' }],
  })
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
  save.resolve({ id: 3 })
  await waitFor(() => expect(row.querySelector('.entry-auto')).toHaveTextContent('Auto'))
  const titles = () => Array.from(row.querySelectorAll('.entry-title'), el => el.textContent)
  expect(titles()).toEqual(['Old'])
  vi.mocked(apiPost).mockResolvedValueOnce({ id: 5 })
  await fireEvent.change(select, { target: { value: 'New' } })
  await fireEvent.click(add)
  await waitFor(() => expect(titles()).toEqual(['Old', 'New']))
})
