import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import ListeningChoices from '../../src/lib/components/ListeningChoices.svelte'
import { apiPost } from '../../src/lib/api.js'

vi.mock('../../src/lib/api.js', () => ({ apiPost: vi.fn() }))

const post = vi.mocked(apiPost)

beforeEach(() => vi.resetAllMocks())
afterEach(cleanup)

const album = {
  id: 'itunes_album:100', kind: 'album', title: 'Example Album', artist: 'Example Artist',
  familiarity: 'exploratory', matched_track: 'Example Track',
  apple_music_url: 'https://music.apple.com/us/album/example/100',
  sonos: 'not_verified',
}
const response = (choices, status = 'partial') => ({
  listening: { choices, status, actuation_allowed: false, session_playback_available: false },
})

it('requests a balanced mood preview only on deliberate selection and shows real destination', async () => {
  post.mockResolvedValue(response([album]))
  render(ListeningChoices)
  expect(apiPost).not.toHaveBeenCalled()
  await fireEvent.click(screen.getByRole('button', { name: 'Relaxing' }))
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/music/request/preview', {
    request: 'relaxing', listening: true, count: 6, tracks_per_artist: 3,
  }, { timeout: 30000 })
  const link = await screen.findByRole('link', { name: 'Open album in Apple Music (external)' })
  expect(link).toHaveAttribute('href', album.apple_music_url)
  expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  expect(screen.getByText('Example Album')).toBeInTheDocument()
  expect(screen.getByText(/Mixes and supported playlists may include up to three verified similar tracks/)).toBeInTheDocument()
})

it('submits a free-text mood and never offers an unverified external link or play command', async () => {
  post.mockResolvedValue(response([
    { ...album, apple_music_url: 'https://evil.example/us/album/example/100' },
    { id: 'artist_mix:21,22', kind: 'artist_mix', title: 'Example mix', tracks: [{ title: 'Song 1' }, { title: 'Song 2' }] },
    { id: 'sonos_favorite:123', kind: 'favorite', title: 'Example favorite' },
  ]))
  render(ListeningChoices)
  await fireEvent.input(screen.getByRole('textbox', { name: 'Describe your mood' }), { target: { value: 'Relaxing but upbeat' } })
  await fireEvent.click(screen.getByRole('button', { name: 'Find by mood' }))
  await screen.findByText('Example mix')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/music/request/preview', expect.objectContaining({ request: 'Relaxing but upbeat' }), expect.anything())
  expect(screen.queryByRole('link', { name: 'Open album in Apple Music (external)' })).not.toBeInTheDocument()
  expect(screen.getByText('Mix playback unavailable for this selection')).toBeInTheDocument()
  expect(screen.getByText('Playlist playback unavailable for this selection')).toBeInTheDocument()
})

it('renders honest empty results and does not reuse stale choices on error', async () => {
  post.mockResolvedValueOnce(response([album])).mockResolvedValueOnce(response([], 'unavailable')).mockRejectedValueOnce(new Error('offline'))
  render(ListeningChoices)
  await fireEvent.click(screen.getByRole('button', { name: 'Party' }))
  await screen.findByText('Example Album')
  await fireEvent.click(screen.getByRole('button', { name: 'Something new' }))
  await screen.findByText(/couldn’t verify a new mix or album/)
  expect(screen.queryByText('Example Album')).not.toBeInTheDocument()
  await fireEvent.click(screen.getByRole('button', { name: 'Upbeat' }))
  await screen.findByRole('alert')
  expect(screen.queryByText('Example Album')).not.toBeInTheDocument()
})

it('blocks repeated requests while loading and fails closed on missing listening contract', async () => {
  /** @type {(value: any) => void} */
  let resolve = () => { throw new Error('request has not started') }
  post.mockImplementation(() => new Promise(r => { resolve = r }))
  render(ListeningChoices)
  await fireEvent.click(screen.getByRole('button', { name: 'Focus' }))
  expect(screen.getByRole('button', { name: 'Party' })).toBeDisabled()
  await fireEvent.click(screen.getByRole('button', { name: 'Party' }))
  expect(apiPost).toHaveBeenCalledTimes(1)
  resolve({ listening: { choices: [album] } })
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Listening choices are unavailable'))
  expect(screen.queryByText('Example Album')).not.toBeInTheDocument()
})

it('starts only the selected ticket once and reports confirmed playback', async () => {
  const mix = { id: 'artist_mix:21,22', kind: 'artist_mix', title: 'Example mix', tracks: [{ title: 'One' }, { title: 'Two' }] }
  post.mockResolvedValueOnce({
    ...response([mix]),
    listening_selection: { status: 'selection_available', token: 'test-ticket', choice_ids: [mix.id], actuation_allowed: false },
  }).mockResolvedValueOnce({ status: 'started', reason: 'advancing_playback_verified', continuation_tracks: 2, sustained_listening: true })
  render(ListeningChoices)
  await fireEvent.click(screen.getByRole('button', { name: 'Relaxing' }))
  const play = await screen.findByRole('button', { name: 'Play on Sonos' })
  await fireEvent.click(play)
  expect(post).toHaveBeenNthCalledWith(2, '/api/music/listening/start', { token: 'test-ticket', choice_id: mix.id }, { timeout: 120000 })
  await screen.findByText('Your mix started on Sonos. 2 similar tracks queued next. Continuous listening was enabled for this session.')
  expect(screen.queryByRole('button', { name: 'Play on Sonos' })).not.toBeInTheDocument()
})

