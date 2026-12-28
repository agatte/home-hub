import { TAU, clamp, halo, honey, lerp, line, mod, oval, path, shape, smooth, star, wash } from './ink.js'
import { lights, letters, progress } from './voyage.js'

function fallenStar(c, x, y, t, s) {
  c.save()
  c.translate(x, y)
  c.scale(s, s)
  halo(c, 0, -4, 67, '255,148,18', .78)
  halo(c, 0, 3, 73, '255,180,49', .35, .19)
  for (let j = 0; j < 2; j++) {
    const v = (t * .61 + j * .5) % 1
    c.globalAlpha = 1 - v
    c.strokeStyle = '#fff3be'
    c.lineWidth = 1.5
    c.beginPath()
    c.ellipse(0, 4, v * 36 + 9, 2 + v * 9, 0, 0, TAU)
    c.stroke()
  }
  c.globalAlpha = 1
  for (let j = 0; j < 7; j++) {
    const h = mod(t * .58 + j * .146, 1)
    star(c, Math.sin(j * 4 + t) * 16, 6 + 30 * h, 4 - h * 3, '#ffd660')
  }
  c.translate(0, -13 + Math.sin(t * 3.7) * 2.4)
  star(c, 0, 0, 29, '#884020', .78)
  star(c, 0, 0, 26, '#ffb31e', .75)
  star(c, 0, 0, 21, '#fff8c4', .735)
  star(c, 0, 0, 12, '#fff')
  for (let i = 0; i < 4; i++) {
    const u = mod(t * .68 + i / 4, 1)
    star(c, Math.sin(i * 41 + t) * 16, -20 - u * 28, (1 - u) * 4, honey)
  }
  c.restore()
}

export function pickups(c, layout, run, t, bursts) {
  const { w, boatX, size } = layout
  if (run.phase === 'sail') {
    const d = progress(run.seconds)
    const step = Math.min(3920, (w - boatX) * 8)
    for (const [i, k] of lights.entries()) {
      if (run.mask & (1 << i)) continue
      const h = letters[run.leg].stars[i]
      const x = boatX + size * 68 + (k - d) * step
      const y = 548 + h * 149
      if (x < -75 || x > w + 75) continue
      c.globalAlpha = 1 - smooth((d - k - .017) * 22)
      fallenStar(c, x, y, t + i * 61, Math.max(size, .81))
    }
    c.globalAlpha = 1
  }
  for (const b of bursts) {
    const age = t - b.start
    if (age < 0 || age > 1.4) continue
    const x = boatX + size * (72 - age * 145)
    const y = 548 + b.depth * 149
    c.globalAlpha = (1 - age / 1.4) ** 2
    halo(c, x, y - 15 - age * 55, 95, '255,162,36', .93)
    for (let j = 0; j < 34; j++) {
      const a = j * 2.4, r = (.38 + (j % 5) * .19) * 164
      const u = Math.cos(a) * age * r
      const v = -Math.abs(Math.sin(a)) * age * r - 71 * age + 80 * age ** 2
      star(c, x + u, y - 13 + v, j % 4 + 2, '#fff7a6')
    }
    c.globalAlpha = 1
  }
}

// After the round the captain can return the islands' greeting.
// A light takes its position from the tap. Time and a slight side wind do the rest.
export function sendLight(lanterns, time, x) {
  const last = lanterns.at(-1)
  if (last && time - last.start < .24) return false
  if (lanterns.length >= 12) lanterns.shift()
  lanterns.push({ start: time, x: clamp(x, .07, .93) })
  return true
}

export function floatLights(c, layout, time, lanterns) {
  for (const light of lanterns) {
    const age = time - light.start
    if (age < 0 || age > 16) continue
    const sway = Math.sin(time * 1.35 + light.start)
    const fraction = age / 16
    const rise = age * (20 + 24 * smooth(age / 7))
    const x = layout.w * light.x + sway * 8 - age * (2 + light.x * 7)
    const y = 517 - rise
    const scale = lerp(1, .38, fraction) * (.6 + layout.size * .4)
    const alpha = smooth(age / .35) * smooth((16 - age) / 2.5)
    c.save()
    c.translate(x, 520)
    // Fragments of flame stretch down the waves beneath the lantern.
    for (let i = 0; i < 24; i++) {
      const a = i / 24
      c.globalAlpha = alpha * (1 - a) * (1 - smooth(age / 7)) * .72
      oval(c, i % 3 ? '#ff9959' : honey, Math.sin(i * 4 + time * 2) * 9,
        rise * .45 + i * 3 + sway * 2, 7 + Math.sin(i * 11 + time) * 5, 1.24)
    }
    c.globalAlpha = alpha
    c.translate(0, y - 520)
    c.scale(scale, scale)
    c.rotate(sway * .087)
    halo(c, 0, -14, 85, '255,136,35', .67)
    path(c, 'M-15 -37 Q0 -42 15 -37 L9 0 H-9Z', wash(c, -40, 0, '#d14439', '#ff9e36', '#fff0a1'))
    path(c, 'M-8 -38 Q0 -42 8 -38 L5 -1 H-5Z', '#ffdc7965')
    line(c, '#9c4229', 1.5, [-9, 0, 9, 0])
    halo(c, 0, -7, 22, '255,219,87', .92)
    oval(c, '#fff9c9', 0, -5, 2.5, 4.5 + sway)
    for (let i = 0; i < 9; i++) {
      const a = mod(time * .64 + i / 9, 1)
      c.globalAlpha = alpha * (1 - a)
      star(c, Math.cos(time + i * 6.9) * a * 29, a * 60, 2 * (1 - a), honey)
    }
    c.restore()
  }
}

