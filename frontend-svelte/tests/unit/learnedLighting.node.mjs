import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import {
  changeConfirmedLighting,
  confirmedBrightnessPercent,
  describeLearnedLighting,
  rawConfirmedBrightness,
} from '../../src/lib/quietAtlas/learnedLighting.js'

const generic = 'working:day:any'
const kitchen = 'working:day:rain'
const desk = 'working:late_night:golden_hour:bedroom_desk'
const preferences = {
  [generic]: { '2': { bri: 0 }, '5': { bri: 110 } },
  [kitchen]: { '3': { bri: 130, ct: 370 }, '4': { bri: 130 } },
  [desk]: { '2': { bri: 110, sat: 30, hue: 0 } },
}
const explicit_brightness = { [kitchen]: { '3': 130, '4': 130 }, [desk]: { '2': 110 } }
const payload = { status: 'ok', snapshot_format: 'version_2', persistence_blocked: false,
  learned_slots: 3, learned_combos: 5, lights_with_preferences: 4,
  preferences, explicit_brightness }
const allLights = report => report.contexts.flatMap(context => context.lights)

test('labels exact confirmations and keeps legacy, identical neighboring and color values distinct', () => {
  const report = describeLearnedLighting(payload)
  assert.equal(report.state, 'ready')
  assert.deepEqual(report.counts, { slots: 3, entries: 5, fixtures: 4 })
  assert.deepEqual(allLights(report).map(light => light.brightnessConfirmed), [false, false, true, true, true])
  assert.equal(report.contexts[0].lights[0].brightness, 0)
  assert.equal(report.contexts[1].lights[0].kelvin, 2703)
  assert.equal(report.contexts[2].lights[0].saturation, 12)

  // The deployed bridge omitted the explicit map even when reading a v2 file.
  for (const snapshot_format of ['legacy', 'version_2']) {
    const bridge = describeLearnedLighting({ status: 'ok', snapshot_format, persistence_blocked: false, preferences })
    assert.equal(bridge.state, 'ready')
    assert.equal(allLights(bridge).length, 5)
    assert.ok(allLights(bridge).every(light => !light.brightnessConfirmed))
  }
})

test('withholds every confirmation in a partial or contradictory response', () => {
  for (const overrides of [
    { snapshot_format: 'legacy' },
    { persistence_blocked: undefined },
    { explicit_brightness: null },
    { explicit_brightness: { ...explicit_brightness, 'working:night:rain': { '2': 110 } } },
    { explicit_brightness: { ...explicit_brightness, [desk]: { '2': 111 } } }, // same displayed %
    { explicit_brightness: { ...explicit_brightness, [kitchen]: { '3': 130 } } },
    { explicit_brightness: { ...explicit_brightness, [kitchen]: { '3': 130, '4': '130' } } },
    { preferences: { ...preferences, broken: null } },
    { preferences: { ...preferences, [desk]: { '2': { bri: 110, ct: true } } } },
    { learned_combos: 6 },
  ]) {
    const report = describeLearnedLighting({ ...payload, ...overrides })
    assert.equal(report.state, 'partial', JSON.stringify(overrides))
    assert.ok(allLights(report).length > 0)
    assert.ok(allLights(report).every(light => !light.brightnessConfirmed))
  }
  assert.deepEqual(describeLearnedLighting({ ...payload, persistence_blocked: true }),
    { state: 'unavailable', contexts: [], counts: null })
})

const revision = 'a'.repeat(32)
const controls = report => report.contexts.flatMap(context => context.controls ?? [])

test('owner report shows one action for the kitchen pair and preserves raw exact-context values', () => {
  const ownerReport = { ...payload, confirmation_revision: revision }
  const report = describeLearnedLighting(ownerReport, true)
  assert.deepEqual(controls(report).map(control => control.selection), [
    { revision, mode: 'working', period: 'day', weather_class: 'rain', zone_at_time: null,
      expected_brightness: { '3': 130, '4': 130 } },
    { revision, mode: 'working', period: 'late_night', weather_class: 'golden_hour',
      zone_at_time: 'bedroom_desk', expected_brightness: { '2': 110 } },
  ])
  assert.equal(controls(report)[0].fixture, 'Kitchen pendants (L3 and L4)')
  assert.equal(report.contexts[1].lights[0].brightness, 51.2)
  assert.deepEqual(controls(describeLearnedLighting(ownerReport)), [])
  for (const overrides of [
    { explicit_brightness: undefined }, { persistence_blocked: true },
    { confirmation_revision: 1 }, { confirmation_revision: revision + '\n' },
    { explicit_brightness: { [kitchen]: { '3': 130 } } },
    { preferences: { ...preferences, broken: null } },
  ]) {
    assert.deepEqual(controls(describeLearnedLighting({ ...ownerReport, ...overrides }, true)), [])
  }
})

