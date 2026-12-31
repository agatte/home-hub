import { parseEventTimestamp } from '../quietAtlas/eventTimestamp.js'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const record = value => value !== null && typeof value === 'object' && !Array.isArray(value)

export function routineReport(data) {
  if (!record(data) || (data.status !== undefined && data.status !== 'ok') || !Array.isArray(data.routines) || !data.routines.every(r => record(r) && typeof r.name === 'string' && r.name.trim())) return { phase: 'unavailable', routines: [] }
  const matches = data.routines.filter(r => r.name === 'morning_routine')
  if (matches.length > 1) return { phase: 'unavailable', routines: [] }
  return { phase: matches.length ? 'ready' : 'missing', routines: data.routines }
}

export function routineScheduleLabel(routine) {
  const time = typeof routine?.time === 'string' && /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(routine.time) ? routine.time + ' Indianapolis time' : 'Time unavailable'
  const days = routine?.weekdays
  const valid = Array.isArray(days) && days.every(d => Number.isInteger(d) && d >= 0 && d <= 6) && new Set(days).size === days.length
  return time + ' · ' + (valid ? days.length ? [...days].sort((a,b) => a-b).map(d => DAYS[d]).join(', ') : 'No days reported' : 'Days unavailable')
}

export function routineEnabledLabel(enabled) {
  return enabled === true ? 'ON' : enabled === false ? 'OFF' : 'Unknown'
}

export function routineNextLabel(value) {
  if (typeof value !== 'string' || !/(?:Z|[+-]\d\d:\d\d)$/.test(value)) return 'Unavailable'
  const instant = parseEventTimestamp(value)
  return instant === null ? 'Unavailable' : new Intl.DateTimeFormat('en-US', { timeZone: 'America/Indiana/Indianapolis', dateStyle: 'medium', timeStyle: 'short' }).format(instant) + ' (Indianapolis)'
}
