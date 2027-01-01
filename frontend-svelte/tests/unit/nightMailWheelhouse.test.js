import { afterEach, describe, expect, it, vi } from 'vitest'

// Load the shipped browser modules without pulling the WebGL runtime into jsdom.
const wheelhouse = '../../static/night-mail/travels/wheelhouse/'
const moduleFor = async (name) => /** @type {any} */ (await vi.importActual(wheelhouse + name + '.js'))
const route = await moduleFor('route')
const { makeAudio } = await moduleFor('audio')
const { makeRadio } = await moduleFor('radio')
const { interfaceFor } = await moduleFor('panel')
const scene = { render: vi.fn(), dispose: vi.fn(), cut: vi.fn(), pin: vi.fn() }
vi.mock('../../static/night-mail/travels/wheelhouse/scene.js', () => ({ makeScene: () => scene }))
const { mount } = await moduleFor('main')

const closeGames = new Set()
afterEach(() => {
  for (const close of closeGames) close()
  closeGames.clear()
  document.body.replaceChildren()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

describe('Moth on the illustrated river', () => {
  it.each([15, 60, 120])('coasts, stops on the bank, reverses and turns in place at %i fps', (fps) => {
    const s = route.makeRun()
    const sail = (seconds, power, turn = 0, brake = false) => {
      const events = []
      for (let i = 0; i < seconds * fps; i++) events.push(...route.tick(s, 1 / fps, power, turn, brake))
      return events
    }
    s.helm = true
    s.head = 0
    sail(2, 1)
    const z = s.z,
      speed = s.speed
    s.helm = false
    sail(1, 1, 1)
    expect(s.z).toBeLessThan(z)
    expect(s.speed).toBeLessThan(speed)
    expect(s.head).toBe(0)
    s.helm = true
    expect(sail(13, 1)).toEqual(['hull'])
    expect(route.blocked(s)).toBe(false)
    const before = s.z
    expect(sail(1, 0)).toEqual([])
    sail(1, -1)
    expect(s.z).toBeGreaterThan(before)
    sail(2, 0, 0, true)
    const stopped = s.z
    sail(1, 0, 1)
    expect(s.head).toBeGreaterThan(0.6)
    expect(s.z).toBe(stopped)
  })
  it('requires direction, matching evidence and a safe approach, even from the wrong dock', () => {
    const s = { ...route.makeRun(), ...route.LANDINGS[1], phase: 'cross', head: 0, light: true }
    expect(route.tie(s)).toBe('silent')
    expect(route.investigate(s, 0)).toBe(false)
    expect(route.aerial(s, Math.PI).power).toBe(0)
    expect(route.aerial(s, 0)).toMatchObject({ i: 1, power: 1, framed: true })
    s.heard = 2
    expect(route.tie(s)).toBe('dark')
    expect(route.investigate(s, 0)).toBe(true)
    expect(route.tie(s)).toBe('other')
    expect(s.phase).toBe('cross')
    Object.assign(s, route.LANDINGS[0], { speed: 6, seen: 3, heard: 3 })
    expect(route.tie(s)).toBe('')
    s.speed = 0
    expect(route.tie(s)).toBe('delivery')
    expect(s.phase).toBe('stamp')
    expect(route.hang(s, 0, -10.5)).toBe(false)
    s.phase = 'pier'
    expect(route.onPier(1.1, -7)).toBe(false)
    expect(route.hang(s, 0, -7)).toBe(false)
    expect(route.hang(s, -3.5, -10.5)).toBe(true)
    expect(s.pane).toBe(-3)
    expect(route.hang(s, 0, -10.5)).toBe(false)
    expect(route.letter(s, 'Pip', 'Vega', 'Portland').sign).toContain('far left')
  })
  it('distinguishes the two calls and awards optional discoveries only on a stop', () => {
    const s = { ...route.makeRun(true), x: 32, z: -106, phase: 'cross', speed: 4 }
    expect(route.tie(s)).toBe('')
    s.speed = 0
    expect(route.tie(s)).toBe('shed')
    expect(s.shelter).toBe(true)
    expect(route.mooring(s)).toBe('')
    expect(route.aerial(s, 0)).toBeNull()
    s.clock = 0.17
    expect([route.tap(s, 0), route.tap(s, 1)]).toEqual(['station', 'answer'])
    s.z = route.BRIDGE
    s.clock = 6
    const events = []
    for (let j = 0; j < 240; j++) events.push(...route.tick(s, 1 / 60, 0, 0, false))
    expect(events).toEqual(['ticket'])
    expect(route.letter(s, 'Pip', 'Vega', 'Portland').body).toMatch(/railway.*shed/)
  })
  it('limits checkpoints to local game facts and rejects malformed or out-of-bounds positions', () => {
    const s = {
      ...route.makeRun(),
      ...route.MILL,
      phase: 'sheet',
      speed: 2,
      helm: true,
      pet: true,
      city: 'Portland',
      cat: 'Pip',
      bins: [1, 2, 3],
    }
    const kept = route.checkpoint(s)
    expect(kept).not.toMatch(/city|Portland|Pip|bins|helm|speed/)
    expect(route.restore(kept)).toMatchObject({ phase: 'sheet', speed: 0, helm: false, pet: true })
    for (const bad of [
      { phase: 'invalid' },
      { phase: 'pier' },
      { pane: 9 },
      { x: 120 },
      { frequency: 200 },
      { seen: 8 },
      { heard: -1 },
      { clock: Infinity },
      { x: 0, z: route.BRIDGE },
    ]) {
      expect(route.restore(route.checkpoint({ ...s, ...bad }))).toBeNull()
    }
    expect(route.restore('not a save')).toBeNull()
  })
})

// Exercise the real input routing, clocks, DOM, and save boundary. Only drawing is stubbed.
function aboard() {
  const host = document.createElement('div')
  document.body.append(host)
  const store = new Map()
  vi.stubGlobal('localStorage', { getItem: (k) => store.get(k), setItem: (k, v) => store.set(k, v) })
  vi.stubGlobal('matchMedia', () => ({ matches: false }))
  let now = 100
  vi.spyOn(performance, 'now').mockImplementation(() => now)
  let draw
  vi.stubGlobal('requestAnimationFrame', (cb) => {
    draw = cb
    return 1
  })
  vi.stubGlobal('cancelAnimationFrame', () => {})
  const start = (extra = {}) => {
    const { dispose } = mount(
      host,
      {},
      {
        slot: 'fake-slot',
        city: 'Portland, OR',
        shortDate: 'Jan 1',
        cat: 'Pip',
        focus: { az: 270, alt: 35, name: 'Vega' },
        stamp: 'Evening',
        ...extra,
      }
    )
    closeGames.add(dispose)
    return dispose
  }
  const $ = (id) => /** @type {any} */ (host.shadowRoot?.getElementById(id))
  const press = (key, type = 'keydown') =>
    window.dispatchEvent(new KeyboardEvent(type, { key, cancelable: true }))
  const step = (seconds = 0.05) => {
    for (let j = 0; j < Math.round(seconds * 60); j++) draw((now += 1000 / 60))
  }
  const key = (k, s = 0.05) => {
    press(k)
    step(s)
    press(k, 'keyup')
  }
  const state = () => scene.render.mock.calls.at(-1)?.[0]
  const pose = () => scene.render.mock.calls.at(-1)?.[1]
  return { host, $, step, press, key, store, start, state, pose }
}
describe('First person controls', () => {
  it('plays from the first radio call to the window and an alternate sailing with no hardware or pointer lock', () => {
    const { start, $, step, key, state, pose, store } = aboard()
    start()
    $('silent').click()
    step()
    expect($('soundState').textContent).toBe('Sound off')
    key('e')
    key('d', 1.6)
    expect($('line').textContent).toContain('lantern paper')
    key('e')
    expect(state().helm).toBe(true)
    key('c')
    $('face').click()
    key('w', 9.4)
    key(' ', 1)
    key('e')
    expect(state().phase).toBe('sheet')
    key('e')
    expect(pose().reading).toBe(true)
    key('ArrowLeft', 0.43)
    key('ArrowUp', 0.29)
    step(3.5)
    expect(state().phase).toBe('cross')
    key('r')
    expect($('line').textContent).toContain(route.calls[0])
    $('repeat').click()
    step(0.15)
    expect($('transmission').classList.contains('flash')).toBe(true)
    step(1.5)
    expect($('transmission').classList.contains('flash')).toBe(false)
    key('r')
    key('b')
    expect(pose().withCat).toBe(true)
    key('g')
    step(0.44)
    expect(state().chart).toBe(true)
    key('c')
    expect($('sketch').querySelector('svg')?.getAttribute('aria-label')).toContain('visible stars')
    key('c')
    key('h')
    expect(pose().withCat).toBe(false)
    key('w', 10.4)
    key(' ', 1)
    key('g')
    step(1.25)
    expect(state().seen).toBe(1)
    key('c')
    $('face').click()
    const distance = route.distance(state(), route.LANDINGS[0])
    key('w', distance / 8.3 + 0.65)
    key(' ', 1)
    key('e')
    expect(state().phase).toBe('stamp')
    key('e')
    expect(state().phase).toBe('pier')
    key('w', 5)
    key('d', 1.7)
    key('e')
    expect(state()).toMatchObject({ phase: 'home', pane: 3 })
    key('e')
    expect($('print').textContent).toContain('far right')
    expect($('sign').textContent).toBe('Pip')
    expect($('letter').textContent).toContain('Vega')
    expect([...store.keys()]).toEqual(['night-mail:mill-1:fake-slot'])
    $('again').click()
    step()
    expect(state()).toMatchObject({ phase: 'call', mark: 1, chart: false })
  })
  it('keeps progress from a newer tab on pause, pagehide and exit', () => {
    const { start, $, step, store } = aboard()
    start()
    $('silent').click()
    step()
    $('pause').click()
    const newer = route.checkpoint({ ...route.makeRun(), phase: 'mill', frequency: 73 })
    store.set('night-mail:mill-1:fake-slot', newer)
    window.dispatchEvent(new Event('pagehide'))
    expect($('save').textContent).toContain('another tab')
    $('exit').click()
    expect([...store.values()]).toEqual([newer])
    $('silent').click()
    step()
    expect($('goal').textContent).toContain('West Mill')
  })
  it('uses mouse movement with no buttons pressed, pauses on blur, and releases all input on exit', () => {
    const { host, start, $, step, press, key, state, pose } = aboard()
    const dispose = start()
    $('silent').click()
    step()
    const canvas = host.shadowRoot?.querySelector('canvas')
    const move = () =>
      canvas?.dispatchEvent(
        new MouseEvent('mousemove', { bubbles: true, composed: true, buttons: 0, movementX: 78, movementY: 12 })
      )
    move()
    expect(pose().yaw).toBeGreaterThan(0.2)
    key('f')
    expect(pose().yaw).toBe(0)
    press('w')
    step(0.3)
    window.dispatchEvent(new Event('blur'))
    const before = state().clock
    step(1)
    expect($('settings').hidden).toBe(false)
    expect(state().clock).toBe(before)
    $('free').click()
    const z = pose().pz
    move()
    step(1)
    expect(pose().pz).toBe(z)
    expect(pose().yaw).toBe(0)
    dispose()
    dispose()
    expect(scene.dispose).toHaveBeenCalledTimes(1)
    expect(press('e')).toBe(true)
  })
})

describe('Radio and sound', () => {
  it('can retry an unavailable audio context and creates both sound-check bells with audible samples', async () => {
    const checks = []
    const statuses = []
    let close = 0
    vi.stubGlobal(
      'AudioContext',
      class {
        constructor() {
          throw Error('No audio')
        }
      }
    )
    const audio = makeAudio((s) => statuses.push(s))
    closeGames.add(() => audio.dispose())
    expect(await audio.start()).toBe(false)
    expect(statuses).toContain('blocked')
    const param = () => ({ value: 0, setTargetAtTime: vi.fn(), cancelScheduledValues: vi.fn() })
    vi.stubGlobal(
      'AudioContext',
      class {
        state = 'suspended'
        currentTime = 0
        resume() {
          this.state = 'running'
          return Promise.resolve()
        }
        suspend() {
          this.state = 'suspended'
          return Promise.resolve()
        }
        close() {
          close++
          this.state = 'closed'
          return Promise.resolve()
        }
        createGain() {
          return { gain: param(), connect() {}, disconnect() {} }
        }
        createBuffer(ch, count) {
          const data = new Float32Array(count)
          return { getChannelData: () => data }
        }
        createBufferSource() {
          const source = {
            buffer: /** @type {any} */ (null),
            connect() {},
            stop() {},
            playbackRate: param(),
            start(t) {
              checks.push({ t, pcm: source.buffer.getChannelData(0) })
            },
          }
          return source
        }
      }
    )
    expect(await audio.start()).toBe(true)
    expect(audio.check()).toBe(true)
    expect(checks.map((c) => c.t)).toEqual([0, 0.37, 0.83])
    for (const { pcm } of checks) {
      expect(pcm.every(Number.isFinite)).toBe(true)
      expect(pcm.some((x) => Math.abs(x) > 0.1)).toBe(true)
      expect(pcm.every((x) => Math.abs(x) < 0.3)).toBe(true)
    }
    audio.update({ volume: 1, duck: true })
    expect(audio.check()).toBe(false)
    audio.mute(true)
    expect(audio.cue('radio')).toBe(false)
    audio.dispose()
    expect(close).toBe(1)
  })
  it('keeps the original on exit to the helm, cancels a late response and releases media on stop', async () => {
    const host = document.createElement('div')
    const ui = interfaceFor(host)
    const { $ } = ui
    const s = route.makeRun()
    const kept = vi.fn(),
      pause = vi.fn(),
      revoke = vi.fn()
    const trip = {
      media: vi.fn().mockResolvedValue(new Uint8Array(1)),
      recordings: [
        {
          id: 6,
          mode: 'weather',
          time: 'Monday',
          band: 'test',
          title: 'Forecast',
          evidence: 'Test only',
          bins: [1, 2],
        },
        {
          id: 7,
          mode: 'air',
          time: 'Monday',
          band: 'test',
          title: 'Two messages',
          evidence: 'Test only',
          bins: [1, 1],
        },
      ],
    }
    vi.stubGlobal(
      'URL',
      class extends URL {
        static createObjectURL() {
          return 'blob:fake'
        }
        static revokeObjectURL = revoke
      }
    )
    vi.stubGlobal(
      'Audio',
      class {
        play() {
          return Promise.resolve()
        }
        pause = pause
        removeAttribute() {}
        load() {}
      }
    )
    let level = 0.5
    const radio = makeRadio(ui, trip, {
      run: () => s,
      kept,
      releaseMix() {},
      volume: () => level,
      muted: () => true,
    })
    const choose = (i) => $('list').children[i].onclick()
    radio.open()
    $('shelfTab').click()
    await choose(1)
    expect(trip.media).not.toHaveBeenCalled()
    expect(kept).toHaveBeenCalledOnce()
    await choose(0)
    expect($('received').textContent).toContain('Play recording only')
    await $('received').querySelector('button').onclick()
    expect(radio.playing()).toBe(true)
    radio.close(true)
    expect(radio.nowPlaying()).toBe(trip.recordings[0])
    expect(pause).not.toHaveBeenCalled()
    radio.close()
    expect(pause).toHaveBeenCalledOnce()
    expect(revoke).toHaveBeenCalledWith('blob:fake')
    expect(radio.nowPlaying()).toBeNull()
    radio.open()
    $('shelfTab').click()
    const pending = choose(0)
    await choose(1)
    await pending
    expect($('received').textContent).toContain('Two messages')
    expect($('received').querySelector('button')).toBeNull()
    level = 0
    await choose(0)
    expect($('received').textContent).toContain('Master volume is at zero')
    expect($('received').querySelector('button')).toBeNull()
    level = 0.5
    trip.media.mockRejectedValueOnce(new Error('Missing'))
    await choose(0)
    expect($('received').textContent).toContain('Media unavailable')
    expect(radio.playing()).toBe(false)
    radio.close()

    // The R shortcut must stop the recording even before leaving the panel.
    // E instead lets the player carry it back to the helm or the paper.
    const session = aboard()
    session.start(trip)
    session.$('silent').click()
    const play = async () => {
      session.key('r')
      session.$('shelfTab').click()
      await session.$('list').children[0].onclick()
      await session.$('received').querySelector('button').onclick()
      session.step()
    }
    pause.mockClear()
    await play()
    session.key('r')
    expect(session.$('radio').hidden).toBe(true)
    expect(pause).toHaveBeenCalledOnce()
    await play()
    session.key('e')
    expect(pause).toHaveBeenCalledOnce()
    Object.assign(session.state(), route.MILL, { phase: 'sheet' })
    session.key('e')
    expect(session.pose().reading).toBe(true)
    session.key('r')
    expect(pause).toHaveBeenCalledTimes(2)
    expect(session.pose().reading).toBe(true)
  })
})
