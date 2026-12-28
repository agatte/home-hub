import { colour, fir, halo, honey, ink, lerp, line, mod, oval, paper, random, rect, shape, smooth, star, wash } from './ink.js'

// Each stop has its own sky. Intermediate colours follow the boat, never the clock.
const skies = [
  ['#081732', '#152e58', '#69527a', '#ee8565', '#ffd987'],
  ['#071631', '#203466', '#5b5684', '#d56b66', '#ffba69'],
  ['#060e2a', '#112453', '#443776', '#855896', '#ee938c'],
  ['#03152a', '#103d56', '#286174', '#77918e', '#ffbf8e'],
  ['#080f2c', '#1d2c59', '#335487', '#6b7eb0', '#b692b7'],
  ['#34365d', '#695883', '#d48089', '#ffb475', '#ffedaa']
]
export const sea = 511
const width = 2280

export function palette(position, twilight = 0) {
  if (twilight > 0) return skies[5].map((a, j) => colour(a, skies[0][j], twilight))
  const i = Math.min(Math.floor(position), skies.length - 2)
  return skies[i].map((a, j) => colour(a, skies[i + 1][j], smooth(position - i)))
}

export function grain() {
  const c = paper(180, 180), r = random(7330), data = c.createImageData(180, 180)
  for (let i = 0; i < data.data.length; i += 4) {
    const shade = r() > .5 ? 255 : 0
    data.data[i] = data.data[i + 1] = data.data[i + 2] = shade
    data.data[i + 3] = Math.floor(r(1, 14))
  }
  c.putImageData(data, 0, 0)
  return c.canvas
}

function contour(r, x0, y0, x1, y1, roughness, pts) {
  if (x1 - x0 < 4) {
    pts.push(x0, y0)
    return
  }
  const x = lerp(x0, x1, r(.4, .6)), y = lerp(y0, y1, .5) + r(-roughness, roughness)
  contour(r, x0, y0, x, y, roughness * .62, pts)
  contour(r, x, y, x1, y1, roughness * .62, pts)
}

// Break up a silhouette at several scales, then shade individual ridges and
// add a line of trees. These repeating plates move at different speeds.
export function ridge(id) {
  const c = paper(width, 330), r = random(12156 + id * 636)
  const depth = [1, .74, .48][id]
  const tint = ['#43436b', '#28345c', '#152d46'][id]
  const low = ['#b37079', '#8b5671', '#3c4461'][id]
  const peaks = [306, 139, 249, 215, 277, 129, 214, 163, 286, 236, 168, 286, 90, 172, 123, 230, 306]
  const pts = []
  for (let i = 0; i < peaks.length - 1; i++) {
    const at = j => 328 - depth * (330 - peaks[(j + id * 4) % 16])
    contour(r, width * i / 16, at(i), width * (i + 1) / 16, at(i + 1), 30 * depth, pts)
  }
  const bank = [...pts, width, pts[1], width, 331, 0, 331]
  shape(c, wash(c, 80, 343, tint, tint, low), bank)
  c.save()
  c.clip()
  if (id < 2) {
    // Alternate ridges in light and shadow. Snow clings to saddles and
    // breaks into smaller patches below the high, windward faces.
    for (let i = 0; i < pts.length - 18;) {
      const x = pts[i], y = pts[i + 1], d = r(40, 128)
      const j = i + 2 * Math.floor(r(3, 9)), xx = pts[j], yy = pts[j + 1]
      const shade = yy > y, side = shade ? 1 : -1
      const dx = side * d * r(.2, .72)
      const tooth = x + dx * .51 + r(-8, 5)
      const foot = y + d * .55
      shape(c, shade ? '#15204444' : '#ffbc9d21', [x, y - 4, xx, yy - 3, xx + dx * .72, foot - 7,
        tooth + side * 6, foot - 12, x + dx, y + d, tooth, foot, x + 1, y + d * .38])
      if (id === 0 && y < 184 && !shade) {
        const len = r(.34, .96) * Math.max(3, 196 - y)
        shape(c, '#ffe2c04e', [x, y - 5, xx, yy - 4, xx - 2, yy + len * .37,
          x + 8, yy + len * .25, x + 2, y + len * .44, x - 3, y + len * .36, x - len * .6, y + len,
          x - len * .27, y + len * .28])
        line(c, '#ffe9cc63', 1.4, [x - 5, y + 5, xx, yy, xx + 3, yy + 3])
      }
      i = j
    }
  }
  c.restore()
  if (id > 0) {
    for (let i = 2; i < pts.length - 3; i += 2) {
      const x = pts[i], y = pts[i + 1], h = r(4, 23) * id * .72
      shape(c, tint, [x - h * .28, y + 4, x, y - h, x + h * .22, y + 5])
    }
  }
  return c.canvas
}

