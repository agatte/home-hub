// Read-only presentation of a bounded event-log sample, not presence evidence.
export const JOURNAL_DAYS = 7
export const JOURNAL_LIMIT = 50
export const JOURNAL_ZONE = 'America/Indiana/Indianapolis'
export const JOURNAL_FEEDS = [
  { kind: 'activity', label: 'Activity', path: '/api/events/activity?days=7&limit=50&offset=0' },
  { kind: 'lights', label: 'Lighting', path: '/api/events/lights?days=7&limit=50&offset=0' },
  { kind: 'sonos', label: 'Music', path: '/api/events/sonos?days=7&limit=50&offset=0' },
]
/** @type {Readonly<Record<string, [string,string]>>} */
const modes = { general:['General','neutral'],working:['Working','focus'],gaming:['Gaming','play'],watching:['Watching','cinema'],cooking:['Cooking','warm'],relax:['Relaxing','calm'],social:['Social','social'] }
/** @type {Readonly<Record<string,string>>} */
const activitySources = {manual:'Manual mode change',automation:'Automation',pc_agent:'PC agent',ambient:'Ambient signal'}
/** @type {Readonly<Record<string,string>>} */
const lightSources = {ws:'Dashboard request',rest:'API request',scene:'Scene',automation:'Automation',all_lights:'All-lights request'}
/** @type {Readonly<Record<string,string>>} */
const musicSources = {manual:'Manual request',auto:'Automation',suggestion_accepted:'Accepted suggestion'}
/** @type {Readonly<Record<string,string>>} */
const musicTypes = {play:'Play',pause:'Pause',skip:'Skip',volume:'Volume adjustment',auto_play:'Automatic play',owned_retained:'Playback retained',suggestion:'Music suggestion'}
/** @param {unknown} value */
function timestamp(value) {
  if(typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)?$/.test(value)) return null
  const ms=Date.parse(/(?:Z|[+-]\d\d:\d\d)$/.test(value)?value:value+'Z')
  return Number.isFinite(ms)?ms:null
}
/** @param {number|Date} value */
export function journalLocalDate(value) {
  const parts=new Intl.DateTimeFormat('en-US',{timeZone:JOURNAL_ZONE,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(value)
  const get=(/** @type {string} */ key)=>parts.find(p=>p.type===key)?.value
  return get('year')+'-'+get('month')+'-'+get('day')
}
/** @param {Date} [now] */
export function journalYesterday(now = new Date()) {
  // Subtract one calendar date, not 24 local hours across DST.
  const date=new Date(journalLocalDate(now)+'T12:00:00Z')
  date.setUTCDate(date.getUTCDate()-1)
  return date.toISOString().slice(0,10)
}
/** @param {number} ms */
export function journalMomentTime(ms) {
  return new Intl.DateTimeFormat('en-US',{timeZone:JOURNAL_ZONE,hour:'numeric',minute:'2-digit'}).format(ms)
}
/** @param {string} iso */
export function journalDateLabel(iso) {
  return new Intl.DateTimeFormat('en-US',{timeZone:'UTC',weekday:'long',month:'long',day:'numeric',year:'numeric'}).format(new Date(iso+'T12:00:00Z'))
}
/** @param {unknown} value */
function safeLabel(value) { return typeof value==='string' ? value.trim().slice(0,200) : '' }
/** @param {Readonly<Record<string,string>>} labels @param {unknown} value */
function sourceLabel(labels,value) {return typeof value==='string' && Object.hasOwn(labels,value)?labels[value]:'Source not reported or unrecognized'}
/** @typedef {{key:string,kind:string,at:number,date:string,title:string,detail:string,source:string,palette:string,manual:boolean,automatic:boolean}} Moment */
/** @param {string} kind @param {unknown} body @returns {{total:number,received:number,items:Moment[]}|null} */
export function parseJournalFeed(kind,body) {
  if(!body || typeof body!=='object' || Array.isArray(body))return null
  const page=/** @type {Record<string,any>} */(body)
  if(!Number.isSafeInteger(page.total)||page.total<0||!Array.isArray(page.events)||page.events.length>JOURNAL_LIMIT||page.events.length>page.total)return null
  /** @type {Moment[]} */ const items=[]
  const ids=new Set()
  for(const row of page.events){
    if(!row||typeof row!=='object'||Array.isArray(row)||!Number.isSafeInteger(row.id)||row.id<0||ids.has(row.id))return null
    ids.add(row.id)
    const at=timestamp(row.timestamp)
    if(at===null)return null
    let title='',detail='',source='',palette='neutral',manual=false,automatic=false
    if(kind==='activity'){
      if(typeof row.mode!=='string')return null
      if(!Object.hasOwn(modes,row.mode))continue
      const [name,color]=modes[row.mode]
      title=name+' mode recorded';palette=color
      if(typeof row.previous_mode==='string'&&Object.hasOwn(modes,row.previous_mode)&&row.previous_mode!==row.mode)detail='From '+modes[row.previous_mode][0]
      source=sourceLabel(activitySources,row.source);manual=row.source==='manual';automatic=row.source==='automation'
    }else if(kind==='lights'){
      if(typeof row.light_id!=='string')return null
      title=safeLabel(row.light_name)||'Light '+safeLabel(row.light_id)
      detail='Adjustment recorded';source=sourceLabel(lightSources,row.trigger);palette='warm';automatic=row.trigger==='automation'
      // Request transport is not proof of an owner or a physical change.
    }else if(kind==='sonos'){
      if(typeof row.event_type!=='string')return null
      if(!Object.hasOwn(musicTypes,row.event_type))continue
      title=musicTypes[row.event_type]+' recorded';detail=safeLabel(row.favorite_title);source=sourceLabel(musicSources,row.triggered_by);palette='cinema';manual=row.triggered_by==='manual';automatic=row.triggered_by==='auto'
    }else return null
    items.push({key:kind+':'+row.id,kind,at,date:journalLocalDate(at),title,detail,source,palette,manual,automatic})
  }
  return {total:page.total,received:page.events.length,items}
}
/** @param {Array<{kind:string,report:ReturnType<typeof parseJournalFeed>}>} feeds @param {string} date @param {string} [filter] */
export function journalDayMoments(feeds,date,filter='all') {
  const items=feeds.flatMap(feed=>feed.report?.items??[]).filter(item=>item.date===date)
  items.sort((a,b)=>b.at-a.at||a.key.localeCompare(b.key))
  return {items:items.filter(item=>filter==='all'||item.kind===filter),counts:{activity:items.filter(x=>x.kind==='activity').length,lights:items.filter(x=>x.kind==='lights').length,sonos:items.filter(x=>x.kind==='sonos').length},manual:items.filter(x=>x.manual).length,automatic:items.filter(x=>x.automatic).length,unavailable:feeds.filter(x=>!x.report).length,limited:feeds.some(x=>x.report&&x.report.received<x.report.total)}
}
