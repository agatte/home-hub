// Offline NOAA cache readers. No clock assumptions. Wind bearing is FROM, clockwise from true north.
const maxLines = 20000
const firstTime = Date.UTC(1900, 0, 1)
const endTime = Date.UTC(2100, 0, 1)
const air = ['station_id', 'latitude', 'longitude', 'wind_dir_degrees', 'wind_speed_kt', 'temp_c', 'observation_time']
const water = ['#STN', 'LAT', 'LON', 'WDIR', 'WSPD', 'WTMP', 'YYYY', 'MM', 'DD', 'hh', 'mm']

// NOAA uses one physical line per report. Reject malformed rows without shifting later columns.
function csv(line) {
  const fields = []
  const field = /(?:"((?:[^"]|"")*)"|([^",]*))(,|$)/y
  while (fields.length < 96) {
    const token = field.exec(line)
    if (!token) return null
    fields.push((token[1] ?? token[2]).replaceAll('""', '"').trim())
    if (!token[3]) return fields
  }
  return null
}

function utc(value) {
  const match = /^((?:19|20)\d\d-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,3}))?Z$/.exec(value)
  if (!match) return NaN
  const iso = match[1] + '.' + (match[2] ?? '').padEnd(3, '0') + 'Z'
  const time = Date.parse(iso)
  return Number.isFinite(time) && new Date(time).toISOString() === iso ? time : NaN
}

function number(field) {
  if (field === '' || field === 'MM') return null
  return /^[+-]?\d{1,4}(?:\.\d{1,9})?$/.test(field) ? Number(field) : NaN
}

function coords(lat, lon) {
  return Number.isFinite(lat) && Math.abs(lat) <= 90 && Number.isFinite(lon) && Math.abs(lon) <= 180
}

function valid(row) {
  if (!row || (row.kind !== 'air' && row.kind !== 'water')) return false
  const { kind, id, lat, lon, time, dir, speed, temp } = row
  const airport = kind === 'air'
  return typeof id === 'string' && (airport ? /^[A-Z0-9]{4}$/ : /^[A-Z0-9]{4,5}$/).test(id)
    && coords(lat, lon) && Number.isInteger(time) && time >= firstTime && time < endTime
    && (speed !== null || temp !== null)
    && (speed === null || (Number.isFinite(speed) && speed >= 0 && speed <= 120))
    && (dir === null || (Number.isFinite(dir) && dir >= 0 && dir <= 360))
    && (temp === null || (Number.isFinite(temp) && (airport ? temp >= -95 && temp <= 65 : temp >= -5 && temp <= 50)))
}

// NOAA AWC metars.cache.csv (decompressed) or NDBC latest_obs.txt. Temperatures in C, speeds in m/s.
export function parseReports(text) {
  if (typeof text !== 'string' || text.length > 4 * 1024 * 1024) return []
  const lines = text.replace(/^\uFEFF/, '').split(/\r?\n/, maxLines + 1)
  if (lines.length > maxLines) return []
  const start = lines.findIndex(line => line.trim() !== '')
  if (start < 0 || lines[start].length > 4096) return []
  const marine = /^\s*#STN\s/.test(lines[start])
  const fields = marine ? water : air
  const read = marine ? line => line.trim().split(/\s+/) : csv
  const header = read(lines[start])
  if (!header || header.length > 96) return []
  const ix = fields.map(name => header.indexOf(name))
  if (ix.some((i, n) => i < 0 || header.lastIndexOf(fields[n]) !== i)) return []
  const latest = new Map()
  for (const line of lines.slice(start + 1)) {
    if (!line || line.length > 4096 || /[\x00-\x08\x0b-\x1f\x7f]/.test(line)) continue
    const cells = read(line)
    if (marine && cells[0] === '#text' && cells.length !== header.length) return []
    if (!cells || cells.length !== header.length) continue
    const [id, y, x, d, s, t, date, month, day, hour, minute] = ix.map(i => cells[i])
    if (marine && id === '#text') {
      if (d !== 'degT' || s !== 'm/s' || t !== 'degC') return []
      continue
    }
    const stamp = marine ? date + '-' + month + '-' + day + 'T' + hour + ':' + minute + ':00Z' : date
    const speed = number(s)
    const dir = !marine && d === 'VRB' ? null : number(d)
    const row = { kind: marine ? 'water' : 'air', id, lat: number(y), lon: number(x), time: utc(stamp),
      dir, speed: speed === null || marine ? speed : speed * 1852 / 3600, temp: number(t) }
    if (!valid(row) || latest.get(id)?.time >= row.time) continue
    // AWC zero conflates variable direction and calm. 360 is a known northerly wind.
    if (!row.speed || (!marine && !dir)) row.dir = null
    latest.set(id, row)
  }
  return [...latest.values()]
}

export function nearest(reports, lat, lon) {
  if (!coords(lat, lon) || !Array.isArray(reports) || reports.length > maxLines) return null
  const rad = Math.PI / 180
  let best = null
  for (const row of reports) {
    if (!Number.isFinite(row?.lat) || Math.abs(row.lat - lat) > 1.35 || !valid(row)) continue
    const a = Math.sin((row.lat - lat) * rad / 2) ** 2
      + Math.cos(lat * rad) * Math.cos(row.lat * rad) * Math.sin((row.lon - lon) * rad / 2) ** 2
    const km = 12742 * Math.asin(Math.sqrt(Math.min(1, a)))
    if (km > 150 || (best && (km > best.km || (km === best.km && row.time <= best.time)))) continue
    const { kind, id, time, dir, speed, temp } = row
    best = { kind, id, lat: row.lat, lon: row.lon, time, dir, speed, temp, km }
  }
  return best
}
