// The Moth, a little red postal launch. Her waterline is y = 0.
import { amber, halo, honey, ink, lamp, line, oval, paper, path, rect, shape, wash } from './ink.js'

const black = '#091626'
const cream = '#ffe2ae'
const paint = '#d7482e'

function hull(c) {
  // Rigging and funnel
  line(c, black, 1, [-80, -25, -21, -113, 67, -32])
  line(c, ink, 3, [-21, -30, -21, -111])
  line(c, cream, .9, [-22, -61, -22, -110])
  line(c, ink, 2.5, [-30, -95, -10, -95])
  for (let j = 1; j < 6; j++) lamp(c, -21 + 14 * j, -113 + 12.9 * j, 1.3)
  rect(c, black, -49, -81, 16, 54)
  rect(c, '#34405a', -47, -78, 4, 38)
  rect(c, paint, -49, -71, 16, 9)
  rect(c, ink, -52, -85, 22, 6)
  rect(c, '#fca275', -52, -85, 22, 1)
  rect(c, black, -30, -74, 10, 35)

  // Wheelhouse with bent brass visor and a half-open door
  path(c, 'M-34 -23L-30 -67L21 -67L29 -23Z', cream, black, 3)
  rect(c, '#be7a4a', -30, -40, 57, 19)
  rect(c, black, -27, -61, 17, 38)
  rect(c, '#6a3731', -26, -59, 12, 35)
  rect(c, paint, -23, -41, 8, 15)
  path(c, 'M-6 -62H18L23 -43H-6Z', ink)
  const glass = wash(c, -60, -44, '#fffec3', '#ffc145', '#ff8034')
  rect(c, glass, -3, -59, 10, 14)
  rect(c, glass, -24, -58, 10, 13)
  shape(c, glass, [10, -59, 16, -59, 20, -45, 10, -45])
  halo(c, 10, -53, 43, amber, .45)
  line(c, black, 3, [-35, -65, 27, -65])
  path(c, 'M-37 -67Q-15 -74 28 -69L30 -65H-37Z', paint, black, 1.6)
  line(c, cream, 1, [-32, -69, 4, -71, 25, -69])
  line(c, black, 2, [27, -29, 30, -43, 62, -43, 66, -31])
  for (let j = 0; j < 3; j++) rect(c, ink, 31 + 13 * j, -44, 2, 17)

  // Bundles, ropes and bow light
  for (let j = 0; j < 3; j++) {
    const x = -75 + j * 15, y = j === 1 ? -51 : -42
    rect(c, ink, x, y, 16, 21)
    rect(c, j === 0 ? '#b37446' : '#de9a56', x + 1, y + 1, 14, 20)
    rect(c, cream, x + 7, y, 1.8, 18)
    rect(c, '#6b3d34', x + 1, y + 6, 14, 1)
  }
  line(c, ink, 2.4, [78, -31, 78, -57, 69, -57])
  line(c, ink, 1, [78, -47, 69, -57, 69, -50])
  rect(c, black, 64, -53, 10, 13)
  rect(c, honey, 66, -51, 6, 9)
  lamp(c, 69, -47, 3.7)
  path(c, 'M-95 -37Q10 -23 99 -41Q93 -16 69 0L-75 0Q-90 -7 -95 -37Z',
    wash(c, -37, 1, '#fe8050', '#d23c2b', '#6f2031', '#151a30'), black, 3)
  path(c, 'M-91 -31Q15 -17 96 -36', null, cream, 3)
  path(c, 'M-90 -23Q2 -9 93 -28', null, '#6e2831', 1.3)
  path(c, 'M-84 -11Q-5 -4 81 -15', null, '#ffa054', 1.8)
  for (const x of [-58, -35, 37]) {
    oval(c, ink, x, -21, 7)
    oval(c, '#edac64', x, -21, 4.8)
    oval(c, '#263140', x, -21, 3.8)
    oval(c, '#89c1bf', x - 1, -22, 2)
  }
  for (const x of [-76, 58]) {
    line(c, ink, 1.8, [x - 1, -35, x, -28])
    oval(c, black, x, -21, 9, 12, .14)
    oval(c, '#614242', x, -21, 4, 6, .14)
    oval(c, '#be4527', x, -20, 2, 4, .14)
  }
  // Postal envelope on the bow
  rect(c, cream, -14, -23, 22, 12)
  line(c, '#983129', 1.2, [-13, -22, -3, -16, 7, -22])
  oval(c, paint, -3, -16, 1.9)
  lamp(c, -21, -112, 2.1)
}

// Take a little of each harbour on board. The mail itself stays in the
// hold, so the player can always see Fig against the light.
function cargo(c, t, received) {
  if (received >= 1) {
    // A lidded basket with a row of star-split rolls.
    for (let i = 0; i < 3; i++) {
      oval(c, '#5a2c20', -77 + i * 6, -42, 4.7)
      oval(c, i === 2 ? '#c77a39' : '#ffd074', -77 + i * 6, -43, 3.4)
      line(c, cream, .75, [-78 + i * 6, -45, -76 + i * 6, -42, -78 + i * 6, -42, -76 + i * 6, -45])
    }
    path(c, 'M-83 -42Q-75 -38 -59 -41L-62 -34H-80Z', '#a6562c', black, 1.4)
    line(c, '#f1b563', 1, [-80, -39, -64, -37])
  }
  if (received >= 2) {
    // Blue pennants from the tailor flutter in the rigging.
    for (let j = 1; j < 5; j++) {
      const x = -21 + 14 * j, y = -111 + 13 * j
      shape(c, j % 2 ? '#31acd1' : '#2470b8', [x - 6, y - 5, x + 1, y + 2, x - 12 + Math.sin(t * 4 - j) * 2, y + 8])
      line(c, '#bbebff', .82, [x - 6, y - 5, x + 1, y + 1])
    }
  }
  if (received >= 3) {
    c.save()
    c.translate(11, -70)
    path(c, 'M-5 -9H6L4 0H-4Z', '#d77931', black, 1.2)
    line(c, '#5ebfb0', 1.8, [0, -10, 0, -17])
    path(c, 'M0 -10Q-7 -9 -10 -16Q-3 -17 0 -10M1 -10Q3 -16 11 -15Q8 -9 1 -10', '#48b5ac')
    line(c, honey, 1, [-5, -6, 5, -6])
    halo(c, 0, -21, 27, '255,238,144', .55 + .095 * Math.sin(t * 2))
    for (let j = -2; j <= 2; j++)oval(c, '#fff6d9', j * 3, -18 + (j * j) * .62, 2.5, 6, j * .58)
    oval(c, honey, 0, -16, 2.6)
    c.restore()
  }
  if (received >= 4 && received < 5) {
    // The astronomer, with his little telescope tucked into the hatband.
    c.save()
    c.translate(-54, -53)
    path(c, 'M-5 3L-7 -7Q-6 -19 4 -19L10 1Z', '#585c87', black, 1.5)
    oval(c, '#e39362', 0, -20, 7, 8)
    oval(c, '#e8996e', 7, -20, 2, 2)
    oval(c, ink, 4, -22, 1)
    path(c, 'M-7 -20Q-3 -16 7 -18Q8 -10 4 -7Q-4 -9 -7 -20', '#fff5d7')
    path(c, 'M-10 -23L-8 -35L5 -37L9 -25L12 -25L12 -23L-12 -21Z', black)
    line(c, '#db7752', 2, [-8, -26, 6, -28])
    line(c, '#d2883c', 3, [-6, -27, 9, -36])
    line(c, honey, 1.8, [7, -38, 11, -34])
    c.restore()
  }
}

function cat(c, t, gaze, blueBow) {
  c.save()
  c.translate(45, -33)
  const swish = Math.sin(t * 2.1)
  path(c, 'M-1 0Q-14 2 -16 -6Q-19 ' + (-15 + swish * 4) + ' -11 ' + (-14 + swish * 3), null, black, 4)
  oval(c, black, 0, -6, 7.6, 10.8, -.26)
  oval(c, cream, 5.9, -6, 2, 4.8)
  c.save()
  c.translate(3 + gaze, -19 + Math.sin(t * 1.6) * .6)
  path(c, 'M-8 1L-8 -12L-3 -7Q1 -8 4 -7L9 -11L9 2Q9 6 1 7Q-7 7 -8 1Z', black)
  if (t % 4.3 > .11) {
    oval(c, honey, 1, -1, 1.35, 1.9)
    oval(c, honey, 7, -1, 1, 1.65)
  }
  oval(c, '#ffae98', 5, 1, .82)
  line(c, cream, .65, [8, 2, 14, 1])
  line(c, cream, .65, [7, 3, 13, 4])
  line(c, cream, .65, [1, 2, -5, 1])
  line(c, cream, .65, [1, 3, -5, 4])
  c.restore()
  const dy = Math.sin(t * 4) * 1.4
  if (blueBow) {
    path(c, 'M3 -14L-4 -18L-5 -10L4 -13L10 -17L10 -10Z', '#39adee', '#97e4ff', .92)
    oval(c, '#287bb5', 3, -14, 2)
  } else shape(c, '#ffb21c', [6, -15, -5, -14, -16, -17 + dy, -22, -16 + dy, -17, -13 + dy, -4, -11, 7, -12])
  c.restore()
}

export function paintBoat(density) {
  const c = paper(250, 150, density)
  c.translate(125, 135)
  hull(c)
  return c.canvas
}

export function launch(c, boat, x, y, size, t, speed, lean, received = 0) {
  c.save()
  c.translate(x, y)
  c.scale(size, size)
  const swell = Math.sin(t * 1.9) * 1.7 + Math.cos(t * 3.1) * .64
  // Exhaust drifts from a fixed outlet and flattens into the moving air.
  for (let j = 0; j < 28; j++) {
    const age = (t * .55 + j / 28) % 1
    const u = -41 - age * (74 + speed * 136) + Math.sin(t - age * 4) * age * 13
    const v = -86 - age * (77 - speed * 29) + Math.sin(age * 9 + t * 2) * 6 * age
    c.globalAlpha = .105 * (1 - age)
    oval(c, '#f0cdb2', u + age * 6 * Math.sin(age * 17 + t), v + age * 6 * Math.sin(age * 19 + t), 4 + age * 26, 4 + age * 18)
    oval(c, '#f7ede0', u + age * 8, v - age * 5, 2 + age * 16, 2 + age * 12)
  }
  c.globalAlpha = 1
  const roll = Math.sin(t * 1.7) * .022 + Math.cos(t * 2.5) * .011 - speed * .025 + lean * .043
  // Reflected hull, broken into bands by little surface waves.
  c.save()
  c.scale(1, -.67)
  for (let i = 0; i < 17; i++) {
    c.globalAlpha = .48 * (1 - i / 17)
    c.drawImage(boat, 0, (128 - i * 7) * boat.height / 150, boat.width, 7 * boat.height / 150,
      -125 + Math.sin(i * 5 + t * 2.7) * (2 + i * .4), -7 * i - 7, 250, 7.6)
  }
  c.restore()
  c.translate(0, swell)
  c.rotate(roll)
  // Wind lifts the signal flag.
  const flag = [-22, -108]
  for (const side of [0, 1]) for (let i = 0; i <= 12; i++) {
    const u = side ? 1 - i / 12 : i / 12
    flag.push(-22 - u * 35, -108 + side * (14 - u * 4) + u * 4 + Math.sin(u * 7 - t * 4) * u * 3)
  }
  shape(c, '#fe6038', flag)
  line(c, '#ffda80', 1.3, flag.slice(0, 26))
  c.drawImage(boat, -125, -135, 250, 150)
  cargo(c, t, received)
  cat(c, t, Math.sin(t * .74), received >= 2)
  halo(c, 69, -47, 52, amber, .33)
  c.restore()

  c.save()
  c.translate(x, y)
  c.scale(size, size)
  halo(c, 74, 18, 30, amber, .36, 1.54)
  for (let i = 0; i < 30; i++) {
    const a = i / 30
    const drift = Math.sin(i * 4 + t * 2.23) * a * 11
    c.globalAlpha = (1 - a) * (.24 + .22 * Math.sin(i * 8 - t * 2.67))
    oval(c, i % 3 === 0 ? '#ffe0a1' : '#ffa33f', 71 + drift, 1 + a * 72, 6 + drift * .42, 1.4)
  }
  c.globalAlpha = 1
  oval(c, '#05192da1', -2, 1, 86, 3)
  for (let j = 0; j < 47; j++) {
    const u = (j / 47 + t * .52) % 1
    const wave = Math.sin(9 * j + t * 2)
    const sx = 83 - u * (188 + speed * 223)
    const sy = wave * (1.5 + u * 10 * speed) + (u < .26 ? -Math.sin(u * 12) * 4 * speed : u * 8)
    c.globalAlpha = (.28 + .58 * speed) * (1 - u)
    oval(c, j % 3 ? '#fff2c7' : '#8cd5e3', sx, sy, 5 + u * 13, 1.2 + speed * (wave + 1))
  }
  c.globalAlpha = .8
  for (let j = 0; j < 9; j++) {
    const a = (t * 1.48 + j * .35) % 1
    oval(c, '#ffefbc', 74 - a * 26, 1 - (Math.sin(a * Math.PI) * 14 * (j % 3 + 1) / 3) * speed, .65 + speed * .7)
  }
  c.restore()
}
