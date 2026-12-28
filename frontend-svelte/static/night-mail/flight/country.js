// Projection fitted to the public x/y points in post/chart.gz.
// Geography places the ink. No measured elevation, population, weather or actual flight track.
import { clamp } from '../ink.js'

const rad = Math.PI / 180
const west = lon => lon > 0 ? 360 - lon : -lon

function albers(id, south, north, center, scale, dx, dy) {
  const n = (Math.sin(south * rad) + Math.sin(north * rad)) / 2
  const c = Math.cos(south * rad) ** 2 + 2 * n * Math.sin(south * rad)
  return (lat, lon) => {
    const rho = scale * Math.sqrt(c - 2 * n * Math.sin(rad * lat)) / n
    const angle = ((lon - center + 540) % 360 - 180) * n * rad
    return { id, x: dx + rho * Math.sin(angle), y: dy + rho * Math.cos(angle), scale }
  }
}

const main = albers('main', 29.5, 45.5, -96, 2555.665, 1019.702, -2685.24)
const alaska = albers('AK', 55, 65, -154, 646, 245.207, 680.46)
const hawaii = albers('HI', 15, 21.5, -157, 2393.96, 530, -6054.30)

export function project(lat, lon) {
  const w = west(lon)
  return (lat >= 50 && w > 128 ? alaska : lat < 26 && w > 149 ? hawaii : main)(lat, lon)
}

const unit = ({lat, lon}) => [Math.cos(lat * rad) * Math.cos(lon * rad),
  Math.cos(lat * rad) * Math.sin(lon * rad), Math.sin(lat * rad)]

// Use the short arc in geographic space, never traverse the atlas inset gutters.
export function route(a, b) {
  const x = unit(a), y = unit(b)
  const angle = a.lat === b.lat && a.lon === b.lon ? 0 : Math.acos(Math.min(1, Math.max(-1, x.reduce((sum, c, i) => sum + c * y[i], 0))))
  const at = u => {
    if (u <= 0 || angle < 1e-8) return { lat: a.lat, lon: a.lon }
    if (u >= 1) return { lat: b.lat, lon: b.lon }
    const [p,q,r] = x.map((c,i) => c * Math.sin((1-u)*angle) + y[i] * Math.sin(u*angle))
    return { lat: Math.atan2(r, Math.hypot(p,q)) / rad, lon: Math.atan2(q,p) / rad }
  }
  return { at, km: 6371 * angle }
}

// Five deliberately broad painted lake zones. The state cutouts do the detailed work.
const lake = [[47.56,87.6,1.6,5.6],[43.84,86.85,2.65,1.65],
  [44.48,82.66,1.82,1.86],[42.19,81.24,1.18,3.6],[43.68,77.75,.76,2.17]]

function waterInk(t,w) {
  if (t >= 41 && t < 49.4 && w >= 75 && w < 93 && !(t > 46.1 && w < 84.5) &&
    lake.some(([a,b,h,k]) => ((t-a)/h)**2 + ((w-b)/k)**2 < 1)) return 'lake'
  if (w > 127 && (t < 49 || w > 149 || (t <= 61 && w > 141.5) || (t < 59.5 && w > 126.5 + .8 * (t-49)))) return 'sea'
  if (t >= 32.5 && t < 49 && w > 116 && w > Math.min(121, 114 + .9 * (t-32))) return 'sea'
  if (t < 32.5 && w > 117.25) return 'sea'
  if (t < 31 && w >= 81 && w < 97.5) return 'sea'
  if (t < 46 && w < Math.min(82, 82 - 1.02 * (t - 34))) return 'sea'
  return ''
}

// Broad story palettes. A layer can carry a coast and a ridge and town lights at once.
function backdrop(t,w) {
  if (t < 26 && w > 149) return 'volcano'
  if (t > 66.5) return 'tundra'
  if (t > 50) return w >= 115 ? 'snow' : 'pines'
  if (w >= 118.2 && t >= 42) return 'fir'
  if (w > 116.8 && t < 42 && w >= 121 + .46*(t-38)) return 'cypress'
  if (w > 118 && t >= 35 && t < 42) return 'sierra'
  if ((w > 107 && t < 39.25) || (w > 103 && t < 36)) return 'mesa'
  if (w > 104.3 && w <= 115.8 && t >= 35.5) return 'snow'
  if (w > 115.8) return 'basin'
  if ((t < 32 && w < 95) || (t < 35 && w < 81)) return 'marsh'
  if (t >= 43 && w < 94) return 'pines'
  if (w > 94 || (w > 87 && t > 38)) return 'prairie'
  if (t < 35) return 'groves'
  return Math.abs(w - (82.5 - .88 * (t-36))) < 3.8 ? 'folds' : 'groves'
}

