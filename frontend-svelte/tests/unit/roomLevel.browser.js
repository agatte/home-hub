import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, fireEvent } from '@testing-library/svelte'
import RoomLevel from '$lib/components/RoomLevel.svelte'
import { apiPost } from '$lib/api.js'
import { sonosLiveReport } from '$lib/stores/sonos.js'

vi.mock('$lib/api.js', () => ({
  apiGet: async () => ({state:'PLAYING',volume:12,mute:false}),
  apiPost: vi.fn(async () => ({status:'adjusted',volume:14}))
}))
afterEach(() => {
  cleanup()
  sonosLiveReport.set(null)
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

it.each([false,true])('stops the microphone after a single lift or a manual override (%s)', async manual => {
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
  render(RoomLevel,{session:5,cap:18})
  expect(getUserMedia).not.toHaveBeenCalled()
  await fireEvent.click(screen.getByText('Room volume · Optional mic check'))
  await fireEvent.click(screen.getByText('Start mic check'))
  await vi.advanceTimersByTimeAsync(10000)
  expect(getUserMedia).toHaveBeenCalledTimes(1)
  if (manual) sonosLiveReport.set({state:'PLAYING',volume:8,mute:false,track:'',artist:'',album:'',art_url:''})
  level = 0.1
  await vi.advanceTimersByTimeAsync(90000)
  expect(stop).toHaveBeenCalledTimes(1)
  if (manual) expect(apiPost).not.toHaveBeenCalled()
  else {
    expect(apiPost).toHaveBeenCalledTimes(1)
    expect(apiPost).toHaveBeenCalledWith('/api/music/hosting/lift',{session_id:5,volume:12})
  }
})
