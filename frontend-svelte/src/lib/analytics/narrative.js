const ZONE = 'America/Indiana/Indianapolis'

/** @param {unknown} value */
export function validDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const [year, month, day] = value.split('-').map(Number)
  if (year < 1) return false
  const date = new Date(0)
  date.setUTCHours(0, 0, 0, 0)
  date.setUTCFullYear(year, month - 1, day)
  return date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day
}

/** @param {unknown} value */
export function parseNarrative(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid narrative response')
  const data = /** @type {Record<string, unknown>} */ (value)
  if (typeof data.markdown !== 'string' || typeof data.is_today !== 'boolean' ||
      !(data.date === null || validDate(data.date))) throw new Error('Invalid narrative response')
  return { markdown: data.markdown, date: /** @type {string | null} */ (data.date) }
}

/** @param {Date} now */
export function canonicalToday(now) {
  try {
    const parts = new Intl.DateTimeFormat('en-US', { timeZone: ZONE, year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(now)
    const part = (/** @type {string} */ type) => parts.find(p => p.type === type)?.value
    const value = `${part('year')?.padStart(4, '0')}-${part('month')}-${part('day')}`
    return validDate(value) ? value : null
  } catch {
    return null
  }
}

/** @param {string | null} date @param {Date} [now] */
export function narrativeHeading(date, now = new Date()) {
  if (!date || !validDate(date)) return 'Narrative'
  const today = canonicalToday(now)
  if (!today) return 'Recent narrative'
  if (date > today) return 'Narrative'
  if (date === today) return "Today's narrative"
  const [year, month, day] = today.split('-').map(Number)
  const previous = new Date(0)
  previous.setUTCHours(0, 0, 0, 0)
  previous.setUTCFullYear(year, month - 1, day - 1)
  const yesterday = `${String(previous.getUTCFullYear()).padStart(4, '0')}-${String(previous.getUTCMonth() + 1).padStart(2, '0')}-${String(previous.getUTCDate()).padStart(2, '0')}`
  return date === yesterday ? "Yesterday's narrative" : 'Recent narrative'
}

/** @param {string} date */
export function formatNarrativeDate(date) {
  if (!validDate(date)) return ''
  const [year, month, day] = date.split('-').map(Number)
  const value = new Date(0)
  value.setUTCHours(0, 0, 0, 0)
  value.setUTCFullYear(year, month - 1, day)
  return value.toLocaleDateString(undefined, { timeZone: 'UTC', weekday: 'long', month: 'long', day: 'numeric' })
}
