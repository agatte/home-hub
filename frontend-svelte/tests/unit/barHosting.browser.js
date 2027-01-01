import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, fireEvent } from '@testing-library/svelte'
import BarHosting from '$lib/components/BarHosting.svelte'
import { connected, deviceStatus } from '$lib/stores/connection.js'
import { automation, initialAutomationState } from '$lib/stores/automation.js'
import { apiPost, apiGet } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'
import { setManualMode, sonosCommand } from '$lib/stores/init.js'

vi.mock('$lib/stores/init.js', () => ({ setManualMode: vi.fn(), sonosCommand: vi.fn() }))
vi.mock('$lib/api.js', () => ({ apiPost: vi.fn(), apiGet: vi.fn() }))

const choices = {
  favorites: [{title:'Evening',identity:'1234567890abcdef',source:'favorite'}],
  automatic:true,
}
const current = { session_id:4, drinks:2, party:'Test session', last_call:false, sessions:1, volume_cap:18 }
beforeEach(() => {
  vi.mocked(apiGet).mockImplementation(async path => path.endsWith('/live') ? current : choices)
  connected.set(true)
  automation.set({...initialAutomationState, house_state:'home', dnd:{...initialAutomationState.dnd, enabled:false}})
})
afterEach(() => {
  cleanup()
  deviceStatus.set({hue:false,sonos:false})
  vi.unstubAllGlobals()
  vi.useRealTimers()
  vi.resetAllMocks()
})

it('reports separate outcomes for Social and ordering and only starts music on explicit play', async () => {
  vi.mocked(setManualMode).mockImplementation(async (mode, report) => { report?.(false); return 'acknowledged' })
  render(BarHosting)
  await screen.findByText(/empty queue in Normal mode/)
  await fireEvent.click(screen.getByRole('button',{name:/Start Social/}))
  expect(setManualMode).toHaveBeenCalledWith('social', expect.any(Function))
  expect(await screen.findByText(/Opening was not confirmed/)).toBeVisible()
  expect(screen.queryByText('Unsupported')).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
  vi.mocked(apiPost).mockResolvedValueOnce({status:'started',reason:'advancing_playback_verified'})
  await fireEvent.change(screen.getByLabelText('Sonos favorite'),{target:{value:'1234567890abcdef'}})
  await fireEvent.click(screen.getByRole('button',{name:'Play now'}))
  expect(apiPost).toHaveBeenCalledWith('/api/music/hosting/favorite', {identity:'1234567890abcdef',title:'Evening'}, {timeout:50000})
  expect(await screen.findByText(/Playback verified/)).toBeVisible()
  expect(screen.getByRole('link',{name:/Invite guests/})).toHaveAttribute('href','#household-guests')
})

it.each(['away','sleeping','winding_down','dnd','offline'])('blocks starts during %s', async reason => {
  connected.set(reason !== 'offline')
  automation.set({...initialAutomationState, house_state:reason === 'dnd' ? 'home' : reason, dnd:{...initialAutomationState.dnd, enabled:reason === 'dnd'}})
  render(BarHosting)
  await screen.findByText(/mapped music/)
  expect(screen.getByRole('button',{name:/Start Social/})).toBeDisabled()
  expect(setManualMode).not.toHaveBeenCalled()
})

it.each([
  [504, /504/], [503, /503/], ['timeout', /timed out/i], ['invalid', /incomplete/i]
])('keeps a failed favorites report (%s) separate from the live party', async (kind, reason) => {
  let problem
  const dismiss = vi.fn()
  if (kind !== 'invalid') {
    problem = requestFailure('GET', '/api/music/hosting', kind === 'timeout' ? kind : Number(kind))
    problem.dismissToast = dismiss
    vi.mocked(apiGet).mockRejectedValueOnce(problem)
  } else {
    vi.mocked(apiGet).mockResolvedValueOnce({ status:'error', detail:'private' })
  }
  render(BarHosting)
  expect(await screen.findByText(/Test session.*Open/)).toBeVisible()
  expect(screen.getByText(reason)).toBeVisible()
  expect(screen.queryByLabelText('Sonos favorite')).toBeNull()
  expect(screen.queryByText(/Sign in/)).toBeNull()
  if (problem) expect(dismiss).toHaveBeenCalledOnce()
  expect(document.body).not.toHaveTextContent(/private|No automatic|No playable/i)
  expect(apiPost).not.toHaveBeenCalled()
})

