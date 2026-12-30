import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import Personalization from '../../src/routes/personality/+page.svelte'
import QuietAtlasPersonalization from '../../src/routes/quiet-atlas/personalization/+page.svelte'
import AutomationSection from '../../src/routes/settings/sections/AutomationSection.svelte'
import { apiGet, apiPost, apiPut } from '$lib/api.js'
import { camera } from '$lib/stores/camera.js'
import { tick } from 'svelte'

vi.mock('$lib/api.js',()=>({apiGet:vi.fn(),apiPost:vi.fn(),apiPut:vi.fn()}))
const settings={
  personality_enabled:true, emotion_enabled:true, desktop_emotion_enabled:false,
  mood_ring_enabled:false, mood_ring_light_id:'1',
  calibration_bias:{valence:0,arousal:0,focus:0}
}
const vector={valence:0,arousal:0.4,focus:0.6,confidence:0.8}
const sample={...vector,timestamp:'2026-11-28T12:00:00Z'}
/** @param {any} [report] @param {boolean} [empty] @param {boolean} [unavailableHistory] @param {Promise<unknown>} [calibrationHistory] */
function setup(report={enabled:true,vector,preview_hsv:{hue:1000,sat:120,bri:120}},empty=false,unavailableHistory=false,calibrationHistory){
  vi.mocked(apiGet).mockImplementation(async path=>{
    if(path==='/api/personality/mood/current')return report
    if(path==='/api/personality/settings')return settings
    if(path==='/api/personality/mood/history?hours=24'){
      if(unavailableHistory)throw Error('unavailable')
      return {count:empty?0:1,samples:empty?[]:[sample]}
    }
    if(path==='/api/personality/calibration/history?limit=20')return calibrationHistory ?? {count:1,samples:[]}
    throw Error('Unexpected request '+path)
  })
  vi.mocked(apiPost).mockImplementation(async path=>{
    if(path==='/api/personality/settings')return {...settings,desktop_emotion_enabled:true}
    if(path==='/api/personality/calibration')return {status:'ok',bias:{fit:false,samples_used:1}}
    throw Error('Unexpected write '+path)
  })
}
beforeEach(()=>vi.clearAllMocks())
afterEach(() => {
  cleanup()
  camera.set(null)
  vi.useRealTimers()
})

const moodPath = '/api/personality/mood/current'
const moodRequestCount = () => vi.mocked(apiGet).mock.calls.filter(([path]) => path === moodPath).length

it.each([
  ['direct route', Personalization, false],
  ['Quiet Atlas route', QuietAtlasPersonalization, true],
])('does not start polling after leaving the %s during initialization', async (_, Page, fails) => {
  vi.useFakeTimers()
  setup()
  const initialMood = Promise.withResolvers()
  vi.mocked(apiGet).mockImplementationOnce(() => initialMood.promise)

  const { unmount } = render(Page)
  expect(apiGet).toHaveBeenNthCalledWith(1, moodPath)
  unmount()
  if (fails) initialMood.reject(new Error('Initial mood request failed'))
  else initialMood.resolve({ enabled: true, vector })

  await vi.advanceTimersByTimeAsync(0)
  const counts = [moodRequestCount()]
  for (const elapsed of [5000, 5000, 5000]) {
    await vi.advanceTimersByTimeAsync(elapsed)
    counts.push(moodRequestCount())
  }
  expect(counts).toEqual([1, 1, 1, 1])
  expect(apiPost).not.toHaveBeenCalled()
})

