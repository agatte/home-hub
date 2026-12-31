// An inline explanation replaces the toast for that particular request. Raw
// paths, query values, server responses and browser exceptions stay out.
// Only typed errors from this module may supply inline copy.
class DashboardError extends Error {
  /** @param {string} message @param {number} status @param {boolean} timeout */
  constructor(message, status, timeout, detail = message) {
    super(message)
    this.detail = detail
    this.name = timeout ? 'AbortError' : 'HomeHubRequestError'
    this.status = status
    /** @type {(() => void) | undefined} */
    this.dismissToast = undefined
  }
}

/** @param {unknown} error */
export function dismissRequestToast(error) {
  if (!(error instanceof DashboardError)) return
  error.dismissToast?.()
  error.dismissToast = undefined
}

/** @param {unknown} error @param {string} fallback */
export function requestMessage(error, fallback) {
  dismissRequestToast(error)
  return error instanceof DashboardError ? error.message : fallback
}

// Inline notices with their own action label only need the reason.
/** @param {unknown} error @param {string} fallback */
export function requestDetail(error, fallback) {
  dismissRequestToast(error)
  return error instanceof DashboardError ? error.detail : fallback
}

/**
 * Keep initial reads with the same explanation together. Each label belongs
 * to one unavailable control group. Save results stay separate.
 * @param {Record<string, string>} failures
 */
export function readFailureNotices(failures) {
  /** @type {Map<string, string[]>} */
  const groups = new Map()
  for (const [label, detail] of Object.entries(failures)) {
    const names = groups.get(detail) ?? []
    names.push(label)
    groups.set(detail, names)
  }
  return Array.from(groups, ([detail, names]) => {
    if (names.length === 1) return names[0] + ' unavailable. ' + detail
    const list = new Intl.ListFormat('en', { type: 'disjunction' })
    return 'Couldn’t load ' + list.format(names.map(name => name.toLowerCase())) + '. ' + detail
  })
}

// An access refusal is already known before a settings readback completes.
// Keep ambiguous write warnings in the toast until a visible result can replace them.
/** @param {unknown} error */
export function accessRefusal(error) {
  return error instanceof DashboardError && [401, 403].includes(error.status)
    ? requestDetail(error, '') : ''
}

/** @param {unknown} code */
export function cameraChangeReason(code) {
  switch (code) {
    case 'camera_unavailable': return 'The camera preference was saved, but Latitude couldn’t start the camera.'
    case 'camera_paused': return 'The camera preference was saved. Capture is paused during Sleep.'
    case 'camera_shutdown_unconfirmed': return 'Latitude couldn’t confirm that capture stopped. Check the camera light.'
    case 'camera_dependency_unavailable': return 'Camera software is unavailable on Latitude. Check the installation.'
    default: return 'Could not confirm the camera change.'
  }
}

const sections = new Map(Object.entries({
  learning: 'Learning', 'learning/compare': 'Strategy comparison', 'learning/override-rate': 'Manual overrides',
  'learning/lighting': 'Learned lighting', journal: 'Journal', events: 'History', 'events/activity': 'Activity history',
  plants: 'Plant summary', 'pihole/stats': 'Pi-hole statistics', 'remediation/status': 'Automatic fixes',
  vitals: 'System health', 'guest/wifi': 'Guest Wi-Fi', 'guest/invite': 'Guest invitation',
  ambient: 'Room audio', analytics: 'Activity insights', automation: 'Automation',
  bar: 'Home Bar', camera: 'Latitude camera', gameday: 'Game day',
  guest: 'Guest access', host: 'Latitude', lighting: 'Light inventory', lights: 'Light control',
  music: 'Music', notification: 'Notification test', owner: 'Owner session',
  personality: 'Feedback settings', pihole: 'Network settings', routines: 'Routines',
  rules: 'Learned rules', 'rules/suggestions': 'Suggestion history', scenes: 'Lighting scenes', sonos: 'Sonos', weather: 'Weather',
  'automation/pipeline': 'Activity details', 'automation/status': 'Current mode',
  'automation/dnd': 'Do Not Disturb', 'automation/config': 'Automation settings',
  'automation/override': 'Mode change', 'automation/mode-volume': 'Mode volume',
  'automation/mode-brightness': 'Mode brightness', 'automation/mode-scenes': 'Mode lighting',
  'automation/schedule': 'Lighting schedule', 'camera/calibrate': 'Camera calibration',
  'host/travel': 'Latitude travel mode', 'gameday/test': 'Game Day test', 'sonos/tts': 'Sonos announcement',
  'rules/brightness-suggestion': 'Brightness suggestion', 'rules/suggestion': 'Mode suggestion',
}))

