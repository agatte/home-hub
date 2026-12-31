import { afterEach, describe, expect, it, vi } from 'vitest'
import { MotionFrameCache, MotionVersionError } from '../../src/lib/quietAtlas/apartmentMotionAssets.js'
import { ApartmentMotionPlayer } from '../../src/lib/quietAtlas/apartmentMotionPlayer.js'
import { observePower, transitionTrack } from '../../src/lib/quietAtlas/apartmentMotionState.js'

const rest = { view: 'rest', desk: false, cinema: false, readings: {}, starts: [] }

function evidence(desk, cinema, at, source = 'screen') {
  return {
    desk: desk ? { state: desk, source: source + '-desk', observedAt: at } : null,
    cinema: cinema ? { state: cinema, source: source + '-cinema', observedAt: at } : null,
  }
}

function read(before, desk, cinema, time, source) {
  return observePower(before?.readings, evidence(desk, cinema, time, source), time, before?.view)
}

afterEach(() => vi.unstubAllGlobals())

describe('apartment power evidence', () => {
  it('requires a same-source fresh off-to-on observation and keeps watching out of it', () => {
    const unknown = observePower({}, { activity: 'Watching' }, 10000)
    expect(unknown.view).toBe('rest')
    expect(read(unknown, null, 'on', 10001).starts).toEqual([])
    const off = read(unknown, 'off', 'off', 10002)
    const on = read(off, 'off', 'on', 10003)
    expect(on.starts).toEqual(['cinema'])
    expect(transitionTrack(off, on, false)).toBe('cinema-off')
    expect(read(on, 'off', 'on', 10004).starts).toEqual([])
    expect(read(off, 'off', 'on', 10003, 'replacement').starts).toEqual([])
    expect(read(off, 'off', 'on', 19003).starts).toEqual([])
    expect(read(off, 'off', 'on', 10001).starts).toEqual([])
  })

  it('keeps confirmed ignition when the formerly active display switches off in the same sample', () => {
    const desk = read(null, 'on', 'off', 20000)
    const cinema = read(desk, 'off', 'on', 20001)
    expect(transitionTrack(desk, cinema, false)).toBe('cinema-switch')
    expect(transitionTrack(desk, cinema, true)).toBeNull()
    const switchedBack = read(cinema, 'on', 'off', 20002)
    expect(transitionTrack(cinema, switchedBack, false)).toBe('desk-switch')
    expect(transitionTrack(desk, read(desk, 'on', 'on', 20002), false)).toBe('cinema-both')
    expect(transitionTrack(desk, read(desk, null, 'on', 20002), false)).toBeNull()
  })

  it('drops a scene when trustworthy power disappears without inventing an off transition', () => {
    const cinema = read(null, 'off', 'on', 30000)
    const unknown = observePower(cinema.readings, {}, 38001, cinema.view)
    expect(unknown.view).toBe('rest')
    expect(transitionTrack(cinema, unknown, false)).toBeNull()
    expect(read(unknown, 'off', 'on', 38002).starts).toEqual([])
  })
})

function fakePlayer() {
  const room = document.createElement('figure')
  const canvas = document.createElement('canvas')
  const fire = document.createElement('canvas')
  fire.hidden = true
  room.append(canvas, fire)
  Object.defineProperties(room, { clientWidth: { value: 1472 }, clientHeight: { value: 699 } })
  const draws = []
  for (const [element, name] of /** @type {[HTMLCanvasElement, string][]} */ ([[canvas, 'room'], [fire, 'fire']])) {
    const context = { clearRect() {}, drawImage(image) { draws.push([name, image.id]) } }
    vi.spyOn(element, 'getContext').mockReturnValue(/** @type {CanvasRenderingContext2D} */ (/** @type {unknown} */ (context)))
  }
  vi.stubGlobal('createImageBitmap', async blob => ({ id: blob.id, width: 1280, height: 720, close() {} }))
  vi.stubGlobal('requestAnimationFrame', () => 1)
  vi.stubGlobal('cancelAnimationFrame', () => {})
  const quad = [410, 115, 825, 123, 830, 435, 408, 426]
  const track = Array(211).fill(30)
  track[209] = 209
  track[210] = 210
  const projector = Array(211).fill(null)
  projector[210] = quad
  const layout = {
    tracks: Object.fromEntries(['desk-off','desk-from-cinema','cinema-off','cinema-both','cinema-switch','rest-desk'].map(name => [name, track])),
    stills: { rest: 1, desk: 2, cinema: 210, 'cinema-both': 210, 'desk-both': 3 },
    screens: {
      tracks: Object.fromEntries(['desk-off','desk-from-cinema','cinema-off','cinema-both','cinema-switch','rest-desk'].map(name => [name, projector])),
      stills: { rest: null, desk: null, cinema: quad, 'cinema-both': quad, 'desk-both': null },
    },
  }
  const player = new ApartmentMotionPlayer(room, canvas, fire, room, 'desktop', '/private', layout, () => {}, vi.fn())
  player.schedule = vi.fn()
  player.cache.request = vi.fn()
  player.cache.get = id => ({ id })
  player.fire.prime = vi.fn()
  return { player, fire, draws }
}

describe('ignition playback', () => {
  it.each(['cinema-off','cinema-both','cinema-switch'])('keeps %s on the last ignition frame until phase zero can paint atomically', async phase => {
    const { player, fire, draws } = fakePlayer()
    const next = read(null, 'off', 'on', 10000)
    player.startMove(rest, next, phase, 0, 208)
    await player.tick(6990)
    await player.tick(7010)
    expect(draws).toEqual([['room', 209]])
    expect(fire.hidden).toBe(true)
    expect(player.move).not.toBeNull()
    player.fire.first = /** @type {typeof player.fire.first} */ (/** @type {unknown} */ ({ image: { id: 0 }, close() {} }))
    await player.tick(7035)
    expect(draws).toEqual([['room', 209], ['room', 210], ['fire', 0]])
    expect(fire.hidden).toBe(false)
    expect(player.move).toBeNull()
    player.close()
  })

  it.each([['desk', 1830], ['desk', 6000], ['cinema', 1830], ['cinema', 6000]])(
    'queues a second display during the %s turn at %d ms and replays only its earned cue', async (first, at) => {
      const { player } = fakePlayer()
      const deskFirst = first === 'desk'
      const off = read(null, 'off', 'off', 10000)
      const initial = read(off, deskFirst ? 'on' : 'off', deskFirst ? 'off' : 'on', 10001)
      const firstPhase = deskFirst ? 'desk-off' : 'cinema-off'
      const secondPhase = deskFirst ? 'cinema-both' : 'desk-from-cinema'
      player.power = initial
      player.startMove(off, initial, firstPhase, performance.now() - at)
      const firstMove = player.move
      if (firstMove) firstMove.lastSlot = Math.floor(at * .03)
      player.observe(evidence('on', 'on', 10002), 10002)
      expect(player.move).toBe(firstMove)
      expect(player.pending?.device).toBe(deskFirst ? 'cinema' : 'desk')
      player.observe(evidence('on', 'on', 10003), 10003)
      expect(player.move).toBe(firstMove)
      player.fire.first = /** @type {typeof player.fire.first} */ (/** @type {unknown} */ ({ image: { id: 0 }, close() {} }))
      if (firstMove) firstMove.lastSlot = 209
      await player.tick((firstMove?.start ?? 0) + 7010)
      expect(player.pending).toBeNull()
      expect(player.move?.phase).toBe(secondPhase)
      const secondMove = player.move
      player.observe(evidence('on', 'on', 10004), 10004)
      expect(player.move).toBe(secondMove)
      player.close()
    },
  )

  it('cancels the queued ignition when its power goes unknown before the first turn ends', () => {
    const { player } = fakePlayer()
    const off = read(null, 'off', 'off', 10000)
    const desk = read(off, 'on', 'off', 10001)
    player.power = desk
    player.startMove(off, desk, 'desk-off', performance.now() - 1830)
    player.observe(evidence('on', 'on', 10002), 10002)
    expect(player.pending?.device).toBe('cinema')
    player.observe(evidence('on', null, 10003), 10003)
    expect(player.pending).toBeNull()
    expect(player.move?.phase).toBe('desk-off')
    player.close()
  })

  function queueWhileTurning(player, outgoing) {
    const deskFirst = outgoing === 'desk'
    const off = read(null, 'off', 'off', 10000)
    const one = read(off, deskFirst ? 'on' : 'off', deskFirst ? 'off' : 'on', 10010)
    player.power = one
    player.startMove(off, one, deskFirst ? 'desk-off' : 'cinema-off', 0, 54)
    player.observe(evidence('on', 'on', 11840), 11840)
    const incoming = deskFirst ? 'cinema' : 'desk'
    expect(player.pending?.device).toBe(incoming)
    if (player.move) player.move.lastSlot = 99
    return incoming
  }

  it.each(['desk', 'cinema'])('keeps the queued ignition when the outgoing %s reports off', async outgoing => {
    const { player, draws } = fakePlayer()
    const incoming = queueWhileTurning(player, outgoing)
    const desk = incoming === 'desk' ? 'on' : 'off'
    const cinema = incoming === 'cinema' ? 'on' : 'off'
    player.observe(evidence(desk, cinema, 13340), 13340)
    expect(player.goal.view).toBe('rest')
    expect(player.move).toBeNull()
    expect(player.pending?.device).toBe(incoming)
    player.observe(evidence(desk, cinema, 13450), 13450)
    expect(player.pending?.device).toBe(incoming)
    expect(player.move).toBeNull()
    await player.tick(performance.now())
    expect(draws).toEqual([['room', 1]])
    expect(player.pending).toBeNull()
    expect(player.move?.phase).toBe(incoming + '-off')
    const ignition = player.move
    player.observe(evidence(desk, cinema, 13550), 13550)
    expect(player.move).toBe(ignition)
    player.close()
  })

  it('does not treat a missing outgoing reading as an explicit switch-off', () => {
    const { player } = fakePlayer()
    queueWhileTurning(player, 'desk')
    player.observe(evidence(null, 'on', 13340), 13340)
    expect(player.pending).toBeNull()
    expect(player.move).toBeNull()
    player.close()
  })

  it.each(['off', 'unknown', 'source change', 'reduced motion', 'lock'])(
    'cancels an earned edge during the neutral hold on %s', change => {
      const { player } = fakePlayer()
      queueWhileTurning(player, 'desk')
      player.observe(evidence('off', 'on', 13340), 13340)
      expect(player.pending?.device).toBe('cinema')
      if (change === 'off') player.observe(evidence('off', 'off', 13400), 13400)
      if (change === 'unknown') player.observe(evidence('off', null, 13400), 13400)
      if (change === 'source change') player.observe(evidence('off', 'on', 13400, 'other'), 13400)
      if (change === 'reduced motion') player.setReduced(true)
      if (change === 'lock') player.close()
      expect(player.pending).toBeNull()
      expect(player.move).toBeNull()
      player.close()
    },
  )

  it('holds the last visible plate and resumes at the next exact ignition slot after starvation', async () => {
    vi.stubGlobal('performance', { now: () => 5130 })
    const { player, draws } = fakePlayer()
    const next = read(null, 'off', 'on', 10000)
    const track = Array.from({ length: 211 }, (_, index) => index + 1000)
    player.layout.tracks['cinema-off'] = track
    player.startMove(rest, next, 'cinema-off', 0, 118)
    let ready = false
    player.cache.get = id => id !== 1119 || ready ? { id } : undefined

    await player.tick(3990)
    await player.tick(5100)
    expect(draws).toEqual([])
    expect(player.move?.lastSlot).toBe(118)
    ready = true
    await player.tick(5130)
    expect(draws).toEqual([['room', 1119]])
    expect(player.move?.lastSlot).toBe(119)
    expect(player.move?.start).toBeCloseTo(5130 - 119 * 1000 / 30)
    await player.tick(5164)
    expect(draws.at(-1)).toEqual(['room', 1120])
    expect(player.move?.lastSlot).toBe(120)
    player.close()
  })

  it('keeps the seven-second media clock when the original frames are ready', async () => {
    const { player } = fakePlayer()
    const end = read(null, 'on', 'off', 10000)
    player.startMove(rest, end, 'desk-off', 0, 208)
    await player.tick(6990)
    expect(player.move?.start).toBe(0)
    expect(player.move?.lastSlot).toBe(209)
    await player.tick(7000.1)
    expect(player.move).toBeNull()
    player.close()
  })

  it('rebranches nearly simultaneous changes without rewinding the camera or rearming the cue', () => {
    const { player } = fakePlayer()
    const desk = read(null, 'on', 'off', 10000)
    player.settled = desk
    player.goal = desk
    player.power = desk
    player.observe(evidence('on', 'on', 10001), 10001)
    const start = player.move?.start
    expect(player.move?.phase).toBe('cinema-both')
    player.observe(evidence('off', 'on', 10002), 10002)
    expect(player.move?.phase).toBe('cinema-switch')
    expect(player.move?.start).toBe(start)
    player.observe(evidence('off', 'on', 10003), 10003)
    expect(player.move?.start).toBe(start)
    player.close()
  })

  it('preserves one confirmed ignition when an unrelated turn is interrupted', async () => {
    const { player } = fakePlayer()
    const off = read(null, 'off', 'off', 10000)
    const desk = read(off, 'on', 'off', 10001)
    player.power = desk
    player.startMove(off, desk, 'desk-off', performance.now() - 1500, 45)
    player.observe(evidence('off', 'on', 10002), 10002)
    expect(player.goal.view).toBe('rest')
    expect(player.move).toBeNull()
    await player.tick(performance.now())
    expect(player.move?.phase).toBe('cinema-off')
    const start = player.move?.start
    player.observe(evidence('off', 'on', 10003), 10003)
    expect(player.move?.start).toBe(start)
    player.close()
  })

  it('retargets from the opening hold when the old screen reported off first', () => {
    const { player } = fakePlayer()
    const desk = read(null, 'on', 'off', 10000)
    player.settled = desk
    player.goal = desk
    player.power = desk
    player.observe(evidence('off', 'off', 10001), 10001)
    expect(player.move?.phase).toBe('rest-desk')
    player.observe(evidence('off', 'on', 10002), 10002)
    expect(player.move?.phase).toBe('cinema-switch')
    player.close()
  })
})

