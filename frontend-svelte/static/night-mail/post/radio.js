// One clean Robot 36 frame. No playback, microphone, network or storage.
// Timing and VIS 8: classicsstv.com/downloads/daytonpaper.pdf, Robot 36 Color.
// Full-range YCrCb matches the ARISS practice signals. Ignore the alpha channel.
// Fixed control tones have no image samples.
const syncOnly = new Float32Array(0)
const width = 320
const height = 240
const duration = 36910 // 910 ms calibration and VIS + 240 lines at 150 ms
const header = [
  [300, 1900], [10, 1200], [300, 1900], [30, 1200],
  // Seven least-significant-bit-first bits, then even parity.
  ...[0, 0, 0, 1, 0, 0, 0, 1].map(bit => [30, bit ? 1100 : 1300]),
  [30, 1200]
]

function check(ok, message) {
  if (!ok) throw new Error(message)
}

// PCM16 mono or stereo, 44.1/48 kHz, up to 45 s and 9 MiB including metadata.
function pcm(buffer) {
  const invalid = 'Expected a complete PCM16 WAVE file (44.1 or 48 kHz, up to 45 s, 9 MiB)'
  check(buffer instanceof ArrayBuffer && buffer.byteLength >= 44 && buffer.byteLength <= 9 * 1024 * 1024, invalid)
  const view = new DataView(buffer)
  const u16 = i => view.getUint16(i, true)
  const u32 = i => view.getUint32(i, true)
  const tag = i => String.fromCharCode(...new Uint8Array(buffer, i, 4))
  check(tag(0) === 'RIFF' && tag(8) === 'WAVE' && u32(4) === view.byteLength - 8, invalid)

  let offset = 12
  let rate = 0, channels = 0, start = 0, frames = 0
  let chunks = 0
  while (offset < view.byteLength) {
    check(++chunks <= 128 && offset + 8 <= view.byteLength, invalid)
    const id = tag(offset)
    const size = u32(offset + 4)
    const body = offset + 8
    offset = body + size + (size % 2)
    check(offset <= view.byteLength, invalid)
    if (id === 'fmt ') {
      check(!rate && (size === 16 || (size === 18 && u16(body + 16) === 0)), invalid)
      check(u16(body) === 1 && u16(body + 14) === 16, invalid)
      channels = u16(body + 2)
      rate = u32(body + 4)
      check((channels === 1 || channels === 2) && (rate === 44100 || rate === 48000), invalid)
      check(u16(body + 12) === 2 * channels && u32(body + 8) === 2 * channels * rate, invalid)
    }
    if (id === 'data') {
      check(rate && !start && size % (2 * channels) === 0, invalid)
      start = body
      frames = size / (2 * channels)
    }
  }
  check(start && frames && rate && channels, invalid)
  return {start, frames, rate, channels, view, invalid}
}

function readWave(buffer) {
  const {start, frames, rate, channels, view, invalid} = pcm(buffer)
  const needed = duration * rate / 1000
  check(start && frames >= needed && frames <= rate * 45, invalid)

  // First active channel. Clean digital silence only, at most five seconds.
  // An initial sine crossing at exactly zero belongs to the leader.
  let i = 0
  const sample = n => view.getInt16(start + n * 2, true)
  while (i < (5 * rate + 2) * channels && Math.abs(sample(i)) < 32) i++
  // Ignore low-level ringing introduced at the join by some resamplers.
  let peak = 0
  for (let j = i; j < i + 100 * channels; j += channels) peak = Math.max(peak, Math.abs(sample(j)))
  while (i < frames * channels && Math.abs(sample(i)) < peak / 8) i += channels
  const first = Math.max(0, Math.floor(i / channels) - 1)
  check(first <= 5 * rate && first + needed <= frames, 'Missing or incomplete Robot36 signal (up to 5 s of leading silence)')
  const base = first * channels + i % channels
  return { rate, at: n => sample(base + n * channels) }
}

export function decode36(buffer) {
  const { rate, at } = readWave(buffer)
  const pixels = new Uint8ClampedArray(width * height * 4)
  const badSignal = 'Invalid Robot36 header, sync or scan timing'
  let elapsed = 0
  let start = 0

  // Consecutive zero crossings are half a cycle apart. Estimate the frequency
  // at each interval midpoint, then interpolate to the centres of the pixels.
  // Restart at every boundary so a sync pulse cannot tint a neighbouring scan.
  function read(ms, tone = 0) {
    elapsed += ms
    const end = Math.round(elapsed * rate / 1000)
    const step = (end - start) / width
    const line = tone ? null : new Float32Array(width)
    const maxGap = rate / (2 * (tone ? tone - 35 : 1440))
    let cross = -1
    let midpoint = 0
    let hz = 0
    let x = 0
    // Leave a two-sample margin for rounding at 44.1 kHz and filtered joins.
    let previous = at(start + 2)
    for (let n = start + 3; n < end - 2; n++) {
      const sample = at(n)
      if ((sample < 0) !== (previous < 0)) {
        const next = n - 1 + previous / (previous - sample)
        if (cross < 0) {
          check(next - (start + 2) <= maxGap + 1, badSignal)
        } else {
          const frequency = rate / (2 * (next - cross))
          check(tone ? Math.abs(frequency - tone) <= 35 : frequency >= 1440 && frequency <= 2360, badSignal)
          const centre = (cross + next) / 2
          while (line && x < width && start + (x + 0.5) * step <= centre) {
            const t = (start + (x + 0.5) * step - midpoint) / (centre - midpoint)
            const value = hz ? hz + (frequency - hz) * t : frequency
            line[x++] = (value - 1500) * 255 / 800
          }
          midpoint = centre
          hz = frequency
        }
        cross = next
      }
      previous = sample
    }
    check(hz && end - 3 - cross <= maxGap + 1, badSignal)
    if (line) line.fill((hz - 1500) * 255 / 800, x)
    start = end
    return line ?? syncOnly
  }

  for (const [ms, hz] of header) read(ms, hz)
  for (let row = 0; row < height; row += 2) {
    const pair = []
    for (const separator of [1500, 2300]) {
      read(9, 1200)
      read(3, 1500)
      const y = read(88)
      read(4.5, separator)
      read(1.5, 1900)
      pair.push({ y, chroma: read(44) })
    }
    for (let x = 0; x < width; x++) {
      const cr = pair[0].chroma[x] - 128
      const cb = pair[1].chroma[x] - 128
      for (let i = 0; i < 2; i++) {
        const y = pair[i].y[x]
        const p = 4 * ((row + i) * width + x)
        pixels[p] = y + 1.402 * cr
        pixels[p + 1] = y - 0.714136 * cr - 0.344136 * cb
        pixels[p + 2] = y + 1.772 * cb
        pixels[p + 3] = 255
      }
    }
  }
  return pixels
}

