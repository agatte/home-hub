import { errors } from '$lib/stores/errors.js'
import { get } from 'svelte/store'
import { automation } from '$lib/stores/automation.js'
import { requestFailure } from '$lib/requestErrors.js'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import Personalization from '../../src/routes/personality/+page.svelte'
import QuietAtlasPersonalization from '../../src/routes/quiet-atlas/personalization/+page.svelte'
import AutomationSection from '../../src/routes/settings/sections/AutomationSection.svelte'
import { apiGet, apiPost, apiPut } from '$lib/api.js'
import { camera } from '$lib/stores/camera.js'
import { tick } from 'svelte'

vi.mock('$lib/api.js',()=>({apiGet:vi.fn(),apiPost:vi.fn(),apiPut:vi.fn()}))
const settings = {
  personality_enabled: true, emotion_enabled: true, desktop_emotion_enabled: false,
  desktop_presence_enabled: true, mood_ring_enabled: false, mood_ring_light_id: '1',
  calibration_bias: { valence: 0, arousal: 0, focus: 0 },
}
const vector = {
  valence: 0, arousal: 0.4, focus: 0.6, confidence: 0.8,
  age_seconds: 2, factors: { source: 'latitude' },
}
const sample = { ...vector, timestamp: '2026-11-28T12:00:00Z' }
const settingsPath = '/api/personality/settings'
const moodPath = '/api/personality/mood/current'
const historyPath = '/api/personality/mood/history?hours=24'
const feedbackHistoryPath = '/api/personality/calibration/history?limit=20'
const calibrationPath = '/api/personality/calibration'
const settingsReads = () => vi.mocked(apiGet).mock.calls.filter(([path]) => path === settingsPath).length
const reads = () => vi.mocked(apiGet).mock.calls.map(([path]) => path)
const saveFeedback = () => fireEvent.click(screen.getByRole('button', { name: 'Save my feedback' }))
const checkEstimate = () => fireEvent.click(screen.getByRole('button', { name: 'Check estimate' }))
const manual = {
  self_valence: 0, self_arousal: 0, self_focus: 0.5,
  detected_valence: null, detected_arousal: null, detected_focus: null, detected_confidence: null,
}

/** @param {any} [report] @param {any} [preferences] */
function setup(report = { enabled: true, vector }, preferences = settings) {
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === settingsPath) return preferences
    if (path === moodPath) return report
    if (path === historyPath) return { count: 1, samples: [sample] }
    if (path === feedbackHistoryPath) return { count: 1, samples: [{ timestamp: sample.timestamp, self: vector }] }
    throw Error('Unexpected request ' + path)
  })
  vi.mocked(apiPost).mockImplementation(async path => {
    if (path === settingsPath) return { ...settings, desktop_emotion_enabled: true }
    if (path === calibrationPath) return { status: 'ok', bias: { fit: false, samples_used: 1 } }
    throw Error('Unexpected write ' + path)
  })
}
beforeEach(() => vi.clearAllMocks())
afterEach(() => {
  cleanup()
  camera.set(null)
  vi.useRealTimers()
})

it.each([
  ['direct', Personalization],
  ['Quiet Atlas', QuietAtlasPersonalization],
])('loads only saved choices on the %s route, even after waiting and returning', async (_, Page) => {
  vi.useFakeTimers()
  setup()
  for (const count of [1, 2]) {
    const { unmount } = render(Page)
    await vi.advanceTimersByTimeAsync(60000)
    expect(reads()).toEqual(Array(count).fill(settingsPath))
    expect(screen.getAllByRole('heading', { level: 2 })[0]).toHaveTextContent('How do you feel?')
    expect(screen.getByRole('link', { name: 'Automation' })).toHaveAttribute('href', '/quiet-atlas/settings?section=automation')
    expect(screen.queryByText(/Mood-ring light/)).toBeNull()
    unmount()
    await vi.advanceTimersByTimeAsync(60000)
    expect(reads()).toHaveLength(count)
  }
  expect(apiPost).not.toHaveBeenCalled()
})

it.each([
  { ...settings, personality_enabled: false },
  { ...settings, emotion_enabled: false },
  null,
])('keeps manual feedback independent of inactive or unknown sources %j', async preferences => {
  setup(undefined, preferences)
  render(Personalization)
  await tick()
  await fireEvent.input(screen.getByRole('slider', { name: /Energy/ }), { target: { value: '0.7' } })
  expect(screen.queryByRole('button', { name: 'Check estimate' })).toBeNull()
  await saveFeedback()
  expect(await screen.findByRole('status')).toHaveTextContent('Feedback saved')
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(calibrationPath, { ...manual, self_arousal: 0.7 })
  expect(reads().every(path => path === settingsPath)).toBe(true)
})

it('keeps feedback and estimate history separate and on demand', async () => {
  setup()
  render(Personalization)
  await screen.findByRole('button', { name: 'Check estimate' })
  await fireEvent.click(screen.getByRole('button', { name: 'Recent feedback' }))
  await screen.findByText(/Energy 0.40/)
  expect(reads()).toEqual([settingsPath, feedbackHistoryPath])
  await fireEvent.click(screen.getByRole('button', { name: 'Past estimates' }))
  await screen.findByText(/Latest recorded estimate/)
  expect(reads()).toEqual([settingsPath, feedbackHistoryPath, historyPath])
  expect(apiPost).not.toHaveBeenCalled()
})

