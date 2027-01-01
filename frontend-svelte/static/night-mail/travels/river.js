// The illustrated river is a stage for the journey. The separate chart and
// receiver log own the actual sky, place, time and recorded observations.
import {
  amber, clamp, colour, fir, halo, honey, ink, lamp, lerp, line, mod,
  oval, paper, path, random, rect, shape, smooth, star, TAU, wash
} from '../ink.js'
import { clouds, grain, heavens, moon, ridge, sea, water } from '../sky.js'
import { paintPort, port } from '../islands.js'
import { launch, paintBoat } from '../launch.js'

const cream = '#ffe0a2'
const iron = '#111c32'
const dusk = [
  ['#08162f', '#153b61', '#536597', '#c18499', '#ffd1a1'],
  ['#0d1937', '#22436c', '#685985', '#e48386', '#ffca86'],
  ['#05172f', '#12365b', '#286380', '#bf7477', '#ffcc79'],
  ['#0d1432', '#2a3157', '#6d4c72', '#e26d57', '#ffb457']
]

// Three rates of parallax. Keep the horizon low so towers and trusses
// remain distinct even on a narrow screen.
function pan(c, image, w, camera, h) {
  for (let x = -mod(camera, image.width); x < w; x += image.width) {
    c.drawImage(image, x, sea - h, image.width + .5, h + 1)
  }
}

function farShore(seed) {
  const w = 2480, c = paper(w, 238), r = random(seed)
  c.translate(0, 238)
  for (let x = -20; x < w; x += r(3, 11)) {
    const y = 40 + 26 * Math.cos(x / 119) + 16 * Math.sin(x / 66)
    fir(c, r, x, 5, r(7, 28) + y, '#293451')
  }
  let previous = null
  for (let x = 105; x < w - 158; x += r(260, 470)) {
    const ironwork = '#24314b'
    for (let i = 0; i < 5; i++) {
      const y = -90 + i * 16
      line(c, ironwork, 1.5, [x - 13, y, x + 13, y + 16, x + 13, y, x - 13, y + 16, x - 13, y])
    }
    rect(c, ironwork, x - 19, -120, 38, 32)
    shape(c, ironwork, [x - 25, -120, x, -136, x + 25, -120])
    line(c, '#ffa66f', 1, [x - 25, -120, x, -136])
    lamp(c, x, -136, 1.45)
    if (previous !== null) {
      c.beginPath()
      c.moveTo(previous, -74)
      c.quadraticCurveTo((previous + x) * .5, 12, x, -74)
      c.strokeStyle = '#24314bae'
      c.lineWidth = 1
      c.stroke()
    }
    previous = x
    for (let j = 0; j < 9; j++) {
      const dx = x - 90 + j * 25, y = -r(19, 65)
      rect(c, '#12263d', dx, y, 30, -y)
      shape(c, '#12263d', [dx - 3, y, dx + 13, y - r(10, 25), dx + 32, y])
      rect(c, '#15253e', dx + 19, y - 18, 5, 19)
      for (let yy = y + 5; yy < -6; yy += 10) {
        for (let xx = dx + 5; xx < dx + 22; xx += 7) {
          if (r() > .5) rect(c, r() > .5 ? '#ffb564' : '#ca7557', xx, yy, 3, 4)
        }
      }
    }
  }
  for (let x = -12; x < w; x += r(4, 18)) {
    const h = 103 * Math.max(0, Math.sin(x / 92)) ** 3 + 13
    fir(c, r, x, 4, r(.4, 1.35) * h, '#12283d')
    if (r() < .24) lamp(c, x, -r(5, 17), r(.8, 2.2))
  }
  rect(c, wash(c, -95, 0, '#d8969000', '#ffc69729', '#93cfd024'), 0, -95, w, 95)
  rect(c, '#0e2138', 0, -6, w, 6)
  return c.canvas
}

// The illuminated fraction comes from the almanac. Position is illustrative.
export function lunarShade(c, x, y, radius, data) {
  if (!Number.isFinite(data?.fraction) || data.fraction >= .998) return
  const terminator = 1 - 2 * data.fraction
  c.save()
  c.translate(x, y)
  if (/Waning|last quarter/.test(data.phase)) c.scale(-1, 1)
  c.beginPath()
  c.arc(0, 0, radius, Math.PI * .5, Math.PI * 1.5)
  for (let i = 0; i <= 48; i++) {
    const angle = Math.PI * (i / 48 - .5)
    c.lineTo(radius * terminator * Math.cos(angle), radius * Math.sin(angle))
  }
  c.closePath()
  c.fillStyle = '#223650'
  c.fill()
  c.restore()
}

function twilight(c, plates, w, distance, t, season, seed, moonX, moonY, moonData) {
  const offset = seed % 2011
  const tint = .12 + .36 * Math.sin(seed % 317 + distance / 3470) ** 2
  const colors = dusk[season].map((a, i) => colour(a, dusk[(season + 1) % 4][i], tint))
  rect(c, wash(c, 0, sea - 24, ...colors), 0, 0, w, sea + 2)
  halo(c, moonX, sea - 42, w * .68, '255,174,92', .42, .4)
  pan(c, plates.heavens, w, offset + distance * .012, sea)
  for (let j = 0; j < 25; j++) {
    const x = mod(j * 419 + offset - distance * .012, 2147)
    if (x < w) star(c, x, 25 + j * 141 % 267, 3 + Math.sin(t * .89 + j) * 1.7, cream)
  }
  c.drawImage(plates.moon, moonX - 139, moonY - 139, 278, 278)
  lunarShade(c, moonX, moonY, 43, moonData)
  c.globalAlpha = .52
  pan(c, plates.clouds, w, offset + distance * .047 + 2.7 * t, sea - 41)
  c.globalAlpha = .57
  pan(c, plates.hills, w, offset + distance * .135, 191)
  c.globalAlpha = .74
  pan(c, plates.woods, w, offset + distance * .242, 158)
  c.globalAlpha = 1
  pan(c, plates.town, w, offset + distance * .42, 238)
}

// Architecture is inked once. Each landing shares a decking height and
// a mooring post so it lines up with the same bow on every route.
function panes(c, x, y, count, dy = 25, step = 23) {
  const glow = wash(c, y, y + dy, '#fff0ad', '#ffac40', '#d76437')
  for (let i = 0; i < count; i++) {
    const u = x + i * step
    rect(c, iron, u - 3, y - 3, 19, dy + 6)
    if ((i + x) % 7 === 3) continue
    rect(c, glow, u, y, 13, dy)
    rect(c, '#673739', u + 6, y, 1.4, dy)
    rect(c, '#673739', u, y + dy * .39, 13, 1.8)
    rect(c, '#ebac74', u - 3, y + dy + 1, 19, 1)
    halo(c, u + 6, y + dy * .5, dy * 1.6, amber, .36)
  }
}

function pennants(c, x, y, length, slope, n) {
  const v = u => y + u * slope + 88 * u * (1 - u)
  const cord = []
  for (let i = 0; i <= 32; i++) cord.push(x + length * i / 32, v(i / 32))
  line(c, ink, 1.8, cord)
  for (let i = 1; i < n; i++) {
    const u = i / n, xx = x + length * u, yy = v(u)
    shape(c, ['#fc8a47', '#ffe4ad', '#50c0c4', '#c94c3c'][i % 4],
      [xx - 6, yy, xx + 6, yy + 1, xx - 4, yy + 16])
  }
}

function cottage(c, x, y, size, paint, roof) {
  c.save()
  c.translate(x, y)
  c.scale(size, size)
  shape(c, paint, [-55, 0, -55, -73, -21, -124, 14, -73, 62, -73, 62, 0])
  rect(c, '#21253cb0', 12, -79, 50, 79)
  for (let i = 0; i < 14; i++) rect(c, '#321d324b', -55, -i * 5, 117, 1.1)
  rect(c, iron, 22, -136, 13, 49)
  rect(c, '#cb7c53', 23, -134, 4, 21)
  rect(c, iron, 19, -139, 19, 6)
  shape(c, wash(c, -130, -69, roof, '#36243a'), [-22, -127, 30, -127, 70, -70, 13, -70])
  for (let i = 0; i < 8; i++) rect(c, '#e7b09344', -15 + i * 4.2, -121 + i * 6, 47, 1)
  line(c, iron, 6, [-61, -70, -22, -127, 14, -70, 71, -70])
  line(c, '#ffcf9d', 1.7, [-63, -72, -22, -131, 31, -131])
  panes(c, -29, -93, 1, 16)
  panes(c, -43, -55, 2, 30, 25)
  panes(c, 24, -49, 2, 23, 21)
  rect(c, iron, -20, -24, 18, 24)
  rect(c, '#953932', -18, -24, 14, 23)
  lamp(c, 6, -37, 2.1)
  c.restore()
}

function landing(c, r, season, kind) {
  const open = kind === 'bridges' || kind === 'canal'
  const pine = kind === 'canal'
  const snow = season === 0
  const edge = snow ? '#b3d3dc' : '#c28668'
  for (const side of [-1, 1]) {
    const n = pine ? 39 : 18
    for (let i = 0; i < n; i++) {
      const dx = r(open ? (pine ? 100 : 258) : 73, 331)
      const h = (368 - dx) * r(.42, pine ? 1.3 : .81)
      fir(c, r, dx * side, -15, h + 28, i % 3 ? '#15263a' : '#233f50', edge)
    }
    c.save()
    c.scale(side, 1)
    const start = open ? (pine ? 91 : 244) : -1
    const end = side < 0 ? 295 : 368
    const outline = [start, -27, start + 20, -45, end - 55, -32, end, 0, start, 1]
    shape(c, wash(c, -55, 2, '#40536a', '#111c31'), outline)
    line(c, edge, snow ? 4 : 1, outline.slice(0, 8))
    for (let i = 0; i < 68; i++) {
      const x = r(start, end)
      const y = r(-26, 0) * Math.min(1, (end - x) / 55)
      shape(c, i % 3 ? '#132339' : '#30435a', [x - 7, 0, x - 10, y + 7, x, y, x + 9, y + 4, x + 5, 0])
      if (i % 3 === 0) line(c, edge, 1, [x - 7, y + 5, x, y, x + 5, y + 2])
    }
    c.restore()
  }
}

function jetty(c) {
  for (let x = -386; x < -143; x += 28) {
    line(c, ink, 4, [x, 1, x + 21, -17, x + 21, 0])
    rect(c, iron, x - 4, -34, 9, 35)
    rect(c, '#af6741', x - 3, -33, 1.6, 28)
    rect(c, cream, x - 6, -34, 12, 2)
  }
  rect(c, iron, -396, -23, 284, 11)
  rect(c, '#db945c', -396, -23, 284, 2)
  rect(c, '#6e4438', -396, -19, 284, 2)
  for (let i = 0; i < 3; i++) {
    rect(c, '#81433a', -258 + i * 18, -41, 18, 18)
    line(c, '#e9ae73', 1.7, [-258 + i * 18, -23, -241 + i * 18, -40, -257 + i * 18, -40])
  }
  line(c, iron, 4, [-370, -23, -370, -94, -389, -94])
  line(c, iron, 1.6, [-389, -84, -389, -94, -370, -78])
  rect(c, iron, -396, -85, 15, 19)
  rect(c, honey, -393, -82, 9, 13)
  lamp(c, -388, -77, 5)
}

function postOffice(c) {
  cottage(c, 149, -36, 1.16, '#b77450', '#398a91')
  cottage(c, -108, -35, .88, '#d09960', '#cf5942')
  rect(c, '#9e4840', -68, -195, 155, 159)
  rect(c, '#53283a', 38, -201, 49, 166)
  for (let i = 0; i < 22; i++) rect(c, '#47192d45', -68, -41 - 7 * i, 155, 1.6)
  rect(c, iron, -75, -196, 169, 15)
  rect(c, cream, -76, -196, 170, 2)
  shape(c, '#2d5864', [-79, -199, -55, -246, 67, -246, 96, -199])
  for (let i = 0; i < 9; i++) line(c, '#15293c', 2, [-53 + 15 * i, -246, -74 + 21 * i, -199])
  line(c, '#eda976', 2, [-79, -199, -55, -246, 66, -246])
  rect(c, '#3a3c50', -38, -265, 57, 73)
  path(c, 'M-46 -262Q-42 -281 -20 -286L-10 -312L0 -286Q22 -280 26 -262Z', '#327077', iron, 3)
  line(c, cream, 1.7, [-46, -262, -35, -277, -21, -284, -10, -312])
  line(c, ink, 3, [-10, -301, -10, -347])
  shape(c, '#ef6441', [-10, -345, -43, -340, -34, -334, -50, -326, -10, -327])
  lamp(c, -10, -349, 2.4)
  oval(c, iron, -10, -232, 25)
  oval(c, '#fbbb68', -10, -232, 21)
  oval(c, '#ffe9aa', -10, -232, 18)
  for (let j = 0; j < 12; j++) oval(c, '#823f32', -10 + 16 * Math.cos(j * TAU / 12), -232 + 16 * Math.sin(j * TAU / 12), 1.25)
  line(c, ink, 2.4, [-19, -238, -10, -232, 0, -242])
  halo(c, -10, -232, 69, amber, .35)
  panes(c, -55, -166, 4, 30, 24)
  panes(c, 51, -166, 1, 30)
  panes(c, 51, -99, 1, 35)
  rect(c, iron, -77, -126, 172, 10)
  rect(c, '#ffb77b', -77, -125, 172, 2)
  path(c, 'M-54 -36V-74a39 39 0 0 1 78 0V-36Z', iron, '#d69561', 3)
  panes(c, -31, -73, 2, 36, 18)
  rect(c, cream, -36, -105, 41, 23)
  line(c, '#9e4036', 2.4, [-35, -104, -15, -91, 4, -104])
  oval(c, '#b23528', -15, -91, 3.8)
  halo(c, -15, -95, 48, amber, .35)
  for (const x of [-61, 32]) lamp(c, x, -81, 3.4)
  for (let j = 0; j < 4; j++) {
    rect(c, iron, -52 - j * 2, -39 + 5 * j, 70 + j * 4, 8)
    rect(c, '#d8a272', -52 - j * 2, -39 + 5 * j, 70 + j * 4, 1.2)
  }
  pennants(c, -137, -137, 129, -58, 8)
  pennants(c, 75, -190, 149, 109, 9)
}

function paperMill(c) {
  // Tapering brick chimney, a sawtooth roof and rolls waiting on the quay.
  shape(c, '#87413c', [42, -152, 54, -355, 78, -355, 91, -152])
  shape(c, '#341f35', [65, -152, 69, -355, 78, -355, 91, -152])
  line(c, '#ffb16a', 3, [43, -161, 54, -355])
  for (const y of [-310, -255]) rect(c, '#dfbf9b', 53 + (y + 310) * -.06, y, 28 + (y + 310) * .12, 19)
  rect(c, iron, 48, -357, 36, 10)
  rect(c, '#eb8555', 48, -358, 36, 3)
  cottage(c, 162, -32, 1.1, '#ac5341', '#375470')
  rect(c, '#94483e', -144, -186, 256, 157)
  for (let j = 0; j < 4; j++) {
    const x = -144 + j * 64
    shape(c, '#663143', [x, -186, x + 64, -234, x + 64, -184])
    shape(c, '#fcb96b', [x + 21, -190, x + 57, -218, x + 57, -190])
    line(c, cream, 2, [x, -186, x + 64, -234])
    rect(c, '#401f30', x, -189, 5, 157)
    rect(c, '#cb865a', x, -189, 1, 157)
    panes(c, x + 14, -168, 2, 32, 24)
    panes(c, x + 14, -103, 2, 41, 24)
  }
  for (const y of [-189, -121, -42]) {
    rect(c, iron, -150, y, 268, 6)
    rect(c, '#d38d68', -150, y, 268, 1.3)
  }
  for (const [x, y] of [[44, -36], [82, -36], [63, -67]]) {
    rect(c, '#9c725f', x, y - 15, 28, 30)
    rect(c, '#e6bb8a', x, y - 15, 28, 10)
    oval(c, iron, x, y, 15, 17)
    oval(c, '#f5d5a9', x, y, 14, 16)
    oval(c, '#774337', x, y, 5, 6)
  }
  oval(c, '#ffc575', -82, -82, 80)
  oval(c, '#442637', -82, -82, 77)
}

function millWheel() {
  const c = paper(174, 174, 1.4)
  c.translate(87, 87)
  for (let i = 0; i < 18; i++) {
    c.rotate(TAU / 18)
    rect(c, iron, -4, -74, 9, 74)
    rect(c, '#c16c40', -3, -74, 6, 74)
    rect(c, '#f3ab62', -3, -74, 1, 74)
    rect(c, ink, -11, -83, 24, 15)
    rect(c, i % 3 ? '#9b4630' : '#d07334', -10, -81, 21, 11)
    rect(c, '#ffc676', -11, -83, 22, 2)
    oval(c, iron, 1, -73, 2.3)
  }
  for (const [radius, stroke, width] of [[62, ink, 11], [63, '#c76637', 6], [60, '#f9b56a', 1.6]]) {
    c.beginPath()
    c.arc(0, 0, radius, 0, TAU)
    c.lineWidth = width
    c.strokeStyle = stroke
    c.stroke()
  }
  oval(c, iron, 0, 0, 19)
  oval(c, '#dc7e44', 0, 0, 14)
  oval(c, iron, 0, 0, 7)
  return c.canvas
}

function steam(c, x, y, t, scale) {
  for (let i = 0; i < 26; i++) {
    const age = mod(i / 26 + t * .204, 1)
    const dx = (age * age * 137 + age * Math.cos(i + t * .74) * 18) * scale
    const dy = (age * 106 + Math.sin(i * 11 - t) * age * 14) * scale
    c.globalAlpha = .25 * (1 - age)
    oval(c, i % 2 ? '#ffd8ad' : '#dae5ed', x - dx, y - dy, (8 + 37 * age) * scale, (7 + 21 * age) * scale)
  }
  c.globalAlpha = 1
}

function bridges(c) {
  for (const x of [-269, -19, 231]) {
    shape(c, '#45394a', [x - 6, 0, x, -108, x + 38, -108, x + 44, 0])
    rect(c, '#152136', x + 14, -109, 26, 109)
    rect(c, '#ae7c64', x - 5, -103, 48, 7)
    rect(c, '#091b2e', x - 8, -19, 56, 19)
    for (let j = -85; j < -12; j += 12) rect(c, '#10192f', x + 1, j, 37, 2)
  }
  for (const u of [-250, 0]) {
    const arch = []
    for (let j = 0; j <= 10; j++) {
      const x = u + j * 25, h = -123 - 90 * Math.sin(j * Math.PI / 10)
      arch.push(x, h)
      line(c, ink, 3, [x, -112, x, h])
      if (j > 0) line(c, ink, 3, [x - 25, -112, x, h])
      if (j > 1 && j < 9) lamp(c, x, h + 11, 2.3)
    }
    line(c, '#172137', 13, arch)
    line(c, '#c76e4b', 5, arch)
    line(c, '#f9b276', 1.6, arch.map((v, i) => i % 2 ? v - 6 : v))
  }
  rect(c, iron, -327, -118, 650, 13)
  rect(c, '#ca7954', -327, -112, 650, 2)
  for (let i = -304; i <= 304; i += 11) rect(c, '#7a4649', i, -108, 6, 4)
  cottage(c, -296, -32, .67, '#cb834b', '#964a3b')
  cottage(c, 286, -37, .82, '#446880', '#b15040')
}

function nightTrain() {
  const c = paper(430, 83, 1.32)
  for (let i = 0; i < 3; i++) {
    const x = 3 + i * 97
    rect(c, iron, x, 44, 97, 24)
    rect(c, '#a53533', x + 3, 48, 90, 16)
    rect(c, cream, x + 3, 60, 90, 2)
    rect(c, iron, x + 4, 40, 88, 4)
    for (let j = 0; j < 7; j++) rect(c, honey, x + 9 + 11 * j, 51, 8, 7)
    for (const a of [12, 28, 66, 82]) oval(c, ink, x + a, 70, 5)
  }
  rect(c, iron, 291, 47, 88, 23)
  rect(c, iron, 294, 32, 33, 22)
  rect(c, '#a53c33', 297, 37, 26, 26)
  rect(c, honey, 302, 40, 16, 12)
  rect(c, iron, 354, 26, 11, 23)
  rect(c, iron, 350, 21, 20, 6)
  rect(c, '#bf6443', 351, 26, 17, 3)
  for (const x of [307, 330, 353]) {
    oval(c, ink, x, 66, 11)
    oval(c, '#d25435', x, 66, 8)
    oval(c, '#392430', x, 66, 6)
  }
  line(c, cream, 1.8, [307, 66, 353, 66])
  lamp(c, 378, 51, 4.1)
  return c.canvas
}

function lock(c) {
  for (const side of [-1, 1]) {
    c.save()
    c.scale(side, 1)
    rect(c, '#1b293e', 124, -70, 96, 55)
    for (let y = -70; y < -29; y += 9) {
      rect(c, '#725453', 126, y, 94, 7)
      rect(c, iron, 154 + (y % 2) * 15, y, 3, 7)
    }
    cottage(c, 161, -70, .9, '#c07250', '#276773')
    // Mitre gates, angled braces, walkways, gears and lock lamps.
    shape(c, '#5c3732', [0, -5, 0, -89, 110, -112, 114, 0])
    for (let x = 3; x <= 108; x += 9) {
      const y = -86 - x * .2
      rect(c, x % 2 ? '#b26042' : '#834a3e', x, y, 7, -y)
    }
    line(c, iron, 7, [4, 0, 4, -87, 105, -4, 105, -107, 4, -2])
    for (let q = 0; q < 3; q++) line(c, iron, 5, [0, -83 + 35 * q, 107, -106 + q * 38])
    for (let x = 0; x <= 109; x += 13) rect(c, iron, x, -109 - x * .2, 2, 22)
    line(c, iron, 3, [0, -109, 111, -131])
    line(c, cream, 1.4, [0, -111, 111, -133])
    rect(c, '#27364b', 101, -115, 40, 115)
    rect(c, iron, 119, -115, 23, 115)
    rect(c, '#ac826d', 96, -123, 50, 8)
    oval(c, iron, 116, -99, 15)
    oval(c, '#bd744b', 116, -99, 11)
    oval(c, iron, 116, -99, 6)
    rect(c, iron, 102, -176, 5, 57)
    rect(c, iron, 95, -183, 20, 22)
    lamp(c, 105, -171, 6)
    c.restore()
  }
}

function boathouse(c) {
  cottage(c, 132, -26, 1.3, '#c4764e', '#347481')
  shape(c, '#467580', [-137, 0, -137, -146, -27, -228, 87, -146, 87, 0])
  for (let i = 0; i < 18; i++) rect(c, '#193b51', -133 + i * 12, -149, 2, 149)
  line(c, iron, 16, [-149, -138, -27, -229, 98, -138])
  line(c, '#e35e38', 6, [-149, -142, -27, -233, 98, -142])
  line(c, cream, 1.5, [-149, -145, -27, -236, 99, -145])
  rect(c, iron, -145, -143, 239, 10)
  rect(c, '#ffc38a', -143, -141, 237, 2)
  oval(c, ink, -27, -177, 25)
  for (let i = 0; i < 16; i++) {
    c.save()
    c.translate(-27, -177)
    c.rotate(TAU * i / 16)
    rect(c, i % 4 ? '#f45f38' : cream, -4.2, -21, 8.5, 8.5)
    c.restore()
  }
  rect(c, wash(c, -116, 0, '#071425', '#172b42', '#b36a45'), -92, -115, 136, 115)
  for (const x of [-120, 55]) panes(c, x, -111, 1, 44)
  for (const x of [-85, 36]) lamp(c, x, -104, 3.5)
  path(c, 'M-81 -28Q-31 -11 27 -28L13 -7H-70Z', '#bd4433', iron, 2)
  path(c, 'M-81 -28Q-31 -11 27 -28', null, cream, 3)
  line(c, cream, 2, [-16, -22, -16, -97])
  shape(c, '#da9861', [-17, -88, -17, -34, -59, -34])
  line(c, iron, 3, [-27, -231, -27, -290])
  pennants(c, -27, -286, 147, 91, 9)
  lamp(c, -27, -290, 2.7)
}

const buildings = { post: postOffice, mill: paperMill, bridges, canal: lock, shed: boathouse }
function illustrate(kind, season, seed) {
  if (kind === 'stars' || kind === 'light') {
    const id = kind === 'stars' ? 4 : 0
    return { image: paintPort(id, 1.28), id }
  }
  const c = paper(900, 470, 1.28)
  c.translate(450, 460)
  landing(c, random(seed), season, kind)
  buildings[kind](c)
  jetty(c)
  return {
    image: c.canvas, wheel: kind === 'mill' && millWheel(),
    train: kind === 'bridges' && nightTrain()
  }
}

// One graph travels with the selected reel. Height encodes received levels
// or valid messages. The animation only scans the graph in time order.
function signalLights(c, data, x, t, waterSide) {
  if (!data || (data.mode === 'sea') !== waterSide) return
  const { bars, peak, mode } = data
  const span = Math.min(512, 44 * bars.length)
  const mid = mode === 'weather' || mode === 'fm'
  const y = waterSide ? sea + 111 : mid ? sea - 95 : 132
  const gap = span / bars.length
  const scan = mod(t * .115, 1) * bars.length
  for (let i = 0; i < bars.length; i++) {
    const xx = x + (i + .5) * gap - span * .5
    const height = bars[i]
    const by = y + (waterSide ? 3 * Math.sin(t * 1.5 + i) : 0)
    const top = by - 78 * height
    const col = i === peak ? honey : '#a9faf2'
    const intensity = Math.max(0, 1 - Math.abs(scan - i) * .51)
    if (waterSide) {
      shape(c, '#9b4e31', [xx - 6, by, xx - 2, by - 11, xx + 2, by - 11, xx + 6, by])
      oval(c, '#0b2135', xx, by, 8, 2.7)
    }
    line(c, '#152d42d4', 4.4, [xx, by, xx, top])
    line(c, '#8ce2d988', 1.9, [xx, by, xx, top])
    if (height > 0) {
      halo(c, xx, top, 14 + 20 * intensity, i === peak ? '255,177,56' : '120,245,225', .58)
      if (i === peak) star(c, xx, top, 11, col)
      else oval(c, col, xx, top, 2.1 + intensity * 3)
      if (waterSide || mid) line(c, '#fff1b66b', 1.9, [xx - 4, by + 6, xx + 4, by + 6])
    } else oval(c, '#567789', xx, by, 1.8)
  }
}

function harbour(c, art, x, size, t, lamps) {
  if (art.id !== undefined) port(c, art.image, art.id, x, sea, size, t, 0)
  c.save()
  c.translate(x, sea)
  c.scale(size, size)
  if (art.wheel) steam(c, 66, -354, t, 1.2)
  if (art.id === undefined) c.drawImage(art.image, -450, -460, 900, 470)
  if (art.wheel) {
    c.save()
    c.translate(-82, -82)
    c.rotate(.32 * t)
    c.drawImage(art.wheel, -87, -87, 174, 174)
    c.restore()
    for (let j = 0; j < 21; j++) {
      const u = mod(j / 21 + t * 1.7, 1)
      oval(c, '#c6f1efbc', -55 + u * 64, -4 - Math.sin(u * Math.PI) * (5 + j % 6 * 3), 1.8, 1.2)
    }
  }
  if (art.train) {
    // The line disappears into cuttings. Steam rises above both spans.
    const head = mod(t * 69 + 429, 1030) - 326
    c.save()
    c.beginPath()
    c.rect(-302, -322, 604, 209)
    c.clip()
    steam(c, head - 19, -171, t * 1.7, .68)
    c.drawImage(art.train, head - 378, -194, 430, 83)
    c.restore()
  }
  if (lamps > 0) {
    for (const dx of [-343, -205]) line(c, iron, 3.5, [dx, -23, dx, -133])
    path(c, 'M-343 -131 Q-274 -91 -205 -131', null, iron, 2)
    for (let i = 0; i < 4; i++) {
      const xx = -317 + i * 29, yy = -105 - (i - 1.5) ** 2 * 4
      rect(c, ink, xx - 9, yy - 9, 18, 25)
      rect(c, i < lamps ? honey : '#47556d', xx - 6, yy - 6, 12, 18)
      if (i < lamps) lamp(c, xx, yy + 3, 6)
    }
  }
  c.restore()
}

function reeds() {
  const c = paper(416, 202), r = random(6081)
  for (let i = 0; i < 144; i++) {
    const x = r(-17, 355), h = (1 - x / 373) * r(21, 165)
    const u = x + r(-47, 53), y = 201 - h
    shape(c, i % 3 ? '#071727' : '#0f2633', [x, 206, x + 3, 206, lerp(x, u, .45) + 6, y + h * .32, u, y])
    if (i % 7 === 0) {
      line(c, '#071423', 2.6, [x, 206, u, y])
      oval(c, '#071423', u, y, 4.4, 15, (u - x) / h)
      line(c, '#df805843', 1.4, [u - 2, y + 6, u - 2, y - 5])
    }
  }
  return c.canvas
}

function edges(c, bank, w, t, distance, season) {
  for (const side of [-1, 1]) {
    c.save()
    c.translate(side < 0 ? w : 0, 800)
    const scale = Math.min(1, w / 1610)
    c.scale(side * scale, scale)
    const dx = Math.sin(distance * .004 + side) * 54
    c.drawImage(bank, dx - 76, -181)
    c.drawImage(bank, -134 + dx * 1.46, -142)
    c.restore()
  }
  const winter = season === 0
  for (let j = 0; j < (winter ? 95 : 32); j++) {
    const u = Math.sin(j * 17.1) * .35 + .65
    const x = mod(j * 353.1 - (distance + t * 24) * u, w + 58) - 29 + 15 * Math.sin(t + j * 7)
    const y = winter ? mod(j * 131 + t * 46 * u, 822) - 11 : 687 + Math.cos(j * 91) * 76 + 19 * Math.sin(j + t * .71)
    c.globalAlpha = winter ? .59 * u : .49 + .46 * Math.sin(j + t * 2.4)
    if (!winter) halo(c, x, y, 15 * u, '255,192,79', .64)
    oval(c, winter ? '#fff5e4' : '#ffe882', x, y, 2.32 * u)
  }
  c.globalAlpha = 1
}

const waterline = depth => 574 + depth * 142
function buoys(c, x, size, t, depth, arrived) {
  const lane = Math.round(depth * 2)
  for (let i = 0; i < 3; i++) {
    const dx = x + (i - 1) * 21 * size
    const y = waterline(i * .5)
    const lit = i === lane
    const color = lit ? '#aeffe4' : '#ffd79a'
    c.save()
    c.translate(dx, y + 1.9 * Math.sin(t * 1.65 + i))
    const s = size * (.88 + i * .13)
    c.scale(s, s)
    oval(c, '#091728a8', 0, 1, 28, 4)
    for (let j = 0; j < 6; j++) {
      c.globalAlpha = .47 - j * .061
      oval(c, color, Math.sin(j * 5 - t * 2.1) * 6, j * 4 + 2, 13 - j, 1.3)
    }
    c.globalAlpha = 1
    if (lit) {
      halo(c, 0, -16, arrived ? 60 : 39, '82,248,198', .35)
      c.beginPath()
      c.ellipse(0, 0, 44 + Math.sin(t * 2 + i) * 4, 7, 0, 0, TAU)
      c.strokeStyle = '#afffe7ba'
      c.lineWidth = 2
      c.stroke()
    }
    c.rotate(.08 * Math.sin(t * 2 + i))
    path(c, 'M-16 -2L-7 -16V-24H7V-16L16 -2Z', lit ? '#188684' : '#c34e33', ink, 2)
    rect(c, color, -9, -13, 18, 5)
    rect(c, iron, -4, -33, 8, 10)
    if (lit) halo(c, 0, -31, 21, '97,255,222', .84)
    oval(c, color, 0, -31, lit ? 5 : 3)
    c.restore()
  }
}

function bell(c, x, y, size, elapsed) {
  if (elapsed < 0 || elapsed > 2) return
  c.save()
  for (let i = 0; i < 3; i++) {
    const age = (elapsed - .17 * i) / 1.58
    if (age <= 0 || age >= 1) continue
    c.beginPath()
    c.ellipse(x, y, size * (65 + age * 240), 16 + 56 * age, 0, 0, TAU)
    c.strokeStyle = i === 1 ? '#fff2ac' : '#c7ffef'
    c.lineWidth = 3 - age * 2
    c.globalAlpha = (1 - age) * .85
    c.stroke()
  }
  c.restore()
}

export function river(canvas) {
  const c = canvas.getContext('2d')
  if (!c) throw new Error('Canvas unavailable')
  const plates = {
    heavens: heavens(), clouds: clouds(), moon: moon(), hills: ridge(0), woods: ridge(2),
    boat: paintBoat(2.3), bank: reeds()
  }
  const texture = c.createPattern(grain(), 'repeat')
  const harbours = new Map()
  let view, viewScale, seedKey, facing = 1
  return ({
    width, height, dpr = 1, time: t = 0, x = 0, depth = .5, velocity = 0,
    seed = 0, month = 6, stops = [], arrived = false, cargo = 0, pulse = 99, lamps = 0, moonData, light = false, resting = false, signal, landing
  }) => {
    if (!(width > 0 && height > 0)) return
    const density = Math.min(dpr, Math.sqrt(2000000 / (width * height)), 1600 / height)
    const cw = Math.max(1, Math.round(width * density)), ch = Math.max(1, Math.round(height * density))
    const scale = ch / 800, w = cw / scale
    if (canvas.width !== cw) canvas.width = cw
    if (canvas.height !== ch) canvas.height = ch
    if (!view || view.canvas.width !== cw || viewScale !== scale) {
      viewScale = scale
      view = paper(cw, Math.ceil((sea + 2) * scale))
      view.scale(scale, scale)
    }
    const season = Math.floor((month % 12) / 3)
    if (seedKey !== seed + '/' + season) {
      seedKey = seed + '/' + season
      plates.town = farShore(seed)
      harbours.clear()
      facing = 1
    }
    const compact = smooth((1550 - w) / 760)
    const size = 1.09 - .36 * compact
    const boat = (1.71 - .34 * compact) * (.9 + depth * .23)
    const bx = w * (.385 - .039 * compact)
    const by = waterline(depth)
    const pier = Math.min(w * .69, bx + 490 * size)
    const drift = 8.32 * size, distance = x * drift
    const moonX = w * (.435 - .211 * compact) + Math.sin(x * .006 + seed % 17) * w * .051
    const moonY = 139 + 104 * compact + 11 * Math.sin(x * .004)
    twilight(view, plates, w, distance, t, season, seed, moonX, moonY, moonData)
    const lights = [], visible = new Set()
    let nearest = null
    for (const stop of stops) {
      if (!nearest || Math.abs(stop.x - x) < Math.abs(nearest.x - x)) nearest = stop
    }
    for (const stop of stops) {
      const px = pier + (stop.x - x) * drift
      if (px < -470 * size || px > w + 470 * size) continue
      visible.add(stop.kind)
      if (!harbours.has(stop.kind)) {
        harbours.set(stop.kind, illustrate(stop.kind, season, seed + stop.x))
      }
      harbour(view, harbours.get(stop.kind), px, size, t, nearest === stop ? lamps : 0)
      for (const [dx, r] of [[-390, .61], [-133, .52], [4, .82], [117, .52], [216, .34]]) {
        lights.push([px + dx * size, size * r, 59 + 139 * r, .81])
      }
    }
    const signalX = pier + (landing - x) * drift
    if (signal && Math.abs(signalX - w / 2) < w / 2 + 290) signalLights(view, signal, signalX, t, false)
    // Release distant artwork. Only the banks within the viewport stay resident.
    for (const key of harbours.keys()) if (!visible.has(key)) harbours.delete(key)
    c.save()
    c.setTransform(scale, 0, 0, scale, 0, 0)
    c.lineCap = c.lineJoin = 'round'
    c.drawImage(view.canvas, 0, 0, w, view.canvas.height / scale)
    water(c, w, t, distance, 1.85, moonX, lights, view.canvas, 0)
    if (signal && Math.abs(signalX - w / 2) < w / 2 + 290) signalLights(c, signal, signalX, t, true)
    const mooring = bx + (1.71 - .34 * compact) * 146
    for (const stop of stops) {
      const dx = mooring + (stop.x - x) * drift
      if (dx > -90 && dx < w + 90) buoys(c, dx, size, t, depth, arrived && stop === nearest)
    }
    if (Math.abs(velocity) > .5) facing = Math.sign(velocity)
    if (arrived && nearest) {
      const dx = mooring + (nearest.x - x) * drift + (Math.round(depth * 2) - 1) * 21 * size
      const y = waterline(Math.round(depth * 2) * .5)
      c.beginPath()
      c.moveTo(bx + boat * 77, by - 25 * boat)
      c.quadraticCurveTo((bx + dx + boat * 77) * .5, Math.max(y, by) + 7, dx, y - 9 * size)
      c.strokeStyle = '#ffcc86'
      c.lineWidth = 2.6
      c.stroke()
    }
    if (light) {
      const origin = bx + 19 * boat, top = by - 77 * boat
      const u = pier, v = sea - 63 + 36 * Math.sin(t * .67)
      const beam = c.createLinearGradient(origin, top, u, v)
      beam.addColorStop(0, '#fff7cd9c')
      beam.addColorStop(1, '#ffe5a41a')
      shape(c, beam, [origin, top - 4, u - 14, v - 64, u + 14, v + 64, origin, top + 4])
      halo(c, u, v, 125, '255,225,134', .32)
      if (nearest && Math.abs(nearest.x - x) < 19) {
        const xx = mooring + (nearest.x - x) * drift - 38
        const yy = waterline(.5) - 31 + 4 * Math.sin(2 * t)
        halo(c, xx, yy, 39, '255,190,97', .65)
        star(c, xx, yy, 8, cream)
      }
    }
    bell(c, bx, by, boat, pulse)
    c.save()
    c.translate(bx, 0)
    c.scale(facing, 1)
    launch(c, plates.boat, 0, by, boat, t + .45, clamp(Math.abs(velocity) / 75), 0, cargo, !resting)
    c.restore()
    edges(c, plates.bank, w, t, distance, season)
    rect(c, texture, 0, 0, w, 800)
    rect(c, wash(c, 0, 208, '#03102786', '#09172b00'), 0, 0, w, 208)
    rect(c, wash(c, 732, 800, '#05162900', '#030e2085'), 0, 732, w, 68)
    c.restore()
  }
}
