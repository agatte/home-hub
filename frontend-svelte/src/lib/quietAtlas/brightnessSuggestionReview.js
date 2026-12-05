import { brightnessAcceptanceFeedback } from './brightnessAcceptanceFeedback.js'
import { lightingFixtureLabel } from './learnedLighting.js'
import { brightnessOfferTargets, validBrightnessSuggestion } from './suggestionValidation.js'

export const brightnessReviewParam = 'brightness_suggestion'
export const brightnessOwnerPrompt = 'Open your configured HomeHub HTTPS address on home Wi-Fi, or use the kiosk’s local HomeHub address. In More, select Unlock owner controls. Then review the suggestion and choose a response.'

/** @param {{protocol:string, hostname:string}} location */
export function ownerLoginTransport(location) {
  return location.protocol === 'https:' || (location.protocol === 'http:' &&
    ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname))
}

/** @param {unknown} value */
export function brightnessReviewId(value) {
  if (typeof value !== 'string' || !/^[1-9][0-9]{0,15}$/.test(value)) return null
  const id = Number(value)
  return Number.isSafeInteger(id) ? id : null
}

/** @param {unknown} offer */
export function brightnessReviewDetails(offer) {
  if (!validBrightnessSuggestion(offer)) return null
  const { payload } = /** @type {any} */ (offer)
  const context = [payload.mode, payload.period, payload.weather_class, payload.zone_at_time]
    .filter(value => typeof value === 'string' && value.trim()).map(value => value.replaceAll('_', ' ')).join(' · ')
  const targets = Object.entries(brightnessOfferTargets(payload) || {}).map(([id, bri]) => ({
    fixture: lightingFixtureLabel(id), percent: Math.round(Number(bri) * 1000 / 254) / 10,
  }))
  return { context, targets }
}

const reviewStates = new Set(['pending', 'missing', 'wrong_kind', 'expired', 'context_changed', 'invalid', 'resolved'])

/** @param {number} id @param {typeof fetch} [fetcher] */
export async function readBrightnessReview(id, fetcher = fetch) {
  if (brightnessReviewId(String(id)) === null) return { state: 'invalid', details: null }
  try {
    // Same-origin POST supplies Origin for the existing owner gate. This
    // endpoint only reads, including when called on open or reconnect.
    const response = await fetcher('/api/rules/brightness-suggestion/review/' + id, {
      method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store',
      signal: AbortSignal.timeout(8000),
    })
    if (response.status === 401 || response.status === 403) return { state: 'locked', details: null }
    if (response.ok) {
      const result = await response.json()
      if (reviewStates.has(result?.state) &&
          (!result.offer || result.offer.id === id)) {
        const details = brightnessReviewDetails(result.offer)
        if (result.state !== 'pending' || details) return { state: result.state, details }
      }
    }
  } catch { /* Keep the pinned ID visible so the owner can recheck it. */ }
  return { state: 'unavailable', details: null }
}

/** @param {number} status @param {'accept'|'dismiss'} action @param {string} [detail] */
export function brightnessResponseFailure(status, action, detail) {
  if (status === 401 || status === 403) {
    return { locked: true, message: brightnessOwnerPrompt }
  }
  if (status === 410) {
    const message = detail === 'expired' ? 'This suggestion has expired.'
      : detail === 'context_changed' ? 'The lighting context changed. No preference was saved.'
      : detail === 'invalid' ? 'This suggestion has invalid lighting details.'
      : 'This suggestion is no longer pending.'
    return { locked: false, message }
  }
  if (status === 409 && action === 'accept') {
    return { locked: false, message: 'A lighting reset blocked this acceptance. No preference was saved or adjustment requested.' }
  }
  return { locked: false, message: action === 'accept'
    ? 'Brightness acceptance unconfirmed. Check saved preferences and actual lights before another action.'
    : 'Dismissal unconfirmed. Check suggestion history before another action.' }
}

/** @param {number} id @param {'accept'|'dismiss'} action @param {typeof fetch} [fetcher] */
export async function respondToBrightnessReview(id, action, fetcher = fetch) {
  if (brightnessReviewId(String(id)) === null) return brightnessResponseFailure(410, action)
  try {
    const response = await fetcher('/api/rules/brightness-suggestion/' + action + '/' + id, {
      method: 'POST', credentials: 'same-origin', redirect: 'error', signal: AbortSignal.timeout(20000),
    })
    if (!response.ok) {
      const detail = response.status === 410 ? (await response.json().catch(() => null))?.detail : undefined
      return brightnessResponseFailure(response.status, action, detail)
    }
    const result = await response.json()
    if (action === 'accept') return { locked: false, message: brightnessAcceptanceFeedback(result).message }
    if (result?.status === 'ok') return { locked: false, message: 'Dismissal acknowledged.' }
  } catch { /* An uncertain post is never retried automatically. */ }
  return brightnessResponseFailure(0, action)
}
