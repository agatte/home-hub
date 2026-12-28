// Small drawing vocabulary for the painted backgrounds and moving pieces.
// All angles are in radians. Distances are in a space 800 units tall.
export const TAU = Math.PI * 2
export const clamp = (x, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x))
export const lerp = (a, b, t) => a + (b - a) * t
export const mod = (x, n) => (x % n + n) % n
export function smooth(t) {
  t = clamp(t)
  return t * t * (3 - 2 * t)
}

export function random(seed) {
  return (min = 0, max = 1) => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
    return lerp(min, max, seed / 4294967296)
  }
}

export function paper(w, h, density = 1) {
  const el = document.createElement('canvas')
  el.width = Math.ceil(w * density)
  el.height = Math.ceil(h * density)
  const c = el.getContext('2d')
  if (!c) throw new Error('Canvas unavailable')
  c.scale(density, density)
  c.lineJoin = c.lineCap = 'round'
  return c
}

export function colour(a, b, t) {
  const rgb = [1, 3, 5].map(i => Math.round(lerp(
    parseInt(a.slice(i, i + 2), 16), parseInt(b.slice(i, i + 2), 16), t
  )))
  return 'rgb(' + rgb.join(',') + ')'
}

export function wash(c, top, bottom, ...stops) {
  const g = c.createLinearGradient(0, top, 0, bottom)
  stops.forEach((v, i) => g.addColorStop(i / (stops.length - 1), v))
  return g
}

export function rect(c, fill, x, y, w, h) {
  c.fillStyle = fill
  c.fillRect(x, y, w, h)
}

export function oval(c, fill, x, y, rx, ry = rx, angle = 0) {
  c.fillStyle = fill
  c.beginPath()
  c.ellipse(x, y, rx, ry, angle, 0, TAU)
  c.fill()
}

export function halo(c, x, y, radius, rgb, opacity, stretch = 1) {
  c.save()
  c.translate(x, y)
  c.scale(1, stretch)
  c.globalAlpha *= opacity
  const g = c.createRadialGradient(0, 0, 0, 0, 0, radius)
  for (const [u, a] of [[0, 1], [.14, .74], [.39, .31], [.72, .068], [1, 0]]) {
    g.addColorStop(u, 'rgba(' + rgb + ',' + a + ')')
  }
  rect(c, g, -radius, -radius, 2 * radius, 2 * radius)
  c.restore()
}

export function trace(c, points) {
  c.beginPath()
  c.moveTo(points[0], points[1])
  for (let i = 2; i < points.length; i += 2) c.lineTo(points[i], points[i + 1])
}

export function shape(c, fill, points) {
  c.fillStyle = fill
  trace(c, points)
  c.fill()
}

export function line(c, ink, weight, points) {
  c.strokeStyle = ink
  c.lineWidth = weight
  trace(c, points)
  c.stroke()
}

export function path(c, d, fill, ink, width = 1) {
  const p = new Path2D(d)
  if (fill) {
    c.fillStyle = fill
    c.fill(p)
  }
  if (ink) {
    c.lineWidth = width
    c.strokeStyle = ink
    c.stroke(p)
  }
}

export function star(c, x, y, r, fill, wide = .7) {
  shape(c, fill, [x, y - r, x + .18 * r, y - .18 * r, x + wide * r, y, x + .18 * r, y + .18 * r,
    x, y + r, x - .18 * r, y + .18 * r, x - wide * r, y, x - .18 * r, y - .18 * r])
}

// Firs are built branch by branch. Render the intricate ones into island layers once.
export function fir(c, rand, x, y, h, fill, edge) {
  const w = h * rand(.1, .225)
  const lean = rand(-.045, .045) * h
  line(c, fill, Math.max(.8, h * .028), [x, y, x + lean, y - h * .96])
  const rows = h > 70 ? 27 : 10
  for (const dir of [-1, 1]) {
    const pts = [x, y - h * .14, x + lean, y - h]
    for (let i = 1; i <= rows; i++) {
      const f = i / rows, vx = x + lean * (1 - f), vy = y - h * (1 - .85 * f)
      const b = w * dir * rand(.54, 1.04) * Math.pow(f, .8)
      pts.push(vx + b * .38, vy - h * .055, vx + b * .75, vy - h * .012,
        vx + b * .67, vy - h * .014, vx + b, vy + rand(-.02, .018) * h,
        vx + b * .7, vy, vx + b * .76, vy + h * .012)
      if (edge && dir === -1 && rand() < .54) {
        line(c, edge, rand(.45, 1.7), [vx + b * 1.08, vy, vx + b * .72, vy - h * .02, vx + b * .46, vy - h * .055])
      }
    }
    shape(c, fill, pts)
  }
}

export const amber = '255,149,53'
export const honey = '#ffdb86'
export const ink = '#0d192c'
export function lamp(c, x, y, r = 1) {
  halo(c, x, y, r * 13, amber, .54)
  oval(c, '#ffab47', x, y, r * 1.4)
  oval(c, '#fff6c3', x, y, r)
}
