import { halo, honey, ink, line, paper, random, rect, oval, star, wash } from './ink.js'
import { paintPort, port } from './islands.js'
import { renderer } from './scene.js'
import { count, letters } from './voyage.js'

// Fig's extra piece of mail is drawn from the 25 star lights in the game.
const chart = [
  [24, 95], [30, 73], [30, 23], [54, 33], [69, 45],
  [94, 39], [114, 39], [136, 43], [171, 16], [174, 53],
  [172, 71], [182, 98], [159, 119], [128, 134], [97, 140],
  [66, 133], [43, 117], [62, 84], [134, 80], [101, 96],
  [20, 89], [7, 98], [18, 111], [188, 88], [196, 103]
]
function fig(c, x, y, scale) {
  c.save()
  c.translate(x, y)
  c.scale(scale, scale)
  const route = ids => line(c, '#fff1b8bd', 1.4, ids.flatMap(i => chart[i]))
  route([...Array(17).keys(), 0])
  route([20, 21, 22])
  route([23, 24])
  route([17, 19, 18])
  for (const [i, [px, py]] of chart.entries()) {
    halo(c, px, py, 14, '255,205,104', .53)
    star(c, px, py, i === 17 || i === 18 ? 9 : 4.6, i === 19 ? honey : '#fffae3')
  }
  c.restore()
}

export const bonus = {
  port: 'Fig’s sky', colour: '#345278',
  text: 'I have been counting too. I thought there were twenty-six, but one of them was the brass button on your coat.',
  sign: 'Fig, first mate',
  reply: 'On the back there’s a small, floury paw print.'
}

export function stamp(canvas, id) {
  const c = canvas.getContext('2d')
  const letter = letters[id] ?? bonus
  c.save()
  c.scale(canvas.width / 200, canvas.height / 236)
  rect(c, '#fff9e5', 0, 0, 200, 236)
  c.globalCompositeOperation = 'destination-out'
  for (let i = 4; i < 236; i += 12) {
    oval(c, ink, 0, i, 4)
    oval(c, ink, 200, i, 4)
    if (i < 200) {
      oval(c, ink, i, 0, 4)
      oval(c, ink, i, 236, 4)
    }
  }
  c.globalCompositeOperation = 'source-over'
  rect(c, letter.colour, 11, 11, 178, 214)
  rect(c, wash(c, 17, 191, letter.colour, '#fcbb7c'), 16, 16, 168, 174)
  c.save()
  c.beginPath()
  c.rect(16, 16, 168, 174)
  c.clip()
  oval(c, '#ffefb4', 56, 85, 24)
  star(c, 148, 51, 9, honey)
  star(c, 85, 39, 6, honey)
  if (letter === bonus) {
    rect(c, wash(c, 17, 191, '#081a3c', '#13536b'), 16, 16, 168, 174)
    fig(c, 19, 42, .8)
  } else {
    port(c, paintPort(id + 1, .6), id + 1, 102, 177, .326, .33, 0)
    rect(c, ink, 15, 177, 170, 13)
  }
  c.restore()
  c.fillStyle = '#fff4d3'
  c.textAlign = 'center'
  c.font = 'bold 15px Georgia, serif'
  c.fillText(letter.port.toUpperCase(), 100, 213, 163)
  c.font = 'bold 24px Georgia, serif'
  c.fillText('0' + (id + 1), 37, 45)
  c.restore()
}

// A trace of the baker's flour is left beside Fig's stamp.
function paw(c) {
  const powder = random(17)
  c.save()
  c.translate(1442, 914)
  c.rotate(.31)
  for (const [x, y, rx, ry, angle] of [
    [-35, -17, 9, 13, -.56], [-14, -35, 10, 15, -.17],
    [13, -36, 9, 14, .2], [33, -17, 9, 13, .58],
    [0, 5, 18, 19, 0], [-15, 13, 14, 12, -.4], [15, 13, 14, 12, .4]
  ]) {
    c.save()
    c.translate(x, y)
    c.rotate(angle)
    oval(c, '#ffedc332', 0, 0, rx, ry)
    for (let i = 0; i < 460; i++) {
      const a = powder(0, Math.PI * 2)
      const r = Math.sqrt(powder()) * (i % 13 ? 1 : 1.68)
      oval(c, '#fff3d68a', rx * Math.cos(a) * r, ry * Math.sin(a) * r, powder(.4, 1.34))
    }
    c.restore()
  }
  c.restore()
}

// The souvenir is a fresh print of the actual port with the player's star tally.
// It contains no account, date, dashboard state or external artwork.
export function postcard(id, mask) {
  const c = paper(1800, 1200), art = paper(1700, 1000)
  const scene = renderer(art.canvas)
  scene.resize(1700, 1000, 1)
  const subject = letters[id] ?? bonus
  if (subject === bonus) {
    scene.draw({ position: 3.48, time: 8, depth: .62, speed: 1, title: true, received: 5 })
    fig(art, 823, 16, 1.86)
  } else {
    scene.draw({ position: id + 1, time: 4, depth: .63, speed: 0, title: true, delivered: 5, print: true })
  }
  rect(c, '#f8eac9', 0, 0, 1800, 1200)
  c.drawImage(art.canvas, 50, 50)
  if (subject === bonus) paw(c)
  c.save()
  c.translate(142, 306)
  c.rotate(-.086)
  c.fillStyle = honey
  c.font = 'italic 56px Georgia, serif'
  c.fillText(subject === bonus ? 'A map of' : 'Greetings from', 24, -84)
  c.fillStyle = '#fff2d3'
  c.font = 'italic bold 109px Georgia, serif'
  c.fillText(subject.port, 0, 30, 726)
  c.restore()
  const square = paper(200, 236)
  stamp(square.canvas, id)
  c.save()
  c.translate(1552, 780)
  c.rotate(.11)
  c.shadowColor = '#04152f99'
  c.shadowBlur = 13
  c.drawImage(square.canvas, 0, 0, 160, 189)
  c.restore()
  c.fillStyle = ink
  c.font = 'italic bold 54px Georgia, serif'
  c.fillText('Night Mail', 63, 1141)
  c.textAlign = 'right'
  c.font = 'bold 24px Georgia, serif'
  c.fillText('THE LANTERN ISLES     /     0' + (id + 1), 1739, 1134)
  for (let i = 0; i < 5; i++) star(c, 806 + i * 47, 1126, 21, i < count(mask) ? subject.colour : '#ccb997')
  return c.canvas
}