// Each crossing has something to notice beyond the bow.
function whale(c, x, y, s, u) {
  c.save()
  c.translate(x, y)
  c.scale(s, s)
  c.beginPath()
  c.rect(-280, -240, 560, 240)
  c.clip()
  c.save()
  c.translate(102 - u * 204, 43 - 78 * Math.sin(u * Math.PI))
  c.rotate((.5 - u) * 1.63)
  path(c, 'M-99 -23C-44 -58 13 -44 78 -11L103 -19Q124 -20 133 -14Q104 -15 83 -3Q113 10 116 20Q89 17 77 6C39 7 -25 44 -86 12Q-115 -2 -99 -23Z', '#112742')
  path(c, 'M-103 -12C-81 5 -40 17 36 10Q-39 39 -87 12Z', '#587284')
  path(c, 'M-95 -24C-41 -53 -4 -39 30 -29M-88 1Q-68 15 -40 17', null, '#8aa6b0', 1.8)
  path(c, 'M-28 1Q-23 20 -3 30Q13 37 28 31Q4 16 -2 -3Z', '#0b2139')
  path(c, 'M-1 -38L18 -51L24 -30', '#132640')
  oval(c, honey, -63, -5, 1.5)
  c.restore()
  for (let i = 0; i < 68; i++) {
    const a = (u + i * .037) % 1, h = 14 + Math.sin(i * 28) * 12
    const xx = (i % 2 ? 1 : -1) * 54 + Math.sin(i * 4.4) * 42
    oval(c, '#fff5db99', xx - a * 27, -h * Math.sin(a * Math.PI) * Math.sin(u * Math.PI), 2.5 * a, 1.7)
  }
  c.restore()
}

// A shoal, the old sailing packet, lanterns, a whale and finally the silver shower.
export function encounter(c, w, t, leg, progress, sea) {
  const u = clamp((progress - .26) * 2.1)
  if (u === 0 || u === 1) return
  c.save()
  c.globalAlpha = smooth(u * 7) * smooth((1 - u) * 7)
  const x = w * (.84 - .62 * u), size = clamp(w / 1000, .55, 1)
  if (leg === 0) {
    for (let j = 0; j < 9; j++) {
      const a = clamp((u - j * .062) * 2.24)
      const cx = x + size * (Math.sin(j * 9) * 65 - 105 + a * 214), y = sea + 29 + j % 4 * 8
      if (a === 0 || a === 1) continue
      oval(c, '#ffdab161', cx, y, 19, 1.8)
      c.save()
      c.translate(cx, y - Math.sin(a * Math.PI) * 43 * size)
      c.rotate((a - .5) * 1.9)
      oval(c, '#15283d', 0, 0, 12 * size, 5 * size)
      shape(c, '#15283d', [-6, 0, -14, -6, -14, 6])
      oval(c, '#fff8a3', 5, -1, 1.2)
      c.restore()
    }
  }
  if (leg === 1) {
    c.translate(x, sea - 4 + 2 * Math.sin(t))
    c.scale(size, size)
    c.rotate(.03 * Math.sin(t))
    line(c, '#121c30', 3, [-5, -2, -5, -138])
    shape(c, '#d48b6d', [-9, -132, -9, -33, -71, -22])
    path(c, 'M2 -126Q48 -97 61 -39L1 -27Z', '#ffdda4')
    line(c, '#97705d', 1.7, [4, -122, 13, -44, 53, -48])
    shape(c, '#ca4c31', [-4, -136, 30, -132, -4, -124])
    shape(c, '#0d1e37', [-84, -19, 67, -13, 55, 3, -64, 3])
    halo(c, 7, -20, 43, '255,141,49', .67)
    oval(c, '#fff4c4', 7, -20, 4)
  }
  if (leg === 2) {
    for (let i = 0; i < 36; i++) {
      const xx = mod(i * 431 + w - u * 360, w + 110) - 55
      const y = sea - mod(u * (271 + i % 4 * 14) + i * 97, 435)
      const r = 2 + i % 4
      halo(c, xx, y, r * 9, '255,175,67', .55)
      oval(c, '#fb9056', xx, y, r * .82, r * 1.35)
      oval(c, '#fff6be', xx, y + 2, r * .65, r * .88)
    }
  }
  if (leg === 3) whale(c, x, sea + 1, size * .94, u)
  if (leg === 4) {
    for (let i = 0; i < 47; i++) {
      const k = (u * 2 + i * .361) % 1
      const xx = mod(i * 243 - k * 307, w + 100) - 50, v = mod(i * 81, 200) + k * 166
      const g = c.createLinearGradient(xx, v, xx + 91, v - 60)
      g.addColorStop(0, '#fff5b3')
      g.addColorStop(1, '#fff8c000')
      c.save()
      c.globalAlpha *= Math.sin(k * Math.PI)
      line(c, g, 1.6, [xx, v, xx + 91, v - 60])
      star(c, xx, v, 4, '#fff5c6')
      c.restore()
    }
  }
  c.restore()
}
