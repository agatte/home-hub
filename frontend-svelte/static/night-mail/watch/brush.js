import { paper, path, random, wash } from '../ink.js'

export function glaze(c, x, y, u, v, ...stops) {
  const g = c.createLinearGradient(x, y, u, v)
  stops.forEach((s, i) => g.addColorStop(i / (stops.length - 1), s))
  return g
}

export function plate(density, x, y, w, h, draw) {
  const c = paper(w, h, density)
  c.translate(-x, -y)
  draw(c)
  return target => target.drawImage(c.canvas, x, y, w, h)
}

export function clip(c, d) {
  c.save()
  c.clip(new Path2D(d))
}

// A pointed brush. Tufts follow the curve of the shoulder, haunch and cheek.
export function stroke(c, x, y, dx, dy, width, arch, col) {
  const len = Math.hypot(dx, dy) || 1
  const nx = -dy / len, ny = dx / len
  const mx = x + dx * .45, my = y + dy * .45
  c.fillStyle = col
  c.beginPath()
  c.moveTo(x, y)
  c.quadraticCurveTo(mx + nx * (arch + width), my + ny * (arch + width), x + dx, y + dy)
  c.quadraticCurveTo(mx + nx * (arch - width), my + ny * (arch - width), x, y)
  c.fill()
}

export function fur(c, r, n, fill, x, y, w, h, angle, curve = 0) {
  for (let i = 0; i < n; i++) {
    const u = r(), v = r()
    const a = angle + (u - .5) * curve + r(-.24, .24)
    const l = r(4, 19)
    const ox = x + u * w, oy = y + v * h
    const dx = l * Math.cos(a), dy = l * Math.sin(a)
    stroke(c, ox, oy, dx, dy, r(.41, 1.65), l * -.11, fill)
    if (i % 5 === 0) stroke(c, ox + 1.3, oy + 1.3, dx * .81, dy * .83, .77, -1, fill)
  }
}

// The ruff starts behind the cheeks. Layer short dark tufts below the
// chin and leave a few long cream strands over the front of the chest.
export function ruff(c) {
  const r=random(349)
  path(c,'M-80 36Q-99 83 -84 123L-90 120L-63 151L-68 149L-39 167L-40 163L-6 182L24 171L29 175L55 155L57 160L78 134L79 140Q94 112 86 73L75 30Z',
    wash(c,54,179,'#352b2e','#4a3c3b','#958372','#665d58','#342c31'))
  for(let layer=0;layer<3;layer++){
    for(let i=0;i<320;i++){
      const x=r(-1,1),v=Math.abs(x)
      const length=r(14,52)-8*v
      const colors=layer===2?['#f9ead0','#cbbba7','#ece0c2','#a39b90','#695b53']:
        layer===1?['#666061','#a69381','#e9dac0','#837368','#2d282d']:
        ['#a29581','#3d3839','#796d5f','#c9bdaa','#393338']
      const y=128-layer*21-36*v*v+r(-13,9)
      const hue=colors[Math.floor(r(0,colors.length))]
      stroke(c,x*(78-layer*5),y,17*x+r(-8,11),length,r(1,8),-6*x,hue+'bb')
      stroke(c,x*(78-layer*5),y,19*x+r(-7,7),length+10,r(.4,1.5),-5*x,hue)
    }
  }
}
