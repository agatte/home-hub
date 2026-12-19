export const PAN_MS = 7000
export const FPS = 30
export const POWER_MAX_AGE_MS = 8000
export const DEVICES = ['desk', 'cinema']
export const PHASES = [
  'desk-off', 'cinema-off', 'cinema-both', 'desk-from-cinema',
  'rest-desk', 'rest-cinema', 'rest-both', 'rest-from-desk-both',
  'desk-already-on', 'cinema-already-on',
]
export const SWITCH_PHASES = ['desk-switch', 'cinema-switch']
export const STILLS = ['rest', 'desk', 'cinema', 'desk-both', 'cinema-both']

function qualified(reading, now) {
  if (!reading || !['off', 'on'].includes(reading.state) ||
      typeof reading.source !== 'string' || !reading.source ||
      !Number.isSafeInteger(reading.observedAt) || reading.observedAt > now ||
      now - reading.observedAt > POWER_MAX_AGE_MS) return null
  return reading
}

/** A view follows fresh display evidence. Activity and mode are deliberately absent. */
export function observePower(previous, power, now, previousView = 'rest') {
  const readings = {}
  const starts = []
  for (const device of DEVICES) {
    const current = qualified(power?.[device], now)
    const prior = qualified(previous?.[device], now)
    if (!current || (prior?.source === current.source && current.observedAt < prior.observedAt)) {
      readings[device] = null
      continue
    }
    readings[device] = current
    if (current.state === 'on' && prior?.state === 'off' && prior.source === current.source &&
        current.observedAt > prior.observedAt) starts.push(device)
  }
  const desk = readings.desk?.state === 'on'
  const cinema = readings.cinema?.state === 'on'
  const view = desk && cinema
    ? starts.at(-1) ?? (previousView === 'desk' ? 'desk' : 'cinema')
    : desk ? 'desk' : cinema ? 'cinema' : 'rest'
  return { readings, starts, view, desk, cinema }
}

export function stillKey({ view, desk, cinema }) {
  return desk && cinema ? view + '-both' : view
}

/** Every animated ignition maps to an exact approved track and a freshly observed edge. */
export function transitionTrack(from, next, interrupted) {
  if (!from || interrupted) return null
  if (next.starts.length === 1) {
    const device = next.starts[0]
    if (from.view === 'rest' && !from.desk && !from.cinema && !(next.desk && next.cinema)) {
      return device + '-off'
    }
    if (device === 'desk' && from.view === 'cinema' && from.cinema && !from.desk) {
      if (next.cinema) return 'desk-from-cinema'
      if (next.readings.cinema?.state === 'off') return 'desk-switch'
    }
    if (device === 'cinema' && from.view === 'desk' && from.desk && !from.cinema) {
      if (next.desk) return 'cinema-both'
      if (next.readings.desk?.state === 'off') return 'cinema-switch'
    }
  }
  if (next.view === 'rest' && from.view !== 'rest' &&
      (!from.desk || next.readings.desk?.state === 'off') &&
      (!from.cinema || next.readings.cinema?.state === 'off')) {
    return from.desk && from.cinema
      ? from.view === 'desk' ? 'rest-from-desk-both' : 'rest-both'
      : 'rest-' + from.view
  }
  if (from.desk && from.cinema && next.desk && next.cinema && from.view !== next.view) {
    return next.view + '-already-on'
  }
  return null
}

const clamp = value => Math.max(0, Math.min(1, value))

function ease(value) {
  const progress = clamp(value)
  const rampWidth = .37
  const edge = t => (t - rampWidth / Math.PI * Math.sin(Math.PI * t / rampWidth)) / (2 * (1 - rampWidth))
  if (progress < rampWidth) return edge(progress)
  if (progress > 1 - rampWidth) return 1 - edge(1 - progress)
  return (progress - rampWidth / 2) / (1 - rampWidth)
}

const angle = { rest: -45, desk: -70, cinema: -21 }

export function panAppearance(from, to, phase, slot) {
  const elapsed = slot * 1000 / FPS
  const arc = ease((elapsed - 650) / 5200)
  const level = device => {
    if (from[device] === to[device]) return Number(to[device])
    if (to[device] && ((device === 'desk' && ['desk-off', 'desk-from-cinema', 'desk-switch'].includes(phase)) ||
        (device === 'cinema' && phase.startsWith('cinema-')))) {
      return ease((elapsed - (device === 'desk' ? 1280 : 1550)) / 3650)
    }
    const p = clamp(elapsed / 350)
    const blend = p * p * (3 - 2 * p)
    return to[device] ? blend : 1 - blend
  }
  return {
    yaw: angle[from.view] + (angle[to.view] - angle[from.view]) * arc,
    desk: level('desk'),
    cinema: level('cinema'),
  }
}

export function stillAppearance(target) {
  return { yaw: angle[target.view], desk: Number(target.desk), cinema: Number(target.cinema) }
}

const palette = {
  rest: { header: [64,81,76], wall: [52,66,63], base: [42,55,51], warm: [120,123,103], cool: [103,129,127] },
  desk: { header: [82,64,47], wall: [67,51,39], base: [54,43,35], warm: [174,119,65], cool: [92,101,109] },
  cinema: { header: [82,53,44], wall: [66,43,37], base: [54,39,32], warm: [169,83,41], cool: [79,77,104] },
}

export function apartmentTint({ yaw, desk, cinema }) {
  const arc = yaw + 45
  const left = desk * (.42 + .58 * Math.max(0, -arc / 25))
  const right = cinema * (.42 + .58 * Math.max(0, arc / 24))
  const total = Math.max(1, left + right)
  const weights = [1 - (left + right) / total, left / total, right / total]
  const entries = Object.entries(palette.rest).map(([key, color]) => [
    key, color.map((_, i) => Math.round(
      palette.rest[key][i] * weights[0] + palette.desk[key][i] * weights[1] +
        palette.cinema[key][i] * weights[2])).join(' '),
  ])
  return { ...Object.fromEntries(entries), spill: 50 - 10 * Math.max(0, arc / 24) }
}