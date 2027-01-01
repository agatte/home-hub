import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { apiGet, apiPost } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'
import { tick } from 'svelte'
import Taste from '$lib/components/TasteProfileCard.svelte'
import Bandit from '$lib/components/MusicBanditDiagnostics.svelte'
import Listening from '$lib/components/ListeningChoices.svelte'
import Discovery from '$lib/components/ShadowDiscoveryPanel.svelte'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn() }))

const get = vi.mocked(apiGet)
const post = vi.mocked(apiPost)
const raw = vi.fn()
const detail = 'private server dump /imports/demo.xml'
const reply = (body, status = 200) => ({ ok: status === 200, status, json: async () => body })
const clicks = (name) => fireEvent.click(screen.getByRole('button', { name }))
const profile = {
  import_track_count: 3, import_artist_count: 1, genre_distribution: { Example: 1 },
  top_artists: [{ name: 'Fixture One', play_count: 3 }],
}
const stats = { track_count: 3, artist_count: 1, genre_count: 1 }
const shadow = { shadow: true, actuation_allowed: false }
const preview = {
  ...shadow, status: 'shadow_ready', policy: 'gentle',
  clusters: [{ artist_name: 'Fixture Two', score: 0.5, novelty_ratio: 1, tracks: [
    { provider: 'itunes_search', provider_id: 'test-2', track_name: 'Invented sample' },
  ] }],
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('fetch', raw)
  get.mockImplementation(async path => path.endsWith('discovery/status')
    ? { ...shadow, source_enabled: true } : { ...shadow, status: 'inactive' })
})
afterEach(() => vi.unstubAllGlobals())

async function upload() {
  const file = new File(['<plist/>'], 'fixture.xml', { type: 'application/xml' })
  const input = await screen.findByLabelText(/Import Library XML|Re-import/)
  await fireEvent.change(input, { target: { files: [file] } })
  expect(raw.mock.calls[1][0]).toBe('/api/music/import')
  expect(raw.mock.calls[1][1].method).toBe('POST')
  expect(raw.mock.calls[1][1].body.get('file').name).toBe('fixture.xml')
}

it('only offers first-import guidance for a confirmed empty profile', async () => {
  const first = Promise.withResolvers()
  raw.mockReturnValueOnce(first.promise)
  render(Taste)
  expect(screen.queryByText(/Import your Apple Music library/)).toBeNull()
  first.resolve(reply({ profile: null }))
  expect(await screen.findByText(/Import your Apple Music library/)).toBeVisible()
  expect(raw).toHaveBeenCalledExactlyOnceWith('/api/music/profile')
})

it.each([reply({ profile: null, detail }, 403), reply({}), reply({ profile: { ...profile, import_track_count: -1 } })])(
  'does not turn a failed or malformed read into an empty library %#', async response => {
    raw.mockResolvedValueOnce(response)
    render(Taste)
    expect(await screen.findByRole('alert')).toHaveTextContent(/profile unavailable/i)
    expect(document.body).not.toHaveTextContent(/private server|Import your Apple Music library|Fixture One/)
    expect(raw).toHaveBeenCalledTimes(1)
  },
)

it.each([[400, /library XML/i], [413, /50 MB/i], [403, /access|owner/i], [500, /refresh/i]])(
  'explains a refused upload without copying the response body (%i)', async (status, expected) => {
    raw.mockResolvedValueOnce(reply({ profile: null })).mockResolvedValueOnce(reply({ detail }, status))
    render(Taste)
    await upload()
    expect(await screen.findByRole('alert')).toHaveTextContent(expected)
    expect(document.body).not.toHaveTextContent(detail)
    expect(raw).toHaveBeenCalledTimes(2)
  },
)

