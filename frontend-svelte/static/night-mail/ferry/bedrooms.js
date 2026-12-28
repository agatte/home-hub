import { clamp, fir, halo, honey, ink, lamp, line, mod, oval, paper, path, random, rect, shape, smooth, star, TAU, wash } from '../ink.js'

// The two leaves are painted towards one another, with the spine at x=600.
// Large, still passages are printed once. Heads, light and page move independently.
const black = '#0b1224'
const wine = '#52283b'
const peach = '#ffb879'

function across(c, a, b, ...stops) {
  const g = c.createLinearGradient(a, 0, b, 0)
  stops.forEach((s, i) => g.addColorStop(i / (stops.length - 1), s))
  return g
}
function crop(c, d) {
  c.save()
  c.clip(new Path2D(d))
}
function ring(c, x, y, rx, ry, col, w = 1) {
  c.beginPath()
  c.ellipse(x, y, rx, ry, 0, 0, TAU)
  c.lineWidth = w
  c.strokeStyle = col
  c.stroke()
}
function print(c, layer, x, y, w, h) {
  c.drawImage(layer.canvas, x, y, w, h)
}
function grain() {
  const c = paper(256, 256)
  const r = random(606)
  const tile = c.createImageData(256, 256)
  for (let i = 0; i < tile.data.length; i += 4) {
    const pale = r() < .48
    tile.data[i] = pale ? 255 : 15
    tile.data[i + 1] = pale ? 233 : 17
    tile.data[i + 2] = pale ? 183 : 45
    tile.data[i + 3] = r(0, 30)
  }
  c.putImageData(tile, 0, 0)
  for (let i = 0; i < 970; i++) {
    const x = r(0, 256), y = r(0, 256)
    line(c, i % 3 ? '#100f2618' : '#fff6d61a', r(.25, 1.8), [x, y, x + r(1, 8), y + r(-1.7, .3)])
  }
  return c.canvas
}

// A prairie windmill at sundown and the last sail crossing the sound.
function prairie(c, r) {
  rect(c, wash(c, 10, 242, '#263460', '#765384', '#d67470', '#ffac61', '#ffe5a3'), 0, 0, 325, 317)
  halo(c, 115, 101, 168, '255,167,60', .8)
  halo(c, 115, 101, 81, '255,212,91', .81)
  oval(c, '#fff6bf', 115, 101, 18.5)
  for (let i = 0; i < 30; i++) {
    const x = r(-15, 285), y = r(18, 157), w = r(12, 147)
    shape(c, i % 4 ? '#ffb9935b' : '#c97c8a96', [x, y, x + w * .25, y - 2, x + w * .67, y - r(1, 5), x + w, y, x + 7, y + 1])
    line(c, '#ffebac90', .8, [x, y + 1, x + w * .47, y + 1])
  }
  for (let j = 0; j < 5; j++) {
    const p = [0, 315]
    for (let x = 0; x <= 330; x += 3) {
      p.push(x, 172 + j * 14 + Math.sin(x / (29 + 9 * j) + j * 2) * (j === 0 ? 7 : 10) + r(-1, 1))
    }
    shape(c, ['#b86669', '#8c545f', '#73465b', '#a76246', '#693f41'][j], [...p, 330, 315])
    line(c, '#ffd996a1', .85, p.slice(2))
  }
  for (let j = 0; j < 18; j++) {
    const x = r(28, 296), y = r(190, 211)
    oval(c, '#65365088', x, y, r(5, 17), r(1, 6))
  }
  path(c, 'M158 208V190L176 179L211 190V208Z', '#884044')
  path(c, 'M175 180L203 182L219 195L189 193Z', '#432e48')
  path(c, 'M153 193L175 177L194 193L190 195L175 182L155 195Z', '#652e40')
  rect(c, '#432d40', 168, 194, 12, 14)
  for (const x of [163, 186, 202, 234]) lamp(c, x, 197, 1.3)
  path(c, 'M226 197V167Q231 154 236 167V199Z', '#654455', '#58354a')
  line(c, '#ffcc7f', 1.6, [226, 169, 226, 193])
  const iron = '#372338'
  line(c, iron, 2.1, [81, 235, 91, 145, 95, 145, 105, 235])
  line(c, iron, 1, [85, 216, 100, 194, 87, 177, 96, 161, 89, 161, 98, 178, 85, 194, 102, 216])
  line(c, iron, 1.4, [82, 171, 103, 171, 103, 167, 84, 167, 84, 171])
  shape(c, iron, [92, 145, 60, 140, 55, 148, 78, 148])
  c.save()
  c.translate(93, 145)
  for (let i = 0; i < 15; i++) {
    shape(c, iron, [1, 4, -2, 24, 4, 24, 2, 9])
    c.rotate(TAU / 15)
  }
  ring(c, 0, 0, 23, 23, iron)
  ring(c, 0, 0, 15, 15, iron, .65)
  oval(c, iron, 0, 0, 3)
  c.restore()
  for (let j = 0; j < 8; j++) {
    line(c, '#eda25290', 1.3, [0, 253 + j * 9, 244, 215 + j * 2.8, 313, 209 + j * 1.7])
  }
  for (let j = 0; j < 370; j++) {
    const x = r(0, 325), y = r(246, 325), h = r(8, 38)
    const col = r() < .48 ? '#e1a457' : '#583249'
    line(c, col, 1.1, [x, y, x + 3, y - h])
    oval(c, col, x + 3.5, y - h, 1, 4, .44)
  }
  for (const [x, y] of [[198, 104], [220, 97], [233, 84], [248, 90], [212, 115]]) {
    c.save()
    c.translate(x, y)
    path(c, 'M-7 -2Q-2 -3 0 1Q3 -4 8 -4Q2 -2 0 3Q-3 0 -7 -2', '#523651')
    c.restore()
  }
}
function sound(c, r) {
  rect(c, wash(c, 0, 215, '#071935', '#1d3863', '#506c98', '#ac859f', '#ffc796'), 0, 0, 325, 320)
  halo(c, 126, 104, 155, '137,218,240', .37)
  for (let i = 0; i < 155; i++) {
    const x = r(20, 290), y = r(20, 162)
    if (i % 18) oval(c, '#fff9d6ad', x, y, r(.35, 1.1))
    else star(c, x, y, 3.5, '#fffcdb')
  }
  halo(c, 126, 104, 63, '255,244,186', .76)
  oval(c, wash(c, 73, 134, '#fffbd9', '#ffda97'), 126, 104, 23)
  for (let i = 0; i < 32; i++) {
    const a = r(0, TAU), d = r(.2, 21)
    oval(c, '#b8796834', 126 + Math.cos(a) * d, 104 + Math.sin(a) * d, r(.4, 2.2))
  }
  for (let i = 0; i < 20; i++) {
    const y = r(114, 179), x = r(0, 270)
    line(c, '#f7cbcab3', r(.5, 2.1), [x, y, x + r(22, 98), y - 1.3])
  }
  path(c, 'M24 213L65 164L102 181L113 176L147 190L177 156L188 159L205 133L211 132L218 121L230 135L242 137L257 158L278 153L315 210Z', '#66547a')
  path(c, 'M166 171L177 156L188 159L205 133L211 132L218 121L230 135L242 137L252 152L234 141L232 144L219 128L226 147L213 139L198 165L200 150L184 170L178 163Z', '#edb6aa')
  path(c, 'M182 178L217 128L215 139L197 165L202 166L191 179L198 159Z', '#fff1d1a0')
  // Lift the horizon clear of Bea’s shoulder.
  c.save()
  c.translate(-25, -18)
  for (let j = 0; j < 3; j++) {
    const col = ['#414671', '#253a5d', '#132845'][j]
    for (let x = 18; x < 323; x += 2) {
      const h = 17 + Math.cos(x / 44 + j * 2) * 9 - j * 3.8 + r(-2, 4)
      rect(c, col, x, 214 - h, 2.1, h + 1)
    }
  }
  rect(c, wash(c, 213, 309, '#8da1c0', '#435a86', '#243f67', '#112444'), 0, 213, 320, 97)
  for (let i = 0; i < 540; i++) {
    const y = r(213, 300), bright = i % 3 === 1
    rect(c, bright ? '#ffdeb7b5' : '#172e5075', bright ? r(98, 152) : r(0, 300), y, r(2, bright ? 17 : 44), r(.5, 1.8))
  }
  for (let i = 0; i < 21; i++) lamp(c, r(86, 256), r(206, 211), r(.38, .98))
  for (const x of [50, 74, 50, 258, 267, 273, 293]) fir(c, r, x, 281, r(115, 205), '#0e223c', '#996f7a')
  for (let i = 0; i < 17; i++) {
    const y = 213 + i * 4
    oval(c, '#ffcd93be', 114 + Math.sin(i*6.79)*5, y, r(4,10), r(.6,1.4))
  }
  path(c, 'M86 244L124 243L118 248H93Z', ink)
  path(c, 'M108 241V212L91 242Z', '#ffd29e')
  path(c, 'M111 220L120 240H111Z', '#c86c62')
  line(c, ink, 1, [109, 245, 109, 211])
  lamp(c, 109, 214, 1)
  c.restore()
  fir(c,r,53,291,184,'#0b2234','#6c5662')
}
function windowView(c, r, bea) {
  const arch = 'M24 309V96Q24 23 146 23H166Q288 23 288 96V309Z'
  path(c, arch, '#142133', black, 30)
  path(c, arch, null, '#916451', 21)
  path(c, arch, null, '#372435', 17)
  path(c, arch, null, '#e5a56f', 10)
  path(c, arch, null, '#59323d', 7)
  crop(c, arch)
  if (bea) sound(c, r)
  else prairie(c, r)
  path(c, 'M47 266L151 20H169L65 266ZM232 178L289 38V68L240 184Z', '#ffe9b214')
  const rim = bea ? '#e9bd9b' : '#ffcf89'
  for (const x of [26, 158, 286]) {
    rect(c, rim, x - 6, 18, 13, 292)
    rect(c, '#281c31', x - 5, 18, 10, 292)
    rect(c, '#55333c', x, 18, 3, 290)
  }
  for (const y of [72, 264]) {
    rect(c, '#1f1b31', 23, y - 3, 269, 8)
    rect(c, rim, 23, y + 4, 269, 1.4)
  }
  line(c, '#352136', 4, [77, 17, 158, 71, 232, 21])
  c.restore()
  rect(c, '#1a1429', 0, 302, 312, 18)
  rect(c, '#9d6150', 0, 304, 313, 4)
  rect(c, rim, 12, 301, 292, 2)
  // Brocade gathered to the outside, with a cord and two tassels.
  const cloth = bea ? ['#0f192c', '#304166', '#66466a', '#222439', '#785067', '#151e30'] :
    ['#17172e', '#743147', '#9c414e', '#3a1d38', '#8c3d54', '#241730']
  path(c, 'M-4 -10H111Q96 68 49 157Q76 245 78 341H-4Z', across(c, 0, 84, ...cloth), black, 3)
  for (let i = 1; i <= 5; i++) {
    const x = 12 + i * 7, u = 12 + i * 19
    path(c, 'M'+u+' -5Q'+(u - 5)+' 87 '+x+' 157Q'+(x + i * 6)+' 220 '+(x + i * 5)+' 324', null, i % 2 ? '#fb9b7060' : '#100f2777', 2)
  }
  path(c, 'M110 0Q96 68 49 157Q76 245 78 341', null, '#cc825c', 3)
  path(c, 'M-6 146Q34 191 62 145M-4 141Q30 185 61 146M49 156Q62 153 65 182', null, '#cc8250', 3.5)
  line(c, '#ffda77', 1.4, [4, 149, 24, 161, 39, 161, 55, 152])
  path(c, 'M65 182L59 205Q66 208 75 204L69 182Z', '#b8703a')
  oval(c, '#f4b75f', 66, 180, 5)
}

// The same little silhouette portrait in both rooms.
function likeness(c) {
  c.save()
  c.translate(394, 111)
  line(c, '#d99f60', 1.2, [-39, -36, 0, -82, 39, -36])
  oval(c, honey, 0, -82, 3)
  oval(c, '#0b1529ae', -3, 6, 57, 66)
  /** @type {Array<[number, string]>} */
  const molding = [[11, '#3a2631'], [9, '#925433'], [6, '#edb972'], [4, '#5d3840'], [1, '#bc8752']]
  for (const [d, col] of molding) {
    oval(c, col, 0, 0, 44 + d, 52 + d)
  }
  oval(c, wash(c, -52, 48, '#97615b', '#df9b62', '#ffd68d', '#865438'), 0, 0, 43, 51)
  for (let i = 0; i < 52; i++) {
    const a = TAU * i / 52
    oval(c, i % 4 ? '#6d3b39' : '#ffe09e', Math.cos(a) * 51, Math.sin(a) * 59, i % 4 ? 1.2 : 2)
  }
  path(c, 'M-35 26L-27 11Q-26 1 -19 -1V-5Q-25 -7 -26 -18C-28 -38 -4 -35 -6 -20L-2 -15L-6 -13Q-5 -7 -13 -6L-12 -1L-4 10L5 8L11 11L-6 17L-15 12L-10 35L-25 35L-26 29Z', '#432936')
  oval(c, '#432936', -27, -22, 6)
  path(c, 'M9 -10Q10 -26 22 -20Q34 -13 25 -3Q20 1 25 5L32 19L28 28L24 25L26 37H8L12 15L4 13L2 9L9 8L15 3L15 -2L9 -4L10 -7L6 -8Z', '#432936')
  oval(c, '#432936', 27, -15, 5)
  shape(c, '#ffe6aa', [18, -18, 21, -25, 24, -19, 29, -22, 26, -15])
  path(c, 'M-34 27Q-20 40 30 27Q10 54 -10 46Z', '#432936')
  ring(c, 0, 0, 44, 52, '#5e3234', 2)
  c.restore()
}
function walls(c, r, bea) {
  rect(c, wash(c, 0, 486, bea ? '#101c39' : '#241e39', bea ? '#254058' : '#62334b', '#4f2d43'), 0, 0, 600, 680)
  halo(c, 258, 202, 355, bea ? '111,174,205' : '248,131,71', .43)
  for (let j = 0; j < 11; j++) {
    for (let i = 0; i < 8; i++) {
      const x = 298 + i * 44 + (j % 2) * 22, y = j * 39 + 7
      c.save()
      c.translate(x, y)
      const col = '#ffcb8b26'
      path(c, 'M0 -30C1 -17 20 -16 17 -4C17 4 9 5 10 -2Q12 -5 14 -2M0 -30C-1 -17 -20 -16 -17 -4C-17 4 -9 5 -10 -2Q-12 -5 -14 -2', null, col, 1.1)
      path(c, 'M0 9Q-11 1 -9 -9Q-3 -8 0 -1Q3 -8 9 -9Q11 1 0 9M0 -15Q6 -10 0 -6Q-6 -10 0 -15', col)
      oval(c, col, 0, 15, 1.7)
      c.restore()
    }
  }
  rect(c, '#100f26', 0, 0, 600, 11)
  rect(c, '#986056', 0, 11, 600, 2)
  rect(c, '#452430', 0, 14, 600, 3)
  rect(c, '#13142b', 0, 407, 600, 186)
  for (let x = 10; x < 600; x += 43) {
    rect(c, across(c, x, x + 40, '#774143', '#402437', '#23192e'), x, 402, 40, 204)
    rect(c, '#824836', x + 3, 410, 1, 175)
  }
  rect(c, '#3a1d2d', 0, 383, 600, 21)
  rect(c, '#ad6952', 0, 385, 600, 3)
  rect(c, wash(c, 574, 680, '#120f22', '#462433', '#17172a'), 0, 574, 600, 106)
  for (let i = 0; i < 140; i++) {
    const y = r(584, 680), x = r(8, 560)
    line(c, '#e39c6735', r(.25, 1.1), [x, y, x + r(5, 94), y])
  }
  /** @type {Array<[number, string]>} */
  const rug = [[0, '#372438'], [5, '#b36b50'], [9, '#533145'], [27, '#b4654e'], [31, '#312033']]
  for (const [k, col] of rug) {
    oval(c, col, 588, 646, 390 - k * 2.7, 47 - k * .4)
  }
  for (let j = 0; j < 21; j++) {
    oval(c, '#e9976180', 580 - 340 * Math.cos(j * .069), 646 + 41 * Math.sin(j * .069), 6, 1.6)
  }
  windowView(c, r, bea)
  likeness(c)
  // Edge of the adjoining wall.
  rect(c, across(c, 564, 600, '#171528', '#865036', '#3c2132', '#54303d', '#2f1829'), 567, 0, 33, 597)
  for (const j of [566, 574, 592])rect(c, '#e3965366', j, 0, 1.3, 597)
  halo(c, 494, 268, 240, '251,127,43', .62)
  path(c, 'M339 384L476 218L513 217L586 354V384Z', wash(c, 220, 375, '#ffca6873', '#ffbc6425'), null)
  halo(c, 503, 397, 132, '255,143,50', .47, .42)
  halo(c, 496, 609, 213, '255,138,47', .19, .4)
}
function cabinet(c, bea) {
  oval(c, '#100d20b0', 478, 591, 130, 14)
  for (const x of [430, 553]) {
    oval(c, '#211629', x, 564, 12, 23)
    rect(c, '#3f2531', x - 13, 583, 26, 6)
    rect(c, '#ac5e4c', x + 5, 568, 2, 12)
  }
  rect(c, across(c, 403, 580, '#231629', '#6b3037', '#7f4038', '#402034'), 410, 423, 160, 140)
  for (let j = 0; j < 3; j++) {
    const y = 428 + j * 41
    rect(c, '#29182b', 421, y, 138, 39)
    rect(c, wash(c, y, y + 33, '#b35941', '#793738', '#652c37'), 423, y + 3, 134, 33)
    rect(c, '#dc8051', 423, y + 3, 134, 1)
    rect(c, '#2f1c2d', 433, y + 8, 117, 24)
    rect(c, '#854032', 435, y + 10, 114, 21)
    oval(c, '#271326', 489, y + 20, 10, 6)
    ring(c, 489, y + 22, 6, 6, '#d88b48', 2)
    oval(c, '#f6bf64', 489, y + 17, 4)
  }
  rect(c, '#361d2f', 402, 406, 177, 21)
  rect(c, '#9e5540', 401, 409, 178, 9)
  rect(c, '#ffb660', 401, 407, 178, 3)
  rect(c, '#ca7140', 407, 422, 166, 2)
  // Spare books on one side, a teacup on the other.
  if (bea) {
    oval(c, '#ab6754', 543, 404, 29, 3)
    oval(c, '#f1c38d', 543, 402, 29, 3)
    ring(c, 561, 389, 9, 8, '#f5c18b', 4)
    path(c, 'M521 378H563Q560 404 541 402Q523 403 521 378Z', across(c, 523, 562, '#fff3b3', '#ffc976', '#b76640'), '#784033', 1.3)
    oval(c, '#94412c', 542, 378, 20, 3)
    ring(c, 542, 378, 20, 3, '#fff8cf', 2)
    for (let j = 0; j < 4; j++)star(c, 527 + j * 9, 390, 2.5, '#206170')
  } else {
    for (let j = 0; j < 3; j++) {
      const x = 520 + j % 2 * 9, y = 398 - 12 * j
      rect(c, ['#812c3c', '#275364', '#743046'][j], x, y, 46, 11)
      rect(c, '#efb265', x, y + 1, 46, 1)
      for (const d of [5, 8, 38])rect(c, '#ffc971', x + d, y + 2, 1, 7)
    }
  }
}
function readingLight(c, bea) {
  c.save()
  c.translate(490, 0)
  oval(c, '#472233', 0, 401, 44, 6.2)
  oval(c, '#b15832', 0, 398, 37, 6)
  oval(c, '#f4aa4b', 0, 396, 34, 4)
  path(c, 'M-26 396Q-4 386 -8 364L-4 265H4L8 364Q4 386 26 396Z', across(c, -10, 10, '#6c2830', '#f59c44', '#fff294', '#9b4826', '#6a3c25'), '#5f2824', 2)
  const enamel = bea ? ['#402541', '#497b83', '#c8ca99', '#427474', '#26304b'] : ['#63263c', '#c4643b', '#ffcd82', '#bb4a33', '#6b2240']
  path(c, 'M-10 304Q-8 311 -23 330C-49 364 -17 365 -13 381H13C17 365 49 364 23 330Q8 311 10 304Z', across(c, -36, 32, ...enamel), '#57283a', 2)
  for (const [y, rx] of [[305, 13], [311, 11], [331, 24], [361, 27], [381, 14], [387, 17]]) {
    oval(c, '#7c4025', 0, y, rx, 3)
    oval(c, '#f9bb60', 1, y - 1, rx, 1.5)
  }
  for (let i = 0; i < 5; i++) star(c, (i - 2) * 12, 345, i === 2 ? 10 : 5, '#fff294')
  path(c, 'M8 337Q19 342 14 352', null, '#fffbd380', 2)
  line(c, '#8f4728', 1.6, [42, 264, 42, 311])
  for (let j = 0; j < 10; j++) oval(c, '#ffda65', 42, 277 + j * 4, 1.6)
  oval(c, '#ffc357', 42, 316, 3.5, 5.3)
  oval(c, '#de8139', 0, 179, 5, 9)
  oval(c, '#ffd971', 1, 175, 2.5, 4)
  // Scalloped amber silk, sewn in strips.
  const shade = 'M-39 186Q0 180 39 186Q49 234 76 267Q66 279 53 271Q44 285 29 274Q16 287 0 276Q-16 287 -29 274Q-44 285 -53 271Q-66 279 -76 267Q-49 234 -39 186Z'
  path(c, shade, wash(c, 182, 278, bea ? '#d77732' : '#c55b32', '#f5983b', '#ffe178', '#fff1a4', '#f8ac44'), '#a8532c', 2)
  crop(c, shade)
  for (let i = -7; i <= 7; i++) {
    const x = i * 5.7, b = i * 11
    shape(c, i % 2 ? '#ffd8864d' : '#ab453044', [x, 183, b, 280, b + 10, 280, x + 5.65, 183])
    line(c, '#fff5af75', 1, [x, 184, b, 278])
  }
  halo(c, 0, 242, 87, '255,251,178', .81)
  c.restore()
  path(c, 'M-39 187Q0 181 39 187M-39 192Q0 186 39 192M-70 262Q0 275 70 262', null, '#a9592a', 2.3)
  for (let j = -7; j <= 7; j++) {
    const x = j * 9.8, y = 280 - j * j * .16
    line(c, '#ef9d3b', 1.3, [x, y - 4, x, y + 7])
    oval(c, '#ffdf78', x, y + 7, 1.6, 2.5)
  }
  c.restore()
}


const metal = (c, x, width) => across(c, x - width, x + width, '#4b2631', '#9f562e', '#eda24e', '#fbe19c', '#9c5c37', '#5c2f32')
function pommel(c, x, y, r) {
  oval(c, '#27182b', x, y + 2, r + 1.5, r + 1.5)
  oval(c, metal(c, x, r), x, y, r)
  oval(c, '#ffdc8e', x + r * .32, y - r * .53, r * .45, r * .3)
  oval(c, '#fff9d6', x + r * .54, y - r * .5, r * .18)
  oval(c, '#371d3684', x, y + r * .53, r * .72, r * .38)
}
function bolster(c, x, y, w, h, angle, pale, bea) {
  c.save()
  c.translate(x, y)
  c.rotate(angle)
  c.scale(w / 216, h / 153)
  const base = 'M-107 -74Q-89 -62 -71 -69Q-47 -73 -17 -68Q44 -74 59 -67Q79 -62 101 -72Q111 -70 102 -49Q97 -40 105 -19C130 40 91 48 112 74Q84 72 66 67C33 77 -32 69 -71 72Q-90 66 -106 76Q-119 79 -109 56Q-100 37 -112 16Q-122 -15 -109 -44Q-114 -68 -107 -74Z'
  const cotton = pale ? ['#ffdfab', '#fbe4c5', '#b78b88', '#74405a'] :
    bea ? ['#e0bab1', '#c9877e', '#814e60', '#43354e'] : ['#a7a7b0', '#787493', '#47476d', '#30233f']
  path(c, base, wash(c, -74, 78, ...cotton), '#301f35', 2)
  crop(c, base)
  if (!pale) {
    for (let i = -9; i < 10; i++) {
      for (let j = -4; j < 4; j++) {
        const u = i * 23 + (j % 2) * 11, v = j * 22
        oval(c, '#ffcea570', u, v, 5, 1.9, -.7)
        oval(c, '#fff2ce60', u + 6, v - 5, 3)
        line(c, '#ffe1a856', .85, [u - 6, v + 5, u + 5, v - 4])
      }
    }
  }
  path(c, 'M-110 -71Q-78 -60 -65 -24Q-84 -44 -103 -48Q-77 -16 -88 -4Q-87 -24 -117 -53ZM-112 57Q-82 34 -72 19Q-79 38 -97 49L-65 45L-114 65ZM92 -62Q76 -38 44 -31Q63 -43 76 -63L69 -41Z', '#70344840')
  path(c, 'M-106 -62Q-46 -66 14 -60Q63 -61 96 -64Q98 -46 91 -27M-104 -58Q-96 -22 -99 11C-95 40 -104 55 -100 64', null, '#fff5bf92', 1.8)
  halo(c, 48, 0, 125, '57,15,45', .7)
  c.restore()
  c.restore()
}
function bedstead(c, bea) {
  // Low brass rail in front of the window.
  oval(c, '#0e0d21c7', 188, 614, 303, 19)
  rect(c, wash(c, 496, 605, '#2c172e', '#7c3844', '#39203a'), 0, 456, 439, 134)
  rect(c, '#1e1229', 0, 566, 441, 39)
  rect(c, '#73333b', 0, 578, 441, 17)
  rect(c, '#ba6551', 0, 582, 441, 2)
  for (const x of [17, 397]) {
    oval(c, '#32172c', x, 600, 18, 23)
    rect(c, '#583035', x - 13, 616, 26, 9)
    rect(c, '#a65242', x - 9, 606, 4, 11)
  }
  path(c, 'M-9 274Q19 241 65 274Q104 298 145 293', null, '#231729', 18)
  path(c, 'M-9 270Q19 237 65 270Q104 294 145 289', null, '#ca7d46', 11)
  path(c, 'M-9 268Q19 235 65 268Q104 292 145 287', null, '#ffce79', 2)
  for (const x of [5, 31, 60, 92]) {
    rect(c, metal(c, x, 5), x - 5, 269, 10, 200)
    pommel(c, x, 288, 8)
  }
  bolster(c, 102, 355, 211, 149, -.18, false, bea)
  bolster(c, 104, 391, 219, 162, .29, true, bea)
  path(c, 'M-10 460L353 431Q418 419 426 460L431 527H-10Z', wash(c, 448, 515, '#eed4b9', '#835a6d'), black, 2)
}

// Piece the quilt on a flat grid, then carry each stitch over the knees.
function patchwork(c, bea) {
  const r = random(bea ? 499 : 104)
  const dark = bea ? '#164657' : '#672034'
  const bright = bea ? '#54a89b' : '#d34b37'
  const palette = bea ? ['#1b6472', '#ef935e', '#225575', '#87c0a2', '#a13d39', '#f2c47e'] :
    ['#a0333c', '#df6647', '#2b4765', '#ffc067', '#7d2235', '#578182']
  const quilt = 'M-12 450Q37 442 98 446L160 429Q208 428 265 407Q315 373 354 382C390 384 397 432 418 436Q453 436 466 484Q468 501 465 546Q455 562 439 560Q416 581 392 571Q376 580 359 576Q339 590 295 577Q271 580 251 575Q201 586 168 574Q132 572 120 575Q70 568 56 573Q19 580 -12 571Z'
  path(c, quilt, dark, black, 3)
  crop(c, quilt)
  const map = (x, y) => {
    const f = clamp(y / 145)
    const h = 35 * Math.exp(-(((x - 91) / 163) ** 2)) - 35 * Math.exp(-(((x - 350) / 92) ** 2))
    return [x + f * (x - 230) / 16 + Math.sin(x / 27 + f * 2) * 4, 423 + y + h * (1 - f) + 4 * Math.sin(x / 14 + f * 2.1)]
  }
  const poly = (x, y, corners) => {
    const p = []
    for (let i = 0; i < corners.length; i += 2) p.push(...map(x + corners[i], y + corners[i + 1]))
    return p
  }
  for (let j = -1; j < 3; j++) {
    for (let i = -1; i < 8; i++) {
      const x = i * 68 + 15, y = j * 68 + 34
      const block = poly(x, y, [-34,-34,0,-34,34,-34,34,0,34,34,0,34,-34,34,-34,0])
      const a = (i + j) % 2
      const col = palette[Math.floor(r(0, 6))]
      shape(c, a ? dark : bright, block)
      for (let k = 0; k < 8; k++) {
        const u = (k - .5) * Math.PI / 4, v = u + Math.PI / 8
        const point = (angle, d) => [Math.cos(angle) * d, Math.sin(angle) * d]
        shape(c, k % 2 ? a ? col : '#ffd27f' : a ? '#f7bf77' : col,
          poly(x, y, [0, 0, ...point(u, 16), ...point(v, 31), ...point(u + Math.PI / 4, 16)]))
      }
      shape(c, a ? '#9b433c' : dark, poly(x, y, [0, -10, 10, 0, 0, 10, -10, 0]))
      star(c, ...map(x, y), 7, '#ffdf8a')
      for (const d of [-1, 1]) {
        for (const h of [-1, 1]) {
          shape(c, a ? bright : dark, poly(x, y, [d * 33, h * 33, d * 33, h * 14, d * 14, h * 33]))
        }
      }
      line(c, '#edb17391', .85, block)
    }
  }
  for (let i = 0; i < 1150; i++) {
    const x = r(0, 462), y = r(387, 580)
    line(c, '#fff6bd45', r(.4, 1.3), [x, y, x + 2.2, y - .8])
  }
  rect(c, wash(c, 402, 582, '#ffd79050', '#ae4c3521', '#42173558', '#15163786'), 0, 370, 474, 220)
  // Cool plum troughs and thin slopes of reflected amber.
  for (const [x, y, bend, w] of [[33,438,-18,25],[116,441,14,18],[174,435,-13,12],[213,431,23,18],[281,410,-17,24],[329,405,6,17],[373,408,22,32],[420,440,23,19]]) {
    c.save()
    c.translate(x, y)
    const d = 'M0 0Q-6 61 '+(bend - w)+' 180L'+(bend + w)+' 182Q'+(bend - 7)+' 91 0 0Z'
    path(c, d, across(c, bend - w, bend + w, '#210f2100', '#1a133aaa', '#220e29ac', '#ffbc6d41', '#32152900'))
    path(c, 'M0 0Q1 67 '+(bend + 6)+' 155', null, '#ffa36269', 2.1)
    c.restore()
  }
  path(c, quilt, null, '#fbb064', 10)
  path(c, quilt, null, wine, 6)
  c.restore()
  // Turned-down sheet with a picot edge.
  const border = 'M-10 439Q34 440 78 442C144 447 182 443 226 418C265 397 309 374 350 379Q381 378 400 422Q365 401 330 410Q307 418 249 455Q192 481 146 477Q68 466 -10 474Z'
  path(c, border, wash(c, 380, 472, '#ffe2a5', '#f0b37a', '#ffdb9d', '#ba7875'), '#642d38', 1.5)
  path(c, 'M-10 466Q94 460 144 470Q204 475 253 444Q325 394 352 401Q381 402 397 418', null, bea ? '#427771' : '#b14f43', 3.5)
  path(c, 'M-10 440Q43 443 105 443Q180 449 245 410Q313 372 355 382', null, '#fff0b6', 2.3)
  path(c, 'M210 448Q245 408 297 395Q272 399 210 448M131 447L179 462L154 445M47 441L73 455L62 443', '#87404367')
  for (let i = 0; i < 51; i++) {
    const x = i * 7.5, y = 460 - smooth((x - 167) / 176) * 66 + 4 * Math.sin(i * .27 - 3)
    oval(c, '#7a3e465e', x, y, 1.25, 1.5)
  }
  // Turned posts stop short of the scene at the fold.
  for (const [x, y, k] of [[18, 267, 13], [445, 472, 9]]) {
    rect(c, metal(c, x, k), x - k, y + 1, k * 2, 605 - y)
    pommel(c, x, y, k * 1.47)
    for (const py of [y + 24, y + 28, 545, 562, 591]) {
      rect(c, metal(c, x, k + 3), x - k - 3, py, 2 * k + 6, 6)
      rect(c, '#edaa54', x - k - 3, py, 2 * k + 6, 1)
    }
    pommel(c, x, 605, k + 1)
  }
}

const hairEdge = '#4b374f'
const blush = '#f5a575'
const chin = '#57263c'
const silver = '#ffe8ba'
function locks(c, bea) {
  // June's loose chignon, Bea's soft, silver curls.
  const cool = bea ? '#697091' : '#605779'
  const mid = bea ? '#b3bcca' : '#c2a4a0'
  const hair = across(c, -92, 61, '#363457', cool, mid, '#ecd0ab', '#fff0c5')
  if (!bea) {
    path(c, 'M-35 -50C-45 -100 -112 -99 -114 -55C-121 -40 -118 -16 -100 -10C-80 6 -46 -3 -41 -17Z', wash(c, -98, -10, '#ffdeaa', '#aa91a0', '#544665'), black, 2.5)
    path(c, 'M-104 -28C-122 -70 -71 -85 -53 -54Q-49 -37 -68 -27C-101 -17 -98 -48 -77 -46C-64 -40 -84 -32 -85 -39', null, '#574b6c', 3)
    path(c, 'M-111 -39C-113 -81 -74 -83 -62 -71M-106 -51Q-98 -72 -80 -70M-103 -24Q-95 -10 -78 -18M-90 -47Q-82 -58 -70 -50', null, '#fce0acac', 2)
    line(c, '#724039', 5, [-94,-94,-55,-57])
    line(c, honey, 1.7, [-94,-94,-55,-57])
    oval(c, '#843f47', -96,-94,7)
    oval(c, '#ff985e', -96,-95,4.5)
    oval(c, '#ffe8b1', -94,-97,2)
  }
  const d = bea ?
    'M-52 59C-91 69 -118 35 -104 13C-122 -13 -95 -48 -84 -50C-88 -74 -57 -86 -45 -83C-36 -111 -2 -112 14 -97C38 -102 71 -83 64 -59Q78 -39 60 -17L30 18L-29 70Q-57 84 -52 59Z' :
    'M-50 57Q-86 50 -81 23C-101 -1 -95 -55 -61 -74C-40 -100 4 -108 40 -87Q78 -76 62 -32L13 19L-34 61Z'
  path(c, d, hair, black, 2.5)
  crop(c, d)
  halo(c, -43, 22, 91, '25,22,59', .77)
  if (bea) {
    for (const [x,y,k] of [[-73,39,1],[-89,15,.88],[-87,-16,1],[-74,-42,.85],[-60,-62,1],[-36,-69,.97],[-18,-86,1],[16,-83,.85]]) {
      c.save()
      c.translate(x, y)
      c.scale(k, k)
      path(c, 'M19 -10C-10 -37 -37 -2 -15 15Q0 24 8 12Q-7 16 -9 5C-12 -2 -6 -15 19 -10Z', mid)
      path(c, 'M-19 10Q-28 -12 -4 -19M-17 5Q-21 -5 -8 -13', null, silver, 2)
      path(c, 'M-9 -1Q-12 9 0 11Q11 12 7 2Q4 -4 0 3', null, cool, 2.5)
      c.restore()
    }
  }
  path(c, 'M-60 44C-93 18 -101 -67 -11 -92M-53 -29Q-57 -60 -5 -91M-50 31Q-79 -29 -22 -76', null, '#fff0c885', 2)
  c.restore()
}
function fringe(c, bea) {
  const light = wash(c, -98, 11, '#fff0c8', '#efd4aa', bea ? '#bdb4b3' : '#a8929c', '#78607a')
  if (bea) {
    path(c, 'M-55 6Q-77 -11 -69 -49C-60 -83 -25 -95 9 -89C36 -101 58 -83 67 -69C78 -45 45 -34 39 -52C30 -39 15 -40 5 -49Q-13 -27 -30 -40Q-27 -25 -42 -14Q-50 -5 -42 8Q-47 13 -55 6Z', light, hairEdge, 2)
    path(c, 'M-44 -37C-68 -57 -25 -94 -6 -64Q2 -46 -15 -46Q-26 -46 -22 -58M2 -68C23 -79 39 -58 26 -51Q17 -44 11 -57M34 -72C41 -85 68 -69 54 -56Q51 -51 45 -59', null, '#997480', 2)
    path(c, 'M-57 -30Q-59 -52 -40 -67M-39 -64Q-19 -83 -8 -63M-44 -57Q-25 -69 -15 -62M5 -84Q27 -92 37 -75M48 -83Q66 -75 65 -63M12 -65Q24 -69 26 -59', null, '#fff1cd', 3.2)
    path(c, 'M-35 -25Q-49 -32 -45 -16Q-38 -8 -34 -19M-54 2Q-42 29 -55 29Q-61 32 -63 21', null, '#b0a0ab', 4)
    path(c, 'M-72 -59Q-52 -97 -20 -98Q-51 -87 -62 -48Z', '#b3423f', '#5b3652', 2)
    path(c, 'M-71 -53L-97 -68Q-102 -56 -95 -46L-75 -45L-85 -26Q-70 -23 -60 -34L-64 -51Z', '#e65943', '#57263c', 2)
    oval(c, '#ffad59', -69, -48, 6)
    path(c, 'M-89 -60L-71 -49L-77 -33', null, '#ffb85c', 2)
  } else {
    path(c, 'M-58 -6C-85 -46 -42 -97 -6 -96C13 -103 59 -83 59 -54Q39 -54 25 -68Q6 -48 -14 -41Q-41 -32 -41 -12Q-41 0 -51 4Z', light, '#755269', 1.6)
    path(c, 'M-54 -20Q-55 -42 -26 -52Q10 -66 19 -80M-48 -5Q-48 -28 -20 -44Q14 -58 25 -68M14 -88Q45 -85 51 -62', null, '#725574', 1.75)
    path(c, 'M-48 -49Q-22 -81 8 -83M-56 -35Q-31 -65 -7 -65M-38 -33Q-3 -52 11 -67M37 -80Q50 -74 53 -60', null, '#fff3d0', 2.3)
    path(c, 'M-80 -50Q-55 -95 -13 -97Q19 -103 42 -85M9 -76Q-16 -36 -6 -31Q2 -26 3 -36', null, '#ffe8c9', 1.8)
    path(c, 'M-49 -24C-30 -28 -27 -18 -34 -9C-45 7 -36 17 -31 13', null, '#ae8a92', 4)
    path(c, 'M-40 -23Q-27 -24 -37 -9Q-42 -1 -41 4', null, '#ffe4bd', 1.6)
  }
}
function eye(c, x, y, k, lift, gaze, dark, down) {
  c.save()
  c.translate(x, y)
  c.scale(k, 1)
  path(c, 'M-15 -11Q-5 -26 9 -16Q-6 -20 -15 -11Z', dark, dark, 1.2)
  path(c, 'M-10 -14Q-5 -17 5 -17', null, silver, 1.25)
  path(c, 'M-13 4Q-7 11 6 8M-19 1L-13 2M-18 6L-14 5', null, '#a15244ab', 1.2)
  c.save()
  c.scale(1, Math.max(.01, lift))
  path(c, 'M-12 -1Q-2 -11 10 0Q5 6 -2 5Q-9 5 -12 -1Z', '#fff3cb')
  c.translate(0, down)
  oval(c, '#472337', 1 + gaze * 2.8, -.6, 5, 5.3)
  oval(c, '#1f1a2b', 1 + gaze * 2.8, -1.5, 3, 4.1)
  oval(c, '#fff6be', 2 + gaze * 2.8, -3, 1.65)
  c.restore()
  const y1 = 7 - lift * 18
  path(c, 'M-16 -4Q-14 -1 -10 -2Q-2 '+y1+' 10 0Q1 '+(y1 - 4)+' -10 -4Z', chin, chin, 1.45)
  c.restore()
}
function head(c, bea) {
  locks(c, bea)
  const skin = across(c, -57, 70, '#b65750', '#e28668', '#f4aa78', '#ffcc8a', '#ffe69e')
  const d = bea ?
    'M-52 9Q-62 -24 -42 -58Q-7 -90 41 -71C64 -57 65 -43 61 -24Q57 -13 64 -3Q71 5 66 15C66 37 56 56 38 59Q10 68 -18 49Q-47 35 -52 9Z' :
    'M-52 3Q-57 -28 -32 -58Q-10 -80 27 -74Q50 -71 57 -48Q63 -35 58 -22Q56 -15 62 -7Q67 7 64 20Q60 51 40 58C23 68 -12 58 -31 40Q-46 26 -52 3Z'
  path(c, d, skin, chin, 2)
  crop(c, d)
  path(c, 'M-55 -31Q-56 22 -5 33Q-16 27 -20 16Q-5 36 13 41Q28 58 51 52L37 74L-36 57Z', '#b2554d64')
  path(c, 'M-55 8Q-22 -33 -19 -39Q-8 -30 8 -43Q25 -32 39 -46Q62 -33 67 -47L51 -79L-28 -92L-63 -26Z', '#b4534870')
  halo(c, 4, 13, 38, '229,62,52', .83, .79)
  halo(c, 63, 11, 14, '206,72,50', .32)
  oval(c, '#ffce9d8a', 8, 8, 8, 2.8, -.16)
  for (const [x,y] of [[-6,13],[1,15],[6,13],[-1,18]]) oval(c, '#a84d4599', x, y, .95)
  path(c, 'M6 -37Q19 -41 30 -36M16 -33Q27 -34 37 -32', null, '#b967488f', 1)
  path(c, 'M2 27Q12 43 33 45M-2 30Q12 51 23 51', null, '#b4544491', 1.25)
  c.restore()
  path(c, 'M-40 3C-53 -19 -70 -5 -62 8Q-56 23 -43 19Q-36 14 -40 3Z', blush, '#773344', 1.7)
  path(c, 'M-57 5Q-60 -3 -52 -1Q-45 1 -51 8Q-52 13 -46 12', null, '#bd5445', 2)
  oval(c, '#af5441', -48, 21, 6)
  oval(c, bea ? '#57b4b4' : '#ffecc7', -48, 19, 5.4)
  oval(c, '#fffbdf', -46, 17, 2.3)
  fringe(c, bea)
}
function expression(c, bea, time, talk, lean) {
  const blink = (offset, range) => smooth((Math.abs(mod(time + offset, range) - range / 2) - .028) / .091)
  const open = blink(bea ? -.96 : .91, bea ? 5.07 : 4.39)
  const lift = bea ? 1 : .72 + talk * .25
  const wink = bea ? smooth((Math.abs(lean - .58) - .075) * 7) : 1
  const gaze = bea ? .35 : .25 + 2.1 * lean
  eye(c, 52, -11, .64, open * lift, .5, hairEdge, gaze)
  eye(c, 11, -10, 1.08, open * lift * wink, 1, hairEdge, gaze)
  path(c, bea ? 'M42 -15Q48 -2 57 1Q66 7 55 12Q50 14 42 12' : 'M40 -18Q48 -1 58 5Q64 11 55 13Q51 15 43 12', wash(c, -10, 17, '#ffcf8e', '#ffd290', '#f29463'), '#a54939', 1.55)
  path(c, 'M40 12Q42 8 47 12M50 2Q58 4 56 7', null, '#bd5346', 1.3)
  oval(c, '#ffedaf', 55, 6, 3, 1.8, .4)
  path(c, 'M22 20Q18 22 18 28M51 20Q55 22 54 26', null, '#c66a45', 1.4)
  const drop = 33 + talk * 7
  path(c, 'M22 24Q37 30 50 23Q40 '+(drop + 10)+' 22 24Z', '#863345', '#692c36', 1.25)
  path(c, 'M25 25Q37 29 48 24Q39 33 25 25', '#fff6da')
  if (talk > .4) oval(c, '#eb856a', 37, 33, 5, 1.5)
  path(c, 'M21 23Q30 32 51 22', null, '#75273b', 1.65)
  path(c, 'M31 37Q37 40 42 37', null, '#c46c56', 1.7)
  if (!bea) {
    // Low round spectacles, brass hinges and a little catch of light.
    line(c, '#692c32', 2.7, [-45, -5, -4, -9])
    line(c, '#f6c482', 1.15, [-45, -6, -4, -10])
    path(c, 'M32 -8Q37 -12 44 -8', null, '#682c32', 3.2)
    for (const [x,rx] of [[55,11.5],[14,20]]) {
      oval(c, '#ffdbb12a', x,-4,rx,16)
      ring(c, x, -4, rx, 16, '#732e33', 3.6)
      ring(c, x, -4, rx - 1.1, 15, '#ffc86a', 1.2)
      line(c, '#fff4ca91', 2, [x - rx * .62, 1, x - rx * .23,-11])
    }
    oval(c, '#ffe37e', -5, -8, 2.4)
  }
}


function nightdress(c, bea) {
  const d = 'M101 440Q99 367 121 332Q143 306 181 297L223 296Q276 302 289 346Q304 394 319 437L235 482L130 467Z'
  const cols = bea ? ['#1e223f','#25506a','#338184','#6fb69c','#ffcc81'] : ['#4a2038','#862d48','#bb4348','#dc6351','#ffae63']
  path(c, d, across(c, 98, 316, ...cols), '#30192d', 2.8)
  crop(c, d)
  for (let j = 0; j < 14; j++) {
    const y = 310 + j * 11
    path(c, 'M107 '+y+'Q174 '+(y + 19)+' 235 '+(y + 1)+'T310 '+(y - 19), null, '#ffc78456', 1.25)
    for (let i = 0; i < 10; i++) {
      const x = i * 20 + 105 + j % 2 * 10
      path(c, 'M'+x+' '+y+'l2 3l3 -4', null, '#ffdf9c4d', 1.15)
    }
  }
  rect(c, wash(c, 300, 465, '#73233651', '#5f223726', '#200f3294'), 90, 278, 236, 200)
  path(c, 'M132 386L185 328C219 375 212 398 224 445L127 444ZM204 311Q231 360 235 405Q251 325 260 319Z', '#140e2e51')
  c.restore()
  path(c, 'M168 297L182 270L224 267L227 312L220 336Z', wash(c, 275, 319, '#633043', '#bd584a', '#f5a969'), '#7f3f45', 1.8)
  path(c, 'M158 294Q180 298 221 330L210 349Q196 349 174 337Q152 330 145 309Z', wash(c, 296, 349, '#fff0c1', '#e9ac79'), chin, 1.8)
  path(c, 'M224 302Q229 295 233 294L246 308L241 338Q235 347 221 330Z', '#ffe6a0', chin, 1.7)
  path(c, 'M149 308Q173 333 210 340L215 330L170 302M226 305L232 335L241 320', null, '#c3704a', 1.4)
  for (let j = 0; j < 9; j++) oval(c, '#ffdd9d', 157 + j * 6, 324 + j * 5.6 - j * j * .28, 3, 4)
  oval(c, '#7a3326', 221, 333, 8)
  oval(c, '#f59e4d', 221, 332, 6)
  star(c, 222, 332, 6, '#ffffc6')
  path(c, 'M221 340Q248 380 260 450', null, '#ef965d', 2.5)
  for (const [x,y] of [[233,356],[242,377],[249,398]])pommel(c,x,y,3.5)
}
function book(c, phase) {
  const k = smooth(phase)
  // The cuff peeks out beneath the fore edge. The palm runs behind the cover.
  path(c, 'M274 365Q300 400 341 398Q362 394 382 379L403 385Q386 409 362 416Q330 426 304 415Z', wash(c,374,415,'#ed925b','#9e4045','#652337'), '#43142a', 2)
  path(c, 'M368 391Q369 402 386 404L405 387Q396 375 383 377Z', wash(c,381,403,'#ffb472','#bf4f40','#943645'), '#652436', 1.6)
  for (let j = 0; j < 4; j++) {
    path(c,'M'+(371 + j * 3)+' '+(390 - j * 2)+'q5 9 14 10',null,'#ffce7fa8',1.6)
  }
  path(c,'M367 363L388 348Q408 339 410 359Q416 384 393 393Q377 391 367 363Z',blush,chin,1.6)
  c.save()
  c.translate(318, 411)
  c.rotate((1 - k) * -.04)
  // A dark green cloth cover with the Moth stamped in gold leaf.
  path(c, 'M-94 -99Q-44 -104 -2 -77Q38 -113 81 -112L84 -26Q48 -18 9 7L0 9Q-43 -12 -90 -18Z', '#26182b', '#1f1825', 3)
  const pages = 'M-87 -107Q-49 -112 0 -79Q32 -113 75 -119L78 -42L0 3L-83 -30Z'
  path(c, pages, wash(c, -117, -69, '#fff1bc', '#e5ad72', '#f3ca84'), '#673d2e', 1.5)
  crop(c, pages)
  for (let j = 0; j < 3; j++) {
    path(c, 'M-89 '+(-104 + j * 2.5)+'Q-38 -99 0 -76Q39 -104 78 '+(-116 + j * 1.8), null, '#a76436', .85)
  }
  c.restore()
  // The free edge bows towards the reader as the page turns.
  const rise = Math.sin(k * Math.PI)
  const x = 74 - 161 * k, y = -115 - 24 * rise + 8 * k
  const arc = 'M0 -78Q'+(x * .75 + 12 * rise)+' '+(y - 4)+' '+x+' '+y+'q'+(-17 * rise)+' 39 4 65L0 -10Z'
  path(c, arc, wash(c, -145, -68, '#fff5ca','#ffe6a2','#be794b'), '#de9b51', 1.1)
  if (rise > .08) {
    crop(c, arc)
    path(c,'M'+(x-2)+' '+y+'q'+(-17*rise)+' 40 1 62',null,'#fff5c3',3)
    c.restore()
  }
  const front = 'M-94 -98Q-47 -96 -5 -73L1 6Q-39 -17 -89 -21Z'
  path(c, front, across(c, -91, -7, '#13243b', '#23616a', '#174353', '#0f2432'), '#32182a', 2)
  path(c, 'M-87 -92Q-46 -90 -12 -71L-6 -4Q-40 -24 -83 -28Z', null, '#ecac5b', 1.7)
  path(c, 'M5 -73Q34 -97 80 -111L83 -28Q49 -20 8 5Z', wash(c,-106,0,'#418580','#1e5863','#293048'), '#2a1d31', 2.2)
  path(c, 'M11 -70Q37 -91 75 -102L77 -33Q48 -24 14 -5Z', null, '#f1b86a', 2.1)
  path(c, 'M-6 -74Q-2 -81 6 -74L10 6Q3 11 0 7Z', '#122537', '#4c2731', 1.4)
  for (const y of [-68,-64,-13,-9]) line(c,honey,1.7,[y/14,y,8+y/14,y-.3])
  path(c, 'M-68 -48Q-54 -42 -27 -40L-38 -32L-59 -35ZM-56 -51L-50 -71L-48 -48ZM-47 -70L-32 -46L-45 -48Z', '#ffcb74')
  star(c,-32,-62,7,'#ffda7b')
  star(c,43,-50,13,'#f5c372')
  path(c, 'M4 6L8 25L14 19L19 24L11 3Z', '#c6423d', '#702638')
  halo(c, -75,-33,37,'23,15,35',.49)
  halo(c, 72,-41,25,'21,23,32',.5)
  c.restore()
}
function embroider(c, x, y, a, col) {
  c.save()
  c.translate(x,y)
  c.rotate(a)
  for (let j = -3; j <= 3; j++) {
    path(c, 'M'+(j * 5)+' 0l-2 6l5 6l-3 8l5 5', null,col,1.6)
  }
  c.restore()
}
function readingArms(c) {
  const skin = wash(c,356,406,'#ffe39b','#f7af75','#ce6152')
  // The far thumb is behind the leaf. Fingers wrap from the board's edge.
  const edge = wash(c,339,388,'#ffe29e', '#ffbc7b','#dd7c56')
  path(c,'M402 344Q390 337 382 342Q377 346 383 350Q373 351 375 357Q375 359 379 360Q373 361 373 365Q374 370 379 370Q374 372 376 376Q378 379 388 378Q393 379 395 384Q399 388 407 382Q414 375 411 362Q410 351 402 344Z',edge,chin,1.75)
  path(c,'M383 350Q402 347 404 357M379 360Q399 357 403 366M379 370Q399 368 399 376',null,'#994338',1.55)
  for(const [x,y] of [[387,345],[382,355],[380,365],[382,374]]) {
    oval(c,'#df876b',x,y,4.2,2.6,-.08)
    oval(c,'#ffe0a7',x-.6,y-.6,3.8,2,-.08)
    line(c,'#a64a3d90',.8,[x+8,y-2,x+7,y+1])
  }
  path(c, 'M157 316Q119 305 109 338C98 376 109 426 134 437Q151 449 176 436L226 403L208 367Q171 368 162 380Q182 337 157 316Z',
    wash(c, 316, 445, '#ec8962', '#bf4749', '#85334a', '#4c1d38'), '#461c35', 2.5)
  path(c, 'M116 346Q129 313 154 319M164 379Q150 389 151 403Q165 385 205 380M113 382Q119 418 146 422', null, '#ffb36a88', 2.5)
  path(c, 'M137 350Q166 359 157 387Q152 382 137 350M122 390Q127 421 148 420Q128 415 122 390', '#73203980')
  for (let j = 0; j < 5; j++) embroider(c, 144 + j * 12,421 - j * 7,-2.1,'#ffbd8054')
  // June holds the bottom corner with four relaxed fingers, thumb inside.
  path(c, 'M200 380Q210 374 215 363Q217 352 224 349Q227 347 228 351L229 366L249 379L241 398L216 402Z', skin, chin, 1.7)
  path(c, 'M207 375Q214 366 224 361Q235 353 243 348Q252 343 263 343Q272 345 266 351Q261 355 249 356Q270 356 275 361Q280 367 274 370Q279 375 273 379Q271 380 268 381Q273 387 264 391Q260 392 256 391Q257 396 250 398Q240 400 230 396L212 393Z', skin,chin,1.8)
  path(c,'M248 356Q242 358 238 362M274 370Q267 367 250 368M269 381Q260 378 248 378M256 391Q248 387 241 387',null,'#98433d',1.45)
  path(c,'M227 366L225 369M237 370L235 373M235 377L233 380M247 359L246 362M254 351L253 349M255 374L254 371',null,'#b7584496',1)
  for(const [x,y,a] of [[263,348,-.3],[271,363,.23],[269,374,.15],[264,385,.3]])oval(c,'#ffdaa0',x,y,3.6,1.75,a)
  path(c,'M247 378Q249 382 244 387',null,'#9b502e',5)
  path(c,'M246 378Q248 382 243 387',null,'#ffdc76',3)
  oval(c,'#fcf1c1',246,380,2.7)
  path(c, 'M187 365Q219 354 234 397L213 413Q204 384 185 381Z', wash(c,362,410,'#eea564','#c34f45','#793049'), '#602136',1.7)
  for(let i=0;i<5;i++) path(c,'M'+(188+i*4)+' '+(379-i*2)+'q18 2 25 31',null,'#ffcf8b75',1.3)
}
function listeningArms(c) {
  const shade = wash(c,305,444,'#86c699','#429687','#235971','#20263f')
  // Bea is listening with her jaw cupped in one hand.
  path(c, 'M242 312Q231 307 224 293Q218 283 221 279Q224 276 229 283L239 292Q229 266 238 265L247 277L245 259Q244 253 250 255Q253 255 257 266L261 280Q267 266 270 271Q276 277 279 295L281 328L246 340Z',
    across(c,220,278,'#dc7455','#ffb675','#ffdfa0'), chin,1.7)
  path(c,'M238 292L247 305M245 275Q245 283 252 290M260 278L263 295M251 268L249 264',null,'#b05541',1.45)
  path(c, 'M244 325Q254 342 278 322Q313 340 327 387Q340 415 316 426Q279 437 263 402Q245 369 244 325Z', shade, '#132436',2.2)
  path(c, 'M254 357Q264 392 303 411Q275 400 254 357M264 352L317 377L281 357L315 362Z', '#193b505e')
  path(c,'M269 333Q299 344 318 384M258 354Q266 361 278 362',null,'#ffd89198',2.4)
  path(c, 'M234 312Q258 316 281 301L292 330Q275 349 238 345Z', wash(c,301,347,'#a2cda4','#519f8e','#346276'), '#2b3850',1.7)
  for(let i=0;i<9;i++)line(c,'#ffda907c',1.65,[240+i*5,317-i*1.2,244+i*5.6,343-i*.97])
  path(c, 'M162 317Q127 304 110 340C88 390 112 448 153 449L234 439L232 398Q179 391 168 385Q182 343 162 317Z', shade, '#142239',2.3)
  path(c, 'M115 350Q134 308 158 325M170 387Q192 392 225 397M118 394Q125 416 163 417',null,'#ffd6818c',2.1)
  path(c,'M163 381Q152 390 149 412Q153 395 176 393M174 433Q137 433 126 418L138 437Z','#17173369')
  for(let i=0;i<5;i++)embroider(c,147+i*14,433-i*.7,-2.9,'#f6dc9755')
  path(c, 'M220 405Q248 396 268 397Q287 395 310 404L324 410Q330 417 321 419L309 415Q318 423 310 427Q319 435 308 438L289 433Q292 442 278 438Q259 432 248 431L215 432Z', wash(c,396,438,'#ffe097','#e68b5c','#bb574b'),chin,1.9)
  path(c,'M309 415L288 406M310 427L283 414M290 433L269 421M299 417L298 420',null,'#a34a3a',1.4)
  line(c,honey,3.4,[286,423,282,430])
  oval(c,'#ffef9c',285,425,2.2)
  path(c,'M208 392Q225 397 242 396Q237 416 245 443L208 447Q199 426 208 392Z',shade,'#19314a',1.6)
  for(let j=0;j<6;j++)path(c,'M'+(211+j*5)+' 401q-4 22 1 38',null,'#ffdf9386',1.6)
}

function kitten(c, time, settle) {
  if (!settle) return
  const t = time * 1.21
  c.save()
  c.globalAlpha *= smooth(settle * 3)
  c.translate(600 - (1 - settle) * 112, 632)
  const fur = '#0b1321'
  oval(c,'#140e25ba',0,0,99,12)
  halo(c,4,-28,128,'255,145,44',.49,.6)
  c.save()
  c.scale(1, .99 + .02 * Math.sin(t * 1.9))
  path(c,'M-55 -8C-73 -18 -51 -51 -24 -57C5 -66 57 -54 66 -29Q80 -2 43 1H-35Z',wash(c,-62,0,'#664453','#201c35',fur), '#0c1022',2.3)
  path(c,'M-46 -47Q-9 -74 34 -48Q48 -43 59 -37',null,'#f09756',1.6)
  path(c,'M-25 -18Q-10 -47 29 -41Q62 -33 45 -9Q35 -2 28 -5',null,'#3f2944',3)
  const tail = Math.sin(time * 2) * (1 - settle)
  path(c,'M37 -42Q96 -10 47 2Q20 10 -16 '+(1-tail*8),null,fur,13)
  path(c,'M50 -35Q81 -10 40 -3Q29 -1 21 -1',null,'#644055',1.9)
  const paws = wash(c,-11,2,'#ffe6a4','#ffedbc','#bf8873')
  path(c,'M-71 -2Q-73 -10 -62 -11Q-42 -12 -42 -3Q-45 4 -64 1Q-68 2 -71 -2ZM-38 0Q-44 -7 -29 -10Q-15 -14 -11 -6Q-6 1 -21 2Q-33 3 -38 0Z',paws,fur,1.8)
  path(c,'M-64 0L-63 -4M-59 0L-58 -4M-33 0L-32 -4M-28 1L-27 -4',null,'#9a5f54',1.15)
  c.restore()
  c.translate(-40, -34 - 26 * (1 - settle))
  c.rotate(-.23 * settle + .07 * Math.sin(t))
  path(c,'M-29 -2L-27 -36L-8 -20Q2 -23 11 -18L27 -31L28 -4Q35 18 4 23Q-29 24 -29 -2Z', fur, '#442140',2)
  path(c,'M-28 -2L-26 -34L-9 -20M7 -18L26 -30L27 -5',null,peach,1.75)
  shape(c,'#b95150',[-24,-14,-23,-27,-15,-17])
  shape(c,'#b95150',[17,-16,23,-24,23,-9])
  for(const s of [-1,1]) {
    const x = s * 12
    const sleep = smooth((settle - .75) * 5)
    if (sleep < 1) oval(c,honey,x,0,3,5 * (1 - sleep))
    if (sleep > 0) path(c,'M'+(x-5)+' 0q5 '+(6 * sleep)+' 10 0',null,'#ffda89',1.7)
    for(let j=0;j<3;j++) line(c,'#ffd5ab',.9,[s*11,9+j*2,s*37,7+j*6])
  }
  shape(c,'#ff8874',[-4,7,0,10,4,7,0,6])
  path(c,'M-5 12Q-2 14 0 10Q2 13 5 12',null,'#f6c293',.94)
  path(c,'M12 19L21 24L31 20L30 32L20 28L11 32Z','#3c9fcb','#0b1428',1.4)
  oval(c,'#88dfff',21,26,3)
  c.restore()
}
function paintRoom(bea, density) {
  const r = random(bea ? 1996 : 1997)
  const scene = paper(600,680,density)
  walls(scene,r,bea)
  cabinet(scene,bea)
  readingLight(scene,bea)
  bedstead(scene,bea)
  nightdress(scene,bea)
  patchwork(scene,bea)
  const portrait = paper(210, 194, density)
  portrait.translate(123,114)
  head(portrait,bea)
  const hands = paper(335,225,density)
  hands.translate(-90,-238)
  if (bea) listeningArms(hands)
  else readingArms(hands)
  return (c, time, gain, pulse, read) => {
    c.save()
    if (bea) {
      c.translate(1200, 0)
      c.scale(-1, 1)
    }
    c.beginPath()
    c.rect(0,0,600,680)
    c.clip()
    print(c,scene,0,0,600,680)
    const opacity = c.globalAlpha
    const breath = Math.sin(time * (bea ? 1.9 : 1.62))
    const nod = bea ? -.03 + .12 * read + .015 * breath : .077 + .094 * read + .02 * Math.sin(time * .76)
    c.save()
    c.translate((bea ? 218 : 211) + pulse * 1.2, (bea ? 227 : 231) + breath * 1.3 + read * 3 - pulse * 4)
    c.rotate(nod)
    print(c,portrait,-123,-114,210,194)
    expression(c, bea, time, bea ? .24 + .42 * pulse : read * (.58 + .35 * Math.sin(time * 3)), read)
    c.restore()
    if (!bea)book(c,read)
    print(c,hands,90,238,335,225)
    rect(c, across(c, 0,600,'#070d2b21','#13264500','#080f241a'),0,0,600,680)
    rect(c, wash(c, 520,680,'#0a0f2900','#0a1125a0'),0,520,600,160)
    rect(c, '#051635' + Math.round((1 - gain) * 149).toString(16).padStart(2,'0'),0,0,600,680)
    halo(c, 490,244,199,'255,146,32',.37 * gain)
    halo(c, 490,251,93,'255,244,172',(.55 + .028 * Math.cos(time * 2.6)) * gain,.81)
    halo(c, 323,305,166,'255,178,78',.15 * gain)
    halo(c, 485,409,109,'255,170,58',.17 * gain,.3)
    halo(c, 485,247,70,'255,241,159',(.26 + .14 * pulse) * gain,.86)
    rect(c, across(c, 0,169,'#050e295c','#0c123a0f','#040b2100'),0,0,169,680)
    halo(c, 593,347,247,'255,157,52',.19 * gain + .42 * pulse,1.52)
    if(bea) {
      for(let j=0;j<3;j++){
        const f = mod(time * .27 + j / 3, 1)
        c.globalAlpha *= .37 * Math.sin(Math.PI*f)
        const x = 539 + Math.sin(time * 1.3+j) * 4
        path(c,'M'+x+' '+(379 - f*43)+'q-9 -8 -2 -15t1 -15',null,'#fff5cd',2.2)
        c.globalAlpha = opacity
      }
    }
    for(let j=0;j<32;j++){
      const y = mod(j * 83 - time * 4,420)
      const x = 340 + j * 82 % 240 + Math.sin(j * 4 + time * .53) * 7
      c.globalAlpha = opacity * (.24 + .18 * Math.sin(j * 3 + time * 1.4)) * gain
      oval(c,honey,x,y,j % 4 ? .68 : 1.3)
    }
    c.restore()
  }
}

export function bedrooms(density = 1, folded = false) {
  // Fold vertically on phones. Fig rests on the fold as the book opens.
  density = Math.round(clamp(density,.5,2) * 40) / 40
  const leftPage = paintRoom(false,density)
  const rightPage = paintRoom(true,density)
  const flecks = grain()
  const height = folded ? 500 : 680
  const width = folded ? 600 : 1200
  return (c, { time = 0, left = 1, right = 1, knock = 0, read = 0, cat = 0 } = {}) => {
    const pulse = clamp(Math.abs(knock))
    c.save()
    c.lineJoin = c.lineCap = 'round'
    c.beginPath()
    c.rect(0,0,width,folded ? 2*height : height)
    c.clip()
    leftPage(c,time,clamp(left),knock < 0 ? pulse : 0,clamp(read))
    c.save()
    if (folded) c.translate(-600,height)
    rightPage(c,time,clamp(right),knock > 0 ? pulse : 0,clamp(read))
    c.restore()
    c.save()
    if (folded) {
      rect(c,wash(c,height-47,height+34,'#0e0e3200','#341a24b0','#180e3500'),0,height-47,600,81)
      c.translate(600,height-600)
      c.rotate(Math.PI/2)
    }
    halo(c,600,311,50,'255,180,68',.46 + .42 * pulse,9.4)
    rect(c,across(c,594,606,'#ed853d00','#fdd17c','#ffe999','#fdd17c','#ed853d00'),594,0,12,602)
    for(let j=0;j<10;j++) {
      const f = mod(j/10-time*.012,1)
      star(c,600,20+f*535,2.9 + 3 * Math.sin(f*17)**2,'#fffadc')
    }
    if (pulse) {
      c.globalAlpha *= pulse
      for(let i=0;i<3;i++)ring(c,600,folded?300:331,47+i*37,47+i*37,'#ffde84a6',2-i*.35)
      lamp(c,600,folded?300:331,9)
    }
    c.restore()
    c.save()
    if (folded) c.translate(-300,height-632)
    kitten(c,time,smooth(cat))
    c.restore()
    rect(c,c.createPattern(flecks,'repeat'),0,0,width,folded?height*2:height)
    c.restore()
  }
}