it('distinguishes unavailable history from an empty result and clears an earlier result', async () => {
  setup()
  render(Personalization)
  const button = await screen.findByRole('button', { name: 'Past estimates' })
  await fireEvent.click(button)
  await screen.findByText(/Latest recorded estimate/)
  await fireEvent.click(button)
  vi.mocked(apiGet).mockResolvedValueOnce({ count: 0, samples: [] })
  await fireEvent.click(button)
  expect(await screen.findByText(/No estimates recorded/)).toBeVisible()
  await fireEvent.click(button)
  vi.mocked(apiGet).mockRejectedValueOnce(new Error('unavailable'))
  await fireEvent.click(button)
  expect(await screen.findByText(/Could not load/)).toBeVisible()
  expect(screen.queryByText(/Latest recorded estimate|No estimates recorded/)).toBeNull()
})

it.each([
  [{ enabled: false, reason: 'service_unavailable', vector: null }, /service is unavailable/],
  [{ enabled: false, reason: 'emotion_disabled', vector }, /estimates are off/],
  [{ enabled: true, reason: 'no_fresh_face', vector: null }, /No recent estimate/],
  [{ enabled: true, vector: { ...vector, confidence: null } }, /Estimate unavailable/],
  [{ enabled: true, vector: { ...vector, factors: { source: 'desktop' } } }, /Estimate unavailable/],
])('distinguishes missing or disabled readings and never pairs an invalid estimate %o', async (report, message) => {
  setup(report)
  render(Personalization)
  await screen.findByRole('button', { name: 'Check estimate' })
  await checkEstimate()
  expect(await screen.findByText(message)).toBeVisible()
  expect(screen.queryByRole('checkbox', { name: /Include this estimate/ })).toBeNull()
  await saveFeedback()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(calibrationPath, manual)
})

it('pairs only the selected estimate without copying it over the user’s answers', async () => {
  setup({ enabled: true, vector: { ...vector, factors: { source: 'desktop' } } },
    { ...settings, emotion_enabled: false, desktop_emotion_enabled: true })
  render(Personalization)
  expect(await screen.findByRole('checkbox', { name: /Latitude facial estimates/ })).not.toBeChecked()
  expect(screen.getByRole('checkbox', { name: /Desktop facial estimates/ })).toBeChecked()
  await checkEstimate()
  expect(await screen.findByText(/Latest input.*Desktop/)).toBeVisible()
  const pair = screen.getByRole('checkbox', { name: /Include this estimate/ })
  expect(pair).not.toBeChecked()
  await fireEvent.click(pair)
  expect(apiPost).not.toHaveBeenCalled()
  await saveFeedback()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(calibrationPath, {
    ...manual, detected_valence: 0, detected_arousal: 0.4, detected_focus: 0.6, detected_confidence: 0.8,
  })
  expect(screen.queryByRole('checkbox', { name: /Include this estimate/ })).toBeNull()
  expect(reads()).toEqual([settingsPath, moodPath, settingsPath])
})

it('expires a selected reading on the service clock without polling or using stale evidence', async () => {
  vi.useFakeTimers()
  setup()
  render(Personalization)
  await vi.advanceTimersByTimeAsync(0)
  await checkEstimate()
  await vi.advanceTimersByTimeAsync(0)
  await fireEvent.click(screen.getByRole('checkbox', { name: /Include this estimate/ }))
  await vi.advanceTimersByTimeAsync(27999)
  expect(screen.getByRole('checkbox', { name: /Include this estimate/ })).toBeChecked()
  await vi.advanceTimersByTimeAsync(1)
  expect(screen.queryByRole('checkbox', { name: /Include this estimate/ })).toBeNull()
  expect(screen.getByText(/estimate expired/i)).toBeVisible()
  await saveFeedback()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(calibrationPath, manual)
  expect(reads()).toEqual([settingsPath, moodPath, settingsPath])
})

it.each([
  ['Check estimate', moodPath, { enabled: true, vector }],
  ['Past estimates', historyPath, { count: 1, samples: [sample] }],
])('discards a late %s response across a master opt-out', async (name, path, reply) => {
  setup()
  render(Personalization)
  const master = await screen.findByRole('checkbox', { name: /Desktop presence and facial estimates/ })
  const pending = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(pending.promise)
  await fireEvent.click(screen.getByRole('button', { name }))
  vi.mocked(apiPost).mockResolvedValueOnce({ ...settings, personality_enabled: false })
  await fireEvent.click(master)
  expect(master).not.toBeChecked()
  pending.resolve(reply)
  await pending.promise
  await tick()
  expect(screen.queryByText(/Latest input|Latest recorded estimate/)).toBeNull()
  expect(screen.queryByRole('button', { name: 'Check estimate' })).toBeNull()
  await saveFeedback()
  expect(apiPost).toHaveBeenLastCalledWith(calibrationPath, manual)
  expect(reads()).toEqual([settingsPath, path, settingsPath])
})

it('drops an opted-in comparison when one camera is disabled, even if the other stays selected', async () => {
  setup(undefined, { ...settings, desktop_emotion_enabled: true })
  render(Personalization)
  const latitude = await screen.findByRole('checkbox', { name: /Latitude facial estimates/ })
  await checkEstimate()
  await fireEvent.click(screen.getByRole('checkbox', { name: /Include this estimate/ }))
  vi.mocked(apiPost).mockResolvedValueOnce({ ...settings, emotion_enabled: false, desktop_emotion_enabled: true })
  await fireEvent.click(latitude)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(settingsPath, { emotion_enabled: false })
  expect(screen.queryByText(/Latest input/)).toBeNull()
  expect(screen.getByRole('button', { name: 'Check estimate' })).toBeEnabled()
  await saveFeedback()
  expect(apiPost).toHaveBeenLastCalledWith(calibrationPath, manual)
  expect(reads()).toEqual([settingsPath, moodPath, settingsPath])
})