const probes = [[0,0],[-1,0],[1,0],[0,-1],[0,1],[-.7,-.7],[.7,-.7],[-.7,.7],[.7,.7]]
const panel = s => s === 'AK' || s === 'HI' ? s : 'main'

// Build once from atlas(db). stateAt is chart(index).stateAt, reused without copying the chart.
export function world(index, stateAt) {
  const bands = new Map()
  for (const p of index.places) {
    if (p.region) continue
    const y = Math.floor(p.lat)
    if (!bands.has(y)) bands.set(y, [])
    bands.get(y).push(p)
  }
  function sample({lat,lon}) {
    const w = west(lon)
    const {id,x,y,scale} = project(lat,lon)
    const wet = waterInk(lat,w)
    const reach = scale * (id === 'AK' ? 55 : 25) / 6371
    let water = 0
    if (wet) for (const [a,b] of probes) {
      const u = x + a*reach, v = y + b*reach
      const s = u >= 0 && u < 2000 && v >= 0 && v < 1200 && stateAt(u,v)
      if (!s || panel(s.ab) !== id) water++
    }
    let lamps = 0
    const k = Math.cos(lat * rad)
    for (let j = Math.floor(lat-.3); j <= Math.floor(lat+.3); j++) {
      for (const p of bands.get(j) || []) {
        const dx = (west(p.lon)-w) * k
        const d2 = (p.lat-lat)**2 + dx*dx
        if (d2 < .09) lamps += (1 - d2/.09)**2
      }
    }
    const ground = backdrop(lat,w)
    // Blank chart can be Canada. In that case require the narrower painted lake interior.
    if (water === probes.length && wet === 'lake') {
      const core = [
        [47.42,87.8,.86,3.95], [43.86,86.92,2.05,.95], [44.7,82.76,1.48,1.04],
        [42.14 - .31*(w-81.24),81.24,.51,2.29], [43.63,77.82,.39,1.55]
      ]
      if (!core.some(([a,b,h,k]) => ((lat-a)/h)**2 + ((w-b)/k)**2 < 1)) return { ground:'mist', water:'', shimmer:0, glow:0 }
    }
    // The simplified atlas closes Puget Sound. Give it a narrow, illustrated blue band.
    if (Math.abs(lat-47.65) < .88 && Math.abs(w-122.55) < .53) water = Math.max(water, 3)
    const shimmer = water / probes.length
    return { ground, water: shimmer ? wet : '', shimmer, glow: clamp(Math.log1p(lamps) / 4.2) }
  }
  function port(p) {
    const s = sample(p)
    // A town can have an offshore reference point. Always give Fig a landing.
    const pier = p.region ? .25 : p.state.capital === p.site ? .67 : .48
    return { ...s, shimmer: Math.min(.65,s.shimmer), glow: Math.max(s.glow,pier) }
  }
  function leg(a,b) {
    const { at, km } = route(a,b)
    const n = Math.min(64, Math.max(8, Math.ceil(km / 70)))
    if (!km) return [port(a),port(b)]
    return Array.from({ length: n+1 }, (_,i) => !i ? port(a) : i === n ? port(b) : sample(at(i/n)))
  }
  return { sample, port, leg }
}

// Slice once at a fixed landscape spacing. Crossfade the two far silhouettes and waterline.
// Draw foreground actors from a fixed seed per segment; never reseed on each frame.
export function frame(stops, u) {
  const x = clamp(u) * (stops.length-1)
  const i = Math.min(stops.length-2, Math.floor(x))
  const a = stops[i], b = stops[i+1], f = x-i, blend = f*f*(3-2*f)
  return { left: a.ground, right: b.ground, blend, water: a.water || b.water,
    shimmer: a.shimmer + blend*(b.shimmer-a.shimmer), glow: a.glow + blend*(b.glow-a.glow) }
}