describe('exact private frames in page memory', () => {
  it('invalidates a superseded catalog immediately without cycling old frame URLs', async () => {
    let denied
    const failure = new Promise(resolve => { denied = resolve })
    const fetchMock = vi.fn(async () => ({ status: 409, ok: false }))
    vi.stubGlobal('fetch', fetchMock)
    const cache = new MotionFrameCache('/private/old', 'desktop', vi.fn(), error => {
      cache.pause(true)
      denied(error)
    })
    cache.request([4, 9], true, 4)
    expect(await failure).toBeInstanceOf(MotionVersionError)
    expect(cache.get(4)).toBeUndefined()
    expect(fetchMock).toHaveBeenCalledOnce()
  })

  it('loads each frame ID once, shares it across later windows, and clears it on disposal', async () => {
    let downloaded = () => {}
    const download = new Promise(resolve => { downloaded = () => resolve(undefined) })
    const fetchMock = vi.fn(async (_url, _options) => {
      const data = new Uint8Array(14)
      const view = new DataView(data.buffer)
      view.setUint32(4, 1, true)
      view.setUint32(8, 2, true)
      data.set([71, 89], 12)
      return { ok: true, arrayBuffer: async () => data.buffer, status: 200 }
    })
    vi.stubGlobal('fetch', fetchMock)
    const cache = new MotionFrameCache('/private', 'desktop', downloaded, vi.fn())
    cache.request([4, 4, 9], true, 4)
    await download
    expect(fetchMock).toHaveBeenCalledOnce()
    expect(fetchMock.mock.calls[0][0]).toBe('/private/frames/4,9')
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ cache: 'no-store', credentials: 'same-origin' })
    expect(cache.get(9)?.size).toBe(1)
    cache.request([9, 4, 9], true, 9)
    expect(fetchMock).toHaveBeenCalledOnce()
    expect(cache.bytes).toBe(2)
    cache.pause(true)
    expect(cache.get(4)).toBeUndefined()
    expect(cache.bytes).toBe(0)
  })
})

describe('illustrated activity without display readings', () => {
  function setup() {
    const { player } = fakePlayer()
    player.settled = rest
    let now = 10000
    const poll = scene => player.observe({}, now += 1500, scene)
    const confirm = scene => { poll(scene); poll(scene) }
    return { player, poll, confirm }
  }

  it.each(['desk', 'cinema', 'rest'])('reopens directly at %s without replaying arrival', async scene => {
    for (let visit = 0; visit < 2; visit++) {
      const { player, draws } = fakePlayer()
      player.fire.first = /** @type {typeof player.fire.first} */ (/** @type {unknown} */ ({ image: { id: 0 }, close() {} }))
      player.observe({}, 10000, scene)
      await player.tick(50)
      expect(draws).toEqual([])
      player.observe({}, 11500, scene)
      await player.tick(100)
      expect(player.settled?.view).toBe(scene)
      expect(player.move).toBeNull()
      expect(draws[0]).toEqual(['room', player.layout.stills[scene]])
      player.observe({}, 13000, scene)
      expect(player.move).toBeNull()
      player.close()
    }
  })

  it('requires a matching pair on return, then pans on a real change', async () => {
    const { player, draws } = fakePlayer()
    player.observe({}, 10000, 'rest')
    player.observe({}, 11500, 'desk')
    await player.tick(100)
    expect(draws).toEqual([])
    player.observe({}, 13000, 'desk')
    await player.tick(200)
    expect(player.move).toBeNull()
    player.observe({}, 14500, 'cinema')
    expect(player.move).toBeNull()
    player.observe({}, 16000, 'cinema')
    expect(player.move?.phase).toBe('cinema-switch')
    player.close()
  })

  it('uses a neutral still if three opening polls disagree', async () => {
    const { player, draws } = fakePlayer()
    player.observe({}, 10000, 'desk')
    player.observe({}, 11500, 'cinema')
    player.observe({}, 13000, 'desk')
    await player.tick(100)
    expect(draws).toEqual([['room', 1]])
    expect(player.move).toBeNull()
    player.close()
  })

  it('uses the current still on a browser without panorama support', async () => {
    const { player, draws } = fakePlayer()
    vi.stubGlobal('WebGL2RenderingContext', undefined)
    player.enableLighting('/fixture')
    player.observe({}, 10000, 'desk')
    player.observe({}, 11500, 'desk')
    await player.tick(100)
    expect(draws).toEqual([['room', 2]])
    expect(player.move).toBeNull()
    player.close()
  })

  it('pans once on arrival, ignores a brief gap and follows the latest stable scene after a turn', async () => {
    const { player, poll, confirm } = setup()
    poll('desk')
    expect(player.move).toBeNull()
    poll('desk')
    const arrival = player.move
    if (!arrival) throw new Error('Expected desk arrival')
    expect(arrival.phase).toBe('desk-off')
    poll('rest')
    confirm('desk')
    confirm('cinema')
    expect(player.move).toBe(arrival)
    arrival.lastSlot = 209
    await player.tick(arrival.start + 7010)
    expect(player.move?.phase).toBe('cinema-switch')
    const turn = player.move
    confirm('cinema')
    expect(player.move).toBe(turn)
    expect(player.power.readings).toEqual({})
    expect(player.pending).toBeNull()
  })

  it('holds an illustrated desk through repeated uncertain samples, then expires once', async () => {
    let clock = 0
    vi.stubGlobal('performance', { now: () => clock })
    const { player, confirm } = setup()
    confirm('desk')
    if (!player.move) throw new Error('Expected desk arrival')
    player.move.lastSlot = 209
    await player.tick(7000)
    expect(player.settled?.view).toBe('desk')
    const gap = (ms, at) => {
      clock = ms
      player.observe({}, at, 'rest', 'uncertain')
    }
    gap(0, 15000)
    gap(1500, 16500)
    expect(player.move).toBeNull()
    player.observe({}, 18000, 'desk')
    player.observe({}, 19500, 'desk')
    expect(player.move).toBeNull()
    // Another gap gets a fresh, monotonic deadline even if wall time jumps.
    gap(5000, 21000)
    gap(12999, 900000)
    expect(player.move).toBeNull()
    gap(13000, 900000)
    expect(player.move?.phase).toBe('rest-desk')
    const departure = player.move
    gap(14500, 901500)
    expect(player.move).toBe(departure)
    if (!player.move) throw new Error('Expected desk departure')
    player.move.lastSlot = 209
    await player.tick(20000)
    expect(player.settled?.view).toBe('rest')
    expect(player.move).toBeNull()
  })

  it.each([
    { label: 'slow Rest', scene: 'rest', step: 4100, stamp: 4100 },
    { label: 'frozen Rest', scene: 'rest', step: 1500, stamp: 0 },
    { label: 'slow Cinema', scene: 'cinema', step: 4100, stamp: 4100 },
    { label: 'frozen Cinema', scene: 'cinema', step: 1500, stamp: 0 },
  ])('bounds loss of Desk on $label without confirming an invalid pair', async ({ scene, step, stamp }) => {
    let clock = 1000
    vi.stubGlobal('performance', { now: () => clock })
    const { player } = fakePlayer()
    player.observe({}, clock, 'desk')
    clock = 2500
    player.observe({}, clock, 'desk')
    await player.tick(clock)
    expect(player.settled?.view).toBe('desk')
    for (let i = 0; i < 8; i++) {
      clock = 4000 + i * step
      player.observe({}, 4000 + i * stamp, scene)
      if (clock < 12000) expect(player.move).toBeNull()
      else expect(player.move?.phase).toBe('rest-desk')
    }
    expect(player.move?.start).toBe(4000 + Math.ceil(8000 / step) * step)
  })

  it('keeps one deadline through mixed misses and honors a valid pair on the boundary', async () => {
    let clock = 0
    vi.stubGlobal('performance', { now: () => clock })
    const { player } = fakePlayer()
    player.observe({}, 1000, 'desk')
    player.observe({}, 2500, 'desk')
    await player.tick(clock)
    player.observe({}, 4000, 'rest')
    clock = 2500
    player.observe({}, 6500, 'rest', 'uncertain')
    clock = 4000
    player.observe({}, 8000, 'cinema')
    expect(player.move).toBeNull()
    clock = 8000
    player.observe({}, 12000, 'cinema')
    expect(player.move?.phase).toBe('cinema-switch')
  })

  it('does not let alternating weak and unconfirmed observations renew Desk', async () => {
    let clock = 0
    vi.stubGlobal('performance', { now: () => clock })
    const { player } = fakePlayer()
    player.observe({}, 1000, 'desk')
    player.observe({}, 2500, 'desk')
    await player.tick(clock)
    player.observe({}, 4000, 'rest')
    clock = 4000
    player.observe({}, 8000, 'cinema')
    clock = 7999
    player.observe({}, 11999, 'rest', 'uncertain')
    expect(player.move).toBeNull()
    clock = 8000
    player.observe({}, 12000, 'rest')
    expect(player.move?.phase).toBe('rest-desk')
  })

  it('keeps genuine room changes and power independent of the desk grace period', async () => {
    const { player, confirm } = setup()
    confirm('desk')
    if (!player.move) throw new Error('Expected desk arrival')
    player.move.lastSlot = 209
    await player.tick(player.move.start + 7000)
    player.observe({}, 14000, 'rest', 'uncertain')
    confirm('cinema')
    expect(player.move?.phase).toBe('cinema-switch')
    player.observe({}, 17500, 'rest', 'immediate')
    expect(player.move).toBeNull()
    expect(player.goal.view).toBe('rest')
    await player.tick(18000)
    expect(player.settled?.view).toBe('rest')
    player.observe(evidence('on', 'off', 19000), 19000, 'rest', 'uncertain')
    expect(player.goal.view).toBe('desk')
    expect(player.move).toBeNull()
  })

  it('never opens on a remembered desk or extends an uncertain view through a hold', async () => {
    const { player } = fakePlayer()
    player.setReduced(true)
    player.observe({}, 10000, 'rest', 'uncertain')
    player.observe({}, 11500, 'rest', 'uncertain')
    await player.tick(100)
    expect(player.settled?.view).toBe('rest')
    player.observe({}, 13000, 'desk')
    player.observe({}, 14500, 'desk')
    await player.tick(150)
    player.observe({}, 16000, 'rest', 'uncertain')
    player.observe({}, 17500, 'rest', 'uncertain')
    expect(player.goal.view).toBe('desk')
    player.observe({}, 19000, 'rest', 'immediate')
    expect(player.goal.view).toBe('rest')
    expect(player.move).toBeNull()
    player.close()
    player.observe({}, 20500, 'desk')
    expect(player.goal.view).toBe('rest')
  })

  it('selects the reverse switch and returns to rest', () => {
    const { player, confirm } = setup()
    player.layout.tracks['desk-switch'] = player.layout.tracks['desk-off']
    player.goal = player.settled = read(null, 'off', 'on', 9000)
    confirm('desk')
    expect(player.move?.phase).toBe('desk-switch')
    player.move = null
    player.settled = player.goal
    confirm('rest')
    expect(player.move).toMatchObject({ phase: 'rest-desk' })
  })

  it('uses stills in reduced motion and returns from preview to current activity', () => {
    const { player, confirm } = setup()
    player.setReduced(true)
    confirm('cinema')
    expect(player.goal.view).toBe('cinema')
    player.beginPreview()
    confirm('desk')
    expect(player.goal.view).toBe('cinema')
    player.stopPreview()
    expect(player.goal.view).toBe('desk')
    expect(player.move).toBeNull()
    player.observe(evidence('off', 'on', 20000), 20000, 'desk')
    expect(player.goal.view).toBe('cinema')
  })
})