it.each([
  [{ track_count: 0, artist_count: 0, genre_count: 0 }, reply({ profile })],
  [{ status: 'error', detail }, reply({ profile })],
  [stats, reply({ profile: { ...profile, import_track_count: 5 } })],
  [stats, reply({ profile: null })],
  [stats, reply({ detail }, 503)],
])('does not call an import successful without matching counts and a current profile %#', async (receipt, read) => {
  raw.mockResolvedValueOnce(reply({ profile })).mockResolvedValueOnce(reply(receipt)).mockResolvedValueOnce(read)
  render(Taste)
  await screen.findByText('Fixture One')
  await upload()
  expect(await screen.findByRole('alert')).toHaveTextContent(/import|tracks/i)
  expect(document.body).not.toHaveTextContent(/Imported |private server|undefined tracks/)
  expect(raw).toHaveBeenCalledTimes(3)
})

it('matches an import to the existing profile refresh without extra requests', async () => {
  raw.mockResolvedValueOnce(reply({ profile: null })).mockResolvedValueOnce(reply(stats)).mockResolvedValueOnce(reply({ profile }))
  render(Taste)
  await upload()
  expect(await screen.findByText(/Imported 3 tracks/)).toBeVisible()
  expect(screen.getByText('Fixture One')).toBeVisible()
  expect(raw.mock.calls.map(([path]) => path)).toEqual(['/api/music/profile', '/api/music/import', '/api/music/profile'])
})

it('clears old insights and dismisses the matching toast when the refresh is denied', async () => {
  const denied = requestFailure('GET', '/api/music/bandit-status', 403, detail)
  const dismiss = vi.fn()
  denied.dismissToast = dismiss
  get.mockResolvedValueOnce({ arm_count: 0, total_selections: 0, top_arms: {} }).mockRejectedValueOnce(denied)
  render(Bandit)
  await screen.findByText(/No arm rankings/)
  await clicks('Refresh diagnostics')
  expect(screen.getByRole('alert')).toHaveTextContent(/access denied/i)
  expect(screen.queryByText(/No arm rankings/)).toBeNull()
  expect(dismiss).toHaveBeenCalledTimes(1)
  expect(get).toHaveBeenCalledTimes(2)
})

it('keeps a failed source or malformed preview distinct from no mood matches', async () => {
  const refused = requestFailure('POST', '/api/music/request/preview', 429, detail)
  const dismiss = vi.fn()
  refused.dismissToast = dismiss
  post.mockRejectedValueOnce(refused)
    .mockResolvedValueOnce({ status: 'source_unavailable', listening: { ...shadow, status: 'unavailable', choices: [] } })
    .mockResolvedValueOnce({ listening: { ...shadow, status: 'ready', choices: [{ id: 'bad' }] } })
  render(Listening)
  await clicks('Relaxing')
  expect(screen.getByRole('alert')).toHaveTextContent(/too many requests/i)
  expect(dismiss).toHaveBeenCalledTimes(1)
  for (const mood of ['Party', 'Focus']) {
    await clicks(mood)
    expect(screen.getByRole('alert')).toHaveTextContent(/unavailable/i)
    expect(document.body).not.toHaveTextContent(/No suitable choices|For your mood|private server/)
  }
  expect(post.mock.calls.every(([path]) => path === '/api/music/request/preview')).toBe(true)
})

it('distinguishes a failed live read from confirmed inactivity and clears it on recovery', async () => {
  const failed = requestFailure('GET', '/api/music/live-context/status', 503, detail)
  const dismiss = vi.fn()
  failed.dismissToast = dismiss
  get.mockResolvedValueOnce({ ...shadow, source_enabled: true }).mockRejectedValueOnce(failed)
  const { component } = render(Discovery)
  expect(await screen.findByRole('alert')).toHaveTextContent(/live.*unavailable/i)
  expect(screen.queryByText('No live music context active')).toBeNull()
  expect(dismiss).toHaveBeenCalledTimes(1)
  await component.refreshStatus()
  expect(screen.getByText('No live music context active')).toBeInTheDocument()
  expect(screen.queryByRole('alert')).toBeNull()
  expect(get).toHaveBeenCalledTimes(4)
  expect(post).not.toHaveBeenCalled()
})

