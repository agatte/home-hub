import { encode, decode } from './code.js'
import { pass } from './orbit.js'
import { nearest } from './earth.js'

export const channels = {
  orbit: { title: 'Orbit', label: 'Space station', issue: '01' },
  station: { title: 'Radio', label: 'Weather radio', issue: '02' },
  air: { title: 'Air', label: 'Airport weather', issue: '03' },
  water: { title: 'Sea', label: 'Coastal & lake weather', issue: '04' },
  rail: { title: 'Rail', label: 'Crossing rhythm', issue: '05' },
  sun: { title: 'Sky', label: 'Space weather', issue: '06' }
}

export const bookLimit = 500
const collate = new Intl.Collator('en', { sensitivity: 'base' })
const month = new Intl.DateTimeFormat('en-US',{timeZone:'UTC',month:'short',day:'numeric',year:'numeric'})
export const calendar = iso => iso !== '' && iso != null ? month.format(new Date(iso)) : ''
export const timestamp = time => calendar(time) + ' · ' + new Date(time).toISOString().slice(11,16) + ' UTC'
export const direction = n => ['N','NE','E','SE','S','SW','W','NW'][Math.round(n / 45) % 8]
export const miles = km => Math.round(km * .621371)
const mi = km => (km < .805 ? '<1' : miles(km)) + ' mi'
export const norm = s => s.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '')
  .replace(/[’ʻ'\x60.-]/g,'').replace(/[^a-z0-9]+/g,' ').trim()
  .replace(/\bsaint\b/g, 'st').replace(/\bmount\b/g, 'mt').replace(/\bfort\b/g, 'ft')

function stationDistance([,,,,a,b],lat,lon) {
  const k = Math.PI / 180
  const d = Math.sin((a / 1000 - lat) * k / 2) ** 2
    + Math.cos(lat * k) * Math.cos(a / 1000 * k) * Math.sin((b / 1000 - lon) * k / 2) ** 2
  return 12742 * Math.asin(Math.sqrt(Math.min(1,d)))
}

// A state is a separate entry. No implied visit to the capital.
export function atlas(db) {
  const lookup = new Map()
  const calls = new Map(db.radio.map(row => [row[0], row]))
  const states = Object.entries(db.states).map(([ab,s]) => ({...s,ab,site:s.fips * 100000}))
  states.sort((a,b) => collate.compare(a.name,b.name))
  const byNumber = new Map(states.map(s => [s.fips,s]))
  for (const [site,name,lat,lon,x,y] of db.places) {
    const state = byNumber.get(Math.floor(site / 100000))
    const label = name + ', ' + state.ab
    lookup.set(site, {site,name,label,lat:lat/1000,lon:lon/1000,x,y,state,key:norm(name)})
  }
  for (const s of states) {
    const { lat, lon, x, y, name } = lookup.get(s.capital)
    lookup.set(s.site, {site:s.site,state:s,region:true,reference:name,lat,lon,x,y,
      name:s.name,label:s.name,key:norm(s.name)})
  }
  const places = [...lookup.values()]
  const get = id => lookup.get(id)
  const abbrev = new Map(states.map(s => [s.ab.toLowerCase(),s.ab]))
  const full = new Map(states.map(s => [norm(s.name),s.ab]))
  function search(input, ab = '') {
    if (typeof input !== 'string' || input.length > 96) return []
    let q = norm(input)
    if (!q && !ab) return states.map(s => get(s.site))
    const suffix = q.slice(q.lastIndexOf(' ') + 1)
    if ((!ab || ab === suffix.toUpperCase()) && suffix !== q && abbrev.has(suffix) && !full.has(q)) {
      ab = abbrev.get(suffix)
      q = q.slice(0, -suffix.length - 1)
    } else if (input.includes(',')) {
      const name = norm(input.split(',').pop())
      if (full.has(name) && (!ab || ab === full.get(name))) {
        ab = full.get(name)
        q = q.slice(0,-name.length-1)
      }
    }
    // A city/state query names the place even when the state shares its name.
    if (q === 'nyc' || q === 'new york city') {
      if (ab && ab !== 'NY') return []
      ab = 'NY'
      q = 'new york'
    }
    const matches = []
    for (const p of places) {
      if (ab && p.state.ab !== ab) continue
      let n = 0
      if (p.region && (q === p.key || q === p.state.ab.toLowerCase() || !q)) n = 50
      else if (p.key === q) n = ab ? 55 : 45
      else if (p.key.startsWith(q)) n = p.region ? 34 : 27
      else if (p.key.includes(' ' + q)) n = 22
      else if (p.key.includes(q)) n = 10
      else continue
      if (!p.region && p.state.capital === p.site) n += 3
      matches.push({ n, p })
    }
    return matches.sort((a,b) => b.n - a.n || collate.compare(a.p.label,b.p.label)).map(m => m.p)
  }
  function radioAt(p) {
    let best = Infinity, row
    for (const item of db.radio) {
      const distance = stationDistance(item, p.lat, p.lon)
      if (distance < best) { best = distance; row = item }
    }
    return { id:row[0], channel:row[3] }
  }
  function verify(r) {
    if (!r || !get(r.site) || (r.kind === 'station' && calls.get(r.id)?.[3] !== r.channel)) {
      throw new Error('The place or station isn’t in this edition.')
    }
    return r
  }
  function receive(code) { return verify(decode(code)) }
  // Imports replace tables, not rows. Keep a shallow view of the original
  // four tables so the story can never copy a visitor's weather or sky.
  const original = { air:db.air, water:db.water, orbit:db.orbit, sky:db.sky }
  function readingAt(data, site, kind, date, beats) {
    const p = get(site)
    if (!p || !Object.hasOwn(channels,kind)) throw new Error('Choose a place and a channel.')
    let reading
    if (kind === 'station') reading = radioAt(p)
    if (kind === 'orbit') reading = pass(data.orbit,p.lat,p.lon)
    if (kind === 'sun') reading = field(data.sky)
    if (kind === 'air' || kind === 'water') reading = nearest(data[kind],p.lat,p.lon)
    if (kind === 'rail') reading = {tapped:!!beats, beats:beats || '--.-'}
    if (!reading) return null
    return receive(encode({...reading,site,date,kind}))
  }
  const tune = (site, kind, date = '', beats = '') => readingAt(db,site,kind,date,beats)
  const example = (site, kind) => readingAt(original,site,kind,'','')
  return { states, places, calls, get, search, tune, example, receive, verify, db }
}

// Last complete run of eight consecutive, unflagged one-minute samples.
export function field(rows) {
  if (!Array.isArray(rows) || rows.length > 2000) return null
  let result = null, last = -1, sat = 0
  const values = []
  for (const s of rows) {
    if (!s || !Number.isInteger(s.satellite) || s.satellite < 1 || s.satellite > 63
      || !Number.isFinite(s.total) || s.total <= .05 || s.total > 819 || s.arcjet_flag !== false
      || typeof s.time_tag !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:00Z$/.test(s.time_tag)) {
      values.length = 0
      continue
    }
    const time = Date.parse(s.time_tag)
    if (!Number.isFinite(time) || new Date(time).toISOString().slice(0,19) !== s.time_tag.slice(0,19)) return null
    if (sat !== s.satellite || time !== last + 60000) values.length = 0
    sat = s.satellite
    last = time
    values.push(s.total)
    if (values.length > 8) values.shift()
    if (values.length < 8 || (result && result.time >= time)) continue
    const min = Math.min(...values), span = Math.max(...values) - min
    const trace = values.map(v => span ? Math.round(31 * (v - min) / span) : 16)
    result = { satellite:sat, time, total:s.total, trace }
  }
  return result
}

export function details(index, r) {
  const p = index.get(r.site)
  const source = p.region ? 'Using ' + p.reference + ' as the state reference. ' : ''
  if (r.kind === 'station') {
    const row = index.calls.get(r.id)
    return {
      title: r.id + '  ·  ' + (162.4 + r.channel * .025).toFixed(3) + ' MHz',
      line: row[1] + ', ' + row[2] + '  ·  ' + mi(stationDistance(row,p.lat,p.lon)) + ' away',
      note: source + 'NOAA transmitter directory. Terrain and station status affect reception.'
    }
  }
  if (r.kind === 'rail') {
    return {
      title: r.beats.split('').map(b => b === '-' ? '━' : '•').join(' '),
      line: r.tapped ? 'Tapped rhythm' : 'U.S. crossing pattern',
      note: r.tapped ? 'A rhythm entered on the brass key. No sound was recorded.' :
        'Two long, one short, one long. Hold the brass key to tap your own.'
    }
  }
  if (r.kind === 'orbit') {
    return {
      title:'ISS  ·  ' + r.elevation.toFixed(1) + '° ' + direction(r.azimuth) + '  ·  ' + mi(r.range),
      line:timestamp(r.time),
      note:source + 'Highest one-minute sample in the orbital track. Visibility and radio reception depend on conditions.'
    }
  }
  if (r.kind === 'sun') {
    return {
      title:'GOES-' + r.satellite + '  ·  ' + r.total.toFixed(1) + ' nT',
      line:timestamp(r.time),
      note:'The line follows eight minutes of magnetometer readings at the satellite. This channel is global.'
    }
  }
  const speed = r.speed === null ? '' : (r.dir === null ? '' : direction(r.dir) + ' ') + Math.round(r.speed * 2.23694) + ' mph'
  const temp = r.temp === null ? '' : (r.kind === 'water' ? 'Water ' : '') + Math.round(32 + r.temp * 1.8) + '°F'
  return {
    title:[r.id,temp,speed].filter(Boolean).join('  ·  '),
    line:timestamp(r.time),
    note:source + (r.kind === 'water' ? 'Marine' : 'Airport') + ' weather station ' + mi(r.km) + ' away. ' +
      (speed && r.dir !== null ? 'Wind comes from ' + direction(r.dir) + '.' : speed ? '' : 'No wind reading.')
  }
}

export function totals(records, index) {
  const states = new Set(), places = new Set()
  let dc = false
  for (const r of records) {
    const p = index.get(r.site)
    if (p.state.ab === 'DC') dc = true
    else states.add(p.state.ab)
    if (!p.region) places.add(r.site)
  }
  return { states:states.size, places:places.size, dc, count:records.length }
}

export function byJourney(records) {
  // A stable sort keeps same-day and undated stops in the order they were entered.
  return records.slice().sort((a,b) => (a.date || 'z').localeCompare(b.date || 'z','en'))
}

// A journey can be re-sorted and re-read from a different copy. Only
// removal or replacement invalidates keepsakes made from the old book.
export function lostCards(previous, next) {
  const ids = new Set(next.map(encode))
  return previous.some(r => !ids.has(encode(r)))
}

export function addRecords(records, incoming) {
  const marks = new Map(records.map(r => [encode(r),r]))
  for (const r of incoming) marks.set(encode(r),r)
  if (marks.size > bookLimit) throw new Error('This would take the book past 500 cards. Save it and open a fresh tab for another volume.')
  return [...marks.values()]
}

export function saveBook(records) {
  return JSON.stringify({ edition:'Night Mail LP1', cards:records.map(encode) })
}

export function openBook(index, raw) {
  const fail = () => { throw new Error('Choose a Night Mail travel book with up to 500 valid cards.') }
  if (typeof raw !== 'string' || raw.length > 48000) fail()
  let value
  try { value = JSON.parse(raw) } catch { fail() }
  if (!value || Object.keys(value).length !== 2 || value.edition !== 'Night Mail LP1'
    || !Array.isArray(value.cards) || !value.cards.length || value.cards.length > bookLimit) fail()
  return addRecords([], value.cards.map(code => index.receive(code)))
}