it('does not describe an unknown party as closed or open and recovers on the next read', async () => {
  vi.useFakeTimers()
  vi.mocked(apiGet).mockResolvedValueOnce(choices).mockResolvedValueOnce({ sessions:1, volume_cap:20 })
  render(BarHosting)
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText(/Home Bar.*didn.t report/i)).toBeVisible()
  expect(screen.queryByText(/Bar closed|Open a saved menu|Last call/)).toBeNull()
  expect(screen.getByLabelText('Sonos favorite')).toBeVisible()
  await vi.advanceTimersByTimeAsync(15000)
  expect(screen.getByText(/Test session.*Open/)).toBeVisible()
  expect(screen.queryByText(/didn.t report/i)).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it('shows one live read failure and clears it on a confirmed close', async () => {
  vi.useFakeTimers()
  const problem = requestFailure('GET', '/api/music/hosting/live', 502)
  const dismiss = vi.fn()
  problem.dismissToast = dismiss
  vi.mocked(apiGet).mockResolvedValueOnce(choices).mockRejectedValueOnce(problem)
    .mockResolvedValueOnce({ closed:true, sessions:0, volume_cap:20 })
  render(BarHosting)
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText(/Home Bar.*502/)).toBeVisible()
  expect(dismiss).toHaveBeenCalledOnce()
  await vi.advanceTimersByTimeAsync(15000)
  expect(screen.getByText(/Bar closed/)).toBeVisible()
  expect(screen.queryByText(/502/)).toBeNull()
})

it.each([
  ['indeterminate','manual_queue_error_800',/error 800.*check the queue/i],
  ['indeterminate','song_queue_rows',/Sonos reported adding.*couldn’t verify.*previous entries.*didn’t start playback.*Check the Sonos queue before retrying/i],
  ['suppressed','manual_queue_capacity',/2,048.*Nothing was added/i],
  ['suppressed','manual_source_unavailable',/speaker source/i],
  ['suppressed','manual_queue_changed',/queue or source changed/i],
  ['suppressed','unknown',/No specific reason/],
  ['suppressed','manual_append_unverified',/couldn’t verify.*queue.*nothing was added/i],
  ['indeterminate','manual_append_unverified',/couldn’t confirm.*check the queue/i],
  ['indeterminate','manual_volume_unavailable',/volume.*queue may/i],
  ['indeterminate','volume_source_changed',/source changed.*queue may/i],
  ['indeterminate','volume_evidence_unavailable',/volume.*queue may/i],
  ['suppressed','manual_playlist_unverified',/playlist contents.*fit.*queue/i],
  ['suppressed','room_unavailable',/room.*unavailable/i],
  ['indeterminate','manual_play_unverified',/confirm.*playback command/i],
  ['indeterminate','private',/Check Sonos/i],
  ['suppressed','constructor',/Playback held/i],
  ['http',429,/Too many requests.*429/i]
])('explains a favorite result without sending another command (%s %s)', async (status, reason, expected) => {
  if (status === 'http') vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST','/api/music/hosting/favorite',Number(reason)))
  else vi.mocked(apiPost).mockResolvedValueOnce({ status, reason })
  render(BarHosting)
  await fireEvent.change(await screen.findByLabelText('Sonos favorite'), { target:{value:'1234567890abcdef'} })
  await fireEvent.click(screen.getByRole('button',{ name:'Play now' }))
  expect(await screen.findByText(expected)).toBeVisible()
  if (reason === 'manual_queue_error_800') {
    expect(document.body).not.toHaveTextContent(/Playback verified|queue is unchanged/i)
    expect(document.body).toHaveTextContent(/outside Favorites/)
    expect(screen.getByLabelText('Sonos favorite')).toHaveValue('')
  }
  expect(document.body).not.toHaveTextContent(/private|constructor|native code/i)
  expect(apiPost).toHaveBeenCalledOnce()
})

it('hides prior party and favorite details immediately if Play loses the owner session', async () => {
  const problem = requestFailure('POST','/api/music/hosting/favorite',401)
  problem.dismissToast = vi.fn()
  vi.mocked(apiPost).mockRejectedValueOnce(problem)
  render(BarHosting)
  await fireEvent.change(await screen.findByLabelText('Sonos favorite'), { target:{value:'1234567890abcdef'} })
  await fireEvent.click(screen.getByRole('button',{ name:'Play now' }))
  expect(await screen.findByText(/Open More → Unlock owner controls/)).toBeVisible()
  expect(document.body).not.toHaveTextContent(/Evening|Test session|Requesting music/)
  expect(screen.queryByLabelText('Sonos favorite')).toBeNull()
  expect(apiPost).toHaveBeenCalledOnce()
})


it('offers direct music search when Sonos could not supply favorites', async () => {
  vi.mocked(apiGet).mockResolvedValueOnce({ ...choices, favorites:[] })
  render(BarHosting)
  expect(await screen.findByText(/couldn’t verify any playable favorites/i)).toBeVisible()
  expect(screen.getByRole('link',{name:/find music/i})).toHaveAttribute('href','/quiet-atlas/music')
  expect(apiPost).not.toHaveBeenCalled()
})

it('drops the menu and favorites immediately when the owner locks another view', async () => {
  render(BarHosting)
  await screen.findByLabelText('Sonos favorite')
  window.dispatchEvent(new Event('homehub-owner-locked'))
  await vi.waitFor(() => expect(screen.queryByLabelText('Sonos favorite')).toBeNull())
  expect(screen.getByText(/Open More → Unlock owner controls/)).toBeVisible()
  expect(document.body).not.toHaveTextContent(/Test session|Evening/)
  expect(apiPost).not.toHaveBeenCalled()
})

it('reports a verified queued copy in Household', async () => {
  vi.mocked(apiPost).mockResolvedValueOnce({ status:'started', reason:'manual_queue_reused' })
  render(BarHosting)
  await fireEvent.change(await screen.findByLabelText('Sonos favorite'),{target:{value:'1234567890abcdef'}})
  await fireEvent.click(screen.getByRole('button',{name:'Play now'}))
  expect(await screen.findByText(/playing the queued copy/i)).toBeVisible()
  expect(apiPost).toHaveBeenCalledOnce()
})

it.each([undefined,'other'])('uses the same verified Play receipt as Music (%s)', async reason => {
  vi.mocked(apiPost).mockResolvedValueOnce({ status:'started', reason })
  render(BarHosting)
  await fireEvent.change(await screen.findByLabelText('Sonos favorite'),{target:{value:'1234567890abcdef'}})
  await fireEvent.click(screen.getByRole('button',{name:'Play now'}))
  expect(await screen.findByText(/Check Sonos before retrying/i)).toBeVisible()
  expect(document.body).not.toHaveTextContent(/Playback verified/)
  expect(apiPost).toHaveBeenCalledOnce()
})

it('preserves uncertainty without names if a write finishes after leaving Household', async () => {
  const { get } = await import('svelte/store')
  const { errors } = await import('$lib/stores/errors.js')
  errors.set([])
  let complete = () => {}
  vi.mocked(apiPost).mockImplementationOnce(() => new Promise(resolve => {
    complete = () => resolve({ status:'indeterminate', reason:'manual_queue_error_800', detail:'Evening' })
  }))
  const view = render(BarHosting)
  await fireEvent.change(await screen.findByLabelText('Sonos favorite'),{target:{value:'1234567890abcdef'}})
  await fireEvent.click(screen.getByRole('button',{name:'Play now'}))
  view.unmount()
  complete()
  await vi.waitFor(() => expect(get(errors).at(-1)?.message).toMatch(/Check Sonos/i))
  expect(get(errors).at(-1)?.message).not.toMatch(/Evening/)
  errors.set([])
  expect(apiPost).toHaveBeenCalledOnce()
})

it('keeps a failed play visible alongside a lost connection', async () => {
  const problem = requestFailure('POST','/api/music/hosting/favorite',503)
  const dismiss = vi.fn()
  problem.dismissToast = dismiss
  vi.mocked(apiPost).mockImplementationOnce(async () => {
    connected.set(false)
    throw problem
  })
  render(BarHosting)
  await fireEvent.change(await screen.findByLabelText('Sonos favorite'), { target:{value:'1234567890abcdef'} })
  await fireEvent.click(screen.getByRole('button',{ name:'Play now' }))
  expect(await screen.findByText(/Waiting for HomeHub/)).toBeVisible()
  expect(screen.getByText(/503/)).toBeVisible()
  expect(dismiss).toHaveBeenCalledOnce()
  expect(apiPost).toHaveBeenCalledOnce()
})

it('does not present stale sessions or favorites as current', async () => {
  vi.mocked(apiGet).mockResolvedValueOnce({ ...choices, stale:true })
    .mockResolvedValueOnce({ ...current, stale:true })
  render(BarHosting)
  expect(await screen.findByText(/didn.t report whether/i)).toBeVisible()
  expect(screen.queryByText(/Test session/)).toBeNull()
  expect(screen.queryByLabelText('Sonos favorite')).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it('explains how to unlock when hosting reads require sign-in', async () => {
  const locked = Object.assign(new Error('Owner required'), {status:401})
  vi.mocked(apiGet).mockRejectedValueOnce(locked).mockRejectedValueOnce(locked)
  render(BarHosting)
  expect(await screen.findByText(/Open More → Unlock owner controls/)).toBeVisible()
  expect(screen.getByRole('button',{name:/Start Social/})).toBeDisabled()
  expect(screen.queryByText(/Open a saved menu/)).toBeNull()
})

it.each(['resume','favorite'])('leaves paused music alone until an explicit %s', async choice => {
  deviceStatus.set({hue:true,sonos:true})
  vi.stubGlobal('fetch',vi.fn(async () => ({ok:true,json:async () => ({
    state:'PAUSED_PLAYBACK', track:'Rain', artist:'Artist', album:'Album', volume:20
  })})))
  vi.mocked(apiGet).mockResolvedValueOnce({automatic:true,suggested:'1234567890abcdef',
    favorites:[{identity:'1234567890abcdef',title:'Evening',source:'playlist'}]})
  render(BarHosting)
  const resume = await screen.findByRole('button',{name:'Resume current music'})
  const start = await screen.findByRole('button',{name:'Start party playlist'})
  expect(sonosCommand).not.toHaveBeenCalled()
  expect(apiPost).not.toHaveBeenCalled()
  if (choice === 'resume') {
    await fireEvent.click(resume)
    expect(sonosCommand).toHaveBeenCalledWith('play',{})
    expect(apiPost).not.toHaveBeenCalled()
  } else {
    vi.mocked(apiPost).mockResolvedValueOnce({status:'started',reason:'advancing_playback_verified'})
    await fireEvent.click(start)
    expect(apiPost).toHaveBeenCalledWith('/api/music/hosting/favorite',
      {identity:'1234567890abcdef',title:'Evening'},{timeout:50000})
    expect(sonosCommand).not.toHaveBeenCalled()
  }
})

it.each(['live','favorites'])('preserves the unlock path for a typed %s failure', async which => {
  const problem = requestFailure('GET', '/api/music/hosting', 401)
  const dismiss = vi.fn()
  problem.dismissToast = dismiss
  vi.useFakeTimers()
  if (which === 'live') vi.mocked(apiGet).mockResolvedValueOnce(choices).mockRejectedValueOnce(problem)
  else vi.mocked(apiGet).mockRejectedValueOnce(problem).mockResolvedValueOnce(current)
  render(BarHosting)
  await vi.advanceTimersByTimeAsync(30000)
  expect(screen.getByText(/Open More → Unlock owner controls/)).toBeVisible()
  expect(screen.getByRole('button',{name:/Start Social/})).toBeDisabled()
  expect(screen.queryByLabelText('Sonos favorite')).toBeNull()
  expect(document.body).not.toHaveTextContent(/Checking Sonos|Checking Home Bar|Test session|mapped music|Bar closed/)
  expect(dismiss).toHaveBeenCalledOnce()
  expect(apiGet).toHaveBeenCalledTimes(2)
  expect(apiPost).not.toHaveBeenCalled()
})

it.each([503, 'timeout'])('keeps a failed Play visible after the live poll locks owner controls (%s)', async kind => {
  vi.useFakeTimers()
  let fail = () => {}
  vi.mocked(apiPost).mockImplementationOnce(() => new Promise((_resolve, reject) => {
    fail = () => reject(requestFailure('POST','/api/music/hosting/favorite',kind === 'timeout' ? kind : Number(kind)))
  }))
  render(BarHosting)
  await vi.advanceTimersByTimeAsync(0)
  await fireEvent.change(screen.getByLabelText('Sonos favorite'), { target:{value:'1234567890abcdef'} })
  await fireEvent.click(screen.getByRole('button',{name:'Play now'}))
  vi.mocked(apiGet).mockRejectedValueOnce(requestFailure('GET','/api/music/hosting/live',401))
  await vi.advanceTimersByTimeAsync(15000)
  fail()
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText(/Open More → Unlock owner controls/)).toBeVisible()
  expect(document.body).toHaveTextContent(kind === 'timeout' ? /timed out/i : /503/)
  expect(document.body).not.toHaveTextContent(/Evening|Test session|Requesting music/)
  expect(screen.queryByLabelText('Sonos favorite')).toBeNull()
  expect(apiPost).toHaveBeenCalledOnce()
})

it.each(['before','after'])('protects the favorite name if playback completes %s an owner lock', async timing => {
  vi.useFakeTimers()
  let complete = () => {}
  vi.mocked(apiPost).mockImplementationOnce(() => new Promise(resolve => {
    complete = () => resolve({status:'started',reason:'advancing_playback_verified'})
  }))
  render(BarHosting)
  await vi.advanceTimersByTimeAsync(0)
  await fireEvent.change(screen.getByLabelText('Sonos favorite'), { target:{value:'1234567890abcdef'} })
  await fireEvent.click(screen.getByRole('button',{name:'Play now'}))
  if (timing === 'before') {
    complete()
    await vi.advanceTimersByTimeAsync(0)
    expect(screen.getByText(/Playback verified/)).toBeVisible()
  }
  vi.mocked(apiGet).mockRejectedValueOnce(requestFailure('GET','/api/music/hosting/live',401))
  await vi.advanceTimersByTimeAsync(15000)
  if (timing === 'after') complete()
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText(/Open More → Unlock owner controls/)).toBeVisible()
  expect(document.body).not.toHaveTextContent(/Evening|Test session/)
  expect(screen.queryByLabelText('Sonos favorite')).toBeNull()
  expect(apiPost).toHaveBeenCalledOnce()
})


