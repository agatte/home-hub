import { MOTION_URL, MotionAccessError, motionFetch } from './apartmentMotionAssets.js'

const INTERVAL = 2000
const MAX_AGE = 4500
const TIMEOUT = 3000

function linear(byte) {
  const x = byte / 255
  return x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4
}

// Approximate white points in the artist's linear space. The 4000 K point
// matches the reference render. This visual mapping never sets a bulb.
const whites = [
  [153, 1, .99, .96], [200, 1, .81, .63], [250, 1, .654, .378],
  [333, 1, .45, .16], [400, 1, .34, .07], [500, 1, .25, .01],
]

function colors(color) {
  if (color?.kind === 'ct') {
    const m = color.mirek
    if (!Number.isInteger(m) || m < 153 || m > 500) return []
    const i = whites.findIndex(([start]) => start >= m)
    const a = whites[Math.max(0, i - 1)], b = whites[i]
    const t = i ? (m - a[0]) / (b[0] - a[0]) : 0
    return [[1, a[2] + t * (b[2] - a[2]), a[3] + t * (b[3] - a[3])]]
  }
  // A steady indication of the native effect, independent of projector fire.
  if (color?.kind === 'fire') return [[1, .19, .018], [1, .36, .045]]
  const stops = color?.stops
  if (color?.kind !== 'srgb' || !Array.isArray(stops) || !stops.length || stops.length > 5 ||
      !stops.every(s => typeof s === 'string' && /^#[0-9a-f]{6}$/i.test(s))) return []
  return stops.map(s => [1, 3, 5].map(i => linear(parseInt(s.slice(i, i + 2), 16))))
}

function lamp(lamp, end = 0) {
  const level = lamp?.brightness_pct
  if (lamp?.on !== true || !Number.isFinite(level) || level <= 0 || level > 100) return [0, 0, 0]
  const stops = colors(lamp.color)
  if (!stops.length) return [0, 0, 0]
  // Bridge order is bottom to top. Split the middle stop evenly when
  // reducing three or five colors to two independently rendered groups.
  const rgb = [0, 0, 0]
  for (let i = 0; i < stops.length; i++) {
    const index = end === 1 ? stops.length - 1 - i : i
    const weight = end ? Math.min(2, Math.max(0, stops.length - 2 * i)) : 1
    for (let j = 0; j < 3; j++) rgb[j] += stops[index][j] * weight
  }
  return rgb.map(v => v / stops.length * (level / 100))
}

export function hueLayers(lamps) {
  return {
    shade: lamp(lamps?.shade), glass: lamp(lamps?.glass),
    low: lamp(lamps?.gradient, -1), high: lamp(lamps?.gradient, 1),
  }
}

// The owner of the visible panorama controls this subscription's lifetime.
export function watchHue(onChange, onDenied) {
  let closed = false
  let next, expiry, timeout, request
  let delay = INTERVAL

  function close() {
    closed = true
    clearTimeout(next)
    clearTimeout(expiry)
    clearTimeout(timeout)
    request?.abort()
  }

  function clearLight() {
    clearTimeout(expiry)
    if (!closed) onChange(hueLayers(null))
  }

  async function poll() {
    if (closed) return
    const controller = new AbortController()
    request = controller
    const start = performance.now()
    timeout = setTimeout(() => {
      controller.abort()
      clearLight()
    }, TIMEOUT)
    try {
      const response = await motionFetch(MOTION_URL + '/lighting', controller.signal)
      const data = await response.json()
      if (closed || controller.signal.aborted) return
      const age = data?.lighting?.age_ms
      const elapsed = performance.now() - start
      delay = INTERVAL
      if (!Number.isSafeInteger(age) || age < 0 || age >= INTERVAL ||
          elapsed >= TIMEOUT || age + elapsed >= MAX_AGE) {
        clearLight()
        return
      }
      clearTimeout(expiry)
      expiry = setTimeout(clearLight, Math.ceil(MAX_AGE - age - elapsed))
      onChange(hueLayers(data.lighting.lamps))
    } catch (error) {
      if (closed) return
      if (error instanceof MotionAccessError) {
        close()
        onDenied(error)
        return
      }
      if (!controller.signal.aborted) clearLight()
      delay = Math.min(16000, delay * 2)
    } finally {
      clearTimeout(timeout)
      request = null
      if (!closed) next = setTimeout(poll, Math.max(0, delay - (performance.now() - start)))
    }
  }

  poll()
  return close
}
