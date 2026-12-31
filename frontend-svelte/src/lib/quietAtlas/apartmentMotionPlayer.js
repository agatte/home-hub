import { loadRoom } from './apartmentRelight.js'
import { MotionFrameCache, decodeMotionImage } from './apartmentMotionAssets.js'
import { ProjectorFire } from './apartmentProjectorFire.js'
import { apartmentTint, FPS, observePower, PAN_MS, panAppearance, stillAppearance, stillKey, transitionTrack } from './apartmentMotionState.js'

const FINAL = 210
const DESK_GRACE_MS = 8000
/** @type {ReturnType<typeof observePower>} */
const REST = { view: 'rest', desk: false, cinema: false, starts: [], readings: {} }
const EXAMPLE_DESK = { view: 'desk', desk: true, cinema: false, starts: ['desk'], readings: {} }
const EXAMPLE_CINEMA = { view: 'cinema', desk: false, cinema: true, starts: ['cinema'], readings: {} }
const sameView = (a, b) => stillKey(a) === stillKey(b)
const otherDisplay = device => device === 'desk' ? 'cinema' : 'desk'

export class ApartmentMotionPlayer {
  constructor(room, canvas, fireCanvas, surface, device, path, layout, ready, failure) {
    this.room = room
    this.canvas = canvas
    this.surface = surface
    this.ink = canvas.getContext('2d', { alpha: false })
    this.canvas.hidden = true
    if (!this.ink || !fireCanvas.getContext('2d')) throw new Error('Apartment canvas unavailable')
    this.device = device
    this.size = device === 'phone' ? [864, 486] : [1280, 720]
    ;[canvas.width, canvas.height] = this.size
    this.layout = layout
    this.onReady = ready
    this.onFailure = failure
    this.scene = null
    this.candidate = null
    this.candidateAt = 0
    this.openingPolls = 0
    this.deskLossAt = null
    this.power = REST
    this.settled = null
    this.goal = REST
    this.move = null
    this.preview = null
    this.pending = null
    this.generation = 0
    this.raf = 0
    this.decoding = false
    this.closed = false
    this.reduced = false
    this.paintedId = null
    this.fireEpoch = 0
    this.cache = new MotionFrameCache(path, device, () => this.schedule(), failure)
    this.fire = new ProjectorFire(room, fireCanvas, path, () => this.fireCanLoad(), failure, () => this.schedule())
  }

  enableLighting(path) {
    // Never flash the legacy camera framing or baked lamps while the
    // authorized panorama and its first Hue reading are loading.
    this.loadingRoom = true
    const redraw = () => {
      if (this.closed) return
      this.paintedId = null
      this.schedule()
    }
    this.stopLighting = loadRoom(path, this.size, paint => {
      if (this.closed) return
      this.paintRoom = paint
      this.loadingRoom = false
      redraw()
    }, this.onFailure, redraw)
  }

  // The illustrated activity scene is independent of measured display power.
  // Confirm across two polls. Finish the current pan before following the
  // latest stable target, including when the user moves during buffering.
  observeScene(scene, now, restMode) {
    let target = scene === 'desk' ? EXAMPLE_DESK : scene === 'cinema' ? EXAMPLE_CINEMA : REST
    if (target === REST && restMode === 'immediate') {
      this.candidate = null
      this.deskLossAt = null
      this.scene = REST
      if (this.preview === null && (this.move || this.goal !== REST)) this.setGoal(REST, null)
      else if (!this.settled) this.schedule()
      return
    }
    // A repeated or slow server timestamp can prevent a confirming pair
    // forever. Bound the existing Desk illustration with a local clock.
    const losingDesk = this.scene === EXAMPLE_DESK && target !== EXAMPLE_DESK
    const uncertain = losingDesk && target === REST && restMode === 'uncertain'
    const confirmed = !uncertain && target === this.candidate &&
      now > this.candidateAt && now - this.candidateAt <= 4000
    this.candidate = uncertain ? null : target
    this.candidateAt = now
    if (!this.settled) this.openingPolls += 1
    if (!confirmed) {
      if (!losingDesk) {
        // Indefinitely alternating or slow reports must not hide Home.
        if (!this.settled && this.openingPolls === 3) this.schedule()
        return
      }
      const tick = performance.now()
      this.deskLossAt ??= tick
      if (tick - this.deskLossAt < DESK_GRACE_MS) return
      // The deadline can retire Desk but cannot confirm Cinema.
      target = REST
    }
    this.deskLossAt = null
    this.scene = target
    if (!this.settled && !this.move && this.preview === null) {
      // A fresh player has no previous location. Opening or returning to
      // Home is not a movement or display ignition.
      if (this.goal !== target) this.setGoal(target, null)
      else this.schedule()
      return
    }
    this.followScene()
  }

