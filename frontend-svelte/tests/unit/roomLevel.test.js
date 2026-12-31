import { expect, it } from 'vitest'
import { sustainedRise } from '../../src/lib/roomLevel.js'

it('requires a stable baseline and sustained rise without clipping', () => {
  const level = (n,value) => Array(n).fill(value)
  expect(sustainedRise([...level(20,-46), ...level(24,-36)])).toBe(true)
  expect(sustainedRise([...level(43,-46), -16])).toBe(false)
  expect(sustainedRise([...level(20,-120), ...level(24,-36)])).toBe(false)
  expect(sustainedRise([...level(20,-46), ...level(24,-1)])).toBe(false)
  expect(sustainedRise([...level(20,-46), ...level(23,-36)])).toBe(false)
})
