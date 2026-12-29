import { compareJournalInstants, journalInstant, journalLocalDate } from './journalMoments.js'
import { exactTime } from './journalTimeMachine.js'

/** @typedef {import('./journalMoments.js').JournalInstant} Instant */

const modes = {
  gaming: 'Gaming', watching: 'Watching', working: 'Working', cooking: 'Cooking', general: 'General',
  social: 'Social', relax: 'Relaxing', gameday: 'Game Day', pregameday: 'Pre-game', sleeping: 'Sleeping',
  away: 'Away', winding_down: 'Winding Down', morning: 'Morning', idle: 'Inactive',
}
const sources = {
  schedule: 'Schedule', manual: 'Override path', process: 'Process detection', time: 'Time',
  time_of_day: 'Time of day', camera: 'Camera', ambient: 'Ambient', fusion: 'Combined signals',
}
const games = {league_of_legends: 'League of Legends', valheim: 'Valheim', rust: 'Rust'}
const foregrounds = {game: 'Game', media: 'Media', browser: 'Browser', dev: 'Development', other: 'Other', none: 'None'}
const deskReasons = {
  desktop_missing: 'No desktop reading',
  desktop_not_fresh: 'Desktop reading not fresh',
  desktop_no_face: 'No face detected',
  desktop_person_only: 'Person detected, Desk unconfirmed',
  desktop_unlocalized: 'Desk location unconfirmed',
  desktop_other_zone: 'Another zone detected',
  desktop_unqualified: 'Inconclusive desktop reading',
  fused_unconfirmed: 'Combined readings inconclusive',
  zone_conflict: 'Conflicting locations',
}
const outcomes = {pending: 'Pending', accepted: 'Accepted', skipped: 'Skipped', unconfirmed: 'Unconfirmed'}
const reasons = {
  processing: 'Processing', accepted_or_unchanged: 'Accepted or unchanged', guard_or_bridge: 'Guard or bridge',
  non_authoritative_source: 'Source had no authority', no_palette: 'No palette', no_desk_media: 'No Desk media mode',
  activity_mismatch: 'Activity mismatch', foreground_mismatch: 'Foreground mismatch',
  gradient_not_admitted: 'Gradient not admitted', protected: 'Protected', interrupted: 'Interrupted',
}

/** @param {Record<string,string>} labels @param {unknown} value */
function label(labels, value) {
  return typeof value === 'string' && Object.hasOwn(labels, value) ? labels[value] : 'Unknown'
}

// Physical evidence belongs to the sample, independent of the screen frame.
function deskStatus(desk) {
  if (desk?.qualified === true) {
    return desk.mode == null ? 'Qualified · No media mode' : label(modes, desk.mode) + ' · Qualified'
  }
  if (desk?.qualified === false) {
    const reason = label(deskReasons, desk.reason)
    return reason === 'Unknown' ? 'Not qualified' : 'Not qualified · ' + reason
  }
  return desk?.qualified === null && desk.reason === 'presence_unavailable' ? 'Presence unavailable' : 'Unknown'
}

function age(signal) {
  return Number.isFinite(signal?.age_s) && signal.age_s >= 0 ? signal.age_s : null
}

function freshness(signal, fresh) {
  if (age(signal) === null) return 'No reading'
  return (fresh ? 'Fresh at capture' : 'Stale or unavailable') + ' · ' + signal.age_s + 's old'
}

/** @returns {string[]} */
function colors(values, minimum) {
  return Array.isArray(values) && values.length >= minimum && values.length <= 5 &&
    values.every(value => typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value)) ? values : []
}

function lamp(name, reading) {
  if (typeof reading?.on !== 'boolean') return {name, level:'Unknown', detail:''}
  const {on, brightness, ct} = reading
  const level = Number.isFinite(brightness) && brightness >= 0 && brightness <= 100
    ? brightness + '%' : 'Level unknown'
  const white = Number.isInteger(ct) && ct >= 153 && ct <= 500 &&
    !(name === 'Gradient' && reading.effect === 'fire')
  const detail = !on ? '' : white ? Math.round(1_000_000 / ct) + ' K'
    : name === 'Gradient' ? '' : colors(reading.points, 1)[0] ?? ''
  return {name, level:(on ? 'On' : 'Off') + ' · ' + level, detail}
}

/** @param {Instant} cursor */
export function deskTime(cursor) {
  return new Date(cursor.at).toISOString().slice(0, -1) + String(cursor.subMillisecondMicros).padStart(3, '0') + 'Z'
}

function utc(value) {
  return typeof value === 'string' && /(?:Z|\+00:00)$/.test(value) ? journalInstant(value) : null
}

/** @param {any} data @param {Instant} cursor */
export function deskReading(data, cursor) {
  if (data?.at !== deskTime(cursor)) throw Error()
  if (data.sample === null) return null
  const {captured_at, room, desk, desktop, screen, hue} = data.sample
  const captured = utc(captured_at)
  if (!captured || journalLocalDate(captured.at) !== journalLocalDate(cursor.at)) throw Error()
  const delay = (cursor.at - captured.at) * 1000 + cursor.subMillisecondMicros - captured.subMillisecondMicros
  if (delay < 0 || delay > 12_000_000) throw Error()

  const observed = utc(hue?.observed_at)
  const bridge = hue?.fresh === true && age(hue) !== null && observed && compareJournalInstants(observed, captured) <= 0
  const frame = screen?.fresh === true && age(screen) !== null
  const pc = desktop?.fresh === true && age(desktop) !== null
  const game = pc && desktop.foreground === 'game' ? label(games, desktop.game) : 'Unknown'
  const gradient = bridge ? hue.gradient : null
  const fire = gradient?.on === true && gradient.effect === 'fire'
  // Match the Desk Monitor. The physical top is the last Hue point.
  const points = gradient?.on === true && !fire && gradient.ct == null ? colors(gradient.points, 1).slice().reverse() : []
  return {
    time: exactTime(captured),
    offset: delay === 0 ? 'At selection' : (delay < 1000 ? '<0.001' : String(+(delay / 1e6).toFixed(3))) + 's before selection',
    room: label(modes, room?.mode) + ' · ' + label(sources, room?.source),
    desk: deskStatus(desk),
    desktop: pc ? (game === 'Unknown' ? label(foregrounds, desktop.foreground) : game) +
      ' · Committed ' + label(modes, desktop.committed) + (desktop.pending ? ' · Pending ' + label(modes, desktop.pending) : '')
      : freshness(desktop, false),
    frame: freshness(screen, frame),
    decision: frame ? label(outcomes, screen.outcome) + ' · ' + label(reasons, screen.reason) : '',
    activity: frame ? label(modes, screen.activity) + ' frame · Target ' + label(modes, screen.target) : '',
    hue: freshness(hue, bridge),
    observed: bridge ? exactTime(observed) : '',
    lamps: ['Shade', 'Glass', 'Gradient'].map(name => lamp(name, bridge ? hue[name.toLowerCase()] : null)),
    palettes: [
      {name: 'Screen frame', colors: frame ? colors(screen.swatches, 2) : [], empty: 'No fresh colors recorded'},
      {name: 'Hue gradient', colors: points, empty: gradient?.on === false ? 'Off'
        : fire ? 'Native Fire' : gradient?.on === true && gradient.ct != null ? 'White light' : 'No fresh colors recorded'},
    ],
  }
}
