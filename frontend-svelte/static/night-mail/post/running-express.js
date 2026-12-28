import { line, oval, paper } from '../ink.js'
import { express } from './express.js'

// Scale is cache density only. Transform the caller's canvas, then supply
// cumulative rightward distance in the train's own 2080 by 285 coordinate space.
export function runningExpress(scale = 1) {
  const density = Math.max(.4, Math.min(2, scale))
  const body = paper(2080, 285, density)
  const wheel = paper(120, 120, 1.5)
  express(body, 'body')
  express(wheel, 'wheel')

  // Trim the tire from the spinning insert. Its two-unit lip tucks under the rim.
  wheel.globalCompositeOperation = 'destination-in'
  oval(wheel, '#000', 60, 60, 51)
  const groups = [
    [29, 83, 147, 387, 451, 613, 677, 917, 981],
    [26, 1129, 1187, 1268, 1326],
    [37, 1871, 1951],
    [60, 1471, 1603, 1735]
  ]
  return (c, distance = 0) => {
    c.save()
    c.lineJoin = c.lineCap = 'round'
    for (const row of groups) {
      const r = row[0], phase = distance / r
      const a = Math.cos(phase), b = Math.sin(phase)
      for (let i = 1; i < row.length; i++) {
        c.save()
        c.transform(a, b, -b, a, row[i], 279-r)
        c.drawImage(wheel.canvas, -r, -r, 2*r, 2*r)
        c.restore()
      }
    }
    c.drawImage(body.canvas, 0, 0, body.canvas.width/density, body.canvas.height/density)
    gear(c, distance / 60)
    c.restore()
  }
}

function gear(c, angle) {
  const black = '#080e1f', gold = '#f1b75d', cream = '#fff3c0'
  const pen = (ink, width, ...points) => line(c, ink, width, points)
  const u = Math.cos(angle), v = Math.sin(angle)
  const x = 1603 + 20*(u-v), y = 219 + 20*(u+v)
  // Fixed-length main rod, constrained to the piston's line of travel.
  // The poster starts at crank (1623,239) and slider (1806,217).
  const slide = x + Math.sqrt(183*183 + 22*22 - (217-y)**2)
  function pin(at) {
    oval(c, black, at, y, 12)
    oval(c, gold, at, y, 8)
    oval(c, '#29354a', at, y, 4)
    oval(c, cream, at+5*u, y+5*v, 1.8)
  }
  pen(black, 17, x-132, y, x+132, y)
  pen('#a5c3cf', 9, x-132, y, x+132, y)
  pen(cream, 1.5, x-129, y-3, x+128, y-3)
  pin(x-132)
  pin(x+132)
  pen(black, 15, x, y, slide, 217, 1849, 217)
  pen('#c69268', 9, x, y, slide, 217, 1849, 217)
  pen(cream, 2, x, y-4, slide, 213, 1849, 213)
  oval(c, black, slide, 217, 8)
  oval(c, gold, slide, 217, 5)
  oval(c, cream, slide-1, 215, 2)
  pin(x)
}
