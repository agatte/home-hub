import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte'
import { tick } from 'svelte'
import { get } from 'svelte/store'
import MusicSearch from '$lib/components/MusicSearch.svelte'
import Listening from '$lib/components/ListeningChoices.svelte'
import { errors } from '$lib/stores/errors.js'

const token = 'A'.repeat(43)
const detail = 'B'.repeat(43)
const root = '/api/music/search'
const song = { kind: 'song', title: 'Windowsill', artist: 'Linden', album: 'Westbound' }
const track = { ...song, title: 'Far Shore' }
/** @param {{kind:string, title:string, artist?:string, album?:string, alternative?:string, possible_match?:boolean, needs_check?:boolean, hint_seconds?:number}[]} [items] */
const reply = (items = [song], group_size = 0, key = token) =>
  ({ status: 'ready', items, group_size, token: key, expires_in: 120 })
const started = { status: 'started', reason: 'advancing_playback_verified' }
const held = reason => ({ status: 'suppressed', reason, detail: 'private text' })
const post = vi.fn()
const send = (body, status = 200) => post.mockImplementationOnce(async () => Response.json(body, { status }))
const tap = async name => fireEvent.click(screen.getByRole('button', { name }))
const input = () => screen.getByRole('textbox')
const submit = async (value = '  Home  ') => {
  await fireEvent.input(input(), { target: { value } })
  await tap('Search')
  await tick()
}
function requests() {
  return post.mock.calls.map(([url, init]) => [url, init.method, JSON.parse(init.body)])
}
function clockHide() {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
  document.dispatchEvent(new Event('visibilitychange'))
}
beforeEach(() => {
  errors.set([])
  post.mockReset()
  vi.stubGlobal('fetch', post)
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

it('keeps advanced requests out of the search path and loads each panel only when requested', async () => {
  const {default: Workspace} = await import('$lib/components/MusicWorkspace.svelte')
  post.mockImplementation(async url => Response.json(
    url.endsWith('/profile') ? {profile:null}
      : url.endsWith('mode-playlists') ? {mappings:{},favorites:[]}
      : url.endsWith('/host/status') ? {can_control:false} : {}
  ))
  render(Workspace)
  await tick()
  expect(screen.getByRole('search')).toBeVisible()
  expect(post).not.toHaveBeenCalled()
  await fireEvent.click(screen.getByText('Your music, behind the scenes'))
  await tick()
  expect(post).not.toHaveBeenCalled()
  const toggle = () => fireEvent.click(screen.getByText('Manage music'))
  await toggle()
  await vi.waitFor(() => expect(post.mock.calls.map(([url]) => url)).toContain('/api/music/profile'))
  const initial = post.mock.calls.length
  await toggle()
  await toggle()
  await new Promise(resolve => setTimeout(resolve, 0))
  expect(post).toHaveBeenCalledTimes(initial)
  expect(post.mock.calls.map(([url]) => url)).not.toContain('/api/music/discovery/status')
  await fireEvent.click(screen.getByText('Advanced listening tools'))
  await vi.waitFor(() => expect(post.mock.calls.map(([url]) => url)).toContain('/api/music/discovery/status'))
  expect(post.mock.calls.every(([, init]) => !init?.method || init.method === 'GET')).toBe(true)
})

it('does nothing on load, typing, or switching types and submits only a trimmed term', async () => {
  render(MusicSearch)
  await fireEvent.input(input(), { target: { value: '  Linden ' } })
  await tap('Albums')
  await tap('Songs')
  expect(post).not.toHaveBeenCalled()
  send(reply())
  await fireEvent.submit(screen.getByRole('search'))
  expect(await screen.findByText(song.title)).toBeVisible()
  expect(requests()).toEqual([[root, 'POST', { kind: 'song', term: 'Linden' }]])
  expect(document.body).not.toHaveTextContent(token)
  expect(document.querySelectorAll('audio, img, a')).toHaveLength(0)
  await tap('Clear search')
  expect(screen.queryByText(song.title)).toBeNull()
  expect(input()).toHaveFocus()
  expect(post).toHaveBeenCalledTimes(1)
})

it('plays one selection exactly once and waits for a verified receipt', async () => {
  const pending = Promise.withResolvers()
  send(reply())
  post.mockImplementationOnce(() => pending.promise)
  render(MusicSearch)
  await submit()
  const button = await screen.findByRole('button', { name: /Play now Windowsill by Linden/ })
  await fireEvent.click(button)
  await fireEvent.click(button)
  expect(button).toBeDisabled()
  expect(screen.queryByText('Sonos confirmed playback.')).toBeNull()
  pending.resolve(Response.json(started))
  expect(await screen.findByText('Sonos confirmed playback.')).toBeVisible()
  expect(button).toBeDisabled()
  expect(requests()).toEqual([[root, 'POST', { kind: 'song', term: 'Home' }],
    [root + '/play', 'POST', { token, index: 0 }]])
})

const queued = {status:'queued', reason:'manual_queue_added'}

it.each(['song', 'favorite', 'playlist'])('queues a %s once without sending Play', async kind => {
  const pending = Promise.withResolvers()
  send(reply(kind === 'song' ? [song] : [{kind, title:song.title}]))
  post.mockImplementationOnce(() => pending.promise)
  render(MusicSearch)
  if (kind === 'song') await submit()
  else {
    await tap('Playlists')
    await tap('Browse')
  }
  const add = await screen.findByRole('button', {name:/Add to queue Windowsill/})
  const play = screen.getByRole('button', {name:/Play now Windowsill/})
  await fireEvent.click(add)
  expect(play).toBeDisabled()
  await fireEvent.click(play)
  await fireEvent.click(add)
  expect(add).toBeDisabled()
  pending.resolve(Response.json(queued))
  expect(await screen.findByText(/Added to the Sonos queue/)).toHaveTextContent(/Search or browse again/)
  expect(document.body).not.toHaveTextContent(/confirmed playback/)
  expect(add).toBeDisabled()
  expect(play).toBeDisabled()
  expect(requests().slice(1)).toEqual([[root + '/queue', 'POST', {token, index:0}]])
})

it.each([
  [started, 200, /addition was not confirmed/i],
  [{status:'queued'}, 200, /addition was not confirmed/i],
  [{}, 404, /Check the Sonos queue/],
  [held('manual_queue_capacity'), 200, /2,048.*Nothing was added/],
  [{status:'indeterminate',reason:'container_queue_over_capacity'}, 200, /reported adding.*2,048.*Check the Sonos queue.*do not retry/i],
])('does not replay a refused or uncertain Add %#', async (body, code, message) => {
  send(reply())
  send(body, code)
  render(MusicSearch)
  await submit()
  await fireEvent.click(await screen.findByRole('button', {name:/Add to queue Windowsill/}))
  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(document.body).not.toHaveTextContent(/confirmed playback|Added to the Sonos queue|private text/)
  expect(requests().slice(1)).toEqual([[root + '/queue', 'POST', {token, index:0}]])
})

it('identifies playback from a previously queued favorite', async () => {
  send(reply([{kind:'favorite',title:'Evening',needs_check:true,hint_seconds:60}]))
  send({status:'started',reason:'manual_queue_reused'})
  render(MusicSearch)
  await tap('Playlists')
  await tap('Browse')
  await fireEvent.click(await screen.findByRole('button', {name:/Play now Evening/}))
  expect(await screen.findByText(/playing.*queued copy/i)).toHaveAttribute('role', 'status')
  expect(screen.getByText(/Recent failure.*Check saved link/i)).toBeVisible()
  expect(requests().slice(1)).toEqual([[root + '/play', 'POST', {token, index:0}]])
})

it.each(['album', 'artist'])('opens %s details without playing and spends the group only on Play', async kind => {
  send(reply([{ kind, title: kind === 'album' ? song.album : song.artist, artist: song.artist }]))
  send(reply([song, track], 2, detail))
  send(started)
  render(MusicSearch)
  await tap(kind === 'album' ? 'Albums' : 'Artists')
  await submit()
  await fireEvent.click(await screen.findByRole('button', {name: /Songs by Linden/}))
  expect(await screen.findByText(track.title)).toBeVisible()
  expect(requests()[1]).toEqual([root + '/tracks', 'POST', { token, index: 0 }])
  expect(post).toHaveBeenCalledTimes(2)
  await tap(kind === 'album' ? /Play album/ : /Play first 2 songs/)
  await screen.findByText(/confirmed playback/)
  expect(requests()[2]).toEqual([root + '/play', 'POST', { token: detail, index: 'group' }])
  await tap(/Back to results/)
  expect(screen.queryByText(track.title)).toBeNull()
  expect(post).toHaveBeenCalledTimes(3)
})

it('offers songs only for an incomplete album and keeps menu order on Play', async () => {
  send(reply([{ kind: 'album', title: song.album, artist: song.artist }]))
  send(reply([song,track], 0, detail))
  send(started)
  render(MusicSearch)
  await tap('Albums')
  await submit()
  await fireEvent.click(await screen.findByRole('button', {name: /Songs by Linden/}))
  expect(await screen.findByText(/complete track list/)).toBeVisible()
  expect(screen.queryByRole('button', {name: /Play album/})).toBeNull()
  await tap(/Play now Far Shore/)
  await screen.findByText(/confirmed playback/)
  expect(requests()[2]).toEqual([root + '/play', 'POST', { token: detail, index: 1 }])
})

it('browses named Sonos playlists and favorites locally and reports an uncertain write without a retry', async () => {
  send(reply([{ kind: 'playlist', title: 'Kitchen' }, { kind: 'favorite', title: 'Rain' }]))
  send({status:'indeterminate', reason:'manual_queue_error_800', detail:'private text'})
  render(MusicSearch)
  await tap('Playlists')
  await tap('Browse')
  await screen.findByText('Sonos favorite')
  expect(screen.getByText('Sonos playlist')).toBeVisible()
  await tap(/Play now Kitchen/)
  expect(await screen.findByRole('alert')).toHaveTextContent(/800.*queue/)
  expect(document.body).not.toHaveTextContent(/private text|confirmed playback|Kitchen/)
  expect(requests()).toEqual([[root, 'POST', {kind:'playlist',term:''}], [root + '/play', 'POST', {token, index:0}]])
})

it.each([
  [held('catalog_speaker_unverified'), 200, /hasn’t been verified/],
  [held('catalog_unavailable'), 200, /Apple Music didn’t/],
  [{ ...held('catalog_limited'), retry_after: 33 }, 200, /33 seconds/],
  [held('sonos_unavailable'), 200, /Sonos is not available/],
  [held('sonos_list_empty'), 200, /verify any usable playlists/],
  [reply([song], 1), 200, /incomplete/],
  [reply([song], 0, 'bad'), 200, /incomplete/],
  [reply([{...song,kind:'album'}]), 200, /incomplete/],
  [{detail:'private text'}, 401, /Unlock owner/],
  [{detail:'private text'}, 429, /minute.*429/],
  [{detail:'private text'}, 503, /unavailable.*503/],
])('explains a search refusal without exposing raw responses %#', async (body, code, reason) => {
  send(body, code)
  render(MusicSearch)
  await submit()
  expect(await screen.findByRole('alert')).toHaveTextContent(reason)
  expect(screen.queryByText(song.title)).toBeNull()
  expect(document.body).not.toHaveTextContent('private text')
  expect(post).toHaveBeenCalledTimes(1)
  expect(get(errors)).toEqual([])
})

it.each([
  [queued, 200, /not confirmed/],
  [held('dnd_active'), 200, /Do Not Disturb/], [held('favorite_changed'), 200, /renamed/],
  [held('sonos_volume_zero'), 200, /volume is zero/], [held('catalog_changed'), 200, /current listing/],
  [held('sonos_play_mode_owned'), 200, /shuffle and repeat/], [held('selection_expired'), 200, /expired/],
  [held('sleeping_active'), 200, /Sleep/], [held('changed'), 200, /another audio/],
  [held('sonos_muted'), 200, /muted/], [held('tts_active'), 200, /announcement/],
  [{status:'indeterminate',reason:'song_queue_rows',detail:'private text'}, 200, /Sonos reported adding.*couldn’t verify.*previous entries.*didn’t start playback.*Check the Sonos queue before retrying/i],
  [{status:'indeterminate',reason:'container_queue_position'}, 200, /Sonos reported adding.*unique starting position for the new tracks.*didn’t start playback.*Check the Sonos queue before retrying/],
  [{status:'indeterminate',reason:'container_queue_identity'}, 200, /Sonos reported adding.*every track.*didn’t start playback.*Check the Sonos queue/],
  [{status:'indeterminate',reason:'container_queue_receipt'}, 200, /how many tracks.*Check Sonos/],
  [{status:'indeterminate',reason:'container_queue_size'}, 200, /Sonos reported adding.*queue length.*didn’t start playback.*Check the Sonos queue/],
  [{status:'indeterminate',reason:'song_queue_cursor'}, 200, /track number.*Check Sonos/],
  [{status:'indeterminate',reason:'song_queue_final_rows'}, 200, /Sonos reported adding.*final queue check.*didn’t start playback.*Check the Sonos queue/],
  [{status:'started',reason:'song_queue_rows'}, 200, /not confirmed/],
  [{status:'started',reason:'missing'}, 200, /not confirmed/],
  [{}, 401, /Unlock owner/], [{}, 429, /hourly.*429/], [{}, 503, /Check Sonos/],
])('explains a Play refusal or uncertain reply %#', async (body, code, reason) => {
  send(reply())
  send(body,code)
  render(MusicSearch)
  await submit()
  await fireEvent.click(await screen.findByRole('button', {name: /Play now Windowsill/}))
  expect(await screen.findByRole('alert')).toHaveTextContent(reason)
  expect(document.body).not.toHaveTextContent(/private text|confirmed playback/)
  if (code === 401) {
    expect(screen.queryByText(song.title)).toBeNull()
    expect(input()).toHaveValue('')
  }
  expect(post).toHaveBeenCalledTimes(2)
  expect(get(errors)).toEqual([])
})

it('clears results at expiry with no new search or playback call', async () => {
  vi.useFakeTimers({ toFake: ['Date','setTimeout','clearTimeout'] })
  send(reply())
  render(MusicSearch)
  await submit()
  await vi.advanceTimersByTimeAsync(500)
  expect(screen.getByText(song.title)).toBeVisible()
  await vi.advanceTimersByTimeAsync(120000)
  expect(screen.queryByText(song.title)).toBeNull()
  expect(screen.getByText(/results expired/)).toBeVisible()
  expect(post).toHaveBeenCalledTimes(1)
})

it('does not restore a private result when the view hides during lookup', async () => {
  const pending = Promise.withResolvers()
  post.mockImplementationOnce(() => pending.promise)
  render(MusicSearch)
  await submit()
  clockHide()
  pending.resolve(Response.json(reply()))
  await tick()
  await tick()
  expect(input()).toHaveValue('')
  expect(screen.queryByText(song.title)).toBeNull()
  expect(requests()).toHaveLength(1)
})

it('keeps the failure toast when a Play write returns after leaving the page', async () => {
  const pending = Promise.withResolvers()
  send(reply())
  post.mockImplementationOnce(() => pending.promise)
  const view = render(MusicSearch)
  await submit()
  await fireEvent.click(await screen.findByRole('button', {name: /Play now Windowsill/}))
  view.unmount()
  pending.resolve(Response.json({detail:'private text'}, {status:503}))
  await tick()
  await tick()
  expect(get(errors)).toHaveLength(1)
  expect(get(errors)[0].message).not.toMatch(/private text/)
})

it.each([
  ['Something new','source_unavailable',/discovery is unavailable/i],
  ['Something new','no_candidates',/no new matches/i],
  ['Something new','shadow_ready',/verify a new mix/i],
  ['Familiar','no_candidates',/verified familiar music/i],
  ['Party','no_candidates',/matched this mood/i],
])('shows a single actionable message for an empty mood %#', async (button, status, reason) => {
  send({status: status === 'source_unavailable' ? 'shadow_ready' : status, discovery: {status},
    listening:{choices:[],status:'unavailable',actuation_allowed:false},
    listening_selection:{status:'unavailable',reason:'preview_unavailable'}})
  render(Listening)
  await tap(button)
  expect(await screen.findByText(reason)).toBeVisible()
  expect(document.body).not.toHaveTextContent(/music preview is unavailable|For your mood|No suitable choices/)
  expect(requests()).toHaveLength(1)
})


const choice = { title:'Private pick', kind:'favorite', id:'sonos_favorite:abc' }
const mood = {
  status:'shadow_ready',
  listening:{ status:'ready', choices:[choice], actuation_allowed:false },
  listening_selection:{ status:'selection_available', choice_ids:[choice.id], token, actuation_allowed:false, expires_in:120 },
}
async function openPlayer(view) {
  if (view === 'search') {
    send(reply())
    const ui = render(MusicSearch)
    await submit()
    return {ui, play: await screen.findByRole('button', {name:/Play now Windowsill/})}
  }
  send(mood)
  const ui = render(Listening)
  await tap('Familiar')
  return {ui, play:await screen.findByRole('button', {name:'Play on Sonos'})}
}

it.each(['search', 'mood'])('clears results and the ticket on a lock in a second tab for %s', async view => {
  const closed = vi.fn()
  const channel = { onmessage: message => {}, close: closed }
  vi.stubGlobal('BroadcastChannel', class {
    constructor(key) {
      expect(key).toBe('homehub-owner-session')
      return channel
    }
  })
  const {ui} = await openPlayer(view)
  channel.onmessage({data:'locked'})
  await tick()
  expect(input()).toHaveValue('')
  expect(document.body).not.toHaveTextContent(/Private pick|Windowsill/)
  expect(screen.queryByRole('button', { name: /Play .*Sonos/ })).toBeNull()
  ui.unmount()
  expect(closed).toHaveBeenCalledOnce()
  expect(post).toHaveBeenCalledTimes(1)
})

it.each(['search', 'mood'])('ignores a slow %s read after the owner locks', async view => {
  const pending = Promise.withResolvers()
  post.mockImplementationOnce(() => pending.promise)
  if (view === 'search') {
    render(MusicSearch)
    await submit()
  } else {
    render(Listening)
    await tap('Familiar')
  }
  window.dispatchEvent(new Event('homehub-owner-locked'))
  pending.resolve(Response.json(view === 'search' ? reply() : mood))
  await new Promise(resolve => setTimeout(resolve, 0))
  expect(document.body).not.toHaveTextContent(/Private pick|Windowsill/)
  expect(input()).toHaveValue('')
  expect(post).toHaveBeenCalledOnce()
})

it.each(['search', 'mood'])('a delayed refused or uncertain %s Play keeps one safe notice after leaving', async view => {
  for (const status of ['suppressed','indeterminate']) {
    errors.set([])
    const {ui, play} = await openPlayer(view)
    const pending = Promise.withResolvers()
    post.mockImplementationOnce(() => pending.promise)
    await fireEvent.click(play)
    ui.unmount()
    pending.resolve(Response.json({status,reason:'dnd_active',detail:'private text'}))
    await new Promise(resolve => setTimeout(resolve, 0))
    expect(get(errors)).toHaveLength(1)
    expect(get(errors)[0].message).toMatch(status === 'suppressed' ? /did not start/i : /check sonos/i)
    expect(get(errors)[0].message).not.toMatch(/private|windowsill|disturb/i)
  }
  expect(post).toHaveBeenCalledTimes(4)
})

it.each(['search','mood'])('removes %s selections when a Play response reports lost owner access', async view => {
  const {play} = await openPlayer(view)
  send({detail:'private text'},401)
  await fireEvent.click(play)
  await new Promise(resolve => setTimeout(resolve, 0))
  expect(input()).toHaveValue('')
  expect(document.body).not.toHaveTextContent(/Private pick|Windowsill|private text/)
  expect(document.body).toHaveTextContent(/unlock|sign in/i)
})

it('checks the actual deadline when a timer slept through ticket expiry', async () => {
  const {play} = await openPlayer('mood')
  const later = Date.now() + 121000
  vi.spyOn(Date, 'now').mockReturnValue(later)
  await fireEvent.click(play)
  expect(screen.getByText(/choices expired/)).toBeVisible()
  expect(post).toHaveBeenCalledOnce()
})

it('never accepts a bare started status as evidence of actual mood playback', async () => {
  const {play} = await openPlayer('mood')
  send({status:'started'})
  await fireEvent.click(play)
  expect(await screen.findByText(/not confirmed.*Check Sonos/i)).toBeVisible()
  expect(screen.queryByText(/started on Sonos/)).toBeNull()
})

it.each(['search', 'mood'])('lost access on %s also clears the other visible Music tool', async source => {
  const search = await openPlayer('search')
  const suggestions = await openPlayer('mood')
  expect(screen.getByText('Private pick')).toBeVisible()
  expect(screen.getByText('Windowsill')).toBeVisible()
  send({},401)
  await fireEvent.click(source === 'search' ? search.play : suggestions.play)
  await screen.findByText(/Unlock owner|Sign in to HomeHub/)
  expect(document.body).not.toHaveTextContent(/Private pick|Windowsill/)
  expect(post).toHaveBeenCalledTimes(3)
})

it.each(['choices', 'empty', 'pending'])('drops private search on a preview-only owner response (%s)', async variant => {
  const pending = Promise.withResolvers()
  if (variant === 'pending') {
    render(MusicSearch)
    post.mockImplementationOnce(() => pending.promise)
    await submit()
  } else await openPlayer('search')
  render(Listening)
  const card = { ...choice, title:'Preview song' }
  send({
    status:variant === 'empty' ? 'no_candidates' : 'shadow_ready',
    listening:{ status:variant === 'empty' ? 'unavailable' : 'ready',
      choices:variant === 'empty' ? [] : [card], actuation_allowed:false },
    listening_selection:{status:'unavailable',reason:'owner_context_required'},
  })
  await tap('Party')
  if (variant === 'empty') await screen.findByText(/No verified music matched/)
  else {
    await screen.findByText(/Play on Sonos requires a direct owner session/)
    expect(screen.getByText('Preview song')).toBeVisible()
  }
  if (variant === 'pending') pending.resolve(Response.json(reply()))
  await new Promise(resolve => setTimeout(resolve, 0))
  expect(screen.getByRole('textbox',{name:/Song title/})).toHaveValue('')
  expect(document.body).not.toHaveTextContent(/Windowsill/)
  expect(screen.queryByRole('button', {name:/Play on Sonos/})).toBeNull()
  expect(post).toHaveBeenCalledTimes(2)
})

it('a failed mood Play fences a different tool’s pending query', async () => {
  const suggestions = await openPlayer('mood')
  render(MusicSearch)
  const pending = Promise.withResolvers()
  post.mockImplementationOnce(() => pending.promise)
  await fireEvent.input(screen.getByRole('textbox',{name:/Song title/}), {target:{value:'item'}})
  await tap('Search')
  send({},401)
  await fireEvent.click(suggestions.play)
  await screen.findByText(/Sign in to HomeHub/)
  pending.resolve(Response.json(reply()))
  await new Promise(resolve => setTimeout(resolve, 0))
  expect(document.body).not.toHaveTextContent(/Private pick|Windowsill/)
  expect(post).toHaveBeenCalledTimes(3)
})


it('compares local saved versions without playing and preserves the uncertain queue warning', async () => {
  send(reply([{kind:'favorite', title:'Example', alternative:'playlist'},
    {kind:'playlist', title:'Example', possible_match:true}]))
  send({status:'indeterminate',reason:'manual_queue_error_800'})
  render(MusicSearch)
  await tap('Playlists')
  await tap('Browse')
  await fireEvent.click(await screen.findByText('Check saved versions'))
  expect(screen.getByText(/Another saved Sonos playlist/)).toBeVisible()
  expect(screen.getByText(/Possible replacement/)).toBeVisible()
  expect(requests()).toHaveLength(1)
  await fireEvent.click(screen.getAllByRole('button',{name:/Play now Example/})[0])
  expect(await screen.findByRole('alert')).toHaveTextContent(/800.*queue.*Another saved Sonos playlist/)
  expect(screen.queryByText('Example')).toBeNull()
  expect(requests()).toHaveLength(2)
})
