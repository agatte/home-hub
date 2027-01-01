// Coordinates are metres on an imagined river. Positive X points east.
// Only the fictional journey uses these bearings. They never describe a radio source.
export const MILL = { x: -32, z: -66 }
export const BRIDGE = -133
export const LANDINGS = [
  { x: -24, z: -206 },
  { x: 24, z: -206 },
]
export const ISLAND = { x: 0, z: -101 }
export const clamp = (value, low, high) => Math.max(low, Math.min(high, value))
export const wrap = (angle) => Math.atan2(Math.sin(angle), Math.cos(angle))
export const bearing = (from, to) => Math.atan2(to.x - from.x, from.z - to.z)
export const distance = (from, to) => Math.hypot(to.x - from.x, to.z - from.z)
export const direction = (angle) =>
  ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][(8 + Math.round((wrap(angle) * 4) / Math.PI)) % 8]
export const names = ['Star', 'Pine']
export const calls = ['short, short, long', 'long, short']
export const phases = ['call', 'mill', 'sheet', 'cross', 'stamp', 'pier', 'home']
export const lines = [
  'Moth, a waiting room has gone dark. The night trains need a light to stop for. Come to the waterwheel. We saved you one sheet of lantern paper.',
  'There’s a watermark in the paper. Hold it up to your cabin lamp. Beyond the bridge listen for the landing’s call.',
  'I can see the lights from here. Tell your first mate the paw print came through just fine.',
]

export function makeRun(replay = false) {
  return {
    phase: 'call',
    x: 0,
    z: 1,
    head: -0.14,
    speed: 0,
    turn: 0,
    throttle: 0,
    clock: 0,
    helm: false,
    contact: false,
    light: false,
    frequency: 21,
    mark: replay ? 1 : 0,
    seen: 0,
    heard: 0,
    pane: 0,
    pet: false,
    ticket: false,
    chart: false,
    shelter: false,
    listened: false,
    helped: false,
    trainTime: 0,
  }
}

// Local playtest checkpoints contain only game state. No coordinates from the
// real world, letters, receiver content, companion names or travel details.
const keys = [
  'phase',
  'x',
  'z',
  'head',
  'clock',
  'frequency',
  'mark',
  'light',
  'seen',
  'heard',
  'pane',
  'pet',
  'ticket',
  'chart',
  'shelter',
  'listened',
  'helped',
]
export function checkpoint(run) {
  return JSON.stringify(Object.fromEntries(keys.map((k) => [k, run[k]])))
}
export function restore(value) {
  try {
    const s = JSON.parse(value)
    if (
      !s ||
      !phases.includes(s.phase) ||
      ![0, 1, 2, 3].includes(s.heard) ||
      ![0, 1].includes(s.mark) ||
      ![0, 1, 2, 3].includes(s.seen)
    )
      return null
    const next = makeRun()
    for (const k of keys) {
      if (typeof s[k] !== typeof next[k]) return null
      if (typeof next[k] === 'number' && !Number.isFinite(s[k])) return null
      next[k] = s[k]
    }
    if (!Number.isInteger(s.pane) || Math.abs(s.pane) > 3) return null
    if (['stamp', 'pier', 'home'].includes(s.phase) && distance(s, LANDINGS[s.mark]) > 0.01) return null
    if (
      s.clock < 0 ||
      s.clock > 1e8 ||
      Math.abs(s.head) > Math.PI ||
      s.frequency < 0 ||
      s.frequency > 100 ||
      blocked(s)
    )
      return null
    return next
  } catch {
    return null
  }
}

export function blocked({ x, z }) {
  // Clearance includes the bow and stern. Turning in place is always allowed.
  return (
    Math.abs(x) > 41 ||
    z > 17 ||
    z < -209 ||
    (Math.abs(z - BRIDGE) < 6.7 && Math.abs(x) < 6) ||
    (Math.abs(z - MILL.z) < 17 && x < -35.5) ||
    (Math.abs(z + 106) < 14 && x > 37) ||
    (x / 11) ** 2 + ((z - ISLAND.z) / 14) ** 2 < 1
  )
}
export function strength(run) {
  return clamp(1 - Math.abs(run.frequency - 73) / 35, 0, 1)
}
export function tune(run, shift) {
  run.frequency = clamp(run.frequency + shift, 0, 100)
  if (run.phase !== 'call' || Math.abs(run.frequency - 73) > 4) return false
  run.frequency = 73
  run.phase = 'mill'
  return true
}
export function trainX(s) {
  return ((s.clock * 10 + 60) % 196) - 83
}
export function underTrain(s) {
  const dx = trainX(s) - s.x
  return Math.abs(s.z - BRIDGE) < 11 && dx > -3 && dx < 34
}

export function mooring(s) {
  if (s.phase === 'mill' && distance(s, MILL) < 12.5) return 'mill'
  if (s.phase === 'cross') {
    const i = LANDINGS.findIndex((t) => distance(s, t) < 12)
    if (i >= 0) {
      if (i !== s.mark && s.seen & (1 << s.mark)) return 'other'
      if (!(s.heard & (1 << i))) return 'silent'
      if (!(s.seen & (1 << i))) return 'dark'
      return i === s.mark ? 'delivery' : 'other'
    }
    if (distance(s, { x: 32, z: -106 }) < 10 && !s.shelter) return 'shed'
  }
  return ''
}

// The two shore calls are invented and belong only to this river.
// The loop aerial turns with the camera. Both calls can be logged and compared.
export function aerial(s, yaw) {
  if (s.phase !== 'cross' || s.z > BRIDGE - 3) return null
  let signal
  LANDINGS.forEach((port, i) => {
    const sign = { x: port.x, z: -217 }
    const az = bearing(s, sign)
    const gap = wrap(az - s.head - yaw)
    if (!signal || Math.abs(gap) < Math.abs(signal.gap)) {
      const power = 1 - clamp(Math.abs(gap) / 1.25, 0, 1)
      signal = {
        i,
        gap,
        az,
        power: power * power,
        framed: Math.abs(gap) < 0.125,
        heard: !!(s.heard & (1 << i)),
      }
    }
  })
  return signal
}
export function tap(s, station) {
  const t = s.clock % 1.6
  return station === 0
    ? (t >= 0.12 && t < 0.24) || (t >= 0.33 && t < 0.45)
      ? 'station'
      : t >= 0.57 && t < 0.91
        ? 'answer'
        : ''
    : t >= 0.1 && t < 0.51
      ? 'answer'
      : t >= 0.68 && t < 0.83
        ? 'station'
        : ''
}
export function investigate(s, yaw) {
  if (!s.light || s.phase !== 'cross' || s.z > BRIDGE - 3) return false
  const prev = s.seen
  LANDINGS.forEach((port, i) => {
    const sign = { x: port.x, z: -217 }
    if (s.heard & (1 << i) && Math.abs(wrap(bearing(s, sign) - s.head - yaw)) < 0.245) s.seen |= 1 << i
  })
  return prev !== s.seen
}
export function stop(s) {
  s.speed = s.throttle = s.turn = 0
  s.contact = s.helm = false
}
export function tie(s) {
  const place = mooring(s)
  if (!place || Math.abs(s.speed) > 1.6) return ''
  if (['silent', 'other', 'dark'].includes(place)) return place
  stop(s)
  if (place === 'mill') {
    s.phase = 'sheet'
    s.x = MILL.x
    s.z = MILL.z
    s.head = 0
  } else if (place === 'shed') {
    s.shelter = true
    s.x = 32
    s.z = -106
    s.head = 0
  } else {
    Object.assign(s, LANDINGS[s.mark])
    s.phase = 'stamp'
    s.head = 0
    s.light = false
  }
  return place
}

