// Source audio is a local, opt-in recording. The wind and spray are filtered
// noise. Tiny one-shot sounds give feedback without a second music track.
export function soundtrack(audio, onError) {
  let context, master, water, foam, noise
  let enabled = false, awake = true, active = false
  let request = 0

  function prepare() {
    if (context || !window.AudioContext) return
    context = new AudioContext()
    master = context.createGain()
    master.gain.value = .31
    master.connect(context.destination)
    noise = context.createBuffer(1, context.sampleRate * 3, context.sampleRate)
    const data = noise.getChannelData(0)
    for (let i = 0; i < data.length; i++)data[i] = Math.random() * 2 - 1
    // A slight swell in the low rumble and a higher wash while under way.
    water = wash(370, .28)
    foam = wash(1580, 0)
    const swell = context.createOscillator(), span = context.createGain()
    swell.frequency.value = .155
    span.gain.value = .086
    swell.connect(span).connect(water.gain)
    swell.start()
  }

  function wash(frequency, volume) {
    const sea = context.createBufferSource(), filter = context.createBiquadFilter()
    sea.buffer = noise
    sea.loop = true
    filter.type = 'bandpass'
    filter.frequency.value = frequency
    filter.Q.value = .65
    const level = context.createGain()
    level.gain.value = volume
    sea.connect(filter).connect(level).connect(master)
    sea.start()
    return level
  }

  function off() {
    request++
    audio.pause()
    if (context && context.state !== 'closed') context.suspend().catch(() => { })
  }

  function sync() {
    if (!enabled || !awake) { off(); return }
    const token = ++request
    const fail = () => {
      if (token !== request) return
      enabled = false
      off()
      onError()
    }
    try {
      prepare()
      audio.volume = .53
      const resumed = context?.resume()
      const started = audio.play()
      if (foam) foam.gain.value = active ? .049 : 0
      Promise.all([started, resumed]).catch(fail)
    } catch { fail() }
  }

  function cue(kind) {
    if (!enabled || !awake || !context || !master) return
    const at = context.currentTime
    const gain = context.createGain()
    gain.connect(master)
    if (kind === 'knock' || kind === 'reply') {
      // A short noise impulse through a resonant wooden panel.
      const tap = context.createBufferSource(), body = context.createBiquadFilter()
      tap.buffer = noise
      body.type = 'bandpass'
      body.frequency.value = kind === 'knock' ? 425 : 640
      body.Q.value = 5
      tap.connect(body).connect(gain)
      gain.gain.setValueAtTime(.001, at)
      gain.gain.exponentialRampToValueAtTime(3, at + .003)
      gain.gain.exponentialRampToValueAtTime(.001, at + .14)
      tap.start(at, kind === 'knock' ? 0 : 1)
      tap.stop(at + .17)
    } else if (kind === 'star' || kind === 'dock') {
      const ping = context.createOscillator()
      ping.frequency.value = kind === 'dock' ? 387 : 1120
      ping.frequency.exponentialRampToValueAtTime(kind === 'dock' ? 382 : 1530, at + .094)
      gain.gain.setValueAtTime(.0001, at)
      gain.gain.exponentialRampToValueAtTime(.11, at + .008)
      gain.gain.exponentialRampToValueAtTime(.0001, at + .85)
      ping.connect(gain)
      ping.start()
      ping.stop(at + .9)
    } else {
      const source = context.createBufferSource(), filter = context.createBiquadFilter()
      source.buffer = noise
      filter.frequency.value = kind === 'stamp' ? 280 : 2100
      source.connect(filter).connect(gain)
      gain.gain.setValueAtTime(.0001, at)
      gain.gain.exponentialRampToValueAtTime(kind === 'stamp' ? 1 : .084, at + .023)
      gain.gain.exponentialRampToValueAtTime(.0001, at + .25)
      source.start()
      source.stop(at + .3)
    }
  }

  return {
    get enabled() { return enabled },
    setEnabled(on) { enabled = on; sync() },
    setAwake(on) { if (awake !== on) { awake = on; sync() } },
    setCruising(on) {
      active = on
      foam?.gain.setTargetAtTime(on ? .049 : 0, context.currentTime, .55)
    },
    cue
  }
}