  followScene() {
    if (!this.settled || !this.scene || this.preview !== null || this.move || sameView(this.goal, this.scene)) return
    const from = this.settled?.view
    const to = this.scene.view
    const track = !from || from === to ? null : from === 'rest' ? to + '-off'
      : to === 'rest' ? 'rest-' + from : to + '-switch'
    this.setGoal(this.scene, track)
  }

  /**
   * @param {unknown} [scene]
   * @param {unknown} [restMode]
   */
  observe(power, now, scene = null, restMode = null) {
    if (this.closed) return
    if (typeof scene === 'string' && ['desk', 'cinema', 'rest'].includes(scene) && !power?.desk && !power?.cinema) {
      this.power = REST
      this.pending = null
      this.observeScene(scene, now, restMode)
      return
    }
    this.deskLossAt = null
    this.scene = this.candidate = null
    const next = observePower(this.power.readings, power, now, this.power.view)
    this.power = next
    if (this.preview !== null) return
    if (this.pending) {
      const { device, target } = this.pending
      const current = next.readings[device]
      const armed = target.readings[device]
      if (!armed || current?.state !== 'on' || current.source !== armed.source ||
          current.observedAt < armed.observedAt) {
        this.pending = null
      } else if (!sameView(next, target)) {
        const outgoing = otherDisplay(device)
        const before = target.readings[outgoing]
        const after = next.readings[outgoing]
        this.pending = null
        if (before?.state === 'on' && after?.state === 'off' &&
            after.source === before.source && after.observedAt > before.observedAt) {
          // The incoming edge is still valid. Settle on the neutral plate before
          // running that device's single-display ignition.
          this.pending = { device, target: next }
          this.setGoal(REST, null)
          return
        }
      } else if (!next.starts.length) {
        // A steady reading must not interrupt the first move or re-arm the queued edge.
        return
      }
    }
    if (sameView(next, this.goal)) return
    const active = this.move
    const since = active ? Math.max(0, active.lastSlot * 1000 / FPS) : 0
    if (active && next.starts.length === 1 && next.desk && next.cinema) {
      const device = next.starts[0]
      const outgoing = otherDisplay(device)
      if (active.to.view === outgoing && active.to[outgoing] && !active.to[device]) {
        this.pending = { device, target: next }
        return
      }
    }
    if (active && active.to.view === next.view) {
      const alternate = active.phase === 'cinema-both' && !next.desk && next.readings.desk?.state === 'off'
        ? 'cinema-switch'
        : active.phase === 'desk-from-cinema' && !next.cinema && next.readings.cinema?.state === 'off'
          ? 'desk-switch' : null
      if (alternate && this.layout.tracks[alternate]) {
        this.startMove(active.from, next, alternate, active.start, Math.max(-1, active.lastSlot - 1))
        return
      }
    }
    if (active && active.to.view === 'rest' && next.starts.length === 1) {
      const related = transitionTrack(active.from, next, false)
      if (since < 650 && related && this.layout.tracks[related]) {
        this.startMove(active.from, next, related, performance.now() - Math.min(since, 350))
        return
      }
      // Finish the current turn before using an earned ignition from the settled Rest pose.
      this.pending = { device: next.starts[0], target: next }
      return
    }
    if (active && next.starts.length === 1 && !(next.desk && next.cinema)) {
      const from = active.from
      const phase = since < 650 ? transitionTrack(from, next, false) : null
      if (phase && this.layout.tracks[phase]) {
        this.startMove(from, next, phase, performance.now())
      } else {
        // The private package has no arbitrary-angle poses. Establish a neutral
        // plate before playing the confirmed ignition, never a fully lit proxy.
        this.pending = { device: next.starts[0], target: next }
        this.setGoal(REST, null)
      }
      return
    }
    const from = this.settled
    const phase = this.reduced ? null : transitionTrack(from, next, !!active)
    this.setGoal(next, phase)
  }

