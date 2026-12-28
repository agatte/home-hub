// Geocentric almanac for a postcard. East longitude is positive. All times
// use local mean solar time, independent of device time zone and DST.
// Solar elements and 50 arcminute horizon: aa.usno.navy.mil/faq/sun_approx
// and aa.usno.navy.mil/faq/RST_defs. Angles are degrees unless noted.
const rad = Math.PI / 180
const sin = degrees => Math.sin(degrees * rad)
const cos = degrees => Math.cos(degrees * rad)
const epoch = Date.UTC(2000, 0, 1, 12)

function solar(days) {
  const anomaly = 357.529 + 0.98560028 * days
  const mean = 280.459 + 0.98564736 * days
  const lon = mean + 1.915 * sin(anomaly) + 0.020 * sin(2 * anomaly)
  return { anomaly, mean, lon }
}

// Six leading lunar longitude terms and four latitude terms in the
// Astronomical Almanac low-precision series. Use mean Moon/Sun distance
// ratio for the angle of the illuminated disk seen from Earth.
function lunar(days) {
  const sun = solar(days)
  const mean = 218.316 + 13.17639648 * days
  const anomaly = 134.963 + 13.06499295 * days
  const nodeAngle = 93.272 + 13.22935024 * days
  const twice = 2 * (mean - sun.mean)
  const lon = mean + 6.289 * sin(anomaly) + 1.274 * sin(twice - anomaly)
    + 0.658 * sin(twice) + 0.214 * sin(2 * anomaly)
    - 0.186 * sin(sun.anomaly) - 0.114 * sin(2 * nodeAngle)
  const lat = 5.128 * sin(nodeAngle) + 0.280 * sin(anomaly + nodeAngle)
    + 0.277 * sin(anomaly - nodeAngle) + 0.173 * sin(twice - nodeAngle)
  const arc = ((lon - sun.lon) % 360 + 360) % 360
  const alignment = cos(arc) * cos(lat)
  const ratio = 0.00257
  const fraction = (1 + (ratio - alignment) / Math.sqrt(1 + ratio ** 2 - 2 * ratio * alignment)) / 2

  // Near a principal phase (about half a day either side), avoid claiming
  // that the astronomical event itself happened on this particular date.
  const quarter = Math.round(arc / 90)
  const near = ['Near new moon', 'Near first quarter', 'Near full moon', 'Near last quarter']
  const between = ['Waxing crescent', 'Waxing gibbous', 'Waning gibbous', 'Waning crescent']
  const phase = Math.abs(arc - 90 * quarter) <= 6 ? near[quarter % 4] : between[Math.floor(arc / 90)]
  return { phase, fraction }
}

function sunshine(d, hour, north, equator) {
  const { mean, lon } = solar(d)
  const tilt = 23.439 - 0.00000036 * d
  const meridian = mean + hour
  const projection = cos(meridian) * cos(lon) + sin(meridian) * sin(lon) * cos(tilt)
  return north * sin(lon) * sin(tilt) + equator * projection
}

// A common instant for the paired sky. The center of the Sun relative
// to a flat horizon, without the sunrise allowance used in almanac().
export function solarHeight(time, {lat,lon}) {
  const ms = time - epoch
  const angle = (ms % 86400000) / 240000 + lon
  const up = sunshine(ms / 86400000, angle, sin(lat), cos(lat))
  return Math.asin(Math.max(-1,Math.min(1,up))) / rad
}

export function almanac(date, latDeg, lonDeg) {
  if (typeof date !== 'string' || !/^\d{4}-\d\d-\d\d$/.test(date) ||
      !Number.isFinite(latDeg) || Math.abs(latDeg) > 90 ||
      !Number.isFinite(lonDeg) || Math.abs(lonDeg) > 180) return null
  const noon = new Date(date + 'T12:00:00Z')
  if (!Number.isFinite(+noon) || noon.toISOString().slice(0, 10) !== date ||
      noon.getUTCFullYear() < 1800 || noon.getUTCFullYear() >= 2200) return null
  const days = (noon.getTime() - epoch) / 86400000 - lonDeg / 360
  const north = sin(latDeg), equator = cos(latDeg)
  const horizon = sin(-50 / 60)

  // Dot the Sun's equatorial unit vector with local up. Sampling across
  // midnight-to-midnight also handles polar days with just one crossing.
  function above(minute) {
    const d = days + (minute - 720) / 1440
    return sunshine(d, (minute - 720) / 4, north, equator) - horizon
  }

  let prev = above(0)
  let daylightMinutes = 0, sunsetMinutes = null
  for (let end = 1; end <= 1440; end++) {
    const next = above(end)
    if ((prev > 0) !== (next > 0)) {
      const crossing = prev / (prev - next)
      daylightMinutes += prev > 0 ? crossing : 1 - crossing
      if (prev > 0) sunsetMinutes = end - 1 + crossing
    } else if (prev > 0) daylightMinutes++
    prev = next
  }
  const polar = daylightMinutes === 1440 ? 'day' : daylightMinutes === 0 ? 'night' : null
  return { ...lunar(days), daylightMinutes, sunsetMinutes, polar }
}