it('keeps failed previews separate from confirmed no matches', async () => {
  post.mockResolvedValueOnce({ status: 'error', detail }).mockResolvedValueOnce({ ...shadow, status: 'no_candidates', clusters: [] })
  render(Discovery)
  await screen.findByText('No live music context active')
  await clicks('Find recommendations')
  expect(screen.getByRole('alert')).toHaveTextContent(/preview/i)
  expect(document.body).not.toHaveTextContent(/No verified candidates|private server|Start with a request/)
  await clicks('Find recommendations')
  expect(screen.getByText(/No verified candidates/)).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
})

it('requires a feedback receipt and preserves the event identity on an explicit second attempt', async () => {
  post.mockResolvedValueOnce(preview).mockResolvedValueOnce({ status: 'error', detail })
    .mockImplementationOnce(async (_, body) => ({ status: 'ok', feedback: body }))
  render(Discovery)
  await screen.findByText('No live music context active')
  await clicks('Find recommendations')
  await clicks('Fits me')
  expect(screen.getByRole('alert')).toHaveTextContent(/feedback/i)
  expect(screen.queryByText('Saved')).toBeNull()
  expect(document.body).not.toHaveTextContent(detail)
  await clicks('Fits me')
  expect(screen.getByText('Saved')).toBeInTheDocument()
  expect(post.mock.calls[2]).toEqual(post.mock.calls[1])
})

it.each([false, true])('checks the import time for a same-size library, new profile %s', async fresh => {
  const previous = reply({ profile: { ...profile, last_import_at: '2030-01-01T09:00:00Z' } })
  const updated = reply({ profile: { ...profile, last_import_at: '2030-01-01T10:00:00Z' } })
  raw.mockResolvedValueOnce(previous).mockResolvedValueOnce(reply(stats)).mockResolvedValueOnce(fresh ? updated : previous)
  render(Taste)
  await screen.findByText('Fixture One')
  await upload()
  await waitFor(() => expect(raw).toHaveBeenCalledTimes(3))
  if (fresh) {
    expect(await screen.findByText(/Imported 3 tracks/)).toBeVisible()
    return
  }
  expect(screen.getByRole('alert')).toHaveTextContent(/Import unconfirmed/)
  expect(document.body).not.toHaveTextContent('Imported 3 tracks')
})

it('does not attach a delayed feedback receipt to a new preview of the same artist', async () => {
  const pending = Promise.withResolvers()
  post.mockResolvedValueOnce(preview).mockReturnValueOnce(pending.promise).mockResolvedValueOnce(preview)
    .mockImplementationOnce(async (_, feedback) => ({ status: 'ok', feedback }))
  render(Discovery)
  await screen.findByText('No live music context active')
  await clicks('Find recommendations')
  await clicks('Fits me')
  await clicks('Find recommendations')
  pending.resolve({ status: 'ok', feedback: post.mock.calls[1][1] })
  await pending.promise
  await clicks('Fits me')
  expect(post).toHaveBeenCalledTimes(4)
})

const candidate = { title: 'Example item', provider: 'sonos_favorite', provider_id: 'test-1', playback_capable: true }
const approvalPreview = {
  ...shadow, status: 'shadow_ready', discovery: null,
  resolved_request: { kind: 'familiar', mode: 'gaming', policy: 'gentle', familiarity_target: 1, novelty_target: 0 },
  familiar_suggestions: [{ candidate, trust: { state: 'suggestion_only', playback_eligible: false, explicit_approval: false } }],
}

