// Read-only presentation of stored learner values, not a prediction of current Hue state.
/** @param {unknown} value @returns {value is Record<string, unknown>} */
function record(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

/** @param {unknown} value @param {number} min @param {number} max @returns {value is number} */
function bounded(value, min, max) {
  return typeof value === 'number' && Number.isInteger(value) && value >= min && value <= max
}

/** @type {Record<string, string>} */
const fixtures = {
  '1': 'Living room lamp', '2': 'Bedroom desk lamp (L2)', '3': 'Kitchen pendant (L3)',
  '4': 'Kitchen pendant (L4)', '5': 'Bedroom desk lamp (L5)', '6': 'Plant Wash',
}

/** @param {string} token */
function label(token) {
  return token.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase())
}

/**
 * @typedef {{id: string, fixture: string, brightness: number|null, kelvin: number|null, hue: number|null, saturation: number|null}} Preference
 * @typedef {{key: string, activity: string, period: string, weather: string, zone: string|null, lights: Preference[]}} Context
 * @typedef {{slots: number|null, entries: number|null, fixtures: number|null}} StoredCounts
 * @typedef {{state: 'ready'|'empty'|'partial'|'unavailable', contexts: Context[], counts: StoredCounts|null}} LightingReport
 */

/** @param {unknown} payload @returns {LightingReport} */
export function describeLearnedLighting(payload) {
  if (!record(payload) || payload.status !== 'ok' || !record(payload.preferences)) {
    return { state: 'unavailable', contexts: [], counts: null }
  }
  /** @type {Context[]} */
  const contexts = []
  let partial = false
  for (const [key, entries] of Object.entries(payload.preferences)) {
    const parts = key.split(':')
    if (parts.length < 3 || parts.length > 4 || !parts.every(p => /^[a-z][a-z0-9_]*$/.test(p)) || !record(entries)) {
      partial = true
      continue
    }
    const [mode, period, weather, zone] = parts
    /** @type {Preference[]} */
    const lights = []
    for (const [id, values] of Object.entries(entries)) {
      if (!/^[1-9][0-9]*$/.test(id) || !record(values)) { partial = true; continue }
      const { bri, ct, hue, sat } = values
      const brightness = bounded(bri, 1, 254) ? Math.round(bri / 254 * 100) : null
      const kelvin = bounded(ct, 153, 500) ? Math.round(1000000 / ct) : null
      const h = bounded(hue, 0, 65535) ? hue : null
      const s = bounded(sat, 0, 254) ? sat : null
      if ((bri !== undefined && brightness === null) || (ct !== undefined && kelvin === null) ||
          (hue !== undefined && h === null) || (sat !== undefined && s === null)) partial = true
      if (brightness === null && kelvin === null && h === null && s === null) {
        partial = true
        continue
      }
      lights.push({ id, fixture: fixtures[id] || 'Light ' + id, brightness, kelvin,
        hue: h === null ? null : Math.round(h / 65535 * 360) % 360,
        saturation: s === null ? null : Math.round(s / 254 * 100) })
    }
    if (lights.length) contexts.push({ key, activity: mode === 'idle' ? 'General' : label(mode),
      period: label(period), weather: weather === 'any' ? 'Any weather' : label(weather),
      zone: zone ? label(zone) : null, lights })
    else partial = true
  }
  // The API's counts describe stored entries, not independent observations.
  // Derive a check from the complete raw map, not the filtered display rows.
  const rawSlots = Object.values(payload.preferences)
  const countable = rawSlots.every(record)
  const rawEntries = countable ? rawSlots.flatMap(slot => Object.keys(slot)) : []
  /** @param {unknown} value @param {number} expected */
  const checkedCount = (value, expected) =>
    typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 && value === expected ? value : null
  const counts = {
    slots: checkedCount(payload.learned_slots, rawSlots.length),
    entries: countable ? checkedCount(payload.learned_combos, rawEntries.length) : null,
    fixtures: countable ? checkedCount(payload.lights_with_preferences, new Set(rawEntries).size) : null,
  }
  return { state: partial ? 'partial' : contexts.length ? 'ready' : 'empty', contexts,
    counts: Object.values(counts).some(value => value !== null) ? counts : null }
}
