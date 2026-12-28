import { lerp, paper, rect, smooth, wash } from './ink.js'
import { clouds, foreground, forest, grain, heavens, moon, nearBank, palette, ridge, sea, sky, water, weather } from './sky.js'
import { paintPort, port } from './islands.js'
import { launch, paintBoat } from './launch.js'
import { encounter } from './channel.js'

const DISTANCE = 3920

// After the last letter the launch can sail indefinitely. As the boat rests
// at the lighthouse, dawn rolls into dusk. Keep the scenery moving forward.
export function driftView(clock) {
  const cycle = 5.28
  const lap = Math.floor(clock / cycle)
  const p = clock - lap * cycle
  const position = Math.min(5, p)
  return {
    position, lap, twilight: smooth((p - 5) / .28),
    speed: .56 * smooth(Math.min(position, 5 - position) * 12)
  }
}

// One coordinate system for touch, hull, collectible lights and scenery.
export function frame(width, position, twilight = 0) {
  const w = width
  // Match the CSS switch between a left-hand title and a stacked cover.
  // In the stacked layout the sky above the beacon is reserved for type.
  const portrait = w <= 800 ? 1 : 0
  const size = lerp(1, .64, portrait)
  const atPort = 1 - smooth(Math.min(position % 1, 1 - position % 1) * 8)
  const island = lerp(w * .756, w * .723, portrait)
  const boatX = w * (lerp(.295, .244, portrait) + atPort * lerp(.104, .112, portrait))
  const moonX = w * lerp(.563, .205, portrait) - (1 - twilight) * Math.sin(position * 2.4) * w * lerp(.16, .091, portrait)
  const moonY = lerp(165, 319, portrait) + (1 - twilight) * (Math.sin(position * 1.69) * 24 + smooth(position - 4) * 132)
  return { w, portrait, boatX, size, island, moonX, moonY }
}

export function renderer(canvas) {
  const c = canvas.getContext('2d', { alpha: false })
  if (!c) throw new Error('Canvas unavailable')
  const plates = {
    heavens: heavens(), ridges: [ridge(0), ridge(1), ridge(2)],
    forest: forest(), clouds: clouds(), moon: moon(), bank: nearBank(),
    boat: paintBoat(1.8)
  }
  const texture = c.createPattern(grain(), 'repeat')
  const ports = new Map()
  let w, skyLayer, ratio
  function resize(width, height, dpr, quality = 1) {
    // Cap the pixel budget on high density displays and phones.
    const scale = Math.min(dpr, Math.sqrt(2080000 / (width * height)), 1600 / height) * Math.sqrt(quality)
    canvas.width = Math.max(1, Math.round(width * scale))
    canvas.height = Math.max(1, Math.round(height * scale))
    w = 800 * width / height
    ratio = canvas.height / 800
    c.setTransform(canvas.width / w, 0, 0, ratio, 0, 0)
    c.lineJoin = c.lineCap = 'round'
    skyLayer = paper(w, sea + 12, ratio)
  }

  function draw({ position, time: t, speed, depth, lean = 0, title = false, delivered = 0, received = Math.floor(position), lap = 0, twilight = 0, print = false }, waterItems) {
    const distance = position * DISTANCE
    const travel = distance + lap * 5 * DISTANCE
    const layout = frame(w, position, twilight)
    if (print) layout.moonX = w * .568
    const { size, moonX, moonY, boatX, island } = layout
    const light = []
    const view = skyLayer
    sky(view, plates, w, t, travel, position, palette(position, twilight), moonX, moonY, twilight)
    weather(view, w, t, travel, position)
    const leg = Math.floor(position)
    if (leg !== 0) encounter(view, w, t, leg, position % 1, sea)
    const visible = []
    for (let i = 0; i <= 5; i++) {
      const x = island + i * DISTANCE - distance
      if (x < -800 || x > w + 800) continue
      const islandId = i === 0 && lap > 0 ? 5 : i
      if (!ports.has(islandId)) ports.set(islandId, paintPort(islandId, 1.45))
      visible.push(islandId)
      port(view, ports.get(islandId), islandId, x, sea, size, t, position === i ? delivered : 0)
      for (const [dx, r, n] of [[-185, .8, 100], [-44, .68, 137], [62, .92, 202], [142, .69, 109], [211, .47, 124]]) {
        light.push([x + dx * size, r * size, n, .72])
      }
      light.push([x - [395, 402, 415, 386, 393, 395][i] * size, .54 * size, 120, .9])
    }
    for (const id of ports.keys()) if (!visible.includes(id)) ports.delete(id)
    c.drawImage(view.canvas, 0, 0, view.canvas.width / ratio, view.canvas.height / ratio)
    water(c, w, t, travel, position, moonX, light, view.canvas, twilight)
    if (leg === 0) encounter(c, w, t, leg, position % 1, sea)
    const boatScale = size * (.85 + .3 * depth)
    const boatY = 548 + depth * 149
    if (waterItems) waterItems(c, layout, boatY)
    launch(c, plates.boat, boatX, boatY, boatScale, t, speed, lean, received)
    foreground(c, plates.bank, w, t, distance)
    // A very light printed texture and a darker outside edge for the controls.
    c.fillStyle = texture
    c.fillRect(0, 0, w, 800)
    rect(c, wash(c, 0, 126, '#02092080', '#060c2100'), 0, 0, w, 126)
    rect(c, wash(c, 709, 800, '#030d1d00', '#0211239c'), 0, 709, w, 91)
    if (title) {
      const g = c.createLinearGradient(0, 0, w * .547, 0)
      g.addColorStop(0, '#06122e8f')
      g.addColorStop(.65, '#09153166')
      g.addColorStop(1, '#08162c00')
      const shade = lerp(.87, 0, layout.portrait)
      c.globalAlpha = shade
      rect(c, g, 0, 0, w * .547, 800)
      c.globalAlpha = 1
    }
  }
  return { resize, draw }
}
