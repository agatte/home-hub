import { describe, it, expect } from 'vitest'
import { compile } from 'svelte/compiler'
import card from '../../src/lib/components/RoutineCard.svelte?raw'
import { routineReport, routineScheduleLabel, routineEnabledLabel, routineNextLabel } from '../../src/lib/components/routinePresentation.js'
const cases = [
  [routineReport(null).phase, 'unavailable'],
  [routineReport({ routines: [null] }).phase, 'unavailable'],
  [routineReport({ routines: [] }).phase, 'missing'],
  [routineReport({ routines: [{ name: 'other' }] }).phase, 'missing'],
  [routineReport({ routines: [{ name: 'morning_routine' }, { name: 'morning_routine' }] }).phase, 'unavailable'],
  [routineReport({ routines: [{ name: 'morning_routine' }] }).phase, 'ready'],
  [routineScheduleLabel({ time: '06:40', weekdays: [6,0] }), '06:40 Indianapolis time ? Mon, Sun'],
  [routineScheduleLabel({ time: '25:00', weekdays: [0,0] }), 'Time unavailable ? Days unavailable'],
  [routineScheduleLabel({ time: '06:40', weekdays: [] }), '06:40 Indianapolis time ? No days reported'],
  [routineEnabledLabel(undefined), 'Unknown'], [routineEnabledLabel(false), 'OFF'], [routineEnabledLabel(true), 'ON'],
  [routineNextLabel('2026-02-30T06:40:00-05:00'), 'Unavailable'],
  [routineNextLabel('2026-12-01T06:40:00'), 'Unavailable'],
  [routineNextLabel('2026-12-01T06:40:00-05:00'), 'Dec 1, 2026, 6:40 AM (Indianapolis)'],
]
describe('routine report presentation', () => {
  it('distinguishes missing, unavailable and reported schedule values', () => {
    for (const [actual, expected] of cases) expect(actual).toBe(expected)
  })
  it('preserves action handlers and compiles the real component', () => {
    expect(card).toContain("apiPost('/api/routines/morning/test')")
    expect(card).toContain("apiPost('/api/routines/morning/toggle')")
    expect(card).toContain('on:click={toggleMorning}')
    expect(card).toContain('on:click={testMorning}')
    expect(card).toContain('Morning routine not reported.')
    expect(compile(card, { generate: 'dom', css: 'external' }).warnings).toEqual([])
  })
})
