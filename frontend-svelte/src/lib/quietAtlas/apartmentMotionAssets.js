import { PHASES, STILLS, SWITCH_PHASES } from './apartmentMotionState.js'

export const MOTION_URL = '/api/owner/apartment-motion'
export const CACHE_LIMITS = { desktop: 80 * 1024 * 1024, phone: 48 * 1024 * 1024 }
const MAX_PACKET = 3 * 1024 * 1024
const MAX_FRAME_ID = 20000

export class MotionAccessError extends Error {}
export class MotionVersionError extends Error {}

/** @param {string} url @param {AbortSignal} [signal] @param {RequestPriority} [priority] */
export async function motionFetch(url, signal, priority = 'auto') {
  const response = await fetch(url, { mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', signal, priority })
  if ([401, 403, 404].includes(response.status)) throw new MotionAccessError('Apartment view unavailable')
  if (response.status === 409) throw new MotionVersionError('Apartment package changed')
  if (!response.ok) throw new Error('Apartment view request failed')
  return response
}

export async function fetchPacket(url, count, type, signal, priority) {
  const response = await motionFetch(url, signal, priority)
  const bytes = await response.arrayBuffer()
  const header = (count + 1) * 4
  if (bytes.byteLength <= header || bytes.byteLength > MAX_PACKET) throw new Error('Invalid apartment packet size')
  const view = new DataView(bytes)
  let start = view.getUint32(0, true)
  if (start !== 0) throw new Error('Invalid apartment packet')
  const images = []
  for (let i = 0; i < count; i++) {
    const end = view.getUint32((i + 1) * 4, true)
    if (end <= start || header + end > bytes.byteLength) throw new Error('Invalid apartment packet offsets')
    images.push(new Blob([new Uint8Array(bytes, header + start, end - start)], { type }))
    start = end
  }
  if (header + start !== bytes.byteLength) throw new Error('Invalid apartment packet size')
  return { images, bytes: bytes.byteLength }
}

function frameId(value) {
  return Number.isInteger(value) && value > 0 && value <= MAX_FRAME_ID
}

function corners(value) {
  return value === null || (Array.isArray(value) && value.length === 8 &&
    value.every(point => Number.isFinite(point) && Math.abs(point) < 100000))
}

export function validCatalog(data) {
  return ['desktop', 'phone'].every(device => {
    const layout = data?.[device]
    const optional = SWITCH_PHASES.filter(name => name in (layout?.tracks ?? {}))
    return [...PHASES, ...optional].every(name => {
      const ids = layout?.tracks?.[name]
      const plates = layout?.screens?.tracks?.[name]
      return Array.isArray(ids) && ids.length === 211 && ids.every(frameId) &&
        Array.isArray(plates) && plates.length === 211 && plates.every(corners)
    }) && STILLS.every(name => frameId(layout?.stills?.[name]) && corners(layout?.screens?.stills?.[name]))
  })
}

export class MotionFrameCache {
  constructor(path, device, onReady, onFailure) {
    this.path = path
    this.limit = CACHE_LIMITS[device]
    this.ready = new Map()
    this.pending = new Map()
    this.failed = new Map()
    this.attempts = new Map()
    this.target = []
    this.notify = onReady
    this.onFailure = onFailure
    this.bytes = 0
    this.transferred = 0
    this.peak = 0
    this.active = false
    this.generation = 0
    this.paused = false
  }

  get(id) {
    const image = this.ready.get(id)
    if (image) {
      this.ready.delete(id)
      this.ready.set(id, image)
    }
    return image
  }

  /** @param {number[]} ids @param {boolean} active @param {number | null} [essential] */
  request(ids, active, essential = null) {
    this.target = [...new Set(ids)]
    this.active = active
    this.essential = essential
    if (essential !== null && (this.attempts.get(essential) ?? 0) >= 3) {
      this.onFailure(new Error('Apartment frame repeatedly unavailable'))
      return
    }
    this.pump()
  }

  pause(clear = false) {
    this.paused = true
    this.generation += 1
    for (const request of new Set(this.pending.values())) request.abort()
    this.pending.clear()
    this.target = []
    this.failed.clear()
    this.attempts.clear()
    if (clear) {
      this.ready.clear()
      this.bytes = 0
    }
  }

  resume() {
    this.paused = false
  }

  pump() {
    if (this.paused) return
    const limit = this.active ? 2 : 1
    const active = new Set(this.pending.values()).size
    for (let job = active; job < limit; job++) {
      const ids = this.target.filter(id => !this.ready.has(id) && !this.pending.has(id) &&
        (this.failed.get(id) ?? 0) < performance.now()).slice(0, 6)
      if (!ids.length) return
      this.load(ids)
    }
  }

  async load(ids) {
    const request = new AbortController()
    const generation = this.generation
    for (const id of ids) this.pending.set(id, request)
    const timeout = setTimeout(() => request.abort('timeout'), 2500)
    try {
      const { images, bytes } = await fetchPacket(
        this.path + '/frames/' + ids.join(','), ids.length, 'image/jpeg', request.signal,
        this.active ? 'high' : 'low',
      )
      if (generation !== this.generation || request.signal.aborted) return
      this.transferred += bytes
      ids.forEach((id, i) => {
        if (this.ready.has(id)) return
        this.ready.set(id, images[i])
        this.bytes += images[i].size
        this.failed.delete(id)
        this.attempts.delete(id)
      })
      while (this.bytes > this.limit) {
        const oldest = this.ready.keys().next().value
        this.bytes -= this.ready.get(oldest).size
        this.ready.delete(oldest)
      }
      this.peak = Math.max(this.peak, this.bytes)
      this.notify()
    } catch (error) {
      if (generation !== this.generation) return
      if (error instanceof MotionAccessError || error instanceof MotionVersionError) {
        this.onFailure(error)
      } else {
        for (const id of ids) {
          const attempts = (this.attempts.get(id) ?? 0) + 1
          this.attempts.set(id, attempts)
          this.failed.set(id, attempts >= 3 ? Infinity : performance.now() + 650)
        }
        if (this.essential !== null && (this.attempts.get(this.essential) ?? 0) >= 3) {
          this.onFailure(new Error('Apartment frame repeatedly unavailable'))
        } else {
          this.notify()
        }
      }
    } finally {
      clearTimeout(timeout)
      if (generation === this.generation) {
        for (const id of ids) this.pending.delete(id)
        this.pump()
      }
    }
  }
}

export async function decodeMotionImage(blob) {
  if (typeof createImageBitmap === 'function') {
    try {
      const bitmap = await createImageBitmap(blob)
      return { image: bitmap, close: () => bitmap.close() }
    } catch { /* Some WebKit versions decode via an image element. */ }
  }
  const url = URL.createObjectURL(blob)
  const image = new Image()
  try {
    if (typeof image.decode === 'function') {
      image.src = url
      await image.decode()
    } else {
      await new Promise((resolve, reject) => {
        image.onload = resolve
        image.onerror = reject
        image.src = url
      })
    }
    return { image, close: () => URL.revokeObjectURL(url) }
  } catch (error) {
    URL.revokeObjectURL(url)
    throw error
  }
}