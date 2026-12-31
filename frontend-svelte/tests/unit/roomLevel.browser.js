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

/** @param {(mocks: {getUserMedia: import('vitest').Mock, enumerateDevices: import('vitest').Mock}) => void | Promise<void>} [beforeStart] */
async function measure(action = 'Start mic check', beforeStart = () => {}) {
  const stop = vi.fn()
  const track = {muted:false,readyState:'live',getSettings:() => ({deviceId:'desk'})}
  const getUserMedia = vi.fn(async () => ({
    getTracks: () => [{stop}], getAudioTracks: () => [track]
  }))
  const enumerateDevices = vi.fn(async () => [
    {kind:'audioinput',deviceId:'desk',label:'Desk input'},
    {kind:'audiooutput',deviceId:'speaker',label:'Speaker'}
  ])
  vi.stubGlobal('isSecureContext',true)
  vi.stubGlobal('navigator',{mediaDevices:{getUserMedia,enumerateDevices}})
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
  expect(enumerateDevices).not.toHaveBeenCalled()
  await beforeStart({getUserMedia,enumerateDevices})
  await fireEvent.click(screen.getByText(action))
  await vi.advanceTimersByTimeAsync(10000)
  expect(getUserMedia).toHaveBeenCalledTimes(1)
  return { view, stop, track, getUserMedia, enumerateDevices, async raise() {
    level = 0.1
    await vi.advanceTimersByTimeAsync(90000)
  } }
}

async function selectDesk() {
  await fireEvent.click(screen.getByText('List microphones'))
  expect(screen.queryByText('Speaker')).toBeNull()
  await fireEvent.change(screen.getByRole('combobox'),{target:{value:'desk'}})
}

it('shows relative sound and a capped preview without writing or sending device info', async () => {
  vi.mocked(apiGet).mockResolvedValueOnce({state:'PLAYING',volume:17,mute:false})
  const {getUserMedia,stop,raise} = await measure('Preview only',selectDesk)
  expect(getUserMedia).toHaveBeenCalledWith(expect.objectContaining({
    audio:expect.objectContaining({deviceId:{exact:'desk'}})
  }))
  expect(screen.getByText(/0.0 dB from start.*No change/)).toBeVisible()
  await raise()
  expect(screen.getByText(/\+20.0 dB from start.*17% to 18%.*Mic off/)).toBeVisible()
  expect(stop).toHaveBeenCalledOnce()
  expect(vi.mocked(apiGet).mock.calls).toEqual([['/api/sonos/status']])
  expect(apiPost).not.toHaveBeenCalled()
})

it.each(['Preview only','Start mic check'])('rejects a switched microphone in %s',async action => {
  const {track,stop,raise} = await measure(action,selectDesk)
  track.getSettings = () => ({deviceId:'other'})
  await raise()
  expect(screen.getByText(/cannot verify the selected/i)).toBeVisible()
  expect(stop).toHaveBeenCalledOnce()
  expect(apiPost).not.toHaveBeenCalled()
})

it('keeps a missing selection visible and never retries on the default',async () => {
  const {getUserMedia} = await measure('Preview only',async mocks => {
    await selectDesk()
    mocks.enumerateDevices.mockResolvedValueOnce([])
    await fireEvent.click(screen.getByText('List microphones'))
    expect(screen.getByRole('combobox')).toHaveValue('desk')
    mocks.getUserMedia.mockRejectedValueOnce(new DOMException('private','OverconstrainedError'))
  })
  expect(screen.getByRole('status')).toHaveTextContent(/selected microphone unavailable/i)
  expect(getUserMedia).toHaveBeenCalledOnce()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each(['timeout','hidden','stop','destroy','party'])('ends a quiet preview on %s',async reason => {
  const {view,stop} = await measure('Preview only')
  if (reason === 'hidden') {
    const hidden = vi.spyOn(document,'hidden','get').mockReturnValue(true)
    try { await fireEvent(document,new Event('visibilitychange')) } finally { hidden.mockRestore() }
  }
  if (reason === 'stop') await fireEvent.click(screen.getByText('Stop preview'))
  if (reason === 'destroy') view.unmount()
  if (reason === 'party') await view.rerender({session:6,cap:18})
  if (reason === 'timeout') {
    await vi.advanceTimersByTimeAsync(80000)
    expect(screen.getByText(/No sustained rise.*No change/)).toBeVisible()
  }
  expect(stop).toHaveBeenCalledOnce()
  expect(apiPost).not.toHaveBeenCalled()
})

it('releases a late permission grant without interrupting a new preview',async () => {
  let finish = () => {}
  const lateStop = vi.fn()
  const {stop,raise} = await measure('Preview only',({getUserMedia}) => {
    getUserMedia.mockImplementationOnce(() => new Promise(resolve => {
      finish = () => resolve({getTracks:() => [{stop:lateStop}]})
    }))
  })
  await fireEvent.click(screen.getByText('Stop preview'))
  await fireEvent.click(screen.getByText('Preview only'))
  await vi.advanceTimersByTimeAsync(10000)
  finish()
  await vi.advanceTimersByTimeAsync(0)
  expect(lateStop).toHaveBeenCalledOnce()
  expect(stop).not.toHaveBeenCalled()
  await raise()
  expect(screen.getByText(/Would raise Sonos/)).toBeVisible()
  expect(stop).toHaveBeenCalledOnce()
  expect(apiPost).not.toHaveBeenCalled()
})

it('ignores an old input list after starting a preview',async () => {
  let finish = () => {}
  const {raise} = await measure('Preview only',async ({enumerateDevices}) => {
    enumerateDevices.mockImplementationOnce(() => new Promise(resolve => {
      finish = () => resolve([{kind:'audioinput',deviceId:'old',label:'Old input'}])
    }))
    await fireEvent.click(screen.getByText('List microphones'))
  })
  finish()
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.queryByText('Old input')).toBeNull()
  expect(screen.getByText('Desk input')).toBeInTheDocument()
  await raise()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each(['success','failure','remount'])('blocks both starts until a pending lift settles (%s)',async outcome => {
  const {view,getUserMedia,raise} = await measure()
  let finish = () => {}
  vi.mocked(apiPost).mockImplementationOnce(() => new Promise((resolve,reject) => {
    finish = () => outcome === 'failure' ? reject(new Error('offline')) : resolve({status:'adjusted',volume:14})
  }))
  await raise()
  if (outcome === 'remount') {
    view.unmount()
    render(RoomLevel,{session:6,cap:18})
    await fireEvent.click(screen.getByText('Room volume · Optional mic check'))
  }
  const preview = screen.getByText('Preview only')
  const lift = screen.getByText('Start mic check')
  try {
    expect(preview).toBeDisabled()
    expect(lift).toBeDisabled()
    await fireEvent.click(preview)
    await fireEvent.click(lift)
    expect(getUserMedia).toHaveBeenCalledOnce()
  } finally {
    finish()
    await vi.advanceTimersByTimeAsync(0)
  }
  expect(preview).toBeEnabled()
  expect(lift).toBeEnabled()
  if (outcome === 'success') expect(screen.getByRole('status')).toHaveTextContent(/14%/)
  if (outcome === 'remount') expect(screen.getByRole('status')).not.toHaveTextContent(/14%/)
  await fireEvent.click(preview)
  await vi.advanceTimersByTimeAsync(90000)
  expect(getUserMedia).toHaveBeenCalledTimes(2)
  expect(apiPost).toHaveBeenCalledOnce()
})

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
