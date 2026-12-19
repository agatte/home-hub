import { decodeMotionImage, fetchPacket, MotionAccessError, MotionVersionError } from './apartmentMotionAssets.js'

const WIDTH = 768
const HEIGHT = 432
const FIRE_COUNT = 120
const BLOCK = 8

export function fireSlot(now, epoch) {
  return Math.floor(Math.max(0, now - epoch) * .03 + 1e-8) % FIRE_COUNT
}

/** Fit the private package's projector plane to the same centered cover crop as the room. */
export function fireTransform(corners, frameWidth, frameHeight, width, height) {
  if (!corners || !width || !height) return null
  const scale = Math.max(width / frameWidth, height / frameHeight)
  const ox = (width - frameWidth * scale) / 2, oy = (height - frameHeight * scale) / 2
  const points = [0, 2, 4, 6].map(i => [corners[i] * scale + ox, corners[i + 1] * scale + oy])
  if (points.every(([x]) => x <= 0) || points.every(([x]) => x >= width) ||
      points.every(([, y]) => y <= 0) || points.every(([, y]) => y >= height)) return null
  const [[x0,y0],[x1,y1],[x2,y2],[x3,y3]] = points
  const dx1 = x1-x2, dx2 = x3-x2, dx3 = x0-x1+x2-x3
  const dy1 = y1-y2, dy2 = y3-y2, dy3 = y0-y1+y2-y3
  const determinant = dx1*dy2-dx2*dy1
  if (!Number.isFinite(determinant) || Math.abs(determinant) < 1e-8) return null
  const g = (dx3*dy2-dx2*dy3)/determinant, h = (dx1*dy3-dx3*dy1)/determinant
  return [(x1-x0+g*x1)/WIDTH,(y1-y0+g*y1)/WIDTH,0,g/WIDTH,
    (x3-x0+h*x3)/HEIGHT,(y3-y0+h*y3)/HEIGHT,0,h/HEIGHT,0,0,1,0,x0,y0,0,1]
}

export class ProjectorFire {
  constructor(room, canvas, path, canLoad, onDenied, onPrepared) {
    this.room = room
    this.canvas = canvas
    this.ink = canvas.getContext('2d')
    this.path = path
    this.canLoad = canLoad
    this.onDenied = onDenied
    this.onPrepared = onPrepared
    this.blocks = new Map()
    this.blocked = new Map()
    this.attempts = new Map()
    this.first = null
    this.codec = 'webp'
    this.epoch = 0
    this.slot = -1
    this.reduced = false
    this.revision = 0
    this.raf = 0
    this.decoding = false
    this.pending = null
    this.warming = false
    this.paused = false
    this.transferred = 0
    this.viewport = null
    this.resize = typeof ResizeObserver === 'function' ? new ResizeObserver(() => this.place()) : null
    this.resize?.observe(room)
  }

  update(corners, size, level, epoch, reduced, warming = false) {
    if (this.epoch !== epoch || this.reduced !== reduced) {
      this.slot = -1
      this.canvas.hidden = true
      this.revision += 1
    }
    this.epoch = epoch
    this.reduced = reduced
    this.warming = warming && !reduced
    this.viewport = corners && level > 0 ? { corners, size, level } : null
    this.place()
    if (this.warming) this.prime(0, this.blocks.has(0) ? 2 : 1)
  }

  place() {
    const view = this.viewport
    const matrix = view && fireTransform(view.corners, ...view.size, this.room.clientWidth, this.room.clientHeight)
    this.showing = !!matrix && !this.paused
    if (!matrix || !view || this.paused) {
      this.canvas.hidden = true
      if (!this.warming && !this.viewport) this.pending?.abort()
      return
    }
    this.canvas.style.transform = 'matrix3d(' + matrix.join(',') + ')'
    this.canvas.style.opacity = String(view.level)
    if (this.slot < 0 && this.first) {
      this.ink.clearRect(0, 0, WIDTH, HEIGHT)
      this.ink.drawImage(this.first.image, 0, 0)
      this.slot = 0
    }
    if (this.slot >= 0) this.canvas.hidden = false
    this.schedule()
  }

