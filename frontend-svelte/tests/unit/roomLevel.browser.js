import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, fireEvent } from '@testing-library/svelte'
import RoomLevel from '$lib/components/RoomLevel.svelte'
import { apiPost, apiGet } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'
import { sonosLiveReport } from '$lib/stores/sonos.js'

vi.mock('$lib/api.js', () => ({
  apiGet: vi.fn(async () => ({state:'PLAYING',volume:12,mute:false})),
  apiPost: vi.fn(async () => ({status:'adjusted',volume:14}))
}))
afterEach(() => {
  cleanup()
  sonosLiveReport.set(null)
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

async function measure() {
  const stop = vi.fn()
  const getUserMedia = vi.fn(async () => ({
    getTracks: () => [{stop}], getAudioTracks: () => [{muted:false,readyState:'live'}]
  }))
  vi.stubGlobal('isSecureContext',true)
  vi.stubGlobal('navigator',{mediaDevices:{getUserMedia}})
  let level = 0.01
  vi.stubGlobal('AudioContext',class {
    state='running'
    async resume() {}
    async close() {}
    createMediaStreamSource() { return {connect:vi.fn()} }
    createAnalyser() { return {getFloatTimeDomainData: buffer => buffer.fill(level)} }
  })
  vi.useFakeTimers()
  const view = render(RoomLevel,{session:5,cap:18})
  expect(getUserMedia).not.toHaveBeenCalled()
  await fireEvent.click(screen.getByText('Room volume · Optional mic check'))
  await fireEvent.click(screen.getByText('Start mic check'))
  await vi.advanceTimersByTimeAsync(10000)
  expect(getUserMedia).toHaveBeenCalledTimes(1)
  return { view, stop, async raise() {
    level = 0.1
    await vi.advanceTimersByTimeAsync(90000)
  } }
}

it.each([false,true])('stops the microphone after a single lift or a manual override (%s)', async manual => {
  const { stop, raise } = await measure()
  if (manual) sonosLiveReport.set({state:'PLAYING',volume:8,mute:false,track:'',artist:'',album:'',art_url:''})
  await raise()
  expect(stop).toHaveBeenCalledTimes(1)
  if (manual) expect(apiPost).not.toHaveBeenCalled()
  else {
    expect(apiPost).toHaveBeenCalledTimes(1)
    expect(apiPost).toHaveBeenCalledWith('/api/music/hosting/lift',{session_id:5,volume:12})
  }
})

it.each([
  ['NotAllowedError', /microphone permission/i],
  ['NotFoundError', /no microphone/i],
  ['NotReadableError', /microphone.*in use|cannot open.*microphone/i],
  ['sonos', /Sonos.*503/i],
  ['stopped', /start playback/i],
  ['muted', /Sonos is muted/i],
  ['limit', /volume cap.*18/i]
])('explains %s without starting an adjustment', async (reason, message) => {
  const getUserMedia = vi.fn().mockRejectedValue(new DOMException('private',reason))
  vi.stubGlobal('isSecureContext',true)
  vi.stubGlobal('navigator',{mediaDevices:{getUserMedia}})
  const close = vi.fn(async () => {})
  vi.stubGlobal('AudioContext',class {
    async resume() {}
    close = close
  })
  if (reason === 'sonos') vi.mocked(apiGet).mockRejectedValueOnce(requestFailure('GET','/api/sonos/status',503))
  else vi.mocked(apiGet).mockResolvedValueOnce({
    state: reason === 'stopped' ? 'STOPPED' : 'PLAYING', mute: reason === 'muted', volume: reason === 'limit' ? 18 : 12
  })
  render(RoomLevel,{session:5,cap:18})
  await fireEvent.click(screen.getByText('Room volume · Optional mic check'))
  await fireEvent.click(screen.getByText('Start mic check'))
  expect(await screen.findByText(message)).toBeVisible()
  expect(document.body).not.toHaveTextContent('private')
  expect(getUserMedia).toHaveBeenCalledTimes(reason.endsWith('Error') ? 1 : 0)
  expect(close).toHaveBeenCalledOnce()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each([
  ['error', /could not report playback/i],
  ['disconnected', /Sonos is disconnected/i],
  ['TRANSITIONING', /playback is changing/i],
  ['unknown', /unrecognized playback/i],
  ['PAUSED_PLAYBACK', /start playback/i],
])('distinguishes %s from a confirmed playback state', async (state, reason) => {
  const getUserMedia = vi.fn()
  vi.stubGlobal('isSecureContext',true)
  vi.stubGlobal('navigator',{mediaDevices:{getUserMedia}})
  vi.stubGlobal('AudioContext',class { async resume() {} async close() {} })
  vi.mocked(apiGet).mockResolvedValueOnce({ state, mute:false, volume:0, error:'private' })
  render(RoomLevel,{session:5,cap:18})
  await fireEvent.click(screen.getByText('Room volume · Optional mic check'))
  await fireEvent.click(screen.getByText('Start mic check'))
  expect(screen.getByText(reason)).toBeVisible()
  expect(document.body).not.toHaveTextContent('private')
  expect(getUserMedia).not.toHaveBeenCalled()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each([
  [{status:'adjusted',volume:-1}, /no confirmed adjustment/i],
  [{status:'adjusted',volume:99}, /no confirmed adjustment/i],
  [{status:'adjusted',volume:12}, /no confirmed adjustment/i],
  [{status:'adjusted',volume:15}, /no confirmed adjustment/i],
  [{status:'adjusted',volume:14}, /adjustment requested.*14%/i],
  [{status:'suppressed',reason:'party_changed'}, /party or audio controls changed/i],
])('reports only credible room adjustments (%j)', async (result, expected) => {
  vi.mocked(apiPost).mockResolvedValueOnce(result)
  const { stop, raise } = await measure()
  await raise()
  expect(screen.getByText(expected)).toBeVisible()
  expect(stop).toHaveBeenCalledOnce()
  expect(apiPost).toHaveBeenCalledOnce()
})

it.each([false,true])('drops old party feedback when a session changes (late %s)', async late => {
  const { view, stop, raise } = await measure()
  let finish = () => {}
  vi.mocked(apiPost).mockImplementationOnce(() => new Promise(resolve => {
    finish = () => resolve({status:'adjusted',volume:14})
  }))
  await raise()
  if (!late) {
    finish()
    await vi.advanceTimersByTimeAsync(0)
    expect(screen.getByText(/14%/i)).toBeVisible()
  }
  await view.rerender({session:6,cap:18})
  if (late) finish()
  await vi.advanceTimersByTimeAsync(0)
  expect(document.body).not.toHaveTextContent(/14%|before adjusting/i)
  expect(stop).toHaveBeenCalledOnce()
  expect(apiPost).toHaveBeenCalledOnce()
})