it('expires temporary labels without a second request or playback', async () => {
  vi.useFakeTimers()
  vi.mocked(apiGet).mockResolvedValueOnce({automatic:false, favorites:[
    {...choices.favorites[0], needs_check:true, hint_seconds:3},
    {...choices.favorites[0], identity:'other', possible_match:true}
  ]})
  render(BarHosting)
  await vi.advanceTimersByTimeAsync(1)
  expect(screen.getByText(/Check link/)).toBeInTheDocument()
  expect(screen.getByText(/Possible replacement/)).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(3000)
  expect(screen.queryByText(/Check link|Possible replacement/)).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it('loads stopped album art through HomeHub and recovers on a new track after an image failure', async () => {
  const { sonosLiveReport } = await import('$lib/stores/sonos.js')
  const report = {state:'STOPPED',track:'First',position:'0:01:05',duration:'0:03:12',mute:false,artist:'Artist',album:'Album',volume:0,art_url:'http://speaker.test/art'}
  deviceStatus.set({hue:true,sonos:true})
  vi.stubGlobal('fetch',vi.fn(async () => ({ok:true,json:async () => report})))
  render(BarHosting)
  const art = await screen.findByAltText('Album artwork')
  expect(art.getAttribute('src')).toMatch(/^\/api\/guest\/art\?v=\d+$/)
  expect(screen.getByRole('progressbar')).toHaveAttribute('value','65')
  expect(screen.getByText('−2:07')).toBeVisible()
  await fireEvent.error(art)
  expect(screen.queryByAltText('Album artwork')).toBeNull()
  expect(screen.getByText('First')).toBeVisible()
  sonosLiveReport.set({...report,track:'Second'})
  expect((await screen.findByAltText('Album artwork')).getAttribute('src')).not.toBe(art.getAttribute('src'))
  sonosLiveReport.set({...report,track:'Third',art_url:'',duration:'NOT_IMPLEMENTED'})
  await screen.findByText('Third')
  expect(screen.queryByAltText('Album artwork')).toBeNull()
  expect(screen.queryByRole('progressbar')).toBeNull()
  sonosLiveReport.set(null)
})

it('previews locally and submits one seek for the same song on release', async () => {
  const {sonosLiveReport} = await import('$lib/stores/sonos.js')
  const track = {track:'First',artist:'Artist',album:'Album',duration:'0:03:20',position:'0:00:10',
    state:'PAUSED_PLAYBACK',volume:12,mute:false,art_url:''}
  deviceStatus.set({hue:true,sonos:true})
  vi.stubGlobal('fetch',vi.fn(async () => ({ok:true,json:async () => track})))
  vi.mocked(apiPost).mockResolvedValue({status:'unsupported'})
  render(BarHosting)
  const slider = await screen.findByLabelText('Track position')
  await fireEvent.input(slider,{target:{value:'45'}})
  await fireEvent.input(slider,{target:{value:'65'}})
  expect(screen.getByText('1:05')).toBeVisible()
  expect(apiPost).not.toHaveBeenCalled()
  track.track = 'Second'
  sonosLiveReport.set({...track})
  await screen.findByText('Second')
  await fireEvent.change(slider)
  expect(apiPost).not.toHaveBeenCalled()
  const next = screen.getByLabelText('Track position')
  await fireEvent.input(next,{target:{value:'65'}})
  await fireEvent.change(next)
  expect(apiPost).toHaveBeenCalledTimes(1)
  expect(apiPost).toHaveBeenCalledWith('/api/sonos/seek',
    {track:'Second',artist:'Artist',album:'Album',position:65,duration:200},{timeout:10000})
  expect(await screen.findByRole('progressbar')).toBeVisible()
  expect(sonosCommand).not.toHaveBeenCalled()
  sonosLiveReport.set(null)
})

it('keeps both drag previews and released targets stable across delayed speaker reports', async () => {
  const { sonosLiveReport } = await import('$lib/stores/sonos.js')
  const track = {track:'Test',artist:'Artist',album:'Album',duration:'0:03:20',position:'0:00:10',
    state:'PAUSED_PLAYBACK',volume:12,mute:false,art_url:''}
  deviceStatus.set({hue:true,sonos:true})
  vi.stubGlobal('fetch',vi.fn(async () => ({ok:true,json:async () => track})))
  vi.mocked(apiPost).mockResolvedValue({status:'sent'})
  vi.mocked(sonosCommand).mockReturnValue(true)
  render(BarHosting)
  const volume = await screen.findByLabelText('Sonos volume')
  const seek = screen.getByLabelText('Track position')
  await fireEvent.input(volume,{target:{value:'39'}})
  await fireEvent.input(seek,{target:{value:'125'}})
  sonosLiveReport.set({...track,volume:13})
  expect(await screen.findByText('Volume 39%')).toBeVisible()
  expect(screen.getByText('2:05')).toBeVisible()
  expect(sonosCommand).not.toHaveBeenCalled()
  expect(apiPost).not.toHaveBeenCalled()
  await fireEvent.change(volume)
  await fireEvent.change(seek)
  expect(sonosCommand).toHaveBeenCalledWith('volume',{volume:39})
  expect(sonosCommand).toHaveBeenCalledTimes(1)
  expect(apiPost).toHaveBeenCalledTimes(1)
  sonosLiveReport.set({...track})
  expect(await screen.findByText('Seeking…')).toBeVisible()
  expect(volume).toHaveValue('39')
  expect(seek).toHaveValue('125')
  sonosLiveReport.set({...track,position:'0:02:05',volume:39})
  await vi.waitFor(() => expect(seek).toHaveAttribute('aria-busy','false'))
  expect(volume).toHaveAttribute('aria-busy','false')
  sonosLiveReport.set({...track,volume:27})
  expect(await screen.findByText('Volume 27%')).toBeVisible()
  expect(seek).toHaveValue('10')
  await fireEvent.input(volume,{target:{value:'91'}})
  await fireEvent.pointerCancel(volume)
  expect(volume).toHaveValue('27')
  expect(sonosCommand).toHaveBeenCalledTimes(1)
  sonosLiveReport.set(null)
})
