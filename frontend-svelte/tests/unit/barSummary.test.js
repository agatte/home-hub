// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { reportedCount } from '../../src/lib/barSummary.js'

describe('reported bar counts', () => {
  it.each([[0, 0], [4, 4], [-1, null], [1.5, null], [NaN, null], [Infinity, null], ['4', null], [null, null], [undefined, null]])('validates %s', (value, expected) => {
    expect(reportedCount(value)).toBe(expected)
  })
})