it('starts a familiar playlist only through its selected ticket', async () => {
  const favorite = { id: 'sonos_favorite:123', kind: 'favorite', title: 'Evening playlist' }
  post.mockResolvedValueOnce({
    ...response([favorite]),
    listening_selection: { status: 'selection_available', token: 'test-ticket', choice_ids: [favorite.id], actuation_allowed: false },
  }).mockResolvedValueOnce({ status: 'started', reason: 'advancing_playback_verified' })
  render(ListeningChoices)
  await fireEvent.click(screen.getByRole('button', { name: 'Familiar' }))
  await fireEvent.click(await screen.findByRole('button', { name: 'Play on Sonos' }))
  expect(post).toHaveBeenNthCalledWith(2, '/api/music/listening/start', { token: 'test-ticket', choice_id: favorite.id }, { timeout: 120000 })
  await screen.findByText('Your playlist started on Sonos.')
})


it('explains unavailable owner context without offering play', async () => {
  post.mockResolvedValue({ ...response([album]), listening_selection: { status: 'unavailable', reason: 'owner_context_required' } })
  render(ListeningChoices)
  await fireEvent.click(screen.getByRole('button', { name: 'Relaxing' }))
  await screen.findByText('Play on Sonos requires a direct owner session.')
  expect(screen.queryByRole('button', { name: 'Play on Sonos' })).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Open album in Apple Music (external)' })).toBeInTheDocument()
})

it('explains a refused volume adjustment without claiming Sonos is unavailable', async () => {
  const mix = { id: 'artist_mix:21,22', kind: 'artist_mix', title: 'Example mix', tracks: [] }
  post.mockResolvedValueOnce({
    ...response([mix]),
    listening_selection: { status: 'selection_available', token: 'test-ticket', choice_ids: [mix.id], actuation_allowed: false },
  }).mockResolvedValueOnce({ status: 'suppressed', reason: 'volume_cap_source_changed' })
  render(ListeningChoices)
  await fireEvent.click(screen.getByRole('button', { name: 'Relaxing' }))
  await fireEvent.click(await screen.findByRole('button', { name: 'Play on Sonos' }))
  await screen.findByText('The speaker or queue changed before volume could be adjusted. Find music again when ready.')
  expect(screen.getByText('Selection used. Find music for a new selection.')).toBeInTheDocument()
  expect(screen.queryByText('Mix playback unavailable for this selection')).not.toBeInTheDocument()
  expect(post).toHaveBeenCalledTimes(2)
})

it('keeps the expressive mood tiles accessible and selection-driven', async () => {
  post.mockResolvedValue(response([]))
  render(ListeningChoices)
  const group = screen.getByRole('group', { name: 'Suggested moods' })
  const moods = ['Relaxing', 'Upbeat', 'Party', 'Focus', 'Something new', 'Familiar']
  const buttons = [...group.querySelectorAll('button')]
  expect(buttons.map(button => button.getAttribute('aria-label'))).toEqual(moods)
  expect(new Set(buttons.map(button => button.getAttribute('data-palette'))).size).toBe(6)
  expect(buttons.every(button => button.getAttribute('aria-pressed') === 'false')).toBe(true)
  expect(post).not.toHaveBeenCalled()
  await fireEvent.click(screen.getByRole('button', { name: 'Focus' }))
  await screen.findByText(/No verified music matched this mood/)
  expect(screen.getByRole('button', { name: 'Focus' })).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByRole('button', { name: 'Party' })).toHaveAttribute('aria-pressed', 'false')
  expect(post).toHaveBeenCalledTimes(1)
})


it('opens each verified mix track externally without requesting Sonos playback', async () => {
  const track = { provider: 'itunes_search', provider_id: '21', title: 'Song One', artist: 'Artist' }
  const mix = { id: 'artist_mix:21,22', kind: 'artist_mix', title: 'Mood mix', tracks: [
    { ...track, apple_music_url: 'https://music.apple.com/us/album/example/100?i=21' },
    { ...track, provider_id: '22', title: 'Song Two', apple_music_url: 'https://music.apple.com/gb/song/example/22' },
    { ...track, title: 'Wrong song', apple_music_url: 'https://music.apple.com/us/album/example/100?i=22' },
    { ...track, title: 'Unexpected host', apple_music_url: 'https://music.apple.com.evil.example/us/song/example/21' },
    { ...track, title: 'Extra query', apple_music_url: 'https://music.apple.com/us/album/example/100?i=21&i=22' },
    { ...track, title: 'Missing destination' },
  ] }
  post.mockResolvedValue(response([mix]))
  render(ListeningChoices)
  await fireEvent.click(screen.getByRole('button', { name: 'Relaxing' }))
  const details = (await screen.findByText('View mix')).closest('details')
  expect(details).not.toBeNull()
  if (!details) throw Error('Missing mix details')
  details.open = true
  const first = screen.getByRole('link', { name: 'Open Song One in Apple Music' })
  expect(first).toHaveAttribute('href', 'https://music.apple.com/us/album/example/100?i=21')
  expect(first).toHaveAttribute('target', '_blank')
  expect(first).toHaveAttribute('rel', 'noopener noreferrer')
  expect(screen.getByRole('link', { name: 'Open Song Two in Apple Music' })).toHaveAttribute('href', 'https://music.apple.com/gb/song/example/22')
  expect(screen.getAllByRole('link')).toHaveLength(2)
  expect(screen.queryByRole('button', { name: 'Play on Sonos' })).not.toBeInTheDocument()
  first.addEventListener('click', e => e.preventDefault(), { once: true })
  await fireEvent.click(first)
  expect(post).toHaveBeenCalledTimes(1)
})
