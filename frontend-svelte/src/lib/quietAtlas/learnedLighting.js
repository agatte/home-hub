// Presentation and exact-context controls for stored learner values.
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

/** @param {string} id */
export function lightingFixtureLabel(id) {
  return fixtures[id] || 'Light ' + id
}
const pairModes = new Set(['working', 'gaming', 'watching', 'cooking', 'social', 'gameday'])
const periods = new Set(['day', 'evening', 'night', 'late_night'])
const weathers = new Set(['any', 'clear', 'clouds', 'rain', 'thunderstorm', 'snow', 'golden_hour'])
const properties = new Set(['bri', 'ct', 'hue', 'sat'])
const confirmedLightingUrl = '/api/learning/lighting/confirmed'

/** One decimal preserves a unique percentage for every confirmed Hue value.
 * @param {number} brightness
 */
export function confirmedBrightnessPercent(brightness) {
  return Math.round(brightness / 254 * 1000) / 10
}

/** @param {unknown} percent @returns {number|null} */
export function rawConfirmedBrightness(percent) {
  if (typeof percent !== 'number' || percent < 0.4 || percent > 100) return null
  // Compare against decimal tenths without rejecting normal binary float representations.
  const tenths = Math.round(percent * 10)
  return tenths / 10 === percent ? Math.round(tenths * 254 / 1000) : null
}

/**
 * @typedef {{revision: string, mode: string, period: string, weather_class: string, zone_at_time: string|null, expected_brightness: Record<string, number>}} ConfirmedSelection
 * @typedef {{id: string, fixture: string, brightness: number, selection: ConfirmedSelection}} ConfirmedControl
 */

/** @param {string} key @param {Record<string, number>} targets @param {string} revision @returns {ConfirmedControl[]} */
function confirmedControls(key, targets, revision) {
  const [mode, period, weather_class, zone_at_time = null] = key.split(':')
  const paired = pairModes.has(mode) && Object.hasOwn(targets, '3')
  return Object.entries(targets).filter(([id]) => !paired || id !== '4').map(([id, brightness]) => {
    const pair = paired && id === '3'
    return {
      id,
      fixture: pair ? 'Kitchen pendants (L3 and L4)' : fixtures[id],
      brightness,
      selection: { revision, mode, period, weather_class, zone_at_time,
        expected_brightness: pair ? { '3': brightness, '4': brightness } : Object.fromEntries([[id, brightness]]) },
    }
  })
}

/**
 * Send one mutation and interpret only an authoritative receipt. The caller
 * refreshes stored state even when transport or receipt parsing fails.
 * @param {ConfirmedSelection} selection
 * @param {number|null} brightness
 * @param {typeof fetch} [fetcher]
 */
export async function changeConfirmedLighting(selection, brightness, fetcher = fetch) {
  const action = brightness === null ? 'forget' : 'save'
  try {
    const response = await fetcher(confirmedLightingUrl, {
      method: action === 'forget' ? 'DELETE' : 'PATCH',
      credentials: 'same-origin',
      redirect: 'error',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(brightness === null ? selection : { ...selection, brightness }),
      signal: AbortSignal.timeout(8000),
    })
    if (response.status === 403) return 'Change was not saved. Unlock owner controls in More and try again.'
    if (response.status === 422) return 'Change was not saved. The brightness selection was invalid.'
    const receipt = await response.json()
    if (response.status === 200 && receipt?.outcome === 'committed' &&
        typeof receipt.follow_up_failed === 'boolean') {
      const saved = action === 'forget' ? 'Confirmed brightness forgotten.' : 'Confirmed brightness saved.'
      return receipt.follow_up_failed ? saved + ' Storage reported a problem after the change.' : saved
    }
    if (response.status === 409 && receipt?.outcome === 'not_committed' && receipt.reason === 'stale') {
      return 'Change was not saved. The stored preference changed or became unavailable.'
    }
    if (response.status === 503 && receipt?.outcome === 'not_committed') {
      return 'Change was not saved. Preference storage is unavailable.'
    }
  } catch {
    // A connection or response failure can occur after the server commits.
  }
  return 'Save result uncertain. Review the refreshed preferences before making another change.'
}

/** @param {Record<string, unknown>} explicit @param {Record<string, unknown>} preferences */
function validProvenance(explicit, preferences) {
  return Object.entries(explicit).every(([key, targets]) => {
    const parts = key.split(':')
    if (parts.length < 3 || parts.length > 4) return false
    const [mode, period, weather, zone] = parts
    const entries = preferences[key]
    // Each key must already occur in the structurally valid effective map.
    if (!Object.hasOwn(preferences, key) || !record(entries) || !record(targets) ||
        mode.length > 50 || !periods.has(period) || !weathers.has(weather) ||
        (zone && zone.length > 20) || !Object.keys(targets).length) return false
    if (pairModes.has(mode) && (Object.hasOwn(targets, '3') || Object.hasOwn(targets, '4')) &&
        (!Object.hasOwn(targets, '3') || !Object.hasOwn(targets, '4') || targets['3'] !== targets['4'])) {
      return false
    }
    return Object.entries(targets).every(([id, bri]) => {
      const values = entries[id]
      return Object.hasOwn(fixtures, id) && bounded(bri, 1, 254) && record(values) && values.bri === bri
    })
  })
}