// Only a matching endpoint, method, status AND stable code may explain a
// calibration refusal. In particular a generic 500 tells us nothing about Couch.
const calibration = new Map(Object.entries({
  409: {
    camera_disabled: 'The Latitude camera is off. Check Camera detection in Automation.',
    camera_paused: 'The Latitude camera is paused. Wait until HomeHub is awake.',
    exposure_restoring: 'Latitude is restoring camera settings. Wait for it to finish.',
    calibration_busy: 'A calibration is already running. Wait for its result.',
    couch_required: 'Latitude hasn’t confirmed the couch yet. Check its view and wait for Couch in Camera detection.',
    camera_changed: 'The active camera changed. Check the camera status before starting again.',
  },
  422: {
    exposure_out_of_range: 'The camera couldn’t reach the target range. Try normal room lighting.',
  },
  503: {
    camera_unavailable: 'HomeHub can’t open the Latitude camera. Check camera status and availability.',
    exposure_unavailable: 'Latitude couldn’t read the camera’s exposure settings. Check manual exposure support.',
    exposure_rejected: 'The camera rejected the exposure setting. Check manual exposure support.',
    measurement_failed: 'Latitude couldn’t measure a stable brightness. Check the camera view and room lighting.',
    restore_failed: 'The camera couldn’t restore its previous exposure. Check camera status before another calibration.',
  },
  500: {
    save_failed: 'HomeHub couldn’t save the camera baseline. Check Latitude storage before calibrating again.',
    calibration_failed: 'Latitude couldn’t complete calibration. Check camera status before another attempt.',
  },
}))

/** @param {number} status @param {string} text */
function calibrationReason(status, text) {
  if (text.length > 2048) return null
  try {
    const code = JSON.parse(text)?.code
    const reasons = calibration.get(String(status))
    return reasons && typeof code === 'string' && Object.hasOwn(reasons, code)
      ? /** @type {Record<string, string | undefined>} */ (reasons)[code] : null
  } catch { return null }
}

/** @param {string} path */
function section(path) {
  const [, api, area, task] = path.split('/')
  if (api !== 'api') return 'HomeHub'
  return sections.get(area + '/' + task) ?? sections.get(area) ?? 'HomeHub'
}

/**
 * @param {string} method
 * @param {string} path
 * @param {number|'timeout'|'network'|'invalid'} reason
 * @param {string} [body]
 */
export function requestFailure(method, path, reason, body = '') {
  const route = path.split(/[?#]/, 1)[0]
  const label = section(route)
  const read = method === 'GET'
  const check = read ? 'Refresh to check the latest status.' : 'Check the current state before trying again.'
  const status = typeof reason === 'number' ? reason : 0
  let message
  if (method === 'POST' && route === '/api/camera/calibrate' && status) {
    message = calibrationReason(status, body)
  }
  if (method === 'POST' && route === '/api/camera/enable' && status === 500 && body.length <= 2048) {
    try {
      const code = JSON.parse(body)?.code
      if (code === 'camera_preference_failed') message = 'Latitude couldn’t confirm the saved camera preference. Check the switch and camera light.'
      if (code === 'camera_change_failed') message = 'Latitude couldn’t confirm the camera change. Check the switch and camera light.'
    } catch { /* Explain the HTTP status below. */ }
  }
  if (!message) {
    let problem
    switch (reason) {
      case 'timeout': problem = 'The request timed out. ' + check; break
      case 'network': problem = 'The connection to HomeHub failed. ' + check; break
      case 'invalid': problem = 'The reply was unreadable. ' + check; break
      case 401: problem = 'Sign in to HomeHub again.'; break
      case 403: problem = 'Access denied. Check your owner session and connection.'; break
      case 404: problem = 'Unavailable here. Check access and refresh the page.'; break
      case 409:
        if (route === '/api/automation/override') problem = 'HomeHub couldn’t confirm the mode. Check the current mode.'
        else if (route.startsWith('/api/lights/')) problem = 'Check which mode or device has control of this light.'
        else problem = 'The current state conflicts with this request. Refresh before changing it.'
        break
      case 410: problem = 'This item expired or was replaced. Refresh for current choices.'; break
      case 400:
      case 422: problem = 'HomeHub rejected the input. Check the values and their allowed ranges.'; break
      case 429: problem = 'Too many requests. Wait a moment before continuing.'; break
      case 500: problem = 'HomeHub reported an internal error. ' + check; break
      case 502: problem = 'The gateway received an invalid reply. ' + check; break
      case 503: problem = 'The service is temporarily unavailable. ' + check; break
      case 504: problem = 'The gateway timed out waiting for a reply. ' + check; break
      default: problem = 'HomeHub couldn’t complete the request. ' + check
    }
    const detail = problem + (status ? ' (' + status + ')' : '')
    return new DashboardError(label + ' · ' + detail, status, reason === 'timeout', detail)
  }
  return new DashboardError(message, status, reason === 'timeout')
}