it('never reuses a reading or opt-in while refreshing permissions on tab return', async () => {
  setup()
  render(Personalization)
  await screen.findByRole('button', { name: 'Check estimate' })
  await checkEstimate()
  await fireEvent.click(screen.getByRole('checkbox', { name: /Include this estimate/ }))
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  const pending = Promise.withResolvers()
  try {
    document.dispatchEvent(new Event('visibilitychange'))
    await tick()
    expect(screen.queryByText(/Latest input/)).toBeNull()
    vi.mocked(apiGet).mockReturnValueOnce(pending.promise)
    hidden.mockReturnValue(false)
    document.dispatchEvent(new Event('visibilitychange'))
    await tick()
    expect(screen.queryByRole('button', { name: 'Check estimate' })).toBeNull()
    pending.resolve({ ...settings, personality_enabled: false })
    expect(await screen.findByRole('checkbox', { name: /Desktop presence and facial estimates/ })).not.toBeChecked()
    expect(screen.queryByRole('button', { name: 'Check estimate' })).toBeNull()
    expect(reads()).toEqual([settingsPath, moodPath, settingsPath])
  } finally {
    hidden.mockRestore()
  }
})

it('lets the owner clear a legacy light preference without re-enabling sensing', async () => {
  setup(undefined, { ...settings, mood_ring_enabled: true, personality_enabled: false })
  render(Personalization)
  const legacy = await screen.findByRole('checkbox', { name: /Mood-ring light/ })
  expect(legacy).toBeChecked()
  expect(screen.getByText(/cannot control a light/)).toBeVisible()
  vi.mocked(apiPost).mockResolvedValueOnce({ ...settings, personality_enabled: false })
  await fireEvent.click(legacy)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(settingsPath, { mood_ring_enabled: false })
  expect(screen.queryByRole('checkbox', { name: /Mood-ring light/ })).toBeNull()
  expect(screen.getByRole('checkbox', { name: /Desktop presence and facial estimates/ })).not.toBeChecked()
  expect(reads()).toEqual([settingsPath])
})

it.each([
  [-0.3, -0.5, 0.5, true],
  [0.3, 0.5, -0.5, true],
  [-0.31, 0, 0, false],
  [0.31, 0, 0, false],
  [0, -0.51, 0, false],
  [0, 0, 0.51, false],
  [null, 0, 0, false],
])('distinguishes signed adjustments from estimate scores (%s, %s, %s)', async (focus, valence, arousal, shown) => {
  setup(undefined, { ...settings, calibration_bias: { focus, valence, arousal } })
  render(Personalization)
  await screen.findByRole('button', { name: 'Check estimate' })
  const details = screen.queryByText('Stored calibration adjustment')
  expect(Boolean(details)).toBe(shown)
  if (shown && typeof focus === 'number') {
    expect(details?.parentElement).toHaveTextContent('Focus ' + focus.toFixed(2))
  }
})

it('keeps specific inline guidance without a second alert for the same failed request', async () => {
  setup()
  render(Personalization)
  const master = await screen.findByRole('checkbox', { name: /Desktop presence and facial estimates/ })
  for (const path of [settingsPath, calibrationPath]) {
    const error = requestFailure('POST', path, 500)
    const dismiss = vi.fn()
    error.dismissToast = dismiss
    vi.mocked(apiPost).mockRejectedValueOnce(error)
    if (path === settingsPath) await fireEvent.click(master)
    else await saveFeedback()
    await waitFor(() => expect(dismiss).toHaveBeenCalledOnce())
  }
  expect(screen.getByRole('alert')).toHaveTextContent(/could not confirm the change/i)
  expect(screen.getByText(/Check recent feedback before trying again/)).toBeVisible()
  expect(apiPost).toHaveBeenCalledTimes(2)
})

it('shows an unconfirmed feedback save once without exposing server text or retrying', async () => {
  setup()
  render(Personalization)
  await screen.findByRole('button', { name: 'Check estimate' })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'error', detail: 'sensitive detail' })
  await saveFeedback()
  expect(await screen.findByText(/Could not confirm.*feedback/)).toBeVisible()
  expect(screen.queryByText(/sensitive detail|Feedback saved/)).toBeNull()
  expect(apiPost).toHaveBeenCalledTimes(1)
  expect(reads()).toEqual([settingsPath])
})