  schedule() {
    if (!this.showing || this.paused || this.raf || this.decoding || (this.reduced && this.slot === 0)) return
    this.raf = requestAnimationFrame(now => this.draw(now))
  }

  async draw(now) {
    this.raf = 0
    if (!this.showing || this.paused) return
    const slot = this.reduced ? 0 : fireSlot(now, this.epoch)
    this.prime(slot, this.reduced ? 1 : 3)
    const blob = this.blocks.get(Math.floor(slot / BLOCK))?.[slot % BLOCK]
    if (!blob || slot === this.slot) {
      this.schedule()
      return
    }
    const revision = this.revision
    this.decoding = true
    let decoded
    try {
      decoded = await decodeMotionImage(blob)
      if (revision !== this.revision || this.paused || !this.showing) return
      this.ink.clearRect(0, 0, WIDTH, HEIGHT)
      this.ink.drawImage(decoded.image, 0, 0)
      this.canvas.hidden = false
      this.slot = slot
    } catch {
      if (revision !== this.revision || this.paused) return
      if (this.codec === 'webp') this.usePng()
      else this.onDenied(new Error('Projector artwork could not be decoded'))
    } finally {
      decoded?.close()
      this.decoding = false
      this.schedule()
    }
  }

  usePng() {
    this.pending?.abort()
    this.codec = 'png'
    this.blocks.clear()
    this.blocked.clear()
    this.attempts.clear()
    this.first?.close()
    this.first = null
  }

  warmStart() {
    this.warming = true
    this.prime(0, 1)
  }

  async prime(slot, depth) {
    if (this.paused || this.pending || !this.canLoad()) return
    const block = Math.floor(slot / BLOCK)
    const id = Array.from({ length: depth }, (_, index) => (block + index) % 15)
      .find(i => !this.blocks.has(i) && (this.blocked.get(i) ?? 0) < performance.now())
    if (id === undefined) return
    const codec = this.codec
    const request = new AbortController()
    this.pending = request
    const timeout = setTimeout(() => request.abort('timeout'), 2500)
    try {
      const { images, bytes } = await fetchPacket(this.path + '/fire/' + codec + '/' + id,
        BLOCK, 'image/' + codec, request.signal, 'low')
      if (request.signal.aborted || this.codec !== codec) return
      if (id === 0 && !this.first) {
        let first
        try {
          first = await decodeMotionImage(images[0])
        } catch {
          if (!request.signal.aborted) {
            if (codec === 'webp') this.usePng()
            else this.onDenied(new Error('Projector artwork could not be decoded'))
          }
          return
        }
        if (request.signal.aborted || this.codec !== codec) {
          first.close()
          return
        }
        this.first = first
      }
      this.blocks.set(id, images)
      this.transferred += bytes
      this.blocked.delete(id)
      this.attempts.delete(id)
      if (id === 0) this.onPrepared()
    } catch (error) {
      if (error instanceof MotionAccessError || error instanceof MotionVersionError) this.onDenied(error)
      else if (!request.signal.aborted || request.signal.reason === 'timeout') {
        const attempts = (this.attempts.get(id) ?? 0) + 1
        this.attempts.set(id, attempts)
        this.blocked.set(id, attempts >= 3 ? Infinity : performance.now() + 650)
        if (attempts >= 3) this.onDenied(new Error('Projector artwork repeatedly unavailable'))
      }
    } finally {
      clearTimeout(timeout)
      if (this.pending === request) this.pending = null
      this.schedule()
    }
  }

  pause(clear = false) {
    this.paused = true
    this.revision += 1
    this.pending?.abort()
    this.pending = null
    if (this.raf) cancelAnimationFrame(this.raf)
    this.raf = 0
    this.slot = -1
    this.viewport = null
    this.warming = false
    this.canvas.hidden = true
    this.ink?.clearRect(0, 0, WIDTH, HEIGHT)
    if (clear) {
      this.blocks.clear()
      this.first?.close()
      this.first = null
    }
  }

  resume() {
    this.paused = false
  }

  close() {
    this.pause(true)
    this.resize?.disconnect()
  }
}