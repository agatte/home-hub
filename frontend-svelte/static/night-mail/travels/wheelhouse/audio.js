// Fictional wheelhouse effects. No microphone, files or receiver input.
const rate = 16000
const { sin, exp, abs, PI } = Math
const tau = PI * 2
const unit = (n) => (Number.isFinite(n) ? Math.max(0, Math.min(1, n)) : 0)
const beds = { water: 6.8, engine: 1.63, mill: 2.64, train: 2.1, shore: 4.7, hiss: 1.81, pulse: 1.6 }
const cues = {
  purr: 2.6,
  paper: 0.5,
  bell: 0.94,
  whistle: 1.23,
  radio: 0.35,
  step: 0.27,
  hull: 0.7,
  delivery: 0.56,
  rope: 0.8,
  click: 0.09,
  station: 0.11,
  answer: 0.36,
}

// Synthesize once per sound. Shape each impact and its resonance separately.
function render(ctx, name) {
  const loop = Object.hasOwn(beds, name)
  const seconds = loop ? beds[name] : cues[name]
  const size = Math.round(rate * seconds)
  const blend = loop ? rate * 0.055 : 0
  const buffer = ctx.createBuffer(1, size, rate)
  const pcm = buffer.getChannelData(0)
  let seed = size,
    low = 0,
    mid = 0,
    air = 0,
    phase = 0,
    dc = 0
  const knock = (t, hz) =>
    t < 0 ? 0 : (sin(hz * tau * t) + 0.58 * sin(1.79 * hz * tau * t) + 1.5 * mid) * exp(-29 * t)

  for (let i = 0; i < size + blend; i++) {
    const t = i / rate
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
    const noise = seed / 2147483648 - 1
    low += 0.074 * (noise - low)
    mid += 0.27 * (noise - mid)
    air += 0.72 * (noise - air)
    const spray = air - mid
    let x = 0
    if (name === 'water') {
      const crest = Math.max(0, sin(5.2 * t + 1.4 * sin(2.8 * t))) ** 3
      x = low * (1.4 + 0.48 * sin(2.3 * t)) + (mid - low) * (0.42 + 2 * crest) + 0.24 * crest * spray
    } else if (name === 'engine') {
      // Uneven exhaust strokes, with enough upper harmonics for small speakers.
      phase += (26 + 0.65 * sin(15 * t) + mid) / rate
      const stroke = phase % 1
      x = (0.9 * sin(tau * stroke * 6) + 0.6 * sin(tau * stroke * 9) + 2.6 * mid) * exp(-4.5 * stroke)
      x += 0.37 * sin(tau * phase * 4) + low
    } else if (name === 'mill') {
      const gear = (t * 4.7) % 1
      x = low + 0.34 * sin(1050 * t + 0.64 * sin(11 * t)) + (2 * mid + 0.65 * sin(2310 * t)) * exp(-6 * gear)
    } else if (name === 'train') {
      const axle = t % 0.525
      x = 1.32 * low + knock(axle, 275) + 0.84 * knock(axle - 0.113, 391)
    } else if (name === 'shore') {
      const reeds = 1 + 0.53 * sin(3.07 * t) + 0.4 * sin(5.61 * t)
      x = (mid - low) * reeds + spray * 0.23 * reeds
    } else if (name === 'hiss') {
      x = air - low
    } else if (name === 'pulse') {
      // Two short bursts and a long return become distinct as tuning improves.
      const gate = Math.min(abs(t - 0.18) - 0.061, abs(t - 0.39) - 0.061, abs(t - 0.74) - 0.17)
      x = unit(-gate * 95) * (sin(3660 * t + 0.3 * sin(53 * t)) + 0.36 * sin(7350 * t) + mid)
    } else if (name === 'station' || name === 'answer') {
      // The pulsing pilot lamp and these bursts use the same in-game clock.
      x =
        (0.87 * sin(3130 * t + 0.31 * sin(62 * t)) + 0.53 * sin(6280 * t) + 0.55 * spray) *
        Math.min(1, t * 124, (seconds - t) * 66)
    } else if (name === 'purr') {
      const breath = sin((tau * t) / seconds)
      phase += (24 + 1.9 * breath + 2 * low) / rate
      const pulse = phase % 1
      x =
        (sin(5 * tau * pulse) + 0.67 * sin(8 * tau * pulse) + 3.3 * mid) *
        exp(-3 * pulse) *
        (0.24 + abs(breath))
    } else if (name === 'paper') {
      x = (spray + 0.6 * mid) * (exp(-24 * abs(t - 0.092)) + 0.81 * exp(-16 * abs(t - 0.286)))
    } else if (name === 'bell') {
      x =
        sin(3280 * t) * exp(-4.8 * t) +
        0.48 * sin(5050 * t) * exp(-8 * t) +
        0.34 * sin(8820 * t) * exp(-13 * t) +
        air * exp(-82 * t)
    } else if (name === 'whistle') {
      const d = t - 0.019 * t * t + 0.00012 * sin(18 * t)
      x = (sin(1660 * d) + 0.74 * sin(2091 * d) + 0.6 * sin(2470 * d) + 0.76 * mid) * sin((PI * t) / seconds)
    } else if (name === 'radio') {
      x = (air - low) * exp(-7 * t) + 0.43 * knock(t - 0.225, 680)
    } else if (name === 'step') {
      x = knock(t - 0.01, 157) + 0.45 * knock(t - 0.083, 202) + 0.64 * mid * exp(-17 * abs(t - 0.12))
    } else if (name === 'hull') {
      x = knock(t - 0.02, 131) + (0.63 * sin(813 * t + 2.5 * sin(23 * t)) + low) * sin((PI * t) / seconds)
    } else if (name === 'delivery') {
      x = (spray + mid) * exp(-17 * abs(t - 0.092)) + knock(t - 0.253, 201) + 0.54 * knock(t - 0.364, 442)
    } else if (name === 'rope') {
      const pull = sin(33 * t + 29 * t * t)
      x = (mid + 0.28 * sin(1820 * t + 2.7 * pull)) * (1 + 0.65 * pull) * sin((PI * t) / seconds)
    } else {
      x = knock(t - 0.004, 1210) + 0.47 * knock(t - 0.04, 834)
    }
    dc += 0.006 * (x - dc)
    const sample = x - dc
    if (!loop) pcm[i] = sample * Math.min(1, i / 32, (size - i - 1) / 560)
    else if (i < size) pcm[i] = sample
    else {
      const j = i - size
      pcm[j] += (sample - pcm[j]) * (1 - j / blend)
    }
  }
  // Bound the seven layers and up to three simultaneous cues before the master.
  let peak = 0.001
  for (let i = 0; i < size; i++) peak = Math.max(peak, abs(pcm[i]))
  // Soften the largest transients without losing quiet details on small speakers.
  const limit = loop ? 0.18 : 0.26,
    knee = loop ? 0.65 : 1.8
  let mean = 0
  for (let i = 0; i < size; i++) {
    const v = pcm[i] / peak
    pcm[i] = (limit * v * (1 + knee)) / (knee + abs(v))
    mean += pcm[i] / size
  }
  if (loop) {
    const scale = limit / (limit + abs(mean))
    for (let i = 0; i < size; i++) pcm[i] = (pcm[i] - mean) * scale
  }
  return buffer
}

export function makeAudio(notify = () => {}) {
  const buffers = new Map(),
    layers = new Map(),
    shots = new Set(),
    targets = new WeakMap()
  const page = globalThis.document
  let analyzer,
    samples,
    ctx,
    master,
    scene,
    status,
    attempt = 0,
    foot = 1,
    checkUntil = 0
  let muted = false,
    paused = false,
    unlocked = false,
    disposed = false
  const hold = () => (disposed ? 'closed' : muted ? 'muted' : paused || page?.hidden ? 'paused' : '')
  const audible = () =>
    !hold() && unlocked && ctx?.state === 'running' && !scene?.duck && unit(scene?.volume ?? 1) > 0
  function report(next) {
    if (status !== next) {
      status = next
      notify(next)
    }
  }
  function smooth(param, value, lag = 0.05) {
    if (targets.get(param) === value) return
    targets.set(param, value)
    param.setTargetAtTime(value, ctx.currentTime, lag)
  }
  function stopShots() {
    for (const source of shots) source.stop()
    shots.clear()
    checkUntil = 0
  }
  function silence() {
    if (!master || targets.get(master.gain) === 0) return
    master.gain.cancelScheduledValues(0)
    master.gain.value = 0
    targets.set(master.gain, 0)
    stopShots()
  }
  function voice(name, loop, level, pan, delay = 0, speed = 1) {
    if (!buffers.has(name)) buffers.set(name, render(ctx, name))
    const source = ctx.createBufferSource(),
      gain = ctx.createGain()
    source.buffer = buffers.get(name)
    source.loop = loop
    source.playbackRate.value = speed
    gain.gain.value = level
    source.connect(gain)
    if (pan && ctx.createStereoPanner) {
      const stereo = ctx.createStereoPanner()
      stereo.pan.value = pan
      gain.connect(stereo).connect(master)
    } else gain.connect(master)
    if (loop) layers.set(name, { level: gain.gain, rate: source.playbackRate, source })
    else {
      shots.add(source)
      source.onended = () => shots.delete(source)
    }
    source.start(ctx.currentTime + delay)
  }
  function layer(name, level, speed, pan) {
    if (!layers.has(name)) {
      if (!level) return
      voice(name, true, 0, pan, 0, speed)
    }
    const layer = layers.get(name)
    smooth(layer.level, level, name === 'hiss' || name === 'pulse' ? 0.027 : 0.12)
    smooth(layer.rate, speed, 0.12)
  }
  function update(state) {
    scene = state
    if (!audible()) {
      silence()
      return
    }
    smooth(master.gain, 0.69 * unit(state?.volume ?? 1), 0.012)
    if (!state) return
    const speed = unit(state.speed),
      tuning = unit(state.tune)
    const mill = unit(state.mill),
      train = unit(state.train),
      shore = unit(state.shore)
    const outside = state.radio ? 0.48 : 1
    const wake = outside * (1 - 0.42 * Math.max(mill, train, shore))
    layer('water', (0.42 + 0.21 * speed) * wake, 0.91 + 0.33 * speed, -0.28)
    layer('engine', 0.52 * Math.sqrt(speed) * wake, 0.86 + 1.1 * speed, 0.09)
    layer('mill', 0.46 * mill * outside, 1, -0.49)
    layer('train', 0.59 * train * outside, 1, 0.48)
    layer('shore', 0.29 * shore * outside, 1, 0.36)
    layer('hiss', state.radio ? 0.33 * (1 - tuning) : 0, 1, -0.12)
    layer('pulse', state.radio ? 0.69 * tuning ** 2 : 0, 1, -0.12)
  }
  // Read only the output of this game's mixer. No recording, input device or system audio.
  function level() {
    if (!analyzer || !audible()) return 0
    analyzer.getFloatTimeDomainData(samples)
    let peak = 0
    for (const v of samples) peak = Math.max(peak, abs(v))
    return peak
  }
  function cue(name, gain = 1, position = 0) {
    if (!audible() || !Object.hasOwn(cues, name) || ctx.currentTime < checkUntil) return false
    if (shots.size >= 3) {
      const oldest = shots.values().next().value
      oldest.stop()
      shots.delete(oldest)
    }
    if (name === 'step') foot *= -1
    const pan =
      name === 'step'
        ? foot * 0.15
        : name === 'whistle'
          ? 0.46
          : name === 'purr'
            ? -0.31
            : Math.min(1, Math.max(-1, position))
    voice(
      name,
      false,
      name === 'step' || name === 'click' ? 0.64 : unit(gain),
      pan,
      0,
      name === 'step' ? 1 + foot * 0.047 : 1
    )
    return true
  }
  function check() {
    if (!audible()) return false
    stopShots()
    voice('bell', false, 1, -0.12)
    voice('bell', false, 1, 0.12, 0.37, 0.985)
    voice('radio', false, 0.86, 0, 0.83)
    checkUntil = ctx.currentTime + 1.18
    return true
  }

  function release() {
    if (!ctx) return
    ctx.onstatechange = null
    silence()
    for (const { source } of layers.values()) source.stop()
    layers.clear()
    analyzer?.disconnect()
    analyzer = samples = null
    master?.disconnect()
    if (ctx.state !== 'closed') ctx.close().catch(() => {})
    ctx = master = undefined
    unlocked = false
  }
  function changed() {
    if (!ctx || hold() || !unlocked) return
    if (ctx.state === 'closed') {
      release()
      report('closed')
      return
    }
    update(scene)
    report(ctx.state === 'running' ? 'running' : 'suspended')
  }
  async function start() {
    if (hold()) {
      report(hold())
      return false
    }
    if (unlocked && ctx?.state === 'running') {
      changed()
      return true
    }
    const token = ++attempt
    let timer
    try {
      if (!ctx || ctx.state === 'closed') {
        release()
        const Context = globalThis.AudioContext || globalThis.webkitAudioContext
        ctx = new Context()
        master = ctx.createGain()
        master.gain.value = 0
        if (ctx.createAnalyser) {
          analyzer = ctx.createAnalyser()
          analyzer.fftSize = 2048
          samples = new Float32Array(analyzer.fftSize)
          master.connect(analyzer)
          analyzer.connect(ctx.destination)
        } else master.connect(ctx.destination)
        ctx.onstatechange = changed
      }
      // Keep resume in the gesture. Some browsers leave a denied resume pending.
      await Promise.race([
        ctx.resume(),
        new Promise((resolve) => {
          timer = setTimeout(resolve, 1600)
        }),
      ])
      if (attempt !== token || hold()) return false
      if (ctx.state !== 'running') throw Error()
      unlocked = true
      changed()
      return true
    } catch {
      if (attempt === token) {
        release()
        report('blocked')
      }
      return false
    } finally {
      clearTimeout(timer)
    }
  }
  function reconcile() {
    if (disposed) return
    if (hold()) {
      attempt++
      unlocked = false
      silence()
      if (ctx && ctx.state !== 'closed') ctx.suspend().catch(() => {})
      report(hold())
    } else if (ctx) start()
    else report('suspended')
  }
  function mute(yes) {
    if (muted !== !!yes) {
      muted = !!yes
      reconcile()
    }
  }
  function pause(yes) {
    if (paused !== !!yes) {
      paused = !!yes
      reconcile()
    }
  }
  function dispose() {
    if (disposed) return
    disposed = true
    attempt++
    page?.removeEventListener('visibilitychange', reconcile)
    release()
    buffers.clear()
    report('closed')
  }
  page?.addEventListener('visibilitychange', reconcile)
  return { start, mute, pause, check, update, cue, level, dispose }
}