it('waits for initialization and polls every five seconds on each active mount', async () => {
  vi.useFakeTimers()
  for (const previousMountCount of [0, 3]) {
    const calibrationHistory = Promise.withResolvers()
    setup(undefined, false, false, calibrationHistory.promise)

    const { unmount } = render(Personalization)
    await vi.advanceTimersByTimeAsync(5000)
    expect(moodRequestCount()).toBe(previousMountCount + 1)
    calibrationHistory.resolve({ count: 0, samples: [] })
    await vi.advanceTimersByTimeAsync(4999)
    expect(moodRequestCount()).toBe(previousMountCount + 1)
    await vi.advanceTimersByTimeAsync(1)
    expect(moodRequestCount()).toBe(previousMountCount + 2)
    await vi.advanceTimersByTimeAsync(5000)
    expect(moodRequestCount()).toBe(previousMountCount + 3)

    unmount()
    await vi.advanceTimersByTimeAsync(15000)
    expect(moodRequestCount()).toBe(previousMountCount + 3)
  }
  expect(apiPost).not.toHaveBeenCalled()
})

it('qualifies estimates, exposes recorded patterns and never writes on mount',async()=>{
  setup()
  render(Personalization)
  await screen.findByText('Near neutral')
  expect(screen.getByText(/not proof of how you feel/)).toBeInTheDocument()
  expect(screen.getByText('Face confidence')).toBeInTheDocument()
  await screen.findByText('Latest recorded sample')
  expect(screen.getByText(/Recent feedback records \(up to 20\)/)).toBeInTheDocument()
  expect(screen.getByText(/Explore recorded sample strip/)).toBeInTheDocument()
  expect(apiPost).not.toHaveBeenCalled()
})
it('distinguishes unavailable service from off and empty history',async()=>{
  setup({enabled:false,vector:null,reason:'service_unavailable'},true)
  render(Personalization)
  await screen.findByText('The mood service is unavailable.')
  await screen.findByText('No samples recorded in the last 24 hours.')
  expect(screen.getByRole('button',{name:'Use reported estimate'})).toBeDisabled()
  expect(apiPost).not.toHaveBeenCalled()
})
it('reports the mood service separately from camera capture and desktop presence', async () => {
  setup({ enabled: false, reason: 'emotion_disabled', vector })
  render(Personalization)
  await screen.findByText(/estimates are off.*Camera capture and desktop presence have separate controls/)
  expect(screen.getByRole('button', { name: 'Use reported estimate' })).toBeDisabled()
  expect(screen.queryByText(/Emotion detection is off/)).toBeNull()
})

it('does not infer camera activity from a missing estimate', async () => {
  setup({ enabled: true, vector: null, reason: 'no_fresh_face' })
  render(Personalization)
  await screen.findByText('The mood service has no fresh face estimate.')
  expect(screen.getByRole('button', { name: 'Use reported estimate' })).toBeDisabled()
})

it('keeps a desktop-only estimate independent of the Latitude switch', async () => {
  setup()
  const read = vi.mocked(apiGet).getMockImplementation()
  vi.mocked(apiGet).mockImplementation(async path => path === '/api/personality/settings'
    ? { ...settings, emotion_enabled: false, desktop_emotion_enabled: true }
    : read?.(path))
  render(Personalization)
  await screen.findByText('Near neutral')
  expect(screen.getByRole('checkbox', { name: /Emotion detection .Latitude./ })).not.toBeChecked()
  expect(screen.getByRole('checkbox', { name: /Emotion detection .desktop./ })).toBeChecked()
  expect(apiPost).not.toHaveBeenCalled()
})

it('retains explicit self-report and preference payloads',async()=>{
  setup()
  render(Personalization)
  await screen.findByText('Near neutral')
  await fireEvent.click(screen.getByRole('button',{name:'Use reported estimate'}))
  expect(apiPost).not.toHaveBeenCalled()
  await fireEvent.click(screen.getByRole('button',{name:'Save my feedback'}))
  await waitFor(()=>expect(apiPost).toHaveBeenCalledWith('/api/personality/calibration',{
    self_valence:0,self_arousal:0.4,self_focus:0.6,
    detected_valence:0,detected_arousal:0.4,detected_focus:0.6,detected_confidence:0.8
  }))
  await screen.findByText(/Saved \(1\/10 until bias fit\)/)
  await fireEvent.click(screen.getByRole('checkbox',{name:/Emotion detection \(desktop\)/}))
  await waitFor(()=>expect(apiPost).toHaveBeenCalledWith('/api/personality/settings',{desktop_emotion_enabled:true}))
  expect(apiPost).toHaveBeenCalledTimes(2)
})