export function forest() {
  const c = paper(width, 305), r = random(358)
  const sites = [[76, 391, 43], [592, 122, 15], [820, 432, 37], [1588, 259, 27], [1772, 352, 60]]
  for (const [start, span, h] of sites) {
    const shore = r(.1, .65)
    const cliffs = []
    const high = start + span * shore
    contour(r, start, 303, high, 301 - h, h * .48, cliffs)
    contour(r, high, 301 - h, start + span, 303, h * .6, cliffs)
    shape(c, '#10233a', [...cliffs, start + span, 306, start, 306])
    for (let i = 0; i < cliffs.length; i += 2) {
      const x = cliffs[i], y = cliffs[i + 1]
      const height = (307 - y) * (.61 + .44 * Math.cos((x - start) * .063)) + .8
      if (r() < .74) fir(c, r, x, y + 4, r(.45, 2.15) * height, r() > .25 ? '#10243b' : '#142b40')
      oval(c, '#10233a', x, 302, r(6, 19), r(1, 7))
      if (i % 14 === 0) line(c, '#41536b77', 1, [x, y + 1, x - 4, y + 7, x - 5, y + 13])
    }
    for (let i = 0; i < 7; i++) {
      const x = start + r(-21, span + 21)
      oval(c, '#0c223c', x, 300, r(5, 27), r(1, 4))
    }
  }
  rect(c, '#152239', 0, 301, width, 4)
  return c.canvas
}

function cloud(c, r, x, y, w, h) {
  // Thin lower edges keep the high clouds long and wind-swept.
  const profile = []
  for (let i = 0; i < 33; i++) {
    const u = r(-.97, .97)
    profile.push([x + u * w * .75, y - (1 - u * u) * r(.02, .52) * h, r(.08, .34) * w, h * r(.18, .54) * (1 - u * u)])
  }
  c.save()
  c.beginPath()
  c.rect(x - w * 1.22, y - h * 1.14, w * 2.44, h * 1.19)
  c.clip()
  const g = wash(c, y - h, y + h * .08, '#192a50', '#56446b', '#aa6475', '#f39974')
  for (const q of profile) oval(c, g, ...q)
  c.restore()
  for (let i = 0; i < 20; i++) {
    oval(c, i % 5 ? '#fda08274' : '#41265877', x + r(-.69, .69) * w, y + r(-.16, .22) * h, w * r(.12, .55), r(.45, 1.85))
  }
}

export function clouds() {
  const c = paper(width, 480), r = random(7277)
  for (let i = 0; i < 22; i++) {
    const x = r(0, width), y = r(194, 434), w = r(60, 235), h = r(4, 60)
    if (x - w * 1.25 < 0 || x + w * 1.25 > width) continue
    cloud(c, r, x, y, w, h)
  }
  return c.canvas
}

