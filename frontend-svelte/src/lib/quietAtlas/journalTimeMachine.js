import { compareJournalInstants, journalDayBounds, journalInstant, JOURNAL_ZONE } from './journalMoments.js'

/** @typedef {import('./journalMoments.js').JournalInstant} Instant */
/** @typedef {import('./journalMoments.js').JournalReport} Report */
/** @typedef {import('./journalMoments.js').LightField} LightField */
/** @typedef {Instant & {kind:string, title:string, detail:string, source:string, lightId?: string, settings?:LightField[], flags?:string}} Evidence */

const activities = {
  general: 'General', working: 'Working', gaming: 'Gaming', watching: 'Watching',
  cooking: 'Cooking', relax: 'Relaxing', social: 'Social', gameday: 'Game Day', pregameday: 'Pre-game',
}
const checkpointSources = {
  override: 'Override path', automatic_relax: 'Automatic Relax', game_schedule: 'Game Day schedule',
  game_test: 'Game Day test', guest: 'Guest request tag', process: 'Process detection', ambient: 'Ambient signal',
  pc_agent: 'PC agent', automation: 'Automation', time_of_day: 'Time of day',
}
const sceneSources = {
  guest: 'Guest request tag', custom: 'Custom scene', preset: 'Preset', bridge: 'Bridge', atmosphere: 'Atmosphere',
  api: 'API request tag', alexa: 'Alexa request tag', ios_shortcut: 'iOS Shortcut request tag',
}
const clock = new Intl.DateTimeFormat('en-US', {
  timeZone: JOURNAL_ZONE, hour: 'numeric', minute: '2-digit', second: '2-digit', timeZoneName: 'short',
})

/** @param {Instant} instant */
export function exactTime(instant) {
  const micros = instant.at % 1000 * 1000 + instant.subMillisecondMicros
  const label = clock.format(instant.at)
  return micros ? label.replace(/(:\d\d)(?=\s)/, '$1.' + String(micros).padStart(6, '0')) : label
}

/** @param {string} date @param {number} now */
export function timelineBounds(date, now) {
  const { start, end } = journalDayBounds(date)
  const last = { at: Math.min(end - 1, now), subMillisecondMicros: now >= end ? 999 : 0 }
  return { start, last, complete: now >= end, minutes: Math.ceil((last.at - start) / 60_000) }
}

/** @param {Record<string,string>} labels @param {unknown} value */
function label(labels, value) {
  return typeof value === 'string' && Object.hasOwn(labels, value) ? labels[value] : ''
}

/** @param {unknown} value */
function flag(value) {
  return value === true ? 'active' : value === false ? 'inactive' : 'unknown'
}

function checkpoint(state) {
  const activity = label(activities, state?.activity)
  const home = state?.house === 'home' && activity
  const resting = ['away', 'sleeping'].includes(state?.house) && state.activity === null
  if (!home && !resting) {
    return { title: 'Unknown', detail: 'Activity unknown', flags: 'Overrides unknown', source: 'Unusable checkpoint' }
  }
  return {
    title: home ? 'Home' : state.house === 'away' ? 'Away' : 'Sleeping',
    detail: home ? 'Activity · ' + activity : 'Activity not reported',
    flags: 'Mode override ' + flag(state.mode_override) + ' · Light override ' + flag(state.light_override),
    source: label(checkpointSources, state.source) || 'Source unknown',
  }
}

/**
 * Validate the private response independently of the public moment feeds.
 * A bad or missing checkpoint must never silently carry an older state forward.
 * @param {any} body @param {string} date
 */
export function privateHistory(body, date) {
  if (body?.date !== date) return null
  /** @type {Evidence[]} */
  const items = []
  const warnings = []
  const { start, end } = journalDayBounds(date)
  for (const kind of ['scenes', 'checkpoints']) {
    const feed = body[kind]
    const limit = kind === 'scenes' ? 200 : 500
    const name = kind === 'scenes' ? 'Scenes' : 'Checkpoints'
    if (!Array.isArray(feed?.items) || feed.items.length > limit || typeof feed.truncated !== 'boolean') return null
    if (feed.truncated) warnings.push(name + ' incomplete · up to ' + limit + ' records')
    /** @type {Instant | null} */
    let previous = null
    for (const row of feed.items) {
      const instant = journalInstant(row?.timestamp)
      if (!instant || instant.at < start || instant.at >= end) return null
      if (previous && compareJournalInstants(previous, instant) < 0) warnings.push(name + ' out of order')
      previous = instant
      if (kind === 'checkpoints') {
        items.push({ ...instant, kind, ...checkpoint(row.state) })
      } else {
        items.push({
          ...instant, kind, title: typeof row.name === 'string' && row.name.trim()
            ? row.name.trim().slice(0, 100) : 'Unnamed scene',
          detail: 'Activation recorded', source: label(sceneSources, row.source) || 'Source unknown',
        })
      }
    }
  }
  return { items, warnings: [...new Set(warnings)] }
}

/**
 * @param {Report[]} reports
 * @param {ReturnType<typeof privateHistory>} extra
 * @param {ReturnType<typeof timelineBounds>} bounds
 */
export function timeline(reports, extra, bounds) {
  /** @type {Evidence[]} */
  const items = [...(extra?.items ?? []), ...reports.flatMap(report => report.items)]
    .filter(item => item.at >= bounds.start && compareJournalInstants(item, bounds.last) <= 0)
    .sort(compareJournalInstants)
  // One stop for all simultaneous records. IDs give no cross-feed ordering.
  const stops = items.filter((item, i) => !i || compareJournalInstants(items[i - 1], item) !== 0)
  return { items, stops }
}

/**
 * Zoom changes only the scale. Stepping can still reach every record in the day.
 * @param {Instant[]} stops @param {ReturnType<typeof timelineBounds>} bounds
 * @param {number | null} center
 */
export function timelineScale(stops, bounds, center) {
  const min = center === null ? 0 : Math.max(0, Math.min(center - 30, bounds.minutes - 60))
  const max = center === null ? bounds.minutes : Math.min(min + 60, bounds.minutes)
  const start = bounds.start + min * 60_000
  const end = Math.min(bounds.start + max * 60_000, bounds.last.at)
  const span = Math.max(1, end - start)
  const marks = new Set(stops.filter(item => item.at >= start && item.at <= end)
    .map(item => Math.round((item.at - start) * 1000 / span) / 10))
  return { min, max, start, end, marks: [...marks] }
}

/** @param {Evidence[]} items @param {Instant} cursor */
export function inspectMoment(items, cursor) {
  /** @type {Map<string, Evidence[]>} */
  const recent = new Map()
  /** @type {Evidence | undefined} */
  let previous
  /** @type {Evidence | undefined} */
  let next
  for (const item of items) {
    const order = compareJournalInstants(item, cursor)
    if (order > 0) {
      next = item
      break
    }
    if (order < 0) previous = item
    const track = item.kind === 'lights' ? 'lights:' + item.lightId : item.kind
    const group = recent.get(track)
    if (group && compareJournalInstants(group[0], item) === 0) group.push(item)
    else recent.set(track, [item])
  }
  const groups = [...recent.values()].sort((a, b) =>
    compareJournalInstants(b[0], a[0]) || Number(b[0].kind === 'checkpoints') - Number(a[0].kind === 'checkpoints'))
  const selected = groups.filter(group => compareJournalInstants(group[0], cursor) === 0)
  return { previous, next, selected, earlier: groups.slice(selected.length) }
}
