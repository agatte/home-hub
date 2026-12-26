// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { allPlantsHappy, plantSummary } from '../../src/lib/plantSummary.js'

const complete = { total: 2, healthy: 2, needs_attention: 0, needs_water: 0, overdue: 0 }
describe('plant summary', () => {
  it('accepts zero and unclassified health without inventing happiness', () => {
    expect(plantSummary({ total: 0, healthy: 0, needs_attention: 0 })).not.toBeNull()
    expect(allPlantsHappy(plantSummary({ ...complete, healthy: 1 }))).toBe(false)
    expect(allPlantsHappy(plantSummary(complete))).toBe(true)
  })
  it.each([{ total: -1 }, { total: '2' }, { total: 2, healthy: 3 }, { total: 2, healthy: 2, needs_attention: 1 }, { total: 2, needs_water: 0, overdue: 1 }, { total: 1.5 }])('rejects invalid counts: %j', (value) => {
    expect(plantSummary(value)).toBeNull()
  })
  it('only displays complete reported watering details', () => {
    expect(plantSummary({ ...complete, next_watering: { plant: 'Fern', label: 'today' } })?.next_watering).toEqual({ plant: 'Fern', label: 'today' })
    expect(plantSummary({ ...complete, next_watering: { plant: 'Fern' } })?.next_watering).toBeNull()
  })
})
