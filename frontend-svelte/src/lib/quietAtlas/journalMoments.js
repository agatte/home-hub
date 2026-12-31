import { requestDetail } from '../requestErrors.js'
import { parseEventTimestamp } from './eventTimestamp.js'

export const JOURNAL_DAYS = 7
export const JOURNAL_LIMIT = 200
export const JOURNAL_MAX_PAGES = 6
const UTC_DAY_MS = 86_400_000
export const JOURNAL_ZONE = 'America/Indiana/Indianapolis'
export const JOURNAL_FEEDS = [
  { kind: 'activity', label: 'Activity' },
  { kind: 'lights', label: 'Lighting' },
  { kind: 'sonos', label: 'Music' },
]
/** @type {Readonly<Record<string, [string,string]>>} */
const modes = { general:['General','neutral'],working:['Working','focus'],gaming:['Gaming','play'],watching:['Watching','cinema'],cooking:['Cooking','warm'],relax:['Relaxing','calm'],social:['Social','social'] }
/** @type {Readonly<Record<string,string>>} */
const activitySources = {manual:'Manual',automation:'Automation',pc_agent:'PC agent',ambient:'Ambient signal',process:'Process detection'}
/** @type {Readonly<Record<string,string>>} */
const lightSources = {
  ws:'Dashboard request',rest:'API request',scene:'Scene',automation:'Automation',all_lights:'All-lights request',
  brightness_suggestion_accept:'Accepted brightness suggestion',screen_sync:'ScreenSync color',
  screen_sync_daylight:'ScreenSync daylight',rust_brightness_sync:'ScreenSync brightness (Rust)',
}
/** @type {Readonly<Record<string,string>>} */
const musicSources = {manual:'Manual request',auto:'Automation',suggestion_accepted:'Accepted suggestion'}
/** @type {Readonly<Record<string,string>>} */
const musicTypes = {play:'Play',pause:'Pause',skip:'Skip',volume:'Volume adjustment',auto_play:'Automatic play',owned_retained:'Playback retained',suggestion:'Music suggestion'}
const dateFormat = new Intl.DateTimeFormat('en-US',{timeZone:JOURNAL_ZONE,year:'numeric',month:'2-digit',day:'2-digit'})
const timeFormat = new Intl.DateTimeFormat('en-US',{
  timeZone:JOURNAL_ZONE,hour:'numeric',minute:'2-digit',timeZoneName:'short',
})
/** @param {number|Date} value */
export function journalLocalDate(value) {
  const parts=dateFormat.formatToParts(value)
  const get=(/** @type {string} */ key)=>parts.find(p=>p.type===key)?.value
  return get('year')+'-'+get('month')+'-'+get('day')
}

/** @param {string} date @param {number} days */
export function shiftJournalDate(date, days) {
  const calendar = new Date(date + 'T12:00:00Z')
  calendar.setUTCDate(calendar.getUTCDate() + days)
  return calendar.toISOString().slice(0, 10)
}

/** @param {string} date */
function journalMidnight(date) {
  // Indianapolis midnight falls between these two UTC midnights. Search
  // for the date change using the same timezone as row grouping.
  let low = Date.parse(date + 'T00:00:00Z')
  let high = low + UTC_DAY_MS
  while (high - low > 1) {
    const middle = Math.floor((high + low) / 2)
    if (journalLocalDate(middle) < date) low = middle
    else high = middle
  }
  return high
}

/** @param {string} date */
export function journalDayBounds(date) {
  return { start: journalMidnight(date), end: journalMidnight(shiftJournalDate(date, 1)) }
}
/** @param {Date} [now] */
export function journalYesterday(now = new Date()) {
  return shiftJournalDate(journalLocalDate(now), -1)
}
/** @param {number} ms */
export function journalMomentTime(ms) {
  return timeFormat.format(ms)
}
/** @param {string} iso */
export function journalDateLabel(iso) {
  return new Intl.DateTimeFormat('en-US',{timeZone:'UTC',weekday:'long',month:'long',day:'numeric',year:'numeric'}).format(new Date(iso+'T12:00:00Z'))
}
/** @param {unknown} value */
function safeLabel(value) { return typeof value==='string' ? value.trim().slice(0,200) : '' }
/** @param {Readonly<Record<string,string>>} labels @param {unknown} value */
function sourceLabel(labels,value) {return typeof value==='string' && Object.hasOwn(labels,value)?labels[value]:'Source not reported or unrecognized'}