test('legacy two-part effective slots retain exact confirmed pair controls but cannot confer provenance', () => {
  const legacy = 'working:day'
  const mixed = { ...payload, confirmation_revision: revision, learned_slots: 4,
    learned_combos: 6, preferences: { ...preferences, [legacy]: { '2': { bri: 110 } } } }
  const report = describeLearnedLighting(mixed, true)
  assert.equal(report.state, 'ready')
  const old = report.contexts.find(context => context.key === legacy)
  assert.equal(old.weather, 'Weather not recorded')
  assert.equal(old.lights[0].brightnessConfirmed, false)
  assert.equal(old.controls, undefined)
  assert.deepEqual(controls(report).map(control => control.selection),
    controls(describeLearnedLighting({ ...payload, confirmation_revision: revision }, true)).map(control => control.selection))
  const bad = describeLearnedLighting({ ...mixed,
    explicit_brightness: { ...explicit_brightness, [legacy]: { '2': 110 } } }, true)
  assert.equal(bad.state, 'partial')
  assert.deepEqual(controls(bad), [])
  assert.ok(allLights(bad).every(light => !light.brightnessConfirmed))
})

test('shown confirmed percentages round-trip all Hue values and honor safe bounds', () => {
  for (let bri = 1; bri <= 254; bri++) {
    assert.equal(rawConfirmedBrightness(confirmedBrightnessPercent(bri)), bri)
  }
  for (const value of [NaN, Infinity, '50', null, 0, 0.3, 10.25, 100.1]) {
    assert.equal(rawConfirmedBrightness(value), null)
  }
  assert.equal(rawConfirmedBrightness(0.4), 1)
  assert.equal(rawConfirmedBrightness(100), 254)
})

test('mutations send one request and classify committed, stale, rejected and unknown receipts', async () => {
  const [control] = controls(describeLearnedLighting({ ...payload, confirmation_revision: revision }, true))
  for (const [brightness, status, response, message] of [
    [130, 200, { outcome: 'committed', follow_up_failed: false }, /brightness saved/],
    [null, 200, { outcome: 'committed', follow_up_failed: true }, /forgotten.*problem/],
    [120, 409, { outcome: 'not_committed', reason: 'stale' }, /was not saved.*changed/],
    [null, 503, { outcome: 'not_committed', reason: 'storage' }, /was not saved.*unavailable/],
    [120, 403, {}, /Unlock owner controls/],
    [null, 422, {}, /was invalid/],
    [null, 503, { outcome: 'unknown' }, /result uncertain/],
    [120, 502, { outcome: 'committed' }, /result uncertain/],
    [120, 200, 'malformed JSON', /result uncertain/],
    [null, null, null, /result uncertain/],
  ]) {
    let sent = 0
    const result = await changeConfirmedLighting(control.selection, brightness, async (url, options) => {
      sent++
      assert.equal(url, '/api/learning/lighting/confirmed')
      assert.equal(options.method, brightness === null ? 'DELETE' : 'PATCH')
      assert.equal(options.credentials, 'same-origin')
      assert.deepEqual(JSON.parse(options.body),
        brightness === null ? control.selection : { ...control.selection, brightness })
      if (status === null) throw new Error('fixture connection dropped')
      return new Response(typeof response === 'string' ? response : JSON.stringify(response), { status })
    })
    assert.equal(sent, 1)
    assert.match(result, message)
  }
})

test('Learning uses explicit save and forget confirmation with a refresh after each receipt', () => {
  const card = readFileSync(new URL('../../src/lib/components/LearnedLightingCard.svelte', import.meta.url), 'utf8')
  assert.match(card, /apiGet\('\/api\/learning\/lighting', \{ cache: 'no-store' \}\)/)
  assert.match(card, /light\.brightnessConfirmed \? 'Confirmed brightness' : 'Stored brightness'/)
  assert.match(card, /busy \|\| loading/)
  assert.match(card, /replacement === control\.brightness/)
  assert.match(card, /Save brightness.*Confirm forget/s)
  assert.match(card, /changeConfirmedLighting\(control\.selection, brightness\).*receipt = result.*await loadPreferences\(\)/s)
  assert.match(card, /future lighting only/)
})