  setReduced(value) {
    if (this.reduced === value) return
    this.reduced = value
    if (value) {
      const pending = this.pending
      this.pending = null
      if (this.move || pending) {
        const next = this.preview !== null ? EXAMPLE_CINEMA : pending ? this.power : this.goal
        if (this.preview !== null) this.preview = 'hold'
        this.setGoal(next, null)
      }
    }
    this.paintedId = null
    this.schedule()
  }

  beginPreview() {
    if (this.closed || this.preview !== null) return
    this.preview = this.reduced ? 'hold' : 'reset'
    this.pending = null
    this.setGoal(this.reduced ? EXAMPLE_CINEMA : REST, null)
  }

  stopPreview() {
    if (this.preview === null) return
    this.preview = null
    this.pending = null
    this.setGoal(this.scene ?? this.power, null)
  }

  setGoal(next, phase) {
    if (phase && this.settled && this.layout.tracks[phase] && !this.reduced) {
      this.startMove(this.settled, next, phase, performance.now())
      return
    }
    if (next.cinema && (!this.goal.cinema || !this.fireEpoch)) this.fireEpoch = performance.now()
    this.goal = next
    this.move = null
    this.generation += 1
    this.schedule()
  }

  startMove(from, to, phase, start, lastSlot = -1) {
    const ignition = phase === 'cinema-off' || phase === 'cinema-both' || phase === 'cinema-switch'
    if (ignition) this.fireEpoch = start + PAN_MS
    this.goal = to
    this.move = { phase, from, to, start, ignition, lastSlot, waitingAt: null }
    this.generation += 1
    this.schedule()
  }

  schedule() {
    if (this.closed || this.raf || this.decoding) return
    this.raf = requestAnimationFrame(now => this.tick(now))
  }

  selection(now, holdIgnition = false) {
    const move = this.move
    if (move) {
      const end = holdIgnition && move.ignition ? FINAL - 1 : FINAL
      const due = Math.min(end, Math.max(0, Math.floor((now - move.start) * FPS / 1000 + 1e-8)))
      const slot = Math.min(due, move.lastSlot + 1)
      const ids = this.layout.tracks[move.phase]
      return {
        slot, move, overdue: due > slot, id: ids[slot], lookahead: ids.slice(slot, slot + 25),
        projection: this.layout.screens.tracks[move.phase][slot],
        appearance: panAppearance(move.from, move.to, move.phase, slot),
      }
    }
    const key = stillKey(this.goal)
    return {
      slot: FINAL, move: null, overdue: false, id: this.layout.stills[key], lookahead: [],
      projection: this.layout.screens.stills[key], appearance: stillAppearance(this.goal),
    }
  }

  warmPaths(next) {
    if (this.reduced) return []
    if (next.view === 'rest') return ['desk-off', 'cinema-off']
    if (next.desk && !next.cinema) return ['cinema-switch', 'cinema-both', 'rest-desk']
    if (!next.desk && next.cinema) return ['desk-switch', 'desk-from-cinema', 'rest-cinema']
    return [next.view === 'desk' ? 'rest-from-desk-both' : 'rest-both']
  }

  fireCanLoad() {
    if (this.closed) return false
    const play = this.currentSelection
    if (!play?.move || play.slot >= 190) return true
    const required = new Set(play.lookahead.slice(0, 14))
    return [...required].every(id => this.cache.ready.has(id))
  }