const settingsPath = '/api/personality/settings'
const settingsReads = () => vi.mocked(apiGet).mock.calls.filter(([path]) => path === settingsPath).length

it.each([
  ['personality_enabled', /Personality layer/],
  ['emotion_enabled', /Emotion detection .Latitude./],
  ['desktop_emotion_enabled', /Emotion detection .desktop./],
  ['mood_ring_enabled', /Mood-ring light/],
])('keeps the confirmed %s value pending and rereads on rejection', async (key, name) => {
  setup()
  const enabled = { ...settings, desktop_emotion_enabled: true, mood_ring_enabled: true }
  // Provide a fresh snapshot for each read, including the reconciliation GET.
  const read = vi.mocked(apiGet).getMockImplementation()
  vi.mocked(apiGet).mockImplementation(async path =>
    path === settingsPath ? { ...enabled } : read?.(path)
  )
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  render(QuietAtlasPersonalization)
  const checkbox = await screen.findByRole('checkbox', { name })
  expect(checkbox).toBeChecked()
  await fireEvent.click(checkbox)
  expect(checkbox).toBeChecked()
  for (const control of screen.getAllByRole('checkbox')) expect(control).toBeDisabled()
  await fireEvent.click(screen.getByRole('checkbox', { name: /Personality layer/ }))
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(settingsPath, { [key]: false })
  pending.reject(new Error('rejected'))
  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent(/latest stored preferences/)
  if (key === 'mood_ring_enabled') expect(alert).not.toHaveTextContent(/Sensing may/)
  else expect(alert).toHaveTextContent(/Sensing may continue or resume after a restart/)
  expect(checkbox).toBeChecked()
  expect(checkbox).toBeEnabled()
  expect(settingsReads()).toBe(2)
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it('uses the stored result after a lost acknowledgement without retrying the write', async () => {
  setup()
  render(Personalization)
  const master = await screen.findByRole('checkbox', { name: /Personality layer/ })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('timeout'))
  vi.mocked(apiGet).mockResolvedValueOnce({ ...settings, personality_enabled: false })
  await fireEvent.click(master)
  expect(await screen.findByRole('alert')).not.toHaveTextContent(/Sensing may/)
  expect(master).not.toBeChecked()
  const emotion = screen.getByRole('checkbox', { name: /Emotion detection .Latitude./ })
  expect(emotion).toBeChecked()
  expect(emotion).toBeEnabled()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(settingsPath, { personality_enabled: false })
  // A retained opt-in can be cleared without turning the master back on.
  vi.mocked(apiPost).mockResolvedValueOnce({ ...settings, personality_enabled: false, emotion_enabled: false })
  await fireEvent.click(emotion)
  expect(apiPost).toHaveBeenLastCalledWith(settingsPath, { emotion_enabled: false })
  expect(master).not.toBeChecked()
  expect(emotion).not.toBeChecked()
})

it('shows unavailable if neither the save response nor a fresh read confirms settings', async () => {
  setup()
  render(Personalization)
  const master = await screen.findByRole('checkbox', { name: /Personality layer/ })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'error' })
  vi.mocked(apiGet).mockRejectedValueOnce(new Error('unavailable'))
  await fireEvent.click(master)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Could not verify.*Sensing may continue/)
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  expect(settingsReads()).toBe(2)
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it('does not let a slow calibration refresh undo a newer confirmed save', async () => {
  setup()
  render(Personalization)
  const master = await screen.findByRole('checkbox', { name: /Personality layer/ })
  const stale = Promise.withResolvers()
  const read = vi.mocked(apiGet).getMockImplementation()
  vi.mocked(apiGet).mockImplementation(async path =>
    path === settingsPath ? stale.promise : read?.(path)
  )
  await fireEvent.click(screen.getByRole('button', { name: 'Save my feedback' }))
  await waitFor(() => expect(settingsReads()).toBe(2))
  vi.mocked(apiPost).mockResolvedValueOnce({ ...settings, personality_enabled: false })
  await fireEvent.click(master)
  await waitFor(() => expect(master).not.toBeChecked())
  stale.resolve({ ...settings })
  await waitFor(() => expect(screen.getByRole('button', { name: 'Save my feedback' })).toBeEnabled())
  expect(master).not.toBeChecked()
  expect(apiPost).toHaveBeenCalledTimes(2)
  expect(settingsReads()).toBe(2)
})

