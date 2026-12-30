import { expect, it } from 'vitest'
import { polygonError, containsPoint, onEdge } from '$lib/liteGeometry.js'

it('previews a concave shape in either direction, including its boundary', () => {
  const shape = [[-6000,0],[6000,0],[6000,6000],[0,3000],[-6000,6000]]
  for (const p of [shape, [...shape].reverse()]) {
    expect(polygonError(p)).toBe('')
    expect(onEdge(p, 6000, 2000)).toBe(true)
    expect(onEdge(p, 5999, 2000)).toBe(false)
    expect(containsPoint(p, 0, 3000)).toBe(true)
    expect(containsPoint(p, 0, 3001)).toBe(false)
    expect(containsPoint(p, -5500, 5200)).toBe(true)
  }
})

it('rejects crossed, repeated, folded, oversized and malformed shapes', () => {
  for (const p of [
    [[0,0],[3,4],[0,4],[4,0]], [[0,0],[1,0],[2,0]], [[0,0],[3,0],[2,0],[3,3]],
    [[0,0],[2,0],[1,1],[0,0]], [[0,0],[2,0],[1,-1]], [[0,0],[6001,0],[1,1]],
    [[0,0],[0,1],[0.5,1]], [[0,0],[2,0],[2,2],[1,0],[0,2]], Array(21).fill([1,1]), null,
  ]) expect(polygonError(p)).toBeTruthy()
})