/** @param {unknown} value */
function activitySource(value) {
  if (typeof value === 'string') {
    // Request tags may contain client addresses or arbitrary header values.
    if (value === 'guest') return 'Guest request tag'
    if (value === 'physical_context_relax') return 'Automatic Relax'
    if (value === 'gameday:auto' || value === 'gameday:auto:pregame') return 'Game Day schedule'
    if (value === 'gameday:auto:synthetic:pregame') return 'Game Day test'
    if (value.startsWith('api:')) return 'API request'
    if (value.startsWith('alexa:')) return 'Alexa request tag'
    if (value.startsWith('ios_shortcut:')) return 'iOS Shortcut request tag'
  }
  return sourceLabel(activitySources,value)
}

/** @param {string} value */
function modeLabel(value) {
  if (Object.hasOwn(modes, value)) return modes[value][0]
  if (value === 'sleeping') return 'Sleeping'
  if (value === 'idle') return 'Inactive'
  if (value === 'away') return 'Away'
  if (value === 'gameday') return 'Game Day'
  if (value === 'pregameday') return 'Pre-game'
  return 'Unknown (' + safeLabel(value) + ')'
}

const lightFields = [
  ['bri', 'Brightness (0–254)'], ['hue', 'Hue (0–65535)'],
  ['sat', 'Saturation (0–254)'], ['ct', 'Color temperature (mirek)'],
]
/** @param {unknown} value */
function lightValue(value) { return typeof value === 'number' && Number.isSafeInteger(value) ? value : null }

/** @typedef {{label:string,before:number|null,after:number|null}} LightField */
/** @typedef {{at:number,subMillisecondMicros:number}} JournalInstant */
/** @typedef {JournalInstant & {id:number}} JournalRow */
/** @typedef {JournalInstant & {key:string,kind:string,date:string,title:string,detail:string,source:string,palette:string,lightId?:string,settings?:LightField[]}} Moment */
/** @param {JournalInstant} a @param {JournalInstant} b */
export function compareJournalInstants(a, b) {
  return a.at - b.at || a.subMillisecondMicros - b.subMillisecondMicros
}

/** @param {unknown} timestamp */
export function journalInstant(timestamp) {
  const at=parseEventTimestamp(timestamp)
  if(typeof timestamp !== 'string' || at===null)return null
  // Keep Python's remaining fractional digits separate from Date's milliseconds.
  const subMillisecondMicros = Number((timestamp.match(/\.\d{3}(\d{1,3})/)?.[1] ?? '').padEnd(3, '0'))
  return { at, subMillisecondMicros }
}

/** @param {string} kind @param {unknown} body */
export function parseJournalFeed(kind,body) {
  if(!body || typeof body!=='object' || Array.isArray(body))return null
  const page=/** @type {Record<string,any>} */(body)
  if(!Number.isSafeInteger(page.total)||page.total<0||!Array.isArray(page.events)||page.events.length>JOURNAL_LIMIT||page.events.length>page.total)return null
  /** @type {Moment[]} */ const items=[]
  /** @type {JournalRow[]} */ const rows=[]
  const ids=new Set()
  for(const row of page.events){
    if(!row||typeof row!=='object'||Array.isArray(row)||!Number.isSafeInteger(row.id)||row.id<0||ids.has(row.id))return null
    ids.add(row.id)
    const instant = journalInstant(row.timestamp)
    if (!instant) return null
    const { at, subMillisecondMicros } = instant
    rows.push({id:row.id,at,subMillisecondMicros})
    let title='',detail='',source='',palette='neutral'
    /** @type {LightField[]|undefined} */ let settings
    if(kind==='activity'){
      if(!safeLabel(row.mode))return null
      title='Recorded mode · '+modeLabel(row.mode)
      palette=Object.hasOwn(modes,row.mode)?modes[row.mode][1]:'neutral'
      detail=safeLabel(row.previous_mode) ? 'Previous recorded mode · '+modeLabel(row.previous_mode) : 'Previous mode not recorded'
      source=activitySource(row.source)
    }else if(kind==='lights'){
      if(!safeLabel(row.light_id))return null
      title=safeLabel(row.light_name)||'Light '+safeLabel(row.light_id)
      settings=lightFields.map(([field,label])=>({label,before:lightValue(row[field+'_before']),after:lightValue(row[field+'_after'])}))
        .filter(field=>field.before!==null||field.after!==null)
      detail=safeLabel(row.mode_at_time) ? 'Recorded mode at time · '+modeLabel(row.mode_at_time) : 'Mode at time not recorded'
      source=sourceLabel(lightSources,row.trigger);palette='warm'
      if(typeof row.trigger==='string'&&row.trigger.startsWith('celebration:'))source='Celebration'
      if(row.trigger==null||row.trigger==='')source='Trigger not reported'
      else if(source==='Source not reported or unrecognized')source='Unrecognized trigger'
    }else if(kind==='sonos'){
      if(typeof row.event_type!=='string')return null
      if(!Object.hasOwn(musicTypes,row.event_type))continue
      title=musicTypes[row.event_type]+' recorded'
      const level = row.volume
      const volume = Number.isInteger(level) && level >= 0 && level <= 100
        ? 'Recorded volume: ' + level + '%'
        : row.event_type === 'volume' ? 'Volume not recorded' : ''
      detail = [safeLabel(row.favorite_title), volume].filter(Boolean).join(' · ')
      source=sourceLabel(musicSources,row.triggered_by);palette='cinema'
    }else return null
    items.push({
      key:kind+':'+row.id,kind,at,subMillisecondMicros,date:journalLocalDate(at),
      title,detail,source,palette,settings,...(kind==='lights' ? {lightId:row.light_id} : {}),
    })
  }
  return {total:page.total,limit:page.limit,offset:page.offset,rows,items}
}