export function moon() {
  const c = paper(280, 280, 1.5), r = random(2026)
  c.translate(140, 140)
  halo(c, 0, 0, 140, '255,224,144', .3)
  oval(c, wash(c, -41, 41, '#fffde0', '#ffdc94'), 0, 0, 43)
  c.save()
  c.clip()
  for (let i = 0; i < 70; i++) {
    oval(c, '#e3975420', r(-42, 42), r(-42, 42), r(1, 8), r(1, 4))
  }
  for (let i = 0; i < 300; i++) {
    rect(c, '#fffbee80', r(-44, 43), r(-46, 38), 1, 1)
  }
  c.restore()
  return c.canvas
}

export function heavens() {
  const c = paper(width, 440), r = random(6227)
  for (let i = 0; i < 1800; i++) {
    const x = r(0, width), y = r(-4, 410), s = r()
    c.globalAlpha = (1 - y / 465) * r(.32, 1)
    if (s > .99) {
      star(c, x, y, r(2, 5), '#ffedb5')
      halo(c, x, y, 13, '255,205,133', .26)
    } else oval(c, i % 2 ? '#fff1bc' : '#e7efff', x, y, s ** 5 * 1.21 + .3)
  }
  return c.canvas
}

function repeat(c, image, w, camera, y) {
  for (let x = -mod(camera, width); x < w; x += width) c.drawImage(image, x, y)
}

export function sky(c, plates, w, t, distance, position, colors, moonX, moonY, twilight) {
  rect(c, wash(c, 0, sea, ...colors), 0, 0, w, sea + 1)
  const sunset = 1 - smooth(position / 2.4) + smooth(position - 4)
  const aurora = smooth((position - 2.3) / .8) * smooth((4.86 - position) / .65)
  halo(c, moonX, sea - 18, w * .69, '255,159,72', .37 * sunset, .43)
  c.globalAlpha = 1 - .59 * smooth((position - 4) * 1.25) * (1 - twilight)
  repeat(c, plates.heavens, w, distance * .012, 0)
  for (let j = 0; j < 30; j++) {
    const x = mod(j * 383 + 72 * Math.sin(j * 8) - distance * .012, 1729), y = mod(j * 137.1 + 57 * Math.cos(j * 4.8), 305) + 22
    const s = (Math.sin(t * (.83 + (j % 4) * .22) + j * 14) + 1) * 1.7
    if (x < w) star(c, x, y, 1 + s, '#fff3c6')
  }
  c.globalAlpha = 1
  if (aurora > 0) {
    c.save()
    c.globalCompositeOperation = 'screen'
    for (let i = 0; i < 2; i++) {
      const glow = wash(c, -210, 40, '#84a4ff00', '#80a4ff12', '#6cb5f12b', '#36bdc346', '#32e3c581', '#7fffaa0a', '#9dffc000')
      for (let x = -21; x < w; x += 4) {
        const u = (x + distance * .09) * .008 + t * .23
        const y = 191 + Math.sin(u * .87 + i * 4) * 51 + Math.cos(u * 1.7 + i) * 12 + 46 * i
        c.globalAlpha = aurora * (.6 - i * .27) * (.66 + Math.sin(u * 2 + i) * .23 + Math.sin(u * 17) * .1)
        c.save()
        c.translate(x, y)
        c.transform(1, 0, -.32, .73 + .28 * Math.cos(u * 4.3), 0, 0)
        rect(c, glow, 0, -210, 5.6, 250)
        c.restore()
      }
    }
    c.restore()
  }
  const streak = t % 17 - 5
  if (streak > 0 && streak < 1.2) {
    const x = w * .68 - streak * 207, y = 56 + streak * 127
    const trail = c.createLinearGradient(x, y, x + 84, y - 52)
    trail.addColorStop(0, '#ffebad')
    trail.addColorStop(1, '#ffe2b000')
    c.globalAlpha = Math.sin(streak / 1.2 * Math.PI)
    shape(c, trail, [x, y, x + 85, y - 54, x + 86, y - 53])
    star(c, x, y, 4, honey)
    c.globalAlpha = 1
  }
  const s = w < 680 ? .75 : 1
  c.drawImage(plates.moon, moonX - 140 * s, moonY - 140 * s, 280 * s, 280 * s)
  c.globalAlpha = .26 + .52 * sunset
  repeat(c, plates.clouds, w, distance * .055 + t * 2.3, 8)
  c.globalAlpha = 1
  for (let i = 0; i < 3; i++) {
    const opacity = [.56, .76, .95][i]
    c.globalAlpha = opacity
    repeat(c, plates.ridges[i], w, distance * [.083, .149, .24][i] + [160, 470, 87][i], sea - 329)
    c.globalAlpha = 1
    rect(c, wash(c, sea - 130 + i * 20, sea, '#ffcba000', i === 1 ? '#e39c8044' : '#fcbe864b'), 0, sea - 145, w, 145)
  }
  repeat(c, plates.forest, w, distance * .39 + 125, sea - 304)
  const fog = wash(c, sea - 42, sea, '#aeb4bb00', '#8798bf42')
  rect(c, fog, 0, sea - 42, w, 42)
}

