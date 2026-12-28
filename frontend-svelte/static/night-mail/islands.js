// Reusable pieces of the five postal ports. Origin is the centre of the
// island at the waterline. Only nearby ports need an illustration in memory.
import { amber, fir, halo, honey, ink, lamp, lerp, line, oval, paper, path, random, rect, shape, TAU, wash } from './ink.js'

const light = '#ffd19d'
const slate = '#24374a'
const dark = '#101d30'
const copper = '#ac5140'

function windowLight(c, x, y, w, h, on = true) {
  rect(c, '#121a2b', x - 1.7, y - 2, w + 3.4, h + 4)
  if (!on) return
  halo(c, x + w / 2, y + h / 2, h * 1.8, amber, .48)
  rect(c, wash(c, y, y + h, '#fff0ac', '#ffae3b', '#df6138'), x, y, w, h)
  rect(c, '#83402b', x + w * .5 - .6, y, 1.2, h)
  rect(c, '#83402b', x, y + h * .36, w, 1.3)
  rect(c, '#ffd697', x - 1, y + h + 1, w + 2, .8)
}

function house(c, rand, x, y, w, h, tile, walls, floors = 1) {
  c.save()
  c.translate(x, y)
  c.scale(w / 100, h / 100)
  // A gabled end, a long side elevation and an overhanging tile roof.
  shape(c, walls, [0, 0, 0, -51, 23, -92, 46, -51, 46, 0])
  rect(c, '#101b3288', 42, -53, 58, 53)
  rect(c, slate, 46, -53, 54, 53)
  rect(c, '#08193080', 46, -53, 54, 12)
  rect(c, '#261d2c', 0, -3, 100, 4)
  for (let j = 0; j < 11; j++) rect(c, '#1a203535', 0, -5 - j * 4.3, 100, .9)
  for (let j = 0; j < 4; j++) rect(c, '#14263877', [3, 42, 47, 97][j], -51, 2.6, 48)
  rect(c, '#172037', 65, -101, 8, 32)
  rect(c, '#783f34', 65, -98, 3, 29)
  rect(c, '#1b1f2b', 63, -102, 12, 4)
  shape(c, wash(c, -96, -54, tile, '#3c2632'), [21, -96, 78, -96, 106, -49, 47, -49])
  for (let i = 0; i < 7; i++) {
    const u = i / 7
    const xx = 23 + u * 27, yy = -94 + u * 46
    rect(c, '#14203466', xx, yy, 55, 1.6)
    for (let j = 0; j < 8; j++) rect(c, '#ff996e47', xx + j * 6.6, yy - 1.1, rand(1, 6), .8)
  }
  line(c, dark, 5, [-5, -50, 22, -95, 49, -50, 104, -50])
  line(c, '#efac80', 1.3, [-6, -52, 22, -98, 78, -98])
  line(c, '#dea27a', 1, [21, -96, 48, -52])
  windowLight(c, 18, -66, 8, 12, rand() > .25)
  for (let j = 0; j < floors; j++) {
    const hh = 50 / floors
    for (const col of [8, 30, 56, 79]) {
      const door = j === 0 && col === 30
      const hh2 = door ? hh * .74 : hh * .54
      const yy = -hh * j - hh * .77
      windowLight(c, col, yy, door ? 10 : 9, hh2, door || rand() > .24)
      if (door) rect(c, dark, col, yy + hh2 * .64, 10, hh2 * .36)
    }
  }
  rect(c, '#ffe5aa77', 0, -50, 1.5, 47)
  c.restore()
}

// The headland is cut into overlapping basalt columns with a warm edge on the west.
function island(c, rand, outline, snow) {
  const rim = snow ? '#e0e5e4' : '#b98060'
  shape(c, wash(c, -140, 0, '#384957', '#10192e'), outline)
  c.save()
  c.clip()
  for (let i = 0; i < outline.length - 2; i += 2) {
    const [ax, ay, bx, by] = outline.slice(i, i + 4)
    for (let x = ax; x < bx;) {
      const y = lerp(ay, by, (x - ax) / (bx - ax))
      const w = rand(8, 39), s = rand(4, 22), depth = rand(28, 94)
      const tint = ['#1a2a3c', '#23354a', '#141e33', '#293955', '#131e31'][Math.floor(rand() * 5)]
      shape(c, tint, [x, y - 6, x + w, y - 6, x + w - s, y + depth * .47, x + w - s + 2, y + depth * .6, x - s * 1.4, y + depth, x - s, y + depth * .38])
      shape(c, '#0e192c99', [x + w - 7, y, x + w, y - 3, x + w - s, y + depth * .49, x + w - 2 * s, y + depth * .64])
      shape(c, '#ffc18633', [x, y + 2, x + w * .53, y - 4, x + w * .3 - s, y + rand(7, 24), x - s, y + 39])
      if (rand() < .45) line(c, '#56738a66', 1, [x, y + 3, x - s, y + depth * .56])
      x += w * .89
    }
  }
  for (let i = 0; i < 900; i++) {
    rect(c, rand() > .45 ? '#6c82aa30' : '#0c192944', rand(-390, 390), rand(-180, 0), rand(1, 6), rand(1, 2))
  }
  c.restore()
  line(c, dark, 6, outline)
  line(c, rim, snow ? 4 : 1.4, outline)
  for (let i = 0; i < outline.length - 2; i += 2) {
    const [ax, ay, bx, by] = outline.slice(i, i + 4)
    for (let x = ax; x < bx; x += rand(2, 9)) {
      const y = lerp(ay, by, (x - ax) / (bx - ax))
      oval(c, snow ? '#d4d8d8' : '#1d3140', x, y - 1, rand(2, 11), rand(1.2, 5))
    }
  }
}

const bunting = [copper, honey, '#4eb6ba', '#f2cfb0']
const blueBunting = ['#54cce8', '#86c6ec', '#29659c', '#659fca']

function wire(c, x, y, ex, ey, depth, n, flags = []) {
  const curve = t => lerp(y, ey, t) + depth * 4 * t * (1 - t)
  const pts = []
  for (let i = 0; i <= 32; i++) pts.push(lerp(x, ex, i / 32), curve(i / 32))
  line(c, ink, 1.1, pts)
  for (let i = 1; i <= n; i++) {
    const t = i / (n + 1), u = lerp(x, ex, t), v = curve(t)
    if (flags.length) {
      shape(c, flags[i % flags.length], [u - 5, v, u + 5, v + 1, u - 3, v + 13])
    } else lamp(c, u, v + 2, 1.6)
  }
}

function rail(c, x, y, w, h) {
  for (let q = x; q <= x + w; q += 10) line(c, dark, 1.7, [q, y, q, y - h])
  line(c, dark, 2, [x, y - h, x + w, y - h])
  line(c, '#f9bf7d', .7, [x, y - h - 1, x + w, y - h - 1])
}

function pier(c, rand, x, y, length) {
  rect(c, ink, x, y, length, 9)
  rect(c, '#c88256', x, y, length, 1.7)
  for (let j = x + 6; j < x + length - 8; j += 26) {
    rect(c, '#0b1527', j, y - 6, 5, -y + 6)
    rect(c, '#ad6f4a', j, y - 6, 1, -y * .9)
    rect(c, '#ecbd8a', j - 1, y - 6, 7, 2)
    line(c, ink, 3, [j + 2, -2, j + 19, y + 7])
  }
  for (let i = 0; i < 6; i++) {
    const x1 = x + rand(.3, .86) * length, size = rand(6, 14)
    rect(c, '#683d35', x1, y - size, size, size)
    line(c, ink, 1, [x1, y, x1 + size, y - size, x1 + size, y])
  }
  line(c, ink, 3, [x + 18, y, x + 18, y - 54, x + 4, y - 54])
  line(c, ink, 1, [x + 18, y - 42, x + 6, y - 54, x + 6, y - 47])
  rect(c, ink, x + 1, y - 48, 10, 14)
  lamp(c, x + 6, y - 41, 4)
  wire(c, x + 18, y - 49, x + length - 10, y - 38, 20, 9)
}

function beacon(c) {
  // Red bands, turned gallery and a copper cap.
  const body = [-37, 0, -21, -200, 20, -200, 36, 0]
  shape(c, wash(c, -30, 0, '#f3c596', '#997166'), body)
  c.save()
  c.clip()
  for (const y of [-175, -88]) rect(c, '#b84035', -45, y, 90, 39)
  for (let i = 0; i < 32; i++) rect(c, '#43204018', -40, -i * 6, 80, .9)
  shape(c, '#783a4347', [-13, -200, 32, -200, 38, 0, -19, 0])
  shape(c, '#1e254a9e', [5, -200, 32, -200, 38, 0, 7, 0])
  line(c, light, 3.6, [-36, -3, -21, -199])
  c.restore()
  for (const y of [-185, -128, -75]) windowLight(c, -8, y, 7, 15)
  rect(c, dark, -38, -9, 76, 11)
  path(c, 'M-21 0v-29a8 8 0 0 1 16 0V0z', ink)
  lamp(c, -1, -26, 2.3)
  for (let x = -28; x < 30; x += 11)line(c, ink, 2.5, [x * .74, -186, x, -202])
  rect(c, dark, -33, -207, 66, 9)
  rect(c, copper, -34, -206, 68, 3)
  rect(c, ink, -21, -244, 42, 38)
  rect(c, honey, -17, -241, 34, 31)
  rect(c, '#fffbc3', -15, -241, 15, 30)
  for (let x = -18; x < 20; x += 12)rect(c, dark, x, -243, 2, 34)
  rail(c, -32, -207, 64, 13)
  rect(c, ink, -26, -246, 52, 5)
  path(c, 'M-25 -246Q-19 -261 -3 -265L0 -273L3 -265Q20 -260 25 -246Z', '#922f35', ink, 1.5)
  path(c, 'M-24 -247Q-17 -260 -3 -265L-8 -247Z', '#f07841')
  line(c, ink, 2.5, [0, -264, 0, -290])
  oval(c, light, 0, -274, 3)
  halo(c, 0, -226, 106, amber, .59)
  halo(c, 0, -226, 33, '255,204,74', .85)
  oval(c, '#fffee3', 0, -226, 9, 10)
}

function home(c, rand, returning) {
  island(c, rand, [-318, 1, -298, -16, -249, -24, -201, -48, -129, -61, -75, -110, -46, -121, 41, -121, 119, -80, 201, -65, 278, -31, 340, -19, 363, 1])
  for (let i = 0; i < 24; i++) {
    const x = rand(97, 317)
    fir(c, rand, x, -102 + .31 * x, rand(47, 172) * (1.4 - x / 385), i % 2 ? dark : '#203647', '#b6865f')
  }
  for (let i = 0; i < 5; i++)fir(c, rand, -80 - rand(0, 40), -73, rand(65, 113), ink)
  c.save()
  c.translate(0, -119)
  beacon(c)
  c.restore()
  // Stone steps and lamps all the way down to the jetty.
  for (let i = 0; i < 23; i++) {
    const x = -41 - i * 9.6, y = -115 + i * 4.2
    rect(c, dark, x - 11, y, 20, 9)
    rect(c, '#c09976', x - 11, y, 15, 1.3)
    if (i % 6 === 0) {
      line(c, ink, 1.7, [x - 10, y, x - 10, y - 14])
      lamp(c, x - 10, y - 14, 1.8)
    }
  }
  rail(c, -69, -119, 33, 11)
  house(c, rand, 30, -85, 115, 115, '#c86241', '#e2ab79')
  house(c, rand, 145, -54, 77, 72, copper, '#a57662')
  house(c, rand, 214, -28, 68, 66, '#345263', '#d98c56')
  house(c, rand, -170, -39, 111, 90, copper, '#c2916f')
  pier(c, rand, -401, -17, 183)
  wire(c, -235, -55, -160, -105, 17, 6)
  wire(c, 25, -145, 157, -95, 30, 12, returning ? bunting : [])
  if (returning) {
    line(c, ink, 2.7, [-113, -91, -113, -160])
    line(c, ink, 2.7, [-312, -16, -312, -88])
    wire(c, -113, -158, 16, -207, 42, 12, blueBunting)
    wire(c, -312, -86, -113, -158, 39, 16, blueBunting)
    // Nell has drawn a long table up to the landing stage.
    for (const x of [-364, -340, -287, -247]) {
      oval(c, dark, x, -46, 4.5, 5)
      oval(c, '#dc945f', x - 2, -45, 2.8, 3.3)
      shape(c, x === -364 ? copper : slate, [x - 7, -27, x - 4, -41, x + 4, -41, x + 6, -27])
      rect(c, ink, x - 4, -28, 8, 11)
      if (x === -364) {
        line(c, copper, 3, [x - 3, -37, x - 9, -43, x - 10, -53])
        oval(c, '#efa970', x - 10, -54, 2)
      }
    }
    for (let x = -355; x < -256; x += 28)rect(c, dark, x, -33, 3, 16)
    rect(c, light, -357, -35, 95, 7)
    for (let x = -357; x < -263; x += 9)rect(c, '#ae483e', x, -34, 4, 6)
    oval(c, '#cb5134', -323, -40, 6, 6)
    line(c, '#853e2a', 2, [-327, -41, -332, -45])
    for (const x of [-345, -298, -273]) lamp(c, x, -39, 1.8)
  }
}

function mill(c, rand) {
  island(c, rand, [-383, 0, -362, -10, -281, -19, -210, -55, -142, -55, -78, -67, -14, -88, 99, -88, 165, -58, 225, -42, 305, -18, 350, 1])
  for (let i = 0; i < 29; i++) {
    const x = rand(-205, 269)
    fir(c, rand, x, Math.min(-50, -85 + Math.abs(x) * .14), rand(49, 161), i % 3 ? dark : slate)
  }
  c.save()
  c.translate(45, -85)
  shape(c, '#b8866c', [-59, 1, -33, -142, 33, -142, 62, 1])
  shape(c, '#713f43', [11, 1, 6, -142, 33, -142, 62, 1])
  shape(c, '#f0ae79', [-59, 1, -33, -142, -18, -142, -35, 1])
  for (let y = -120; y < 0; y += 8)rect(c, '#522f3844', y * -.14 - 28, y, 32, 1)
  shape(c, '#3a2533', [-50, -141, -36, -187, -11, -206, 49, -177, 52, -141])
  shape(c, copper, [-50, -141, -36, -187, -11, -206, 5, -200, -21, -179, -29, -141])
  for (const y of [-130, -88, -41]) windowLight(c, -8, y, 12, 20)
  for (let x = -60; x <= 60; x += 12)line(c, ink, 3, [x, -55, x * .72, -31])
  rect(c, dark, -63, -58, 126, 6)
  rail(c, -62, -58, 124, 14)
  c.restore()
  house(c, rand, 115, -41, 104, 93, '#61707e', '#cc9169')
  house(c, rand, 215, -20, 68, 63, copper, '#efbc7e')
  house(c, rand, -206, -53, 83, 130, copper, '#b97a56', 2)
  house(c, rand, -130, -47, 93, 104, '#d98e56', '#e1ae86')
  house(c, rand, -215, -14, 163, 83, '#9e3536', '#ba7262')
  pier(c, rand, -408, -17, 166)
  for (let i = 0; i < 5; i++) {
    const x = -275 + i * 69
    line(c, ink, 2, [x, -16, x, -57])
    if (i) wire(c, x - 69, -57, x, -57, 13, 5)
  }
}

function sails(c, t) {
  c.translate(32, -253)
  c.rotate(t * .205 - .52)
  for (let i = 0; i < 4; i++) {
    c.rotate(TAU / 4)
    rect(c, dark, -3, -135, 6, 135)
    shape(c, '#d7a484', [1, -135, 24, -135, 21, -44, 0, -32])
    shape(c, '#f2ce97', [1, -135, 24, -135, 1, -55])
    for (let j = 0; j < 10; j++)rect(c, '#693c3d', -5, -134 + j * 10, 30 - j * .33, 1.6)
    line(c, ink, 1.6, [24, -135, 21, -44])
  }
  oval(c, ink, 0, 0, 12)
  oval(c, copper, 0, 0, 8)
  oval(c, light, -1, -2, 4)
}

function narrows(c, rand) {
  for (let i = 0; i < 10; i++) {
    const x = -175 + i * 41, h = rand(130, 226)
    house(c, rand, x, -65, 86, h, '#3d4a60', '#524457', 2)
    line(c, dark, 1, [x + 48, -h - 53, x + 48, -h - 98])
  }
  rect(c, ink, -195, -86, 460, 60)
  const terraces = [
    { x: -160, y: -71, w: 93, h: 157, colour: '#4b7981' },
    { x: -71, y: -89, w: 109, h: 198, colour: '#c4664b' },
    { x: 35, y: -69, w: 77, h: 176, colour: '#a66958' },
    { x: 102, y: -69, w: 97, h: 138, colour: '#459192' },
    { x: 190, y: -63, w: 75, h: 128, colour: '#e19660' }
  ]
  for (const { x, y, w, h, colour } of terraces) {
    house(c, rand, x, y, w, h, copper, colour, 3)
    if (x < 150) wire(c, x + 15, y - h * .6, x + w + 17, y - h * .52, 22, 7, bunting)
  }
  island(c, rand, [-241, 0, -198, -83, 269, -80, 321, -50, 370, -10, 399, 0])
  for (let i = 0; i < 3; i++) {
    house(c, rand, -122 + i * 123, -36, 116, 91, i % 2 ? '#426f7d' : '#913448', '#b88a70')
  }
  // Open arches on the seaward side of the village.
  for (let x = -343; x < 270; x += 81) {
    c.save()
    c.translate(x, 0)
    path(c, 'M0 0V-65H82V0H73V-12C73 -66 9 -66 9 -12V0Z', '#263950', ink, 2)
    path(c, 'M5 0V-12C5 -70 77 -70 77 -12V0', null, '#bb8062', 2)
    for (let i = 0; i < 9; i++) {
      const a = i * Math.PI / 8
      line(c, '#10192b', 1.5, [41 - 37 * Math.cos(a), -12 - 41 * Math.sin(a), 41 - 44 * Math.cos(a), -12 - 49 * Math.sin(a)])
    }
    lamp(c, 0, -52, 1.6)
    c.restore()
  }
  rect(c, ink, -347, -68, 692, 6)
  rail(c, -344, -68, 675, 12)
  pier(c, rand, -421, -16, 117)
  for (let i = 0; i < 12; i++)rect(c, dark, -349 + i * 3, -17 - i * 4, 16, 5)
  for (let j = 0; j < 6; j++) {
    const x = -303 + j * 115
    line(c, dark, 2, [x, -64, x, -135])
    if (j) wire(c, x - 115, -129, x, -129, 21, 8)
  }
  wire(c, -296, -131, -140, -188, 45, 11, bunting)
}

function garden(c, rand) {
  island(c, rand, [-326, 0, -294, -28, -218, -39, -170, -71, 174, -71, 226, -47, 310, -29, 374, 0])
  for (let i = 0; i < 27; i++) {
    const x = rand(-222, 287)
    fir(c, rand, x, -37, rand(80, 232), i % 3 ? dark : slate)
  }
  for (const [x, y, w, h] of [[-98, -51, 85, 77], [173, -48, 76, 70], [31, -69, 128, 159]]) {
    c.save()
    c.translate(x, y)
    c.scale(w / 100, h / 100)
    halo(c, 0, -25, 154, '79,241,191', .42)
    path(c, 'M-100 0V-39C-100 -91 -18 -84 -7 -105H7C18 -84 100 -91 100 -39V0Z',
      wash(c, -100, 0, '#193f51', '#4a9994', '#ffe49a'), dark, 3)
    for (let j = 0; j < 23; j++) {
      const u = rand(-94, 94), v = rand(11, 42)
      oval(c, '#123c4388', u, -v * .45, 4, v * .55, rand(-.45, .45))
    }
    for (let i = -4; i <= 4; i++) {
      const dx = i * 20
      path(c, 'M' + dx + ' 0V-39C' + dx + ' -92 ' + dx * .1 + ' -87 ' + dx * .07 + ' -105', null, '#10283a', 1.6)
    }
    rect(c, dark, -100, -41, 200, 3)
    rect(c, dark, -100, -17, 200, 2)
    rect(c, dark, -71, -74, 142, 2.7)
    rect(c, dark, -10, -110, 20, 7)
    line(c, dark, 1.6, [0, -110, 0, -129])
    lamp(c, 0, -121, 2)
    for (let u = -90; u < 100; u += 20)lamp(c, u, -31, 1.25)
    c.restore()
  }
  for (const x of [-184, -113, 119, 252, 305]) {
    const y = x < 280 ? -31 : -9
    line(c, ink, 7, [x - 4, y, x, y - 61, x - 15, y - 93])
    line(c, ink, 4, [x, y - 30, x + 22, y - 89])
    for (let i = 0; i < 130; i++) {
      const a = rand() * TAU, r = rand(0, 47)
      const v = y - 85 + r * Math.sin(a) * .67
      oval(c, v > y - 79 ? '#482942' : rand() > .64 ? '#e58980' : '#a55671', x + r * Math.cos(a), v, rand(3, 12), rand(4, 10))
    }
  }
  house(c, rand, -52, -32, 87, 85, '#338686', '#d09266')
  pier(c, rand, -392, -17, 160)
  wire(c, -230, -54, -43, -98, 29, 12)
  wire(c, 31, -74, 245, -101, 29, 13)
}

function observatory(c, rand) {
  island(c, rand, [-296, 0, -270, -18, -255, -54, -165, -74, -117, -132, -66, -179, 117, -179, 151, -123, 221, -91, 251, -41, 344, 0], true)
  for (let i = 0; i < 25; i++) {
    const dir = i % 3 ? 1 : -1, x = dir * rand(103, 287)
    fir(c, rand, x, -169 + (Math.abs(x) - 93) * .87, rand(31, 107), ink, '#afced2')
  }
  c.save()
  c.translate(30, -177)
  // Rotunda and open dome.
  rect(c, '#515170', -93, -74, 186, 76)
  rect(c, '#2e344f', 14, -74, 79, 76)
  for (let x = -80; x < 91; x += 24)windowLight(c, x, -61, 11, 38)
  rect(c, ink, -103, -86, 206, 14)
  rect(c, light, -102, -85, 204, 2)
  rail(c, -98, -86, 196, 12)
  path(c, 'M-94 -87a94 94 0 0 1 188 0Z', wash(c, -176, -86, '#6f9ba5', '#173756'), dark, 3)
  for (let i = -80; i < 90; i += 20)path(c, 'M0 -181 Q' + i + ' -166 ' + i + ' -87', null, ink, 1.5)
  path(c, 'M-79 -87Q-79 -161 -7 -180H15Q-32 -147 -32 -87Z', ink)
  c.save()
  c.translate(-47, -116)
  c.rotate(.57)
  rect(c, dark, -116, -16, 114, 32)
  rect(c, '#c48956', -110, -12, 101, 13)
  rect(c, '#f8c787', -109, -12, 100, 3)
  for (let i = -116; i < -2; i += 47) {
    rect(c, ink, i, -20, 9, 40)
    rect(c, '#e4ae77', i, -19, 3, 36)
  }
  c.restore()
  lamp(c, 53, -147, 2)
  c.restore()
  house(c, rand, -160, -69, 79, 87, '#476685', '#9c7770')
  house(c, rand, 114, -83, 83, 87, '#547695', '#958ba0')
  pier(c, rand, -399, -16, 166)
  for (let i = 0; i < 30; i++) {
    const x = -243 + i * 6, y = -26 - i * 5
    rect(c, dark, x, y, 18, 7)
    rect(c, '#adbecc', x, y, 15, 2)
    if (i % 5 === 0) lamp(c, x, y - 4, 1.9)
  }
}

const towns = [home, mill, narrows, garden, observatory, home]
const chimneys = [[109, -202], [-67, -153], [-88, -229], null, [-107, -156], [109, -202]]

export function paintPort(id, density) {
  const c = paper(900, 470, density), rand = random(1180 + id % 5)
  c.translate(450, 460)
  towns[id](c, rand, id === 5)
  for (let i = 0; i < 73; i++) {
    const x = rand(-325, 379), y = rand(-4, 0)
    oval(c, ink, x, y, rand(2, 18), rand(1, 5))
    if (rand() < .18) lamp(c, x, y - 3, 1.38)
  }
  for (let i = 0; i < 14; i++) {
    const x = rand(-274, 274)
    oval(c, ink, x, -4, rand(9, 28), rand(4, 9))
  }
  return c.canvas
}

export function port(c, image, id, x, y, size, t, delivered) {
  c.save()
  c.translate(x, y)
  c.scale(size, size)
  if (id === 0 || id === 5) {
    const dx = Math.sin(t * .41 - 1.4) * 1100
    const beam = c.createLinearGradient(0, -345, dx || 1, -310)
    beam.addColorStop(0, '#ffdd8799')
    beam.addColorStop(.27, '#ffdd8440')
    beam.addColorStop(1, '#ffcd7900')
    shape(c, beam, [0, -350, dx, -345 + Math.abs(dx) * .055, dx, -345 + Math.abs(dx) * .26, 0, -340])
  }
  c.drawImage(image, -450, -460, 900, 470)
  if (id === 1) {
    c.save()
    sails(c, t)
    c.restore()
  }
  const chimney = chimneys[id]
  if (chimney) {
    for (let j = 0; j < 13; j++) {
      const u = (j + t * 2.75) % 13
      c.globalAlpha = .17 * (1 - u / 13)
      oval(c, '#f6d7b3', chimney[0] - u * u * .32 + Math.sin(u + t) * 2, chimney[1] - u * 5, 3 + u, 4 + u * .8)
    }
    c.globalAlpha = 1
  }
  if (delivered > 0) {
    // As each envelope arrives the whole island hangs out paper lights.
    for (let j = 0; j < 19; j++) {
      const age = delivered - j * .094
      if (age < 0 || age > 10) continue
      const h = age * (34 + j % 4 * 4), u = Math.sin(j * 88) * 280 + Math.sin(t + j) * 7 - 14 * age, v = -20 - h
      c.globalAlpha = Math.min(1, age * 3, (10 - age) * .6)
      halo(c, u, v, 36, amber, .65)
      rect(c, '#e57338', u - 4, v - 6, 8, 10)
      oval(c, honey, u, v - 1, 3.8, 5)
      lamp(c, u, v + 2, 1.8)
    }
  }
  c.restore()
}
