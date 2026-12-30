// One UTC day of SSCWeb ISS GEO samples, inclusive of both endpoints.
// https://sscweb.gsfc.nasa.gov/WebServices/REST/  (locations/iss/.../geo/)
const minute = 60_000
const count = 1_441
const deg = Math.PI / 180
const schema = 'gov.nasa.gsfc.sscweb.schema.'

function unwrap(pair, tag) {
  return Array.isArray(pair) && pair.length === 2 && pair[0] === tag ? pair[1] : null
}

function list(pair, length = count) {
  const data = unwrap(pair, 'java.util.ArrayList')
  return Array.isArray(data) && data.length === length ? data : null
}

function utc(value) {
  const stamp = unwrap(value, 'javax.xml.datatype.XMLGregorianCalendar')
  if (typeof stamp !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00(?:\.000)?(?:Z|\+00:00)$/.test(stamp)) return NaN
  const ms = Date.parse(stamp)
  // Date.parse normalizes impossible dates like February 30.
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 19) === stamp.slice(0, 19) ? ms : NaN
}

function validTrack(track) {
  const { start, step, xyz } = track ?? {}
  if (!Number.isSafeInteger(start) || start % minute || start < Date.UTC(1998, 10, 20) ||
      !Number.isFinite(new Date(start + (count - 1) * minute).getTime()) ||
      step !== minute || !Array.isArray(xyz) || xyz.length !== count) return false

  // Broad ISS-only sanity limits in km, also for directly bundled tracks.
  for (let i = 0; i < count; i++) {
    const row = xyz[i]
    if (!Array.isArray(row) || row.length !== 3) return false
    const [x, y, z] = row
    if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) return false
    const r = Math.hypot(x, y, z)
    if (r < 6600 || r > 7000 || Math.abs(z) > 0.8 * r) return false
    if (i) {
      const prev = xyz[i - 1]
      const chord = Math.hypot(x - prev[0], y - prev[1], z - prev[2])
      if (chord < 410 || chord > 470) return false
    }
  }
  return true
}

// Returns null for partial, ambiguous, malformed or non-ISS data. The caller
// must also match start to its requested UTC window before presenting it.
export function parseOrbit(obj) {
  const response = unwrap(obj, schema + 'Response')
  const result = unwrap(response?.Result, schema + 'DataResult')
  if (result?.StatusCode !== 'SUCCESS' || result.StatusSubCode !== 'SUCCESS') return null
  const sat = unwrap(list(result.Data, 1)?.[0], schema + 'SatelliteData')
  if (sat?.Id !== 'iss') return null
  const geo = unwrap(list(sat.Coordinates, 1)?.[0], schema + 'CoordinateData')
  if (geo?.CoordinateSystem !== 'GEO') return null
  const fields = [sat.Time, sat.RadialLength, geo.X, geo.Y, geo.Z, geo.Latitude, geo.Longitude, geo.LocalTime]
  const values = fields.map(field => list(field))
  const [times, radii, xs, ys, zs, lat, lon, hours] = values
  if (!times || !radii || !xs || !ys || !zs || !lat || !lon || !hours) return null
  const start = utc(times[0])
  const xyz = []
  for (let i = 0; i < count; i++) {
    if (utc(times[i]) !== start + i * minute ||
        !Number.isFinite(lat[i]) || Math.abs(lat[i]) > 52 ||
        !Number.isFinite(lon[i]) || lon[i] < 0 || lon[i] > 360 ||
        !Number.isFinite(hours[i]) || hours[i] < 0 || hours[i] > 24) return null
    xyz.push([xs[i], ys[i], zs[i]])
  }
  const track = { start, step: minute, xyz }
  if (!validTrack(track)) return null
  for (let i = 0; i < count; i++) {
    const [x, y, z] = xyz[i]
    const r = Math.hypot(x, y, z)
    const delta = Math.abs(Math.atan2(y, x) / deg - lon[i])
    if (!Number.isFinite(radii[i]) || Math.abs(r - radii[i]) > 0.01 ||
        Math.abs(Math.asin(z / r) / deg - lat[i]) > 0.001 ||
        Math.min(delta, Math.abs(delta - 360)) > 0.001) return null
  }
  return track
}

// Build the ground observer once. Negative elevations stay available
// for replay, without changing which samples qualify for a postcard.
function observer(track, latDeg, lonDeg) {
  if (!Number.isFinite(latDeg) || Math.abs(latDeg) > 90 ||
      !Number.isFinite(lonDeg) || Math.abs(lonDeg) > 180 || !validTrack(track)) return null

  return observerForSeries(track, latDeg, lonDeg)
}

// For trusted slices of the atlas and forecast. Both can span a UTC boundary.
// The caller skips gaps in the series before reading a sample.
export function observerForSeries(track, latDeg, lonDeg) {
  // WGS84 geodetic site at zero ellipsoidal height. SSC GEO is Earth-fixed.
  const phi = latDeg * deg
  const lambda = lonDeg * deg
  const s = Math.sin(phi), c = Math.cos(phi)
  const sl = Math.sin(lambda), cl = Math.cos(lambda)
  const f = 1 / 298.257223563
  const e2 = f * (2 - f)
  const n = 6378.137 / Math.sqrt(1 - e2 * s * s)
  return i => {
    const [x, y, z] = track.xyz[i]
    const along = cl * x + sl * y - n * c
    const dz = z - n * (1 - e2) * s
    const up = c * along + s * dz
    const east = cl * y - sl * x
    const north = c * dz - s * along
    const horizontal = Math.hypot(east, north)
    const elevation = Math.atan2(up, horizontal) / deg
    return {
      time: track.start + i * minute,
      elevation,
      azimuth: horizontal < 1e-9 ? 0 : (Math.atan2(east, north) / deg + 360) % 360,
      range: Math.hypot(horizontal, up)
    }
  }
}

// Highest estimated sample above the geometric horizon. No interpolation,
// terrain, refraction, illumination or visibility inference. Azimuth is
// clockwise from true north (conventionally 0 at the exact zenith).
export function pass(track, latDeg, lonDeg) {
  const read = observer(track, latDeg, lonDeg)
  if (!read) return null
  let best = null
  for (let i = 0; i < count; i++) {
    const sample = read(i)
    if (sample.elevation > 0 && (!best || sample.elevation > best.elevation)) best = sample
  }
  return best
}

// Use this edition's track. A postcard can refer to a different day.
// Include one sample on either side of the horizon where available.
export function crossing(track, lat, lon) {
  const best = pass(track, lat, lon)
  if (!best) return null
  const read = observer(track, lat, lon)
  if (!read) return null
  const peak = (best.time - track.start) / minute
  let lo = peak, hi = peak
  while (lo > 0 && read(lo).elevation > 0 && lo > peak - 8) lo--
  while (hi < count - 1 && read(hi).elevation > 0 && hi < peak + 8) hi++
  const samples = Array.from({ length: hi - lo + 1 }, (_, j) => {
    const i = lo + j
    const [x, y, z] = track.xyz[i]
    // GEO X is the prime meridian. The display uses east, north, prime.
    const r = Math.hypot(x, y, z)
    return { ...read(i), point: [y / r, z / r, x / r] }
  })
  return { samples, peak: peak - lo }
}
