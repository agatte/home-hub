import { describe, expect, it } from 'vitest'
import card from '../../src/lib/components/LearnedLightingCard.svelte?raw'
import section from '../../src/routes/settings/sections/LearningSection.svelte?raw'
import { describeLearnedLighting } from '../../src/lib/quietAtlas/learnedLighting.js'

describe('stored lighting preference presentation', () => {
  it('distinguishes empty from unavailable or malformed', () => {
    for (const payload of [null, {}, { status: 'error', preferences: {} }, { status: 'ok', preferences: [] }]) {
      expect(describeLearnedLighting(payload).state).toBe('unavailable')
    }
    expect(describeLearnedLighting({ status: 'ok', preferences: {} }).state).toBe('empty')
    expect(describeLearnedLighting({ status: 'ok', preferences: { malformed: {} } }).state).toBe('partial')
  })

  it('reports actual per-fixture values without merging contexts or inventing evidence', () => {
    const report = describeLearnedLighting({ status: 'ok', preferences: {
      'working:evening:any': { '2': { bri: 127, ct: 370, hue: 0, sat: 0 } },
      'working:evening:rain:desk': { '5': { bri: 254 } },
      'idle:night:any': { '6': { ct: 500 } },
    } })
    expect(report.state).toBe('ready')
    expect(report.contexts[0]).toMatchObject({ activity: 'Working', period: 'Evening', weather: 'Any weather', zone: null })
    expect(report.contexts[0].lights[0]).toEqual({ id: '2', fixture: 'Bedroom desk lamp (L2)', brightness: 50, brightnessConfirmed: false, kelvin: 2703, hue: 0, saturation: 0 })
    expect(report.contexts[1]).toMatchObject({ weather: 'Rain', zone: 'Desk' })
    expect(report.contexts[1].lights[0]).toMatchObject({ brightness: 100, kelvin: null })
    expect(report.contexts[2]).toMatchObject({ activity: 'General' })
    expect(report.contexts[2].lights[0].kelvin).toBe(2000)
  })

  it('retains valid partial records but omits invalid values', () => {
    const report = describeLearnedLighting({ status: 'ok', preferences: {
      'working:day:any': { '2': { bri: '120', ct: 0, hue: 65535, sat: 255 }, '4': { bri: NaN }, '9': { bri: 1 } },
      'working:day': null,
    } })
    expect(report.state).toBe('partial')
    expect(report.contexts).toHaveLength(1)
    expect(report.contexts[0].lights).toHaveLength(2)
    expect(report.contexts[0].lights[0]).toMatchObject({ brightness: null, kelvin: null, hue: 0, saturation: null })
    expect(report.contexts[0].lights[1].fixture).toBe('Light 9')
  })

  it('displays verified aggregate counts without claiming independent evidence', () => {
    const preferences = {
      'working:evening:any': { '2': { bri: 100 }, '5': { bri: 80 } },
      'working:evening:rain:desk': { '2': { bri: 120 } },
    }
    const report = describeLearnedLighting({ status: 'ok', preferences,
      learned_slots: 2, learned_combos: 3, lights_with_preferences: 2 })
    expect(report.counts).toEqual({ slots: 2, entries: 3, fixtures: 2 })
    expect(describeLearnedLighting({ status: 'ok', preferences }).counts).toBeNull()
    expect(describeLearnedLighting({ status: 'ok', preferences,
      learned_slots: 20, learned_combos: -3, lights_with_preferences: '2' }).counts).toBeNull()
    expect(describeLearnedLighting({ status: 'ok', preferences: {},
      learned_slots: 0, learned_combos: 0, lights_with_preferences: 0 }).counts)
      .toEqual({ slots: 0, entries: 0, fixtures: 0 })
    expect(describeLearnedLighting({ status: 'ok', preferences: { malformed: null },
      learned_slots: 1, learned_combos: 0, lights_with_preferences: 0 }).counts)
      .toEqual({ slots: 1, entries: null, fixtures: null })
    expect(describeLearnedLighting({ status: 'error', preferences,
      learned_slots: 2, learned_combos: 3, lights_with_preferences: 2 }).counts).toBeNull()
  })

  it('requires verified exact-slot provenance to label a brightness confirmed', () => {
    const preferences = {
      'working:day:any': { '2': { bri: 127 } },
      'working:day:rain': { '2': { bri: 127, ct: 370 } },
    }
    const explicit_brightness = { 'working:day:rain': { '2': 127 } }
    const payload = { status: 'ok', snapshot_format: 'version_2', persistence_blocked: false,
      preferences, explicit_brightness }
    const report = describeLearnedLighting(payload)
    expect(report.contexts.map(context => context.lights[0].brightnessConfirmed)).toEqual([false, true])
    const partial = describeLearnedLighting({ ...payload, preferences: { ...preferences, invalid: [] } })
    expect(partial.state).toBe('partial')
    expect(partial.contexts.every(context => !context.lights[0].brightnessConfirmed)).toBe(true)
  })

  it('displays legacy two-part values without hiding valid exact-context confirmation controls', () => {
    const payload = { status: 'ok', snapshot_format: 'version_2', persistence_blocked: false,
      confirmation_revision: 'a'.repeat(32),
      preferences: { 'working:day': { '2': { bri: 110 } },
        'working:day:rain': { '3': { bri: 130 }, '4': { bri: 130 } } },
      explicit_brightness: { 'working:day:rain': { '3': 130, '4': 130 } } }
    const report = describeLearnedLighting(payload, true)
    expect(report.state).toBe('ready')
    expect(report.contexts[0]).toMatchObject({ weather: 'Weather not recorded',
      lights: [{ brightnessConfirmed: false }] })
    expect(report.contexts[0].controls).toBeUndefined()
    expect(report.contexts[1].controls).toHaveLength(1)
    expect(report.contexts[1].lights.every(light => light.brightnessConfirmed)).toBe(true)
    const bad = describeLearnedLighting({ ...payload,
      explicit_brightness: { ...payload.explicit_brightness, 'working:day': { '2': 110 } } }, true)
    expect(bad.state).toBe('partial')
    expect(bad.contexts.every(context => !context.controls)).toBe(true)
  })

  it('reads owner access separately and retains the existing Learning widgets', () => {
    expect(card).toContain("apiGet('/api/learning/lighting', { cache: 'no-store' })")
    expect(card).toContain("fetch('/api/learning/lighting/confirmed/read'")
    expect(card).toContain("light.brightnessConfirmed ? 'Confirmed brightness' : 'Stored brightness'")
    expect(card).toContain('Save brightness')
    expect(card).toContain('Confirm forget')
    expect(card).toContain('Totals count stored entries')
    expect(card).toContain('Other stored values have no recorded confirmation')
    expect(section).toContain('<LearnedLightingCard />')
    expect(section).toContain('<LearnedRulesCard />')
    expect(section).toContain('<RuleSuggestionHistoryCard />')
    expect(section).toContain('<RemediationStatusCard />')
  })
})