/** @typedef {{kind:string,coverage:'bounded'|'partial'|'unavailable',items:Moment[],recorded:number,issue?:string}} JournalReport */
/**
 * @param {(path:string) => Promise<unknown>} get
 * @param {string} kind
 * @param {{start:number,end:number}} bounds
 * @param {() => boolean} [current]
 * @param {() => number} [clock]
 * @returns {Promise<JournalReport>}
 */
export async function readJournalDay(get, kind, {start, end}, current = () => true, clock = Date.now) {
  const now = clock()
  /** @type {JournalReport} */
  const report = { kind, coverage: 'unavailable', items: [], recorded: 0 }
  if (end <= now - JOURNAL_DAYS * UTC_DAY_MS || start > now) return report

  const inDay = (/** @type {JournalInstant} */ row) => row.at >= start && row.at < end &&
    (row.at < now || (row.at === now && row.subMillisecondMicros === 0))
  const seen = new Set()
  /** @type {number|null} */
  let priorTotal = null
  /** @type {JournalRow|undefined} */
  let priorTail = undefined
  let tiedBoundary = false

  // Overlap one row to detect a shifted offset. Timestamps are the only
  // server sort key, so ties across pages remain uncertain even with overlap.
  for (let index = 0; index < JOURNAL_MAX_PAGES && current(); index++) {
    const offset = index * (JOURNAL_LIMIT - 1)
    let page
    try {
      page = parseJournalFeed(kind, await get(`/api/events/${kind}?days=${JOURNAL_DAYS}&limit=${JOURNAL_LIMIT}&offset=${offset}`))
    } catch (error) {
      report.issue = requestDetail(error, 'Couldn’t read these events. Refresh to check again.')
      return report
    }
    if (!current() || !page || page.offset !== offset || page.limit !== JOURNAL_LIMIT) return report

    const {rows, items, total} = page
    const first = rows[0]
    const tail = rows.at(-1)
    const overlaps = priorTail && first?.id === priorTail.id && compareJournalInstants(first, priorTail) === 0
    const unstable = rows.length !== Math.min(JOURNAL_LIMIT, Math.max(0, total - offset)) ||
      rows.some((row, i) => (i > 0 && compareJournalInstants(row, rows[i-1]) > 0) || (seen.has(row.id) && !(i === 0 && overlaps))) ||
      (priorTotal !== null && (!overlaps || total !== priorTotal))
    if (overlaps && rows[1] && compareJournalInstants(rows[1], first) === 0) tiedBoundary = true

    const dayRows = rows.filter(row => inDay(row) && !seen.has(row.id))
    const dayKeys = new Set(dayRows.map(row => kind + ':' + row.id))
    report.items.push(...items.filter(item => dayKeys.has(item.key)))
    report.recorded += dayRows.length
    rows.forEach(row => seen.add(row.id))
    report.coverage = 'partial'
    if (unstable) return report

    if ((tail && tail.at < start) || offset + rows.length >= total) {
      const rollingCutoff = clock() - JOURNAL_DAYS * UTC_DAY_MS
      if (!tiedBoundary && start >= rollingCutoff) report.coverage = 'bounded'
      return report
    }
    priorTotal = total
    priorTail = tail
  }
  return report
}
