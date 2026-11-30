import { describeFixture } from '../quietAtlas/lightingModel.js'
import { lightStateToCSS } from '../utils/lightColor.js'

const valid = (value, min, max) => typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max

// Preview entries are desired states; absent entries fall back to reported live data.
export function apartmentFixture(id, liveMap, previewMap) {
  const preview = previewMap != null && Object.prototype.hasOwnProperty.call(previewMap, id)
  const state = preview ? previewMap[id] : liveMap?.[id]
  const fixture = describeFixture(preview && state && typeof state === 'object' ? { ...state, reachable: true } : state, id)
  const status = fixture.reachable === false ? 'Unreachable' : fixture.reachable !== true ? 'Unknown' : fixture.on === null ? 'State unavailable' : fixture.on ? 'On' : 'Off'
  const brightness = valid(state?.bri, 1, 254) ? state.bri : null
  const brightnessValid = brightness !== null
  const ctValid = valid(state?.ct, 153, 500)
  const hsValid = valid(state?.hue, 0, 65535) && valid(state?.sat, 0, 254)
  const mode = state?.colormode
  const colorValid = (mode === 'ct' && ctValid) || (mode === 'hs' && hsValid) ||
    (preview && mode == null && (hsValid || (state?.hue == null && ctValid)))
  const appearanceKnown = fixture.on === true && colorValid && brightnessValid
  return {
    source: preview ? 'Preview' : 'Reported', status, on: fixture.on,
    color: appearanceKnown ? lightStateToCSS(state) : 'rgba(80, 80, 90, 0.4)',
    brightness, appearanceKnown,
  }
}