it('does not issue a reconciliation request after leaving the page', async () => {
  setup()
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  const { unmount } = render(QuietAtlasPersonalization)
  await fireEvent.click(await screen.findByRole('checkbox', { name: /Personality layer/ }))
  unmount()
  pending.reject(new Error('unavailable'))
  await pending.promise.catch(() => {})
  expect(settingsReads()).toBe(1)
  expect(apiPost).toHaveBeenCalledTimes(1)
})

const retained = {
  ...settings, personality_enabled: false, emotion_enabled: true,
  desktop_emotion_enabled: false, desktop_presence_enabled: true,
}

const configPath = '/api/automation/config'
const liveConfigPath = configPath + '?require_live=true'
const confirmed = { enabled: true, override_timeout_hours: 4, gaming_effect: 'candle' }

const cameraPath = '/api/camera/status'
const cameraWrite = '/api/camera/enable'
const cameraOff = { status: 'ok', configured: false, enabled: false }
const cameraOn = { status: 'ok', configured: true, enabled: true }

/** @param {unknown} [cameraStatus] */
function renderAutomation(cameraStatus = cameraOff) {
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === settingsPath) return { ...retained }
    if (path === liveConfigPath) return { ...confirmed }
    if (path === cameraPath) return cameraStatus
    throw new Error('Unexpected request')
  })
  return render(AutomationSection)
}

it('allows the Latitude sweep to finish and checks the camera again', async () => {
  renderAutomation(cameraOn)
  const button = await screen.findByRole('button', { name: 'Calibrate' })
  expect(screen.getByText(/Sit on the couch for about 20 seconds/)).toBeInTheDocument()
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', exposure_value: 120, measured_lux: 99 })
  await fireEvent.click(button)
  await waitFor(() => expect(apiPost).toHaveBeenCalledWith('/api/camera/calibrate', {}, { timeout: 45000 }))
  expect(await screen.findByText(/Calibrated: exposure 120/)).toBeInTheDocument()
  expect(vi.mocked(apiGet).mock.calls.filter(([path]) => path === cameraPath)).toHaveLength(2)
})

it.each([
  ['Desktop presence', 'desktop_presence_enabled', false],
  ['Desktop emotion detection', 'desktop_emotion_enabled', true],
  ['Personality enabled', 'personality_enabled', true],
])('Automation changes only the requested preference for %s', async (name, key, value) => {
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  renderAutomation()
  const control = await screen.findByRole('button', { name })
  expect(screen.getByText(/can resume Latitude emotion detection/)).toBeVisible()
  await fireEvent.click(control)
  expect(control).toBeDisabled()
  expect(control).toHaveAttribute('aria-pressed', String(!value))
  expect(screen.getByRole('button', { name: 'Personality enabled' })).toBeDisabled()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(settingsPath, { [key]: value })
  pending.resolve({ ...retained, [key]: value })
  await waitFor(() => expect(control).toHaveAttribute('aria-pressed', String(value)))
  expect(control).toBeEnabled()
  expect(settingsReads()).toBe(1)
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it('warns when the stored desktop preference is still on after an opt-out', async () => {
  renderAutomation()
  const presence = await screen.findByRole('button', { name: 'Desktop presence' })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('write failed'))
  await fireEvent.click(presence)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Sensing may continue or resume after a restart/)
  expect(presence).toHaveAttribute('aria-pressed', 'true')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(settingsPath, { desktop_presence_enabled: false })
  expect(settingsReads()).toBe(2)
})