/** @param {string} token */
function label(token) {
  return token.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase())
}

/**
 * @typedef {{id: string, fixture: string, brightness: number|null, brightnessConfirmed: boolean, kelvin: number|null, hue: number|null, saturation: number|null}} Preference
 * @typedef {{key: string, activity: string, period: string, weather: string, zone: string|null, lights: Preference[], controls?: ConfirmedControl[]}} Context
 * @typedef {{slots: number|null, entries: number|null, fixtures: number|null}} StoredCounts
 * @typedef {{state: 'ready'|'empty'|'partial'|'unavailable', contexts: Context[], counts: StoredCounts|null}} LightingReport
 */

/**
 * @param {unknown} payload
 * @param {boolean} [ownerRead]
 * @returns {LightingReport}
 */
export function describeLearnedLighting(payload, ownerRead = false) {
  if (!record(payload) || payload.status !== 'ok' || !record(payload.preferences) ||
      payload.persistence_blocked === true) {
    return { state: 'unavailable', contexts: [], counts: null }
  }
  /** @type {Context[]} */
  const contexts = []
  let partial = false
  for (const [key, entries] of Object.entries(payload.preferences)) {
    const parts = key.split(':')
    // Two-part effective keys predate weather buckets. They carry no
    // confirmation authority, but must not hide valid exact-slot controls.
    if (parts.length < 2 || parts.length > 4 || !parts.every(p => /^[a-z][a-z0-9_]*$/.test(p)) || !record(entries)) {
      partial = true
      continue
    }
    const [mode, period, weather, zone] = parts
    /** @type {Preference[]} */
    const lights = []
    for (const [id, values] of Object.entries(entries)) {
      if (!/^[1-9][0-9]*$/.test(id) || !record(values)) { partial = true; continue }
      const { bri, ct, hue, sat } = values
      const brightness = bounded(bri, 0, 254) ? Math.round(bri / 254 * 100) : null
      const kelvin = bounded(ct, 153, 500) ? Math.round(1000000 / ct) : null
      const h = bounded(hue, 0, 65535) ? hue : null
      const s = bounded(sat, 0, 254) ? sat : null
      if ((bri !== undefined && brightness === null) || (ct !== undefined && kelvin === null) ||
          (hue !== undefined && h === null) || (sat !== undefined && s === null) ||
          Object.keys(values).some(field => !properties.has(field))) partial = true
      if (brightness === null && kelvin === null && h === null && s === null) {
        partial = true
        continue
      }
      lights.push({ id, fixture: lightingFixtureLabel(id), brightness, brightnessConfirmed: false, kelvin,
        hue: h === null ? null : Math.round(h / 65535 * 360) % 360,
        saturation: s === null ? null : Math.round(s / 254 * 100) })
    }
    if (lights.length) contexts.push({ key, activity: mode === 'idle' ? 'General' : label(mode),
      period: label(period), weather: weather === undefined ? 'Weather not recorded' : weather === 'any' ? 'Any weather' : label(weather),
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
  if (Object.hasOwn(payload, 'explicit_brightness')) {
    const explicit = payload.explicit_brightness
    const invalidCounts = (Object.hasOwn(payload, 'learned_slots') && counts.slots === null) ||
      (Object.hasOwn(payload, 'learned_combos') && counts.entries === null) ||
      (Object.hasOwn(payload, 'lights_with_preferences') && counts.fixtures === null)
    if (payload.snapshot_format !== 'version_2' || payload.persistence_blocked !== false ||
        invalidCounts || !record(explicit) || !validProvenance(explicit, payload.preferences)) {
      partial = true
    } else if (!partial) {
      for (const context of contexts) {
        const targets = explicit[context.key]
        if (!record(targets)) continue
        const verified = /** @type {Record<string, number>} */ (targets)
        for (const light of context.lights) {
          if (!Object.hasOwn(verified, light.id)) continue
          light.brightnessConfirmed = true
          light.brightness = confirmedBrightnessPercent(verified[light.id])
        }
        const revision = payload.confirmation_revision
        if (ownerRead && typeof revision === 'string' && revision.length === 32 && /^[0-9a-f]{32}$/.test(revision)) {
          context.controls = confirmedControls(context.key, verified, revision)
        }
      }
    }
  }
  return { state: partial ? 'partial' : contexts.length ? 'ready' : 'empty', contexts,
    counts: Object.values(counts).some(value => value !== null) ? counts : null }
}