export function nearBank() {
  const c = paper(680, 289), r = random(82)
  for (let i = 0; i < 17; i++) {
    const u = i / 16
    fir(c, r, 43 + u * 402, 292, 242 * (1 - u) * r(.5, 1.16), '#071426', '#213651')
  }
  for (let i = 0; i < 82; i++) {
    const x = r(24, 638), v = 274 + Math.sin(x / 25) * 7
    oval(c, '#071426', x, v, r(5, 37), r(14, 28))
    const h = r(10, 74)
    for (let j = 0; j < 6; j++) {
      const dx = r(-1, 1), dy = h * r(.38, 1)
      shape(c, '#071426', [x - 3, v, x + dx * dy * .53, v - dy * .7, x + dx * dy * .66, v - dy, x + 4, v])
    }
    if (i % 2 === 0) {
      line(c, '#071426', 2, [x, v, x - 10, v - h])
      oval(c, '#071426', x - 10, v - h, 4, 10, -.13)
    }
  }
  return c.canvas
}

export function foreground(c, bank, w, t, distance) {
  for (let i = 0; i < 6; i++) {
    const x = (i * 3920 - distance) * 1.45
    if (x - 462 < w && x > -142) {
      c.save()
      c.translate(x + Math.min(132, w * .16), 0)
      c.scale(-1, 1)
      c.drawImage(bank, 0, 617, 530, 229)
      c.restore()
    }
    const right = x + w - 86
    if (right < w && right > -604) c.drawImage(bank, right, 614, 604, 254)
  }
  for (let j = 0; j < 49; j++) {
    const x = mod(j * 379 + Math.sin(j) * 63 - distance * .94, 1979) + Math.sin(t * .83 + j * 4) * 16
    const y = 699 + Math.sin(j * 3.7) * 90 + Math.cos(j + t * .61) * 12
    if (x < 0 || x > w) continue
    const a = .48 + .48 * Math.sin(j + t * 1.76)
    c.globalAlpha = a
    halo(c, x, y, 9, '255,170,44', .51)
    oval(c, '#ffe083', x, y, 1.35)
  }
  c.globalAlpha = 1
}