it.each([
  { vote: true, switchPreview: true }, { vote: false, switchPreview: true },
  { vote: true, switchPreview: false }, { vote: false, switchPreview: false },
])('keeps the failure toast only after a preview change (vote $vote, changed $switchPreview)', async ({ vote, switchPreview }) => {
  const pending = Promise.withResolvers()
  const path = vote ? '/api/music/discovery/feedback' : '/api/music/trust/approval'
  const failure = requestFailure('POST', path, 503, detail)
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  post.mockResolvedValueOnce(vote ? preview : approvalPreview).mockReturnValueOnce(pending.promise)
    .mockResolvedValueOnce(vote ? approvalPreview : preview)
  render(Discovery)
  await screen.findByText('No live music context active')
  await clicks(vote ? 'Find recommendations' : 'Familiar')
  await clicks(vote ? 'Fits me' : 'Approve for future playback')
  if (switchPreview) await clicks(vote ? 'Familiar' : 'Find recommendations')
  pending.reject(failure)
  await tick()
  if (switchPreview) {
    expect(screen.queryByRole('alert')).toBeNull()
    expect(dismiss).not.toHaveBeenCalled()
  } else {
    expect(screen.getByRole('alert')).toHaveTextContent(failure.detail)
    expect(dismiss).toHaveBeenCalledTimes(1)
  }
  expect(post.mock.calls.filter(([route]) => route === path)).toHaveLength(1)
})

it.each([
  { vote: true, close: 'outer' }, { vote: false, close: 'inner' },
])('keeps the action toast when the $close discovery drawer closes', async ({ vote, close }) => {
  const pending = Promise.withResolvers()
  const failure = requestFailure('POST', vote ? '/api/music/discovery/feedback' : '/api/music/trust/approval', 503, detail)
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  post.mockResolvedValueOnce(vote ? preview : approvalPreview).mockReturnValueOnce(pending.promise)
  render(Discovery)
  const section = (await screen.findByText('No live music context active')).closest('.discovery-lab')
  if (!section) throw new Error('Missing discovery panel')
  const outer = document.createElement('details'), inner = document.createElement('details')
  outer.open = inner.open = true
  section.before(outer)
  outer.append(inner)
  inner.append(section)
  await clicks(vote ? 'Find recommendations' : 'Familiar')
  await clicks(vote ? 'Fits me' : 'Approve for future playback')
  const drawer = close === 'outer' ? outer : inner
  drawer.open = false
  pending.reject(failure)
  await tick()
  expect(dismiss).not.toHaveBeenCalled()
  drawer.open = true
  expect(screen.getByRole('alert')).toHaveTextContent(/unconfirmed/i)
  expect(document.body).not.toHaveTextContent(detail)
  expect(post).toHaveBeenCalledTimes(2)
})

it('requires the right approval receipt before updating a candidate', async () => {
  const trust = { state: 'approved', playback_eligible: true, explicit_approval: true }
  const saved = { ...shadow, status: 'ok', candidate, trust, current_approval_action: 'approve' }
  post.mockResolvedValueOnce(approvalPreview)
    .mockImplementationOnce(async (_, approval) => ({ ...saved, approval, candidate: { ...candidate, provider_id: 'different' } }))
    .mockImplementationOnce(async (_, approval) => ({ ...saved, approval }))
  render(Discovery)
  await screen.findByText('No live music context active')
  await clicks('Familiar')
  await clicks('Approve for future playback')
  expect(screen.getByRole('alert')).toHaveTextContent(/Approval unconfirmed/)
  expect(screen.queryByText('Approved for future playback')).toBeNull()
  await clicks('Approve for future playback')
  expect(screen.getByText('Approved for future playback')).toBeVisible()
  expect(post.mock.calls[2]).toEqual(post.mock.calls[1])
  expect(post.mock.calls.map(([path]) => path)).toEqual([
    '/api/music/request/preview', '/api/music/trust/approval', '/api/music/trust/approval',
  ])
})