it('reconciles a lost Automation reply without repeating the change', async () => {
  renderAutomation()
  const master = await screen.findByRole('button', { name: 'Personality enabled' })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('timeout'))
  vi.mocked(apiGet).mockResolvedValueOnce({ ...retained, personality_enabled: true })
  await fireEvent.click(master)
  expect(await screen.findByRole('alert')).toHaveTextContent(/latest stored preferences/)
  expect(master).toHaveAttribute('aria-pressed', 'true')
  expect(settingsReads()).toBe(2)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(settingsPath, { personality_enabled: true })
})

it('shows unavailable after a rejected desktop change and an incomplete reread', async () => {
  renderAutomation()
  const presence = await screen.findByRole('button', { name: 'Desktop presence' })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'error' })
  vi.mocked(apiGet).mockResolvedValueOnce({})
  await fireEvent.click(presence)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Sensing preferences unavailable.*Sensing may continue/)
  expect(screen.queryByRole('button', { name: 'Desktop presence' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Personality enabled' })).not.toBeInTheDocument()
  expect(settingsReads()).toBe(2)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(settingsPath, { desktop_presence_enabled: false })
})

it('does not use startup defaults if the engine is absent on load', async () => {
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === liveConfigPath) throw new Error('503')
    if (path === configPath) return { ...confirmed, gaming_effect: null }
    if (path === cameraPath) return cameraOff
    if (path === settingsPath) return retained
    throw new Error('Unexpected request')
  })
  render(AutomationSection)
  expect(await screen.findByRole('button', { name: 'Personality enabled' })).toBeEnabled()
  expect(screen.getByRole('alert')).toHaveTextContent(/Engine settings unavailable/)
  expect(screen.queryByRole('button', { name: 'Autonomous mode detection' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Increase manual override timeout' })).toBeNull()
  expect(vi.mocked(apiGet).mock.calls.filter(([path]) => path.startsWith(configPath)))
    .toEqual([[liveConfigPath, { cache: 'no-store' }]])
  expect(apiPost).not.toHaveBeenCalled()
})

it('keeps a rejected engine toggle out of the next timeout edit', async () => {
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
    .mockResolvedValueOnce({ status: 'ok', config: { ...confirmed, override_timeout_hours: 5 } })
  renderAutomation()
  const more = await screen.findByRole('button', { name: 'Increase manual override timeout' })
  const toggle = screen.getByRole('button', { pressed: true, name: 'Autonomous mode detection' })
  await fireEvent.click(toggle)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(configPath, { enabled: false })
  expect(toggle).toHaveAttribute('aria-pressed', 'true')
  expect(more).toBeDisabled()
  pending.reject(new Error('rejected'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/latest engine settings/)
  expect(toggle).toHaveAttribute('aria-pressed', 'true')
  expect(toggle).toHaveTextContent('ON')
  expect(toggle).toBeEnabled()
  await fireEvent.click(more)
  expect(apiPost).toHaveBeenLastCalledWith(configPath, { override_timeout_hours: 5 })
  expect(apiPut).not.toHaveBeenCalled()
  expect(apiPost).toHaveBeenCalledTimes(2)
  expect(screen.getByText('5h')).toBeVisible()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

it('restores the prior hours after a rejected timeout and an unchanged live reread', async () => {
  renderAutomation()
  await screen.findByRole('button', { name: 'Personality enabled' })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('rejected'))
  const more = screen.getByRole('button', { name: 'Increase manual override timeout' })
  await fireEvent.click(more)
  expect(await screen.findByRole('alert')).toHaveTextContent(/latest engine settings/)
  expect(screen.getByText('4h')).toBeVisible()
  expect(screen.queryByText('5h')).toBeNull()
  expect(more).toBeEnabled()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(configPath, { override_timeout_hours: 5 })
  expect(apiGet).toHaveBeenLastCalledWith(liveConfigPath, { cache: 'no-store' })
})

it('uses a fresh confirmed timeout if the receipt was lost', async () => {
  renderAutomation()
  await screen.findByRole('button', { name: 'Personality enabled' })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'error' }).mockResolvedValueOnce({
    status: 'ok', config: { enabled: false, override_timeout_hours: 3, gaming_effect: null },
  })
  vi.mocked(apiGet).mockResolvedValueOnce({ ...confirmed, override_timeout_hours: 3, gaming_effect: null })
  await fireEvent.click(screen.getByRole('button', { name: 'Decrease manual override timeout' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(/latest engine settings/)
  expect(screen.getByText('3h')).toBeVisible()
  await fireEvent.click(screen.getByRole('button', { name: 'Autonomous mode detection' }))
  expect(apiPost).toHaveBeenLastCalledWith(configPath, { enabled: false })
  expect(screen.getByText('3h')).toBeVisible()
  expect(apiPut).not.toHaveBeenCalled()
  expect(apiPost).toHaveBeenCalledTimes(2)
})

it.each(['offline', 'incomplete'])('blocks engine edits after an %s reread', async state => {
  renderAutomation()
  await screen.findByRole('button', { name: 'Personality enabled' })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('unavailable'))
  if (state === 'offline') vi.mocked(apiGet).mockRejectedValueOnce(new Error('503'))
  else vi.mocked(apiGet).mockResolvedValueOnce({ enabled: true, override_timeout_hours: 4 })
  await fireEvent.click(screen.getByRole('button', { name: 'Increase manual override timeout' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Engine settings unavailable/)
  expect(apiGet).toHaveBeenLastCalledWith(liveConfigPath, { cache: 'no-store' })
  expect(screen.queryByRole('button', { name: 'Autonomous mode detection' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Increase manual override timeout' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Personality enabled' })).toBeEnabled()
  expect(apiPut).not.toHaveBeenCalled()
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it('changes only the timeout and displays another tab’s confirmed opt-out', async () => {
  renderAutomation()
  const toggle = await screen.findByRole('button', { name: 'Autonomous mode detection' })
  vi.mocked(apiPost).mockResolvedValueOnce({
    status: 'ok', config: { enabled: false, override_timeout_hours: 5, gaming_effect: null },
  })
  await fireEvent.click(screen.getByRole('button', { name: 'Increase manual override timeout' }))
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(configPath, { override_timeout_hours: 5 })
  expect(apiPut).not.toHaveBeenCalled()
  expect(toggle).toHaveAttribute('aria-pressed', 'false')
  expect(screen.getByText('5h')).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
})

it.each([
  { enabled: false, override_timeout_hours: 4 },
  { ...confirmed, enabled: null },
  { ...confirmed, enabled: true },
])('reconciles an incomplete or mismatched engine receipt without resubmitting %o', async config => {
  renderAutomation()
  await screen.findByRole('button', { name: 'Personality enabled' })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', config })
  vi.mocked(apiGet).mockResolvedValueOnce({ ...confirmed, override_timeout_hours: 6 })
  const toggle = screen.getByRole('button', { name: 'Autonomous mode detection' })
  await fireEvent.click(toggle)
  expect(await screen.findByRole('alert')).toHaveTextContent(/latest engine settings/)
  expect(toggle).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByText('6h')).toBeVisible()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(configPath, { enabled: false })
  expect(apiPut).not.toHaveBeenCalled()
})

it.each([
  null,
  { status: 'ok', enabled: false },
  { ...cameraOff, configured: null },
  { ...cameraOff, enabled: null },
  { ...cameraOff, status: 'error' },
])('does not present an unknown camera state as off or offer to enable it: %o', async report => {
  camera.set(cameraOff)
  renderAutomation(report)
  await screen.findByRole('button', { name: 'Personality enabled' })
  const control = screen.getByRole('button', { name: 'Latitude camera' })
  expect(control).toBeDisabled()
  expect(control).toHaveTextContent('Unknown')
  expect(control).not.toHaveAttribute('aria-pressed')
  expect(apiPost).not.toHaveBeenCalled()
})

it('keeps opt-out available when the saved camera preference is on but the service is down', async () => {
  renderAutomation({ ...cameraOn, enabled: false })
  const control = await screen.findByRole('button', { name: 'Latitude camera', pressed: true })
  expect(screen.getByText(/Camera service: disabled/)).toHaveTextContent(/may start later/)
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  vi.mocked(apiGet).mockResolvedValueOnce(cameraOff)
  await fireEvent.click(control)
  expect(control).toBeDisabled()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(cameraWrite, { enabled: false })
  pending.resolve({ status: 'ok' })
  await waitFor(() => expect(control).toHaveAttribute('aria-pressed', 'false'))
  // A late startup read on the shared telemetry store cannot restore the old preference.
  camera.set(cameraOn)
  await tick()
  expect(control).toHaveAttribute('aria-pressed', 'false')
})

it('offers only stop when the service is running despite an off preference', async () => {
  renderAutomation({ ...cameraOff, enabled: true })
  const stop = await screen.findByRole('button', { name: 'Stop Latitude camera' })
  expect(screen.queryByRole('button', { name: 'Latitude camera' })).toBeNull()
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok' })
  vi.mocked(apiGet).mockResolvedValueOnce(cameraOff)
  await fireEvent.click(stop)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(cameraWrite, { enabled: false })
  expect(await screen.findByRole('button', { name: 'Latitude camera', pressed: false })).toBeEnabled()
})

it('shows a failed enable even if the preference was saved before startup failed', async () => {
  renderAutomation()
  const toggle = await screen.findByRole('button', { name: 'Latitude camera', pressed: false })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'error' })
  vi.mocked(apiGet).mockResolvedValueOnce({ ...cameraOn, enabled: false })
  await fireEvent.click(toggle)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Sensing may continue or resume/)
  expect(toggle).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByText(/Camera service: disabled/)).toBeVisible()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(cameraWrite, { enabled: true })
})

it('rejects a successful stop receipt if the saved preference is still on', async () => {
  renderAutomation(cameraOn)
  const toggle = await screen.findByRole('button', { name: 'Latitude camera', pressed: true })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok' })
  vi.mocked(apiGet).mockResolvedValueOnce({ ...cameraOn, enabled: false })
  await fireEvent.click(toggle)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Sensing may continue or resume/)
  expect(toggle).toHaveAttribute('aria-pressed', 'true')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(cameraWrite, { enabled: false })
})

it('blocks camera controls after an unconfirmed stop and a failed status read', async () => {
  renderAutomation(cameraOn)
  const toggle = await screen.findByRole('button', { name: 'Latitude camera', pressed: true })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('lost reply'))
  vi.mocked(apiGet).mockRejectedValueOnce(new Error('offline'))
  await fireEvent.click(toggle)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Sensing may continue or resume/)
  expect(screen.getByRole('button', { name: 'Latitude camera' })).toBeDisabled()
  expect(screen.queryByRole('button', { name: 'Calibrate' })).toBeNull()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(cameraWrite, { enabled: false })
})

it('ignores an older camera read when returning to the tab starts a fresh check', async () => {
  const stale = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(stale.promise)
  renderAutomation()
  await screen.findByRole('button', { name: 'Personality enabled' })
  expect(screen.getByRole('button', { name: 'Latitude camera' })).toBeDisabled()
  vi.mocked(apiGet).mockResolvedValueOnce(cameraOn)
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
  document.dispatchEvent(new Event('visibilitychange'))
  hidden.mockRestore()
  const toggle = await screen.findByRole('button', { name: 'Latitude camera', pressed: true })
  stale.resolve(cameraOff)
  await stale.promise
  await tick()
  expect(vi.mocked(apiGet).mock.calls.filter(([path]) => path === cameraPath)).toHaveLength(2)
  expect(toggle).toHaveAttribute('aria-pressed', 'true')
  expect(apiPost).not.toHaveBeenCalled()
})
