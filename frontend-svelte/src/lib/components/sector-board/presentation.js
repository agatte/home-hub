import { describeFixture } from '../../quietAtlas/lightingModel.js'
import { lightStateToCSS } from '../../utils/lightColor.js'

// The derived store may already have replaced a missing source weight with zero.
export function voterWeightLabel(kind, data) {
  if (kind !== 'voter') return null
  if (data?.stale === true) return 'Stale'
  const weight = data?.weight
  if (data?.hasData !== true || typeof weight !== 'number' || !Number.isFinite(weight) || weight < 0 || weight > 1) return 'Unavailable'
  return weight === 0 ? '0%*' : `${Math.round(weight * 100)}%`
}

export function lightPresentation(light) {
  const fixture = describeFixture(light, light?.light_id ?? '')
  const status = fixture.reachable === false ? 'Unreachable' : fixture.reachable !== true ? 'Unknown' : fixture.on === null ? 'State unavailable' : fixture.on ? 'On' : 'Off'
  const valid = (v, min, max) => typeof v === 'number' && Number.isFinite(v) && v >= min && v <= max
  const colorValid = fixture.on === true && valid(light.bri, 1, 254) &&
    ((light.colormode === 'ct' && valid(light.ct, 153, 500)) ||
     (light.colormode === 'hs' && valid(light.hue, 0, 65535) && valid(light.sat, 0, 254)))
  return { status, reachable: fixture.reachable, on: fixture.on, color: colorValid ? lightStateToCSS(light) : 'rgba(80, 80, 90, 0.4)' }
}