  async tick(now) {
    this.raf = 0
    if (this.closed) return
    if (this.loadingRoom) return
    if (!this.settled && this.candidate && !this.scene && this.openingPolls < 3 && this.preview === null) return
    const generation = this.generation
    let selection = this.selection(now)
    this.currentSelection = selection
    if (selection.projection && selection.appearance.cinema > 0 && !this.fire.first) {
      this.fire.warmStart()
      if (selection.move?.ignition && selection.slot === FINAL) {
        selection.move.waitingAt ??= now
        selection = this.selection(now, true)
      } else {
        this.schedule()
        return
      }
    }
    const { id, slot, move, lookahead } = selection
    const predictions = this.warmPaths(this.goal).flatMap(name => (this.layout.tracks[name] ?? []).slice(0, 14))
    this.cache.request([id, ...lookahead, ...predictions], !!move, id)
    if (this.closed) return
    if (move && slot <= move.lastSlot) {
      this.schedule()
      return
    }
    const blob = this.cache.get(id)
    // Reproject every camera slot, even when adjacent frames share a JPEG.
    if (this.paintRoom && move) this.paintedId = null
    if (!blob && this.paintedId !== id) {
      // Hold the last authorized plate. Advance only after this original sample arrives.
      if (move) move.waitingAt ??= now
      this.schedule()
      return
    }
    if (this.paintedId !== id) {
      this.decoding = true
      let decoded
      try {
        decoded = await decodeMotionImage(blob)
        if (this.closed || this.generation !== generation) return
        if (decoded.image.width !== this.size[0] || decoded.image.height !== this.size[1]) {
          throw new Error('Unexpected apartment frame size')
        }
        if (this.paintRoom) {
          try {
            this.paintRoom(this.ink, selection, this.goal.view, decoded.image)
            this.room.dataset.panorama = 'true'
          } catch {
            this.stopLighting?.()
            this.paintRoom = null
            delete this.room.dataset.panorama
          }
        }
        if (!this.paintRoom) this.ink.drawImage(decoded.image, 0, 0)
        this.paintedId = id
        this.canvas.hidden = false
        this.onReady()
      } catch (error) {
        if (!this.closed && this.generation === generation) this.onFailure(error)
        return
      } finally {
        decoded?.close()
        this.decoding = false
        if (!this.closed && this.generation !== generation) this.schedule()
      }
    }
    if (move) {
      if (move.waitingAt !== null || selection.overdue) {
        // Discard elapsed stall time from the camera clock. A moving fireplace has
        // its own clock and continues independently when the projector is already on.
        const mediaTime = slot * 1000 / FPS
        move.start = Math.max(move.start, Math.max(now, performance.now()) - mediaTime)
        move.waitingAt = null
      }
      move.lastSlot = slot
    }
    const { appearance, projection } = selection
    this.tint(appearance)
    this.room.dataset.scene = this.goal.view
    this.room.dataset.motion = move && slot < FINAL ? move.phase : 'settled'
    if (move?.ignition && slot === FINAL) this.fireEpoch = performance.now()
    this.fire.update(projection, this.size, appearance.cinema, this.fireEpoch, this.reduced,
      !!move?.ignition && slot < FINAL)
    if (move && slot !== FINAL) {
      this.schedule()
      return
    }

    this.move = null
    this.settled = this.goal
    this.cache.request(predictions, false)
    if (this.preview === 'reset') {
      this.preview = 'desk'
      this.setGoal(EXAMPLE_DESK, 'desk-off')
    } else if (this.preview === 'desk') {
      this.preview = 'hold'
      const switchTrack = !!this.layout.tracks['cinema-switch']
      this.setGoal(switchTrack ? EXAMPLE_CINEMA : { ...EXAMPLE_CINEMA, desk: true },
        switchTrack ? 'cinema-switch' : 'cinema-both')
    } else if (this.scene) {
      this.followScene()
    } else if (this.pending) {
      const { target, device } = this.pending
      this.pending = null
      if (this.power[device] && sameView(this.power, target)) {
        this.setGoal(this.power, transitionTrack(this.settled, { ...this.power, starts: [device] }, false))
      }
    }
  }

  tint(presentation) {
    const colors = apartmentTint(presentation)
    for (const key of ['header', 'wall', 'base', 'warm', 'cool']) {
      this.surface.style.setProperty('--apartment-' + key, colors[key])
    }
    this.surface.style.setProperty('--apartment-spill', colors.spill + '%')
  }

  close() {
    this.closed = true
    this.pending = null
    this.generation += 1
    if (this.raf) cancelAnimationFrame(this.raf)
    this.stopLighting?.()
    this.paintRoom = null
    delete this.room.dataset.panorama
    this.cache.pause(true)
    this.fire.close()
    this.ink.clearRect(0, 0, this.canvas.width, this.canvas.height)
    this.canvas.hidden = true
    delete this.room.dataset.scene
    delete this.room.dataset.motion
    for (const key of ['header', 'wall', 'base', 'warm', 'cool', 'spill']) {
      this.surface.style.removeProperty('--apartment-' + key)
    }
  }
}