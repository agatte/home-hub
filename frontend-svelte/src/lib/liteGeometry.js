// Sensor-relative millimetres. Never infer occupancy from the preview.
function turn([x, y], [a, b], [u, v]) {
  return (a - x) * (v - y) - (b - y) * (u - x)
}

function between([x, y], [a, b], [u, v]) {
  return (u - x) * (u - a) <= 0 && (v - y) * (v - b) <= 0
}

function intersects(a, b, c, d) {
  const u = turn(a, b, c), v = turn(a, b, d)
  const w = turn(c, d, a), z = turn(c, d, b)
  return (!u && between(a, b, c)) || (!v && between(a, b, d)) ||
    (!w && between(c, d, a)) || (!z && between(c, d, b)) || (u * v < 0 && w * z < 0)
}

export function polygonError(points) {
  if (!Array.isArray(points) || points.length < 3) return 'Add at least three corners.'
  const n = points.length
  if (n > 20) return 'Use up to 20 corners.'
  if (!points.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isInteger) &&
    Math.abs(p[0]) <= 6000 && p[1] >= 0 && p[1] <= 6000)) return 'Keep corners inside the map.'
  if (new Set(points.map(p => p.join(':'))).size !== n) return 'Separate overlapping corners.'
  for (let i = 0; i < n; i++) {
    const a = points[i], b = points[(i + 1) % n], c = points[(i + 2) % n]
    if (!turn(a, b, c) && !between(a, c, b)) return 'Move the corner that doubles back.'
    for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue
      if (intersects(a, b, points[j], points[(j + 1) % n])) return 'Move corners so the edges do not cross.'
    }
  }
  return ''
}

export function onEdge(points, x, y) {
  return points.some((a, i) => {
    const b = points[(i + 1) % points.length]
    return !turn(a, b, [x, y]) && between(a, b, [x, y])
  })
}

export function containsPoint(points, x, y) {
  if (polygonError(points)) return false
  let inside = false
  for (let i = 0; i < points.length; i++) {
    const a = points[i], b = points[(i + 1) % points.length]
    const side = turn(a, b, [x, y])
    if (!side && between(a, b, [x, y])) return true
    if ((a[1] > y) !== (b[1] > y) && (side > 0) === (b[1] > a[1])) inside = !inside
  }
  return inside
}