it('keeps delayed live feedback tied to the displayed source even after changing the controls', async () => {
  const pending = Promise.withResolvers()
  post.mockReturnValueOnce(pending.promise).mockImplementationOnce(async (_, feedback) => ({ status: 'ok', feedback }))
  render(Discovery)
  await screen.findByText('No live music context active')
  await fireEvent.click(screen.getByText('Adjust context'))
  await clicks('Use current HomeHub context')
  expect(post.mock.calls[0][0]).toContain('policy=gentle')
  await clicks('Explore')
  await fireEvent.change(screen.getByLabelText('Discovery context'), { target: { value: 'working' } })
  pending.resolve({
    ...shadow, status: 'shadow_ready', discovery: { ...preview, mode: 'social' },
    live_context: { status: 'active', consumer: 'social', semantic_request: 'fixture choice' },
  })
  await screen.findByText('Fixture Two')
  await clicks('Fits me')
  expect(post).toHaveBeenLastCalledWith('/api/music/discovery/feedback', expect.objectContaining({
    action: 'fits_me', mode: 'social', policy: 'gentle', intent: 'fixture choice',
  }))
  expect(post).toHaveBeenCalledTimes(2)
})

it('rejects a live preview for a different policy', async () => {
  post.mockResolvedValueOnce({
    ...shadow, status: 'shadow_ready', discovery: { ...preview, policy: 'explore', mode: 'social' },
    live_context: { status: 'active', consumer: 'social' },
  })
  render(Discovery)
  await screen.findByText('No live music context active')
  await fireEvent.click(screen.getByText('Adjust context'))
  await clicks('Use current HomeHub context')
  expect(screen.getByRole('alert')).toHaveTextContent(/preview unavailable/i)
  expect(screen.queryByRole('button', { name: 'Fits me' })).toBeNull()
  expect(post).toHaveBeenCalledTimes(1)
})

it('keeps a newer result if two previews begin before controls are disabled', async () => {
  const pending = Promise.withResolvers()
  post.mockReturnValueOnce(pending.promise).mockResolvedValueOnce({
    ...shadow, status: 'no_candidates', resolved_request: { mode: 'gaming', policy: 'explore', kind: 'discovery' },
    discovery: null, familiar_suggestions: [],
  })
  render(Discovery)
  await screen.findByText('No live music context active')
  screen.getByRole('button', { name: 'Find recommendations' }).click()
  screen.getByRole('button', { name: 'New music' }).click()
  await screen.findByText(/not have enough verified evidence/i)
  pending.resolve(preview)
  await pending.promise
  await tick()
  expect(screen.queryByText('Fixture Two')).toBeNull()
  expect(screen.getByText(/not have enough verified evidence/i)).toBeVisible()
})

it.each(['artist', 'genre', 'weight', 'plays', 'matching'])(
  'compares the returned %s summary even when counts and import time look current', async difference => {
    const updated = { ...profile, last_import_at: '2030-01-02T09:00:00Z' }
    const artist = { ...profile.top_artists[0] }
    if (difference === 'artist') artist.name = 'Fixture Three'
    if (difference === 'plays') artist.play_count = 9
    const receipt = {
      ...stats, top_artists: [artist],
      top_genres: [[difference === 'genre' ? 'Three' : 'Example', difference === 'weight' ? 0.8 : 1]],
    }
    raw.mockResolvedValueOnce(reply({ profile: { ...profile, last_import_at: '2030-01-01T09:00:00Z' } }))
      .mockResolvedValueOnce(reply(receipt)).mockResolvedValueOnce(reply({ profile: updated }))
    render(Taste)
    await screen.findByText('Fixture One')
    await upload()
    await waitFor(() => expect(raw).toHaveBeenCalledTimes(3))
    if (difference === 'matching') {
      expect(screen.getByText(/Imported 3 tracks/)).toBeVisible()
    } else {
      expect(screen.getByRole('alert')).toHaveTextContent(/import.*profile/i)
      expect(screen.queryByText(/Imported 3 tracks/)).toBeNull()
    }
  },
)