export function encode36(pixels) {
  check(pixels instanceof Uint8ClampedArray && pixels.length === width * height * 4, 'Expected 320×240 RGBA pixels')
  const rate = 48000
  const length = duration * rate / 1000
  const bytes = new Uint8Array(44 + 2 * length)
  const view = new DataView(bytes.buffer)
  const tag = (i, name) => bytes.set([...name].map(ch => ch.charCodeAt(0)), i)
  tag(0, 'RIFF')
  view.setUint32(4, bytes.length - 8, true)
  tag(8, 'WAVEfmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, rate, true)
  view.setUint32(28, 2 * rate, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  tag(36, 'data')
  view.setUint32(40, 2 * length, true)

  let sin = 0
  let cos = 1
  let n = 0
  const tau = 2 * Math.PI
  function emit(end, hz) {
    // Rotate the oscillator through this tone without resetting its phase.
    const s = Math.sin(tau * hz / rate)
    const c = Math.cos(tau * hz / rate)
    while (n < end) {
      view.setInt16(44 + 2 * n++, Math.round(11000 * sin), true)
      const next = sin * c + cos * s
      cos = cos * c - sin * s
      sin = next
    }
  }
  function tone(ms, hz) {
    emit(n + ms * rate / 1000, hz)
  }
  function scan(ms, values) {
    const start = n
    const step = ms * rate / 1000 / values.length
    for (let x = 0; x < values.length; x++) {
      const level = Math.min(255, Math.max(0, values[x]))
      emit(start + Math.round((x + 1) * step), 1500 + 800 * level / 255)
    }
  }

  for (const [ms, hz] of header) tone(ms, hz)
  const y = [new Float32Array(width), new Float32Array(width)]
  const cr = new Float32Array(width / 2)
  const cb = new Float32Array(width / 2)
  for (let row = 0; row < height; row += 2) {
    // 4:2:0 shares chroma across each two-by-two block. Even lines carry Cr.
    cr.fill(128)
    cb.fill(128)
    for (let i = 0; i < 2; i++) {
      for (let x = 0; x < width; x++) {
        const p = 4 * ((row + i) * width + x)
        const luma = 0.299 * pixels[p] + 0.587 * pixels[p + 1] + 0.114 * pixels[p + 2]
        y[i][x] = luma
        cr[x >> 1] += (pixels[p] - luma) / (4 * 1.402)
        cb[x >> 1] += (pixels[p + 2] - luma) / (4 * 1.772)
      }
    }
    for (let i = 0; i < 2; i++) {
      tone(9, 1200)
      tone(3, 1500)
      scan(88, y[i])
      tone(4.5, i ? 2300 : 1500)
      tone(1.5, 1900)
      scan(44, i ? cb : cr)
    }
  }
  return bytes
}


// Recorded signals can have a different sample clock and a noisy leader.
const maxDrift = 105e-6
function samples(buffer) {
  const {start, frames, rate, channels, view, invalid} = pcm(buffer)
  check(start && frames >= duration * rate / 1000 * (1 - maxDrift) && frames <= rate * 45, invalid)
  const sample = (i, c) => view.getInt16(start + 2 * (i * channels + c), true)
  let balance = 0
  if (channels === 2) {
    for (let i = 0; i < frames; i += 29) balance += Math.abs(sample(i, 0)) - Math.abs(sample(i, 1))
  }
  const data = new Int16Array(frames)
  for (let i = 0; i < frames; i++) data[i] = sample(i, balance < 0 ? 1 : 0)
  return { rate, data }
}

// A 1 ms Hann window measures the phase near 1800 Hz. A quarter millisecond
// between readings fits less than one cycle at every valid tone, including white.
function demodulate({ rate, data }) {
  const tau = 2 * Math.PI
  const half = Math.round(rate / 2000)
  const taps = fn => Float64Array.from({ length: 2 * half + 1 }, (_, i) =>
    (1 + Math.cos(Math.PI * (i - half) / half)) * fn(tau * 1800 * (i - half) / rate))
  const cos = taps(Math.cos), sin = taps(Math.sin)
  const hz = new Float32Array(Math.round(data.length * 8000 / rate))
  const phase = [0, 0]
  for (let j = 4; j < hz.length - 4; j++) {
    const n = Math.round(j * rate / 8000)
    let a = 0, b = 0, energy = 0
    for (let k = 0; k < cos.length; k++) {
      const v = data[n - half + k]
      a += cos[k] * v
      b -= sin[k] * v
      energy += v * v
    }
    const angle = Math.atan2(b, a)
    const delta = angle - phase[j % 2]
    const gap = n - Math.round((j - 2) * rate / 8000)
    if (j >= 6 && a * a + b * b > 0.06 * cos.length * energy) hz[j - 1] = (delta < 0 ? delta + tau : delta) * rate / (tau * gap)
    phase[j % 2] = angle
  }
  return hz
}

// Match the leader transitions in the first 5 s, then validate the entire signal.
function locate(hz) {
  let best = Infinity, start = 0
  const limit = Math.min(5 * 8000, hz.length - Math.floor(duration * 8 * (1 - maxDrift)))
  for (let i = 0; i <= limit; i++) {
    let score = 0
    for (let k = -8; k <= 8; k++) {
      if (!k) continue
      score += Math.abs(hz[i + 300 * 8 + k] - (k < 0 ? 1900 : 1200))
      score += Math.abs(hz[i + 310 * 8 + k] - (k < 0 ? 1200 : 1900))
      score += Math.abs(hz[i + 610 * 8 + k] - (k < 0 ? 1900 : 1200))
    }
    if (score < best) {
      best = score
      start = i
    }
  }
  return start
}

// A Robot36 sync ends with the same 1200 -> 1500 Hz step on every line.
// Fit one clock and offset to all 240 such steps. Keep the ordinary decoder's
// checks at the measured boundaries, never stretch or repair individual lines.
function align(hz) {
  const guess = locate(hz)
  const step = 150 * 8
  const edge = (910 + 9) * 8
  const center = edge + step * (height - 1) / 2
  const offsets = new Float64Array(height)
  let sum = 0, slope = 0, weight = 0
  const invalid = 'Inconsistent Robot36 clock or incomplete frame'
  for (let y = 0; y < height; y++) {
    const t = edge + y * step
    const nominal = guess + t
    let i = nominal - 32
    while (i < nominal + 32 && hz[i] < 1350) i++
    check(i > nominal - 32 && i < nominal + 32, invalid)
    const delta = i - nominal - (hz[i] - 1350) / (hz[i] - hz[i - 1])
    offsets[y] = delta
    sum += delta
    slope += delta * (t - center)
    weight += (t - center) ** 2
  }
  const drift = slope / weight
  const origin = guess + sum / height - drift * center
  check(Math.abs(drift) <= maxDrift && Math.abs(origin - guess) <= 2, invalid)
  // Allow one 1/8000 s tick for sample rounding, with no extrapolated rows.
  check(origin >= -1 && origin <= 5 * 8000 + 1, invalid)
  check(origin + duration * 8 * (1 + drift) <= hz.length + 1, invalid)
  // Reject a step or drop even if its average slope falls inside the bound.
  for (let y = 0; y < height; y++) {
    const predicted = sum / height + drift * step * (y - (height - 1) / 2)
    check(Math.abs(offsets[y] - predicted) <= 1.25, invalid)
  }
  return { origin, scale: 1 + drift }
}

export function readNoisy36(buffer) {
  const hz = demodulate(samples(buffer))
  const { origin, scale } = align(hz)
  let pos = origin
  function read(ms, expected) {
    const start = pos
    pos += ms * 8 * scale
    const first = Math.max(5, Math.round(start) + 4)
    const last = Math.min(hz.length - 5, Math.round(pos) - 3)
    let error = 0
    for (let i = first; i < last; i++) {
      const target = expected ?? Math.min(2300, Math.max(1500, hz[i]))
      const delta = hz[i] - target
      check(Math.abs(delta) < 150, 'Invalid Robot36 tone')
      error += delta * delta
    }
    check(error < (last - first) * 35 ** 2, 'Invalid Robot36 header or sync')
    if (expected) return syncOnly
    return Float32Array.from({ length: width }, (_, x) => {
      const offset = Math.max(6, Math.min(ms * 8 - 6, (x + 0.5) * ms * 8 / width))
      const t = Math.min(hz.length - 6, start + offset * scale)
      const i = Math.floor(t)
      return (hz[i] + (hz[i + 1] - hz[i]) * (t - i) - 1500) * 255 / 800
    })
  }
  for (const [ms, tone] of header) read(ms, tone)
  const pixels = new Uint8ClampedArray(width * height * 4)
  for (let y = 0; y < height; y += 2) {
    const lines = [1500, 2300].map(separator => {
      read(9, 1200)
      read(3, 1500)
      const luma = read(88)
      read(4.5, separator)
      read(1.5, 1900)
      return { luma, color: read(44) }
    })
    for (let j = 0; j < width * 2; j++) {
      const x = j % width, p = (y * width + j) * 4
      const l = lines[Math.floor(j / width)].luma[x]
      const cr = lines[0].color[x] - 128, cb = lines[1].color[x] - 128
      pixels[p] = l + 1.402 * cr
      pixels[p + 1] = l - 0.714136 * cr - 0.344136 * cb
      pixels[p + 2] = l + 1.772 * cb
      pixels[p + 3] = 255
    }
  }
  return pixels
}

export function receive36(buffer) {
  try { return decode36(buffer) }
  catch { return readNoisy36(buffer) }
}
