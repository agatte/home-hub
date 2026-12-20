/** Authenticated Hue reports stay separate from the six legacy light IDs.
 * The number is for display grouping only. PUTs always carry the opaque token.
 * @typedef {{token:string, id:string, name:string, role:'bedroom_gradient'|null,
 *   eligible:boolean, reachable:boolean, on:boolean|null, brightness:number|null,
 *   color:string|null, points:string[], max_points:number, modes:string[],
 *   mode:string|null, manual:boolean}} HueFixture
 */

export const hexColor = value => typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value)
export const usableColor = value => hexColor(value) && value !== '#000000'
export const validLevel = value => Number.isInteger(value) && value >= 1 && value <= 100

// An unavailable bridge never supplies discovery or control authority. This
// distinct receipt is good only for releasing an existing HomeHub assignment.
export function unavailableLink(report) {
  return report?.status === 'unavailable' && typeof report.secure === 'boolean' && report.missing === false &&
    Array.isArray(report.fixtures) && !report.fixtures.length &&
    typeof report.unlink_token === 'string' && /^[a-f0-9]{64}$/.test(report.unlink_token)
    ? { token: report.unlink_token } : null
}

/** @param {HueFixture} fixture */
export const stopLimit = fixture => Math.min(5, fixture.max_points)

/** @param {HueFixture} fixture */
export const canAdjust = fixture => fixture.eligible && fixture.reachable &&
  typeof fixture.on === 'boolean' && stopLimit(fixture) >= 2

/** @param {any} report @returns {{fixtures:HueFixture[], lamp:HueFixture|null, missing:boolean}|null} */
export function readHueFixtures(report) {
  if (report?.status !== 'ready' || report.secure !== true ||
      !Array.isArray(report.fixtures) || typeof report.missing !== 'boolean') return null

  const tokens = new Set()
  const ids = new Set()
  const fixtures = []
  let lamp = null
  for (const f of report.fixtures) {
    if (!f || typeof f.token !== 'string' || !f.token.trim() || tokens.has(f.token) ||
        typeof f.id !== 'string' || !/^[1-9]\d*$/.test(f.id) || Number(f.id) <= 6 ||
        typeof f.name !== 'string' || !f.name.trim() ||
        (f.role !== null && f.role !== 'bedroom_gradient') ||
        typeof f.eligible !== 'boolean' || typeof f.manual !== 'boolean' ||
        typeof f.reachable !== 'boolean' || !(f.on === null || typeof f.on === 'boolean') ||
        !(f.brightness === null || validLevel(f.brightness)) ||
        !(f.color === null || hexColor(f.color)) || !Array.isArray(f.points) || !f.points.every(hexColor) ||
        !Number.isSafeInteger(f.max_points) || f.max_points < 0 ||
        !Array.isArray(f.modes) || !f.modes.every(m => typeof m === 'string' && m.trim()) ||
        !(f.mode === null || typeof f.mode === 'string')) return null
    if (f.role) {
      if (lamp || (report.missing && f.reachable)) return null
      lamp = f
    }
    // A vanished binding and a replacement may share a v1 ID. Never allow
    // the replacement to inherit the role or an in-progress edit.
    if (!(report.missing && f.role)) {
      if (ids.has(f.id)) return null
      ids.add(f.id)
    }
    tokens.add(f.token)
    fixtures.push(f)
  }
  if (report.missing && !lamp) return null
  return { fixtures, lamp, missing: report.missing }
}

/** Check the exact current target and its current capabilities before sending.
 * @param {HueFixture} fixture @param {any} action */
export function validHueAction(fixture, action) {
  if (!action || typeof action !== 'object') return false
  const keys = Object.keys(action).sort().join(',')
  if (keys === 'enabled') return action.enabled === false ? !!fixture.role
    : action.enabled === true && !fixture.role && fixture.eligible && fixture.reachable && stopLimit(fixture) >= 2
  if (!fixture.role || !canAdjust(fixture)) return false
  if (keys === 'resume') return action.resume === true && fixture.manual
  if (keys === 'on') return typeof action.on === 'boolean' && action.on !== fixture.on
  if (keys === 'brightness') return validLevel(action.brightness) && action.brightness !== fixture.brightness
  if (keys === 'color') return usableColor(action.color)
  if (keys !== 'points' && keys !== 'mode,points') return false
  return Array.isArray(action.points) && action.points.length >= 2 &&
    action.points.length <= stopLimit(fixture) && action.points.every(usableColor) &&
    (keys === 'points' || fixture.modes.includes(action.mode))
}

/** Read-only projection for Bedroom totals and palettes. Unlinking, offline
 * reports and missing colors must never imply a powered fixture.
 * @param {HueFixture} lamp */
export function bedroomReport(lamp) {
  return {
    light_id: lamp.id, name: 'Bedroom Gradient', reachable: lamp.reachable,
    on: lamp.on ?? undefined, bri: lamp.brightness === null ? undefined : Math.round(lamp.brightness * 2.54),
    colormode: 'gradient', colors: lamp.points.length >= 2 ? lamp.points : lamp.color ? [lamp.color] : [],
  }
}

/** @param {string[]} colors @param {string|null} [mode] */
export function palettePaint(colors, mode = null) {
  if (!colors.length || !colors.every(hexColor)) return ''
  if (colors.length === 1) return colors[0]
  const palette = mode === 'interpolated_palette_mirrored'
    ? [...colors, ...colors.slice(0, -1).reverse()]
    : mode === 'segmented_palette'
      ? colors.map((color, i) => color + ' ' + (100 * i / colors.length) + '% ' + (100 * (i + 1) / colors.length) + '%')
      : colors
  return 'linear-gradient(90deg, ' + palette.join(', ') + ')'
}