export function tick(s, dt, power, wheel, brake) {
  s.clock += dt
  const wasTouching = s.contact
  if (s.helm) {
    s.turn += (wheel * 0.78 - s.turn) * (1 - Math.exp(-dt * 6))
    s.head = wrap(s.head + s.turn * dt)
    s.throttle = brake ? 0 : power
  } else {
    s.turn = 0
    s.throttle = 0
  }
  const target = s.throttle * (s.throttle >= 0 ? 8.3 : 3.9)
  s.speed += (target - s.speed) * (1 - Math.exp(-dt * (brake ? 4.8 : s.throttle ? 1.14 : 1.28)))
  if (Math.abs(s.speed) < 0.016) s.speed = 0
  const to = { x: s.x + s.speed * dt * Math.sin(s.head), z: s.z - s.speed * dt * Math.cos(s.head) }
  s.contact = blocked(to) || (wasTouching && s.speed === 0)
  if (s.contact) {
    // Stop at the edge rather than a frame's travel before it. Otherwise the
    // next small acceleration can repeat the impact and bump sound.
    if (!wasTouching) {
      for (let i = 0; i < 12; i++) {
        const mid = { x: (s.x + to.x) / 2, z: (s.z + to.z) / 2 }
        Object.assign(blocked(mid) ? to : s, mid)
      }
    }
    s.speed = 0
  } else Object.assign(s, to)
  const events = []
  if (s.contact && !wasTouching) events.push('hull')
  if (!s.ticket && s.phase === 'cross' && underTrain(s) && Math.abs(s.speed) < 1.5) {
    s.trainTime += dt
    if (s.trainTime > 0.48) {
      s.ticket = true
      events.push('ticket')
    }
  } else s.trainTime = 0
  return events
}

// Pier coordinates are relative to the moored boat. The moving viewpoint is
// kept inside the ramp and away from the warehouse wall, even at low frame rates.
export function onPier(x, z) {
  if (z > -1.18 || z < -10.95) return false
  const limit = z < -10.22 ? 3.96 : z > -4.2 ? 2.38 : 0.67
  return Math.abs(x) <= limit
}
export const windowAt = (px) => clamp(Math.round(px / 1.2), -3, 3)
export function hang(s, x, z) {
  if (s.phase !== 'pier' || z >= -10.22 || !onPier(x, z)) return false
  s.pane = windowAt(x)
  s.phase = 'home'
  return true
}

export function letter(run, cat, star, city) {
  const notes = []
  if (run.ticket)
    notes.push(
      'When you stopped under the railway, every window ran across your sleeve. I got one under my paw. It was warm for a second.'
    )
  if (run.shelter)
    notes.push('I thought the little boat shed was asleep. Then you tied up and the whole place creaked hello.')
  if (run.pet) notes.push('I left a little fur in the fold. You had your hand on my head and I forgot to move.')
  if (run.listened)
    notes.push(
      'You kept a little of that night in the radio. I recognized the way you lean closer when the set comes on.'
    )
  if (run.chart && star)
    notes.push(
      'You showed me ' + star + ' through the open rail. It stayed in the sky all the way back to the wheel.'
    )
  if (run.helped && !notes.length)
    notes.push(
      'Every time I looked at you, you looked where I was looking. I think that makes me the navigator.'
    )
  if (!notes.length)
    notes.push(
      'I saw the two of us in the waiting room window. A person at the wheel and a very tall cat. I was standing on the mail.'
    )
  const place = city?.split(',')[0]
  const where =
    run.pane === 0
      ? 'right in the middle'
      : run.pane === -3
        ? 'on the far left'
        : run.pane === 3
          ? 'on the far right'
          : run.pane < 0
            ? 'left of the middle'
            : 'right of the middle'
  const memory = notes.length > 2 ? [notes[0], notes[notes.length - 1]] : notes
  return {
    body: memory.join(' '),
    sign:
      'If you come back' +
      (place ? ' to ' + place : '') +
      ', look for the window ' +
      where +
      '. I put my paw where the light comes through.',
    cat,
  }
}
