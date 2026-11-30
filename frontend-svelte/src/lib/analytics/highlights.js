import { canonicalToday, validDate } from './narrative.js'

const INPUTS = new Set(['process', 'camera', 'audio', 'rules', 'sonos', 'weather', 'time'])
/** @typedef {{date: string|null, headline_input: string|null, headline_reason: string, anomaly_inputs: string[]}} Highlights */
/** @returns {Highlights} */
export const emptyHighlights = () => ({ date: null, headline_input: null, headline_reason: '', anomaly_inputs: [] })
const record = value => value !== null && typeof value === 'object' && !Array.isArray(value)

// The envelope date comes from the filename, which is the report's provenance.
/** @returns {Highlights} */
export function parseHighlights(value, now = new Date()) {
  if (!record(value) || !record(value.highlights)) throw new Error('Invalid highlights envelope')
  const h = value.highlights
  if (value.date === null && Object.keys(h).length === 0) return emptyHighlights()
  const today = canonicalToday(now)
  if (!validDate(value.date) || !today || value.date > today) throw new Error('Invalid report date')
  if ('date' in h && h.date !== value.date) throw new Error('Conflicting report date')
  if (!(h.headline_input === null || INPUTS.has(h.headline_input)) ||
      !Array.isArray(h.anomaly_inputs) || !h.anomaly_inputs.every(id => INPUTS.has(id)) ||
      ('headline_reason' in h && typeof h.headline_reason !== 'string')) throw new Error('Invalid highlights')
  return { date: value.date, headline_input: h.headline_input, headline_reason: h.headline_reason ?? '', anomaly_inputs: [...new Set(h.anomaly_inputs)] }
}

// Clear immediately on every mount and ignore all completions from older reads.
/** @param {() => Promise<unknown>} read @param {(value: Highlights) => void} set */
export function createHighlightsLoader(read, set) {
  let generation = 0
  return async () => {
    const current = ++generation
    set(emptyHighlights())
    try {
      const data = parseHighlights(await read())
      if (current === generation) set(data)
    } catch {
      if (current === generation) set(emptyHighlights())
    }
  }
}