const track = { id: 'sonos_favorite:fixture', kind: 'favorite', title: 'Fixture selection' }
const listeningPreview = {
  listening: { ...shadow, status: 'partial', choices: [track] },
  listening_selection: { ...shadow, status: 'selection_available', token: 'mock-only', choice_ids: [track.id] },
}

it.each([
  { path: 'listening/start', first: 'Familiar', result: listeningPreview, action: 'Play on Sonos' },
  { path: 'discovery/feedback', first: 'Find recommendations', result: preview, action: 'Fits me' },
  { path: 'trust/approval', first: 'Familiar', result: approvalPreview, action: 'Approve for future playback' },
  { path: 'request/preview', first: 'Familiar', result: null, action: null },
  { path: 'discovery/preview', first: 'Find recommendations', result: null, action: null },
])('keeps only write failure toasts after leaving Music during $path', async ({ path, first, result, action }) => {
  const pending = Promise.withResolvers()
  const failure = requestFailure('POST', '/api/music/' + path, 403, detail)
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  if (result) post.mockResolvedValueOnce(result)
  post.mockReturnValueOnce(pending.promise)
  const listening = path === 'listening/start' || path === 'request/preview'
  const view = listening ? render(Listening) : render(Discovery)
  if (!listening) await screen.findByText('No live music context active')
  await clicks(first)
  if (action) await clicks(action)
  expect(post.mock.calls.at(-1)?.[0]).toMatch('/api/music/' + path)
  view.unmount()
  pending.reject(failure)
  await tick()
  expect(dismiss).toHaveBeenCalledTimes(action ? 0 : 1)
  expect(post).toHaveBeenCalledTimes(action ? 2 : 1)
})

it.each([401, 403, 429, 'network', 'timeout'])('gives safe listening start guidance for %s', async reason => {
  const failure = requestFailure('POST', '/api/music/listening/start',
    /** @type {number|'network'|'timeout'} */ (reason), detail)
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  post.mockResolvedValueOnce(listeningPreview).mockRejectedValueOnce(failure)
  render(Listening)
  await clicks('Familiar')
  await clicks('Play on Sonos')
  const status = screen.getByText(/Playback could not be confirmed|Sign in to HomeHub|Access denied|Too many requests/i)
  if (typeof reason === 'number') {
    expect(status).toHaveTextContent(failure.detail)
    expect(status).not.toHaveTextContent(/check sonos/i)
  } else {
    expect(status).toHaveTextContent(/check sonos before trying again/i)
  }
  expect(dismiss).toHaveBeenCalledTimes(1)
  expect(document.body).not.toHaveTextContent(/private server|started on Sonos/)
  expect(screen.queryByRole('button', { name: 'Play on Sonos' })).toBeNull()
  expect(post).toHaveBeenCalledTimes(2)
  expect(post).toHaveBeenLastCalledWith('/api/music/listening/start',
    { token: 'mock-only', choice_id: track.id }, { timeout: 120000 })
})

it.each([
  ['manual_queue_error_800', /error 800.*check the queue/i],
  ['song_queue_rows', /Sonos reported adding.*couldn’t verify.*previous entries.*didn’t start playback.*Check the Sonos queue before retrying/i],
])('reports %s once and consumes the listening ticket without retrying', async (reason, expected) => {
  post.mockResolvedValueOnce(listeningPreview).mockResolvedValueOnce({
    status: 'indeterminate', reason, detail: 'private server response'
  })
  render(Listening)
  await clicks('Familiar')
  await clicks('Play on Sonos')
  expect(screen.getByText(expected)).toBeVisible()
  expect(document.body).not.toHaveTextContent(/private server|started on Sonos|queue is unchanged/i)
  expect(screen.queryByRole('button', { name: 'Play on Sonos' })).toBeNull()
  expect(post).toHaveBeenCalledTimes(2)
})