// Each physical streak samples only the sky, land and lamps above the surface.
// Reuse the current frame without copying any pixels back from the water itself.
export function water(c, w, t, distance, position, moonX, lights, source, twilight) {
  const sy = c.canvas.height / 800
  const day = smooth(position - 4) * (1 - twilight)
  const mid = smooth(position / 1.45) * smooth((5 - position) / .93)
  const surf = wash(c, sea, 800,
    colour('#cf8a80', '#506e94', mid),
    colour('#4b526c', '#224666', mid),
    colour('#193650', '#10264b', mid),
    '#07192d')
  rect(c, surf, 0, sea, w, 800 - sea)
  // Flip the water's vertical coordinate once, then undulate rows laterally.
  c.save()
  c.translate(0, sea)
  c.scale(1, -1)
  for (let j = 0; j < 289;) {
    const f = j / 289, height = 1.4 + f * 6
    const v = t * 1.4 + j * 1.65
    const dx = (Math.sin(v) + Math.sin(j * .39 - t * 1.72) + Math.sin(v * .41)) * (1 + f * 10)
    const shallow = j * 1.37 + Math.cos(v * 1.17) * f * 8
    c.globalAlpha = .81 - .65 * f
    c.drawImage(source, 0, (sea - shallow - height * 1.4) * sy, source.width, height * 1.42 * sy,
      dx - Math.abs(dx), -j - height, w + Math.abs(dx) * 2, height + .7)
    j += height
  }
  c.restore()
  rect(c, wash(c, sea, 800, '#0e356523', '#16558438', '#08172e86'), 0, sea, w, 800 - sea)
  rect(c, '#ffc5955c', 0, sea, w, 1.2)
  const r = random(99)
  for (let i = 0; i < Math.ceil(w * .78); i++) {
    const u = r(), y = sea + u * u * 285
    const x = mod(r(0, w + 110) - distance * (.76 + .37 * u) + Math.sin(i + t) * 6, w + 110) - 55
    c.globalAlpha = .14 + .12 * Math.sin(t * 1.43 + i * 7.195)
    oval(c, i % 5 ? '#13192e' : '#97caef', x, y, r(.7, 24) * (.3 + u), r(.4, 1.8) * (.34 + u * .95))
  }
  c.globalAlpha = 1
  // Broken shafts of reflected light.
  for (const [x, s, length, strength] of [[moonX, 1.45, 260, .78 + day * .15], ...lights]) {
    if (x < -125 || x > w + 125) continue
    c.globalAlpha = 1
    halo(c, x, sea + length * .34, 39 * s, '255,151,68', .22 * strength, 2.5)
    for (let i = 0; i < 84; i++) {
      const u = (i / 84 + t * .026) % 1
      const dx = (Math.sin(i * 19.4) + Math.cos(i * 3.1 - t * 1.24)) * (5 + u * 29)
      const y = sea + 1 + length * u * u
      c.globalAlpha = (1 - u) * strength * (.55 + .43 * Math.sin(t * 1.31 + i))
      oval(c, i % 4 ? '#ffb050' : '#fff3a4', x + dx * s, y, (.7 + u) * r(3, 13) * s, r(.4, 1.48))
    }
  }
  c.globalAlpha = 1
}

export function weather(c, w, t, distance, position) {
  // Arctic flurries on the uphill approach. They abate by the last port.
  const amount = smooth((position - 3.12) * 3.3) * smooth((4.66 - position) * 2)
  if (amount > 0) {
    const r = random(22)
    for (let i = 0; i < 281; i++) {
      const rate = r(.31, 1)
      const x = mod(r(0, w) - (t * 27 + distance) * rate, w)
      const y = mod(r(0, 814) + t * 47 * rate, 814) - 7
      c.globalAlpha = amount * rate
      oval(c, '#ffeecf', x + Math.sin(i + t) * 7, y, .2 + rate * 1.7)
    }
    c.globalAlpha = 1
  }
  for (let i = 0; i < 7; i++) {
    const x = mod(w * .29 + i * 37 + t * 23 - distance * .36, w + 300) - 150, y = 321 + Math.sin(i * 2) * 13 - i * 7 + Math.sin(t * .66 + i) * 4
    const v = Math.sin(t * 4.8 + i * 7) * 4, s = .62 + i * .053
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    c.beginPath()
    c.moveTo(-11, v - 3)
    c.quadraticCurveTo(-5, v - 4, 0, 1)
    c.quadraticCurveTo(4, v - 4, 12, v - 4)
    c.quadraticCurveTo(6, v - 3, 0, 3)
    c.fillStyle = ink
    c.fill()
    c.restore()
  }
}