it.each([
  ['personality_enabled', /Desktop presence and facial estimates/],
  ['emotion_enabled', /Latitude facial estimates/],
  ['desktop_emotion_enabled', /Desktop facial estimates/],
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
  await fireEvent.click(screen.getByRole('checkbox', { name: /Desktop presence and facial estimates/ }))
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
  const master = await screen.findByRole('checkbox', { name: /Desktop presence and facial estimates/ })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('timeout'))
  vi.mocked(apiGet).mockResolvedValueOnce({ ...settings, personality_enabled: false })
  await fireEvent.click(master)
  expect(await screen.findByRole('alert')).not.toHaveTextContent(/Sensing may/)
  expect(master).not.toBeChecked()
  const emotion = screen.getByRole('checkbox', { name: /Latitude facial estimates/ })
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
  const master = await screen.findByRole('checkbox', { name: /Desktop presence and facial estimates/ })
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
  const master = await screen.findByRole('checkbox', { name: /Desktop presence and facial estimates/ })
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
  await fireEvent.click(await screen.findByRole('checkbox', { name: /Desktop presence and facial estimates/ }))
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

const cameraCouch = {
  ...cameraOn, zone: 'couch', last_detection: 'present', paused: false, calibrated: false,
  presence: { sources: { latitude: { fresh: true, zone: 'couch', face_present: true, age_s: 2 } } },
}

it('shows individual camera observations without borrowing the desktop room for calibration', async () => {
  renderAutomation({ ...cameraOn, zone: null, ema_lux: 37.2, brightness_fresh: true, calibrated: false,
    presence: { zone: 'couch', strongly_present: true, sources: {
      desktop: { face_present: true, zone: 'bed', fresh: true, age_s: 1 },
      latitude: { face_present: true, zone: null, fresh: true, age_s: 0.8 },
    } },
  })
  expect(await screen.findByText(/Desktop · Bed/)).toBeVisible()
  expect(screen.getByText(/Latitude · Person, room unknown/)).toBeVisible()
  expect(screen.getByText('37 / 255')).toBeVisible()
  expect(screen.queryByText(/Ambient lux|PresenceFusion|Personality layer/)).toBeNull()
  expect(screen.getByText(/Manual Sleep stays on/)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Calibrate' })).toBeDisabled()
  vi.mocked(apiGet).mockResolvedValueOnce(cameraCouch)
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh detection' }))
  expect(await screen.findByText(/Latitude · Couch/)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Calibrate' })).toBeEnabled()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each([undefined, { face_present: null, zone: 'bed', fresh: true, age_s: 0 },
  { face_present: true, zone: 'bed', fresh: false, age_s: 330 },
  { face_present: true, zone: 'desk', fresh: true, age_s: 140 },
  { face_present: true, zone: 'couch', fresh: true, age_s: 3 }])(
  'does not turn a missing, old or conflicting reading into absence or a desktop room', async desktop => {
    renderAutomation({ ...cameraOn, presence: { sources: { desktop } } })
    expect(await screen.findByText(/Desktop · (Unknown|No recent report)/)).toBeVisible()
    expect(screen.queryByText(/Absent|At desk|On couch/)).toBeNull()
    expect(screen.getByRole('button', { name: 'Calibrate' })).toBeDisabled()
  })

const bothCameras = {
  ...cameraCouch,
  presence: { sources: {
    ...cameraCouch.presence.sources,
    desktop: { face_present: true, zone: 'desk', fresh: true, age_s: 1 },
  } },
}

it.each([
  ['stale', 'Stale report'], ['paused', 'Paused'], ['unavailable', 'Unavailable'], ['private', 'Unavailable'],
])('uses camera reporting %s over retained rooms and a recovered service', async (state, label) => {
  renderAutomation({
    ...bothCameras, reporting: { latitude: state, desktop: state },
    startup_reason: 'camera_unavailable', startup_recovered: true,
  })
  expect(await screen.findByText('Latitude · ' + label)).toBeVisible()
  expect(screen.getByText('Desktop · ' + label)).toBeVisible()
  expect(screen.getByText(/unavailable at startup/i)).toHaveTextContent(/service started later/i)
  expect(screen.queryByText(/Latitude · Couch|Desktop · Desk|camera is ready|private/i)).toBeNull()
  expect(screen.getByRole('button', { name: 'Calibrate' })).toBeDisabled()
})

it.each([
  ['exposure_incompatible', /different exposure units/i],
  ['exposure_unverified', /couldn’t verify the saved exposure/i],
  ['setting_unavailable', /couldn’t read the saved calibration/i],
  ['baseline_invalid', /saved brightness baseline is invalid/i],
  ['not_calibrated', /no saved camera calibration/i],
  ['private detail', /Uncalibrated/i],
])('keeps the camera usable when its brightness is unavailable (%s)', async (reason, description) => {
  renderAutomation({ ...cameraCouch, brightness_reason: reason,
    reporting: { latitude: 'current', desktop: 'unavailable' } })
  expect(await screen.findByText(/Latitude · Couch · Current/)).toBeVisible()
  expect(screen.getByText(description)).toBeVisible()
  expect(screen.queryByText(/private detail/)).toBeNull()
})

it('keeps a pending shutdown visible on a new visit with the preference off', async () => {
  renderAutomation({ ...cameraOff, shutdown_unconfirmed: true })
  expect(await screen.findByText(/Latitude · Stop unconfirmed/)).toBeVisible()
  expect(screen.queryByText(/Latitude · Off/)).toBeNull()
  vi.mocked(apiGet).mockResolvedValueOnce({ ...cameraOff, shutdown_unconfirmed: false })
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh detection' }))
  expect(await screen.findByText('Latitude · Off')).toBeVisible()
  expect(apiPost).not.toHaveBeenCalled()
})

it('separates a new report from a confirmed room when Couch has not settled', async () => {
  renderAutomation({ ...bothCameras, zone: null, reporting: { latitude: 'current', desktop: 'current' } })
  expect(await screen.findByText('Latitude · Room unconfirmed · Current')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Calibrate' })).toBeDisabled()
})

it('distinguishes a current camera report from a person and clears the previous startup reason on refresh', async () => {
  renderAutomation({
    ...bothCameras, reporting: { latitude: 'current', desktop: 'current' },
    startup_reason: 'camera_model_unavailable', startup_recovered: true,
    presence: { sources: {
      latitude: { ...bothCameras.presence.sources.latitude, fresh: false },
      desktop: { face_present: false, age_s: 1 },
    } },
  })
  expect(await screen.findByText(/Latitude · Couch · Current/)).toBeVisible()
  expect(screen.getByText(/Desktop · No person detected · Current/)).toBeVisible()
  expect(screen.getByText(/detection model.*startup/i)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Calibrate' })).toBeEnabled()
  vi.mocked(apiGet).mockResolvedValueOnce({
    ...bothCameras, reporting: { desktop: 'current' }, startup_reason: null, startup_recovered: false,
  })
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh detection' }))
  expect(await screen.findByText('Latitude · Unavailable')).toBeVisible()
  expect(screen.getByText('Desktop · Desk · Current')).toBeVisible()
  expect(screen.queryByText(/service started later|detection model.*startup/i)).toBeNull()
  expect(screen.getByRole('button', { name: 'Calibrate' })).toBeDisabled()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each([
  ['camera_paused', /Sleep/], ['camera_pending', /pending/], ['camera_shutdown_unconfirmed', /camera light/],
  ['camera_dependency_unavailable', /software/], ['camera_start_failed', /couldn’t start/],
])('shows the Latitude startup reason %s without claiming recovery', async (reason, message) => {
  renderAutomation({
    ...cameraOn, enabled: false, startup_reason: reason, startup_recovered: false,
    reporting: { desktop: 'paused', latitude: 'paused' },
  })
  expect(await screen.findByText('Latitude · Paused')).toBeVisible()
  expect(screen.getByText(/at startup|when HomeHub opened/i)).toHaveTextContent(/** @type {RegExp} */ (message))
  expect(screen.queryByText(/service started later/i)).toBeNull()
})

it('keeps camera scores out of a hidden tab and ignores an unknown boot reason', async () => {
  renderAutomation({ ...bothCameras, brightness_fresh: true, ema_lux: 129, startup_reason: 'private detail' })
  expect(await screen.findByText('129 / 255')).toBeVisible()
  expect(screen.queryByText(/private detail/)).toBeNull()
  const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  try {
    document.dispatchEvent(new Event('visibilitychange'))
    await tick()
    expect(screen.queryByText(/129 . 255|Latitude · Couch|Desktop · Desk/)).toBeNull()
  } finally {
    hidden.mockRestore()
  }
})

it('keeps paused camera reports out of detection and calibration', async () => {
  renderAutomation({ ...cameraCouch, paused: true, ema_lux: 110 })
  expect(await screen.findByText(/Latitude · Paused/)).toBeVisible()
  expect(screen.queryByText(/110 \/ 255|Latitude · Couch/)).toBeNull()
  expect(screen.getByRole('button', { name: 'Calibrate' })).toBeDisabled()
})

it('keeps the known calibration reason after a refresh and never replays the sweep', async () => {
  renderAutomation(cameraCouch)
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST', '/api/camera/calibrate', 409, '{"code":"couch_required","detail":"private"}'))
  await fireEvent.click(await screen.findByRole('button', { name: 'Calibrate' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Latitude hasn’t confirmed the couch/)
  expect(screen.queryByText(/private|\/api\//)).toBeNull()
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it.each([null, {}, { status: 'ok' }, { status: 'error', detail: 'private' }])(
  'requires a real measurement before reporting calibration success %o', async reply => {
    renderAutomation(cameraCouch)
    vi.mocked(apiPost).mockResolvedValueOnce(reply)
    await fireEvent.click(await screen.findByRole('button', { name: 'Calibrate' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/couldn’t confirm calibration/)
    expect(screen.queryByText(/private|undefined/)).toBeNull()
    expect(apiPost).toHaveBeenCalledTimes(1)
  })

it('allows the Latitude sweep to finish and checks the camera again', async () => {
  renderAutomation(cameraCouch)
  const button = await screen.findByRole('button', { name: 'Calibrate' })
  expect(screen.getByText(/Latitude reported Couch/)).toBeInTheDocument()
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok', exposure_value: 120, measured_lux: 99 })
  await fireEvent.click(button)
  await waitFor(() => expect(apiPost).toHaveBeenCalledWith('/api/camera/calibrate', {}, { timeout: 45000 }))
  expect(await screen.findByText(/Saved camera baseline 99/)).toBeInTheDocument()
  expect(vi.mocked(apiGet).mock.calls.filter(([path]) => path === cameraPath)).toHaveLength(2)
})

it.each([
  ['Desktop presence', 'desktop_presence_enabled', false],
  ['Desktop facial estimates', 'desktop_emotion_enabled', true],
  ['Desktop presence and facial estimates', 'personality_enabled', true],
])('Automation changes only the requested preference for %s', async (name, key, value) => {
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  renderAutomation()
  const control = await screen.findByRole('button', { name })
  expect(screen.getByText(/can resume desktop presence and facial estimates/)).toBeVisible()
  await fireEvent.click(control)
  expect(control).toBeDisabled()
  expect(control).toHaveAttribute('aria-pressed', String(!value))
  expect(screen.getByRole('button', { name: 'Desktop presence and facial estimates' })).toBeDisabled()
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
  const master = await screen.findByRole('button', { name: 'Desktop presence and facial estimates' })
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
  expect(screen.queryByRole('button', { name: 'Desktop presence and facial estimates' })).not.toBeInTheDocument()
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
  expect(await screen.findByRole('button', { name: 'Desktop presence and facial estimates' })).toBeEnabled()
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
  await screen.findByRole('button', { name: 'Desktop presence and facial estimates' })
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
  await screen.findByRole('button', { name: 'Desktop presence and facial estimates' })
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
  await screen.findByRole('button', { name: 'Desktop presence and facial estimates' })
  vi.mocked(apiPost).mockRejectedValueOnce(new Error('unavailable'))
  if (state === 'offline') vi.mocked(apiGet).mockRejectedValueOnce(new Error('503'))
  else vi.mocked(apiGet).mockResolvedValueOnce({ enabled: true, override_timeout_hours: 4 })
  await fireEvent.click(screen.getByRole('button', { name: 'Increase manual override timeout' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Engine settings unavailable/)
  expect(apiGet).toHaveBeenLastCalledWith(liveConfigPath, { cache: 'no-store' })
  expect(screen.queryByRole('button', { name: 'Autonomous mode detection' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Increase manual override timeout' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Desktop presence and facial estimates' })).toBeEnabled()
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
  await screen.findByRole('button', { name: 'Desktop presence and facial estimates' })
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
  await screen.findByRole('button', { name: 'Desktop presence and facial estimates' })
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

it.each(['feedback', 'preferences', 'engine'])('rereads %s when the tab returns before a save finishes', async kind => {
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  const master = 'Desktop presence and facial estimates'
  if (kind === 'feedback') {
    setup()
    render(Personalization)
    await fireEvent.click(await screen.findByRole('checkbox', { name: /Desktop presence and facial estimates/ }))
  } else {
    renderAutomation()
    const name = kind === 'engine' ? 'Autonomous mode detection' : master
    await fireEvent.click(await screen.findByRole('button', { name }))
  }
  document.dispatchEvent(new Event('visibilitychange'))
  await tick()
  expect(screen.queryByRole('button', { name: 'Check estimate' })).not.toBeInTheDocument()
  pending.resolve(kind === 'engine'
    ? { status: 'ok', config: { ...confirmed, enabled: false } }
    : { ...settings, personality_enabled: kind !== 'feedback' })
  if (kind === 'engine') {
    expect(await screen.findByRole('button', { name: 'Autonomous mode detection', pressed: true })).toBeEnabled()
    expect(reads().filter(path => path === liveConfigPath)).toHaveLength(2)
  } else {
    if (kind === 'feedback') expect(await screen.findByRole('button', { name: 'Check estimate' })).toBeEnabled()
    else expect(await screen.findByRole('button', { name: master, pressed: false })).toBeEnabled()
    expect(settingsReads()).toBe(2)
  }
  expect(apiPost).toHaveBeenCalledOnce()
})

it('refreshes saved controls on tab return and ignores delayed earlier reads', async () => {
  renderAutomation()
  const master = { name: 'Desktop presence and facial estimates' }
  const enabled = { name: 'Autonomous mode detection' }
  expect(await screen.findByRole('button', master)).toHaveAttribute('aria-pressed', 'false')
  expect(screen.getByRole('button', enabled)).toHaveAttribute('aria-pressed', 'true')
  const oldSettings = Promise.withResolvers()
  const oldConfig = Promise.withResolvers()
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === settingsPath) return oldSettings.promise
    if (path === liveConfigPath) return oldConfig.promise
    return cameraOn
  })
  document.dispatchEvent(new Event('visibilitychange'))
  await tick()
  expect(screen.queryByRole('button', master)).toBeNull()
  expect(screen.queryByRole('button', enabled)).toBeNull()
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === settingsPath) return { ...retained, personality_enabled: true }
    if (path === liveConfigPath) return { ...confirmed, enabled: false }
    return cameraOff
  })
  document.dispatchEvent(new Event('visibilitychange'))
  expect(await screen.findByRole('button', master)).toHaveAttribute('aria-pressed', 'true')
  oldSettings.resolve(retained)
  oldConfig.resolve(confirmed)
  await Promise.all([oldSettings.promise, oldConfig.promise])
  await tick()
  expect(screen.getByRole('button', master)).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByRole('button', enabled)).toHaveAttribute('aria-pressed', 'false')
  expect(apiPost).not.toHaveBeenCalled()
})

it.each(['engine', 'preference'])('shows only one warning for a failed %s change', async kind => {
  renderAutomation()
  const key = kind === 'engine' ? 'Autonomous mode detection' : 'Desktop presence'
  const toggle = await screen.findByRole('button', { name: key })
  const error = requestFailure('POST', kind === 'engine' ? configPath : settingsPath, 500)
  const dismiss = vi.fn()
  error.dismissToast = dismiss
  vi.mocked(apiPost).mockRejectedValueOnce(error)
  await fireEvent.click(toggle)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Could not confirm/)
  expect(dismiss).toHaveBeenCalledOnce()
  expect(apiPost).toHaveBeenCalledOnce()
})

it('verifies shutdown from the latest report if the tab returns during the readback', async () => {
  renderAutomation(cameraOn)
  const toggle = await screen.findByRole('button', { name: 'Latitude camera', pressed: true })
  const old = Promise.withResolvers()
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'ok' })
  vi.mocked(apiGet).mockReturnValueOnce(old.promise)
  await fireEvent.click(toggle)
  await waitFor(() => expect(reads().filter(path => path === cameraPath)).toHaveLength(2))
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === settingsPath) return retained
    if (path === liveConfigPath) return confirmed
    return cameraOff
  })
  document.dispatchEvent(new Event('visibilitychange'))
  await tick()
  old.resolve(cameraOff)
  await waitFor(() => expect(reads().filter(path => path === cameraPath)).toHaveLength(3))
  expect(await screen.findByRole('button', { name: 'Latitude camera', pressed: false })).toBeEnabled()
  expect(screen.queryByText(/Sensing may continue/)).toBeNull()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(cameraWrite, { enabled: false })
})

it('ignores an older camera read when returning to the tab starts a fresh check', async () => {
  const stale = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(stale.promise)
  renderAutomation()
  await screen.findByRole('button', { name: 'Desktop presence and facial estimates' })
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

it('recognizes a recent desktop Bed pose without a visible face', async () => {
  renderAutomation({ ...cameraOn, presence: { sources: {
    desktop: { detection_source: 'pose', zone: 'bed', face_present: false, fresh: true, age_s: 1 },
  } } })
  expect(await screen.findByText(/Desktop · Bed/)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Calibrate' })).toBeDisabled()
})

it.each([
  { zone: null, face_present: false, age_s: 0 },
  { zone: 'couch', face_present: true, age_s: 10 },
  { zone: 'couch', face_present: null, age_s: 1 },
])('never enables a sweep from a retained couch zone alone %o', async observation => {
  renderAutomation({ ...cameraCouch, ambient_lux: 0, ema_lux: null, presence: { sources: {
    latitude: { ...observation, fresh: true },
  } } })
  const calibrate = await screen.findByRole('button', { name: 'Calibrate' })
  expect(calibrate).toBeDisabled()
  camera.set(cameraCouch)
  await tick()
  expect(calibrate).toBeDisabled()
  expect(screen.queryByText('0 / 255')).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it('expires the checked Couch observation and ignores a late startup report', async () => {
  vi.useFakeTimers()
  try {
    renderAutomation(cameraCouch)
    await vi.advanceTimersByTimeAsync(1)
    const button = screen.getByRole('button', { name: 'Calibrate' })
    expect(button).toBeEnabled()
    await vi.advanceTimersByTimeAsync(6000)
    camera.set(cameraCouch)
    await tick()
    expect(button).toBeDisabled()
    expect(apiPost).not.toHaveBeenCalled()
    expect(vi.mocked(apiGet).mock.calls.filter(([path]) => path === cameraPath)).toHaveLength(1)
  } finally {
    vi.useRealTimers()
  }
})

it('drops calibration readiness on contradictory camera evidence until a new check', async () => {
  renderAutomation(cameraCouch)
  const button = await screen.findByRole('button', { name: 'Calibrate' })
  expect(button).toBeEnabled()
  camera.set({ ...cameraCouch, last_detection: 'absent' })
  await tick()
  camera.set(cameraCouch)
  await tick()
  expect(button).toBeDisabled()
  expect(apiPost).not.toHaveBeenCalled()
})

it.each([['camera_dependency_unavailable', /software is unavailable/], ['camera_shutdown_unconfirmed', /camera light/]])(
  'explains camera startup and shutdown failures without echoing private details', async (code, reason) => {
    renderAutomation(cameraOn)
    const toggle = await screen.findByRole('button', { name: 'Latitude camera', pressed: true })
    vi.mocked(apiPost).mockResolvedValueOnce({ status: 'error', code, detail: 'private' })
    await fireEvent.click(toggle)
    expect(await screen.findByRole('alert')).toHaveTextContent(reason)
    expect(screen.queryByText(/private/)).toBeNull()
    expect(apiPost).toHaveBeenCalledTimes(1)
  })

it('cannot overwrite a newer camera veto with an older status response', async () => {
  const pending = Promise.withResolvers()
  renderAutomation(cameraCouch)
  const button = await screen.findByRole('button', { name: 'Calibrate' })
  expect(button).toBeEnabled()
  vi.mocked(apiGet).mockReturnValueOnce(pending.promise)
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh detection' }))
  camera.set({ ...cameraCouch, last_detection: 'absent' })
  camera.set(cameraCouch)
  pending.resolve(cameraCouch)
  await pending.promise
  await tick()
  expect(screen.getByRole('button', { name: 'Refresh detection' })).toBeEnabled()
  expect(button).toBeDisabled()
  expect(apiPost).not.toHaveBeenCalled()
})

it('cannot transfer an old camera check across Sleep and wake', async () => {
  const initial = get(automation)
  const pending = Promise.withResolvers()
  try {
    renderAutomation(cameraCouch)
    const button = await screen.findByRole('button', { name: 'Calibrate' })
    vi.mocked(apiGet).mockReturnValueOnce(pending.promise)
    await fireEvent.click(screen.getByRole('button', { name: 'Refresh detection' }))
    automation.set({ ...initial, house_state: 'sleeping' })
    await tick()
    pending.resolve(cameraCouch)
    await pending.promise
    await tick()
    automation.set({ ...initial, house_state: 'home' })
    await tick()
    expect(button).toBeDisabled()
    expect(apiPost).not.toHaveBeenCalled()
  } finally {
    automation.set(initial)
  }
})

it('names a missing owner session on the first preference read and keeps manual feedback available', async () => {
  setup()
  const err = requestFailure('GET',settingsPath,401)
  const dismiss = vi.fn()
  err.dismissToast = dismiss
  vi.mocked(apiGet).mockRejectedValueOnce(err)
  render(Personalization)
  expect(await screen.findByText(/Sign in to HomeHub again/)).toBeVisible()
  expect(dismiss).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('button',{name:'Check estimate'})).toBeNull()
  expect(screen.getByRole('button',{name:'Save my feedback'})).toBeEnabled()
})

it.each([
  ['Check estimate',moodPath],
  ['Past estimates',historyPath],
  ['Recent feedback',feedbackHistoryPath],
])('keeps the specific failure for %s inline without echoing private data', async (label,path) => {
  setup()
  render(Personalization)
  await screen.findByRole('button',{name:'Check estimate'})
  const failure = requestFailure('GET',path,429,'private response')
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  vi.mocked(apiGet).mockRejectedValueOnce(failure)
  await fireEvent.click(screen.getByRole('button',{name:label}))
  expect(await screen.findByText(/Too many requests/)).toHaveTextContent(/429/)
  expect(dismiss).toHaveBeenCalledTimes(1)
  expect(document.body).not.toHaveTextContent(/private response|No feedback recorded|No estimates recorded/)
})

it('does not pair a future camera estimate with manual feedback', async () => {
  setup({enabled:true,vector:{...vector,age_seconds:-1}})
  render(Personalization)
  await screen.findByRole('button',{name:'Check estimate'})
  await checkEstimate()
  expect(screen.queryByRole('checkbox',{name:/Include this estimate/})).toBeNull()
  expect(screen.getByText(/Estimate unavailable/)).toBeVisible()
  await saveFeedback()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(calibrationPath,manual)
})

it('keeps a refusal reason beside preference and feedback uncertainty', async () => {
  setup()
  render(Personalization)
  const control = await screen.findByRole('checkbox',{name:/Latitude facial estimates/})
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST',settingsPath,403))
  await fireEvent.click(control)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Access denied/)
  expect(screen.getByRole('alert')).toHaveTextContent(/Sensing may continue/)
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST',calibrationPath,'timeout'))
  await saveFeedback()
  expect(screen.getByText(/Check recent feedback/)).toHaveTextContent(/timed out/)
  expect(apiPost).toHaveBeenCalledTimes(2)
})

it.each(['Desktop presence','Autonomous mode detection'])('preserves 401 from %s after a successful reread', async name => {
  renderAutomation()
  const button = await screen.findByRole('button',{name})
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST',name==='Desktop presence'?settingsPath:configPath,401))
  await fireEvent.click(button)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Sign in to HomeHub again/)
  expect(screen.getByRole('alert')).toHaveTextContent(/latest/)
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it.each(['Desktop presence','Autonomous mode detection','Latitude camera','Calibrate','Save my feedback','Latitude facial estimates'])(
  'keeps the global failure when leaving during a pending %s write', async name => {
    setup()
    const isSwitch = name==='Latitude facial estimates'
    const { unmount } = isSwitch || name==='Save my feedback' ? render(Personalization) : renderAutomation(cameraCouch)
    const control = name === 'Latitude camera'
      ? await screen.findByRole('button', { name, pressed: true })
      : await screen.findByRole(isSwitch ? 'checkbox' : 'button', { name: isSwitch ? /Latitude facial estimates/ : name })
    const request = Promise.withResolvers()
    const failure = requestFailure('POST',settingsPath,503)
    const dismiss = vi.fn()
    failure.dismissToast = dismiss
    vi.mocked(apiPost).mockReturnValueOnce(request.promise)
    await fireEvent.click(control)
    expect(apiPost).toHaveBeenCalledTimes(1)
    unmount()
    request.reject(failure)
    await tick()
    await tick()
    expect(dismiss).not.toHaveBeenCalled()
    expect(apiPost).toHaveBeenCalledTimes(1)
  })

it.each(['person','presence','engine','camera'])('keeps a failed %s write visible while checking the latest report', async kind => {
  setup()
  const { unmount } = kind==='person' ? render(Personalization) : renderAutomation(cameraOn)
  const control = kind==='person' ? await screen.findByRole('checkbox',{ name:/Latitude facial estimates/ })
    : await screen.findByRole('button',{name:kind==='camera'?'Latitude camera':kind==='engine'?'Autonomous mode detection':'Desktop presence',pressed:true})
  const request = Promise.withResolvers()
  const denied = requestFailure('POST',settingsPath,403)
  const dismiss = vi.fn()
  denied.dismissToast = dismiss
  vi.mocked(apiPost).mockRejectedValueOnce(denied)
  vi.mocked(apiGet).mockReturnValueOnce(request.promise)
  await fireEvent.click(control)
  await tick()
  await tick()
  expect(dismiss).not.toHaveBeenCalled()
  unmount()
  request.resolve({})
  await tick()
  await tick()
  expect(dismiss).not.toHaveBeenCalled()
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it.each([
  { enabled: true, code: 'camera_shutdown_unconfirmed', reason: /camera light/ },
  { enabled: false, code: 'camera_shutdown_unconfirmed', reason: /camera light/ },
  { enabled: true, code: 'camera_dependency_unavailable', reason: /software/ },
  { enabled: false, code: 'camera_dependency_unavailable', reason: /software/ },
  { enabled: false, code: 'camera_paused', reason: /Sleep/ },
  { enabled: false, code: 'camera_unavailable', reason: /couldn’t start/ },
])('keeps one safe camera warning if a service refusal arrives after navigation %#', async ({ enabled, code, reason }) => {
  errors.set([])
  const pending = Promise.withResolvers()
  const { unmount } = renderAutomation(enabled ? cameraOn : cameraOff)
  const control = await screen.findByRole('button', {name:'Latitude camera',pressed:enabled})
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  await fireEvent.click(control)
  unmount()
  pending.resolve({status:'error',code,detail:'sensitive detail'})
  await tick()
  expect(get(errors)).toHaveLength(1)
  expect(get(errors)[0]?.message).toMatch(reason)
  expect(get(errors)[0]?.message).not.toMatch(/sensitive/)
  errors.set([])
})

it.each(['person','presence','engine'])('rechecks %s on tab return after a refused write and preserves both reasons', async kind => {
  for(const offline of [false,true]) {
    setup()
    const { unmount } = kind==='person' ? render(Personalization) : renderAutomation()
    const control = kind==='person' ? await screen.findByRole('checkbox',{name:/Latitude facial estimates/})
      : await screen.findByRole('button',{name:kind==='engine'?'Autonomous mode detection':'Desktop presence',pressed:true})
    const path = kind==='engine' ? liveConfigPath : settingsPath
    const old = Promise.withResolvers()
    const failure = requestFailure('POST',path,403)
    const dismiss = vi.fn()
    failure.dismissToast = dismiss
    const latest = kind==='person'?{...settings,emotion_enabled:false}
      :kind==='engine'?{...confirmed,enabled:false}:{...retained,desktop_presence_enabled:false}
    vi.mocked(apiPost).mockRejectedValueOnce(failure)
    vi.mocked(apiGet).mockReturnValueOnce(old.promise).mockImplementation(async url=>{
      if (url===path && offline) throw requestFailure('GET',path,503)
      if (url===path) return latest
      if (url===cameraPath) return cameraOff
      return url===settingsPath?retained:confirmed
    })
    await fireEvent.click(control)
    await tick()
    document.dispatchEvent(new Event('visibilitychange'))
    await tick()
    old.resolve(kind==='person'?settings:kind==='engine'?confirmed:retained)
    await waitFor(()=>expect(dismiss).toHaveBeenCalledTimes(1))
    const warning=await screen.findByRole('alert')
    expect(warning).toHaveTextContent(/403/)
    if(offline){
      expect(warning).toHaveTextContent(/503/)
      if(kind!=='engine')expect(warning).toHaveTextContent(/Sensing may continue/)
    }else{
      expect(warning).toHaveTextContent(/latest/)
      expect(warning).not.toHaveTextContent(/Sensing may continue|Reload this page/)
    }
    expect(apiPost).toHaveBeenCalledTimes(1)
    expect(reads().filter(url=>url===path)).toHaveLength(3)
    unmount()
    vi.clearAllMocks()
  }
})
