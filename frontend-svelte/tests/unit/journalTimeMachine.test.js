// @vitest-environment node
import { assert, test } from 'vitest'
import { journalInstant, parseJournalFeed } from '../../src/lib/quietAtlas/journalMoments.js'
import { exactTime, inspectMoment, privateHistory, timeline, timelineBounds } from '../../src/lib/quietAtlas/journalTimeMachine.js'

const date = '2026-11-01'
const now = Date.parse('2026-11-02T07:00:00Z')
const bounds = timelineBounds(date, now)
const stamp = '2026-11-01T06:30:00'
const state = { house: 'home', activity: 'pregameday', source: 'game_schedule', mode_override: true, light_override: false }
const report = (kind, events) => ({
  kind, recorded: events.length, coverage: /** @type {const} */ ('bounded'),
  items: parseJournalFeed(kind, {total: events.length, events})?.items ?? [],
})
const makeBody = (checkpoints, scenes = []) => ({
  date, checkpoints: {items: checkpoints, truncated: false}, scenes: {items: scenes, truncated: false},
})
const instant = timestamp => {
  const result = journalInstant(timestamp)
  assert.isNotNull(result)
  return result
}

test('uses Indianapolis day bounds through both 1:30 readings and the final microsecond', () => {
  assert.equal(bounds.minutes, 25 * 60)
  assert.equal(timelineBounds('2026-03-08', now).minutes, 23 * 60)
  const data = privateHistory(makeBody([
    {timestamp: '2026-11-02T04:59:59.999999Z', state},
    {timestamp: stamp, state: {house: 'sleeping', activity: null}},
    {timestamp: '2026-11-01T05:30:00Z', state},
  ]), date)
  const { items } = timeline([], data, bounds)
  assert.deepEqual(items.map(exactTime), ['1:30:00 AM EDT', '1:30:00 AM EST', '11:59:59.999999 PM EST'])
  assert.equal(items[0].detail, 'Activity · Pre-game')
  assert.equal(items[0].source, 'Game Day schedule')
  assert.equal(items[0].flags, 'Mode override active · Light override inactive')
  assert.equal(items[1].title, 'Sleeping')
  assert.equal(items[1].detail, 'Activity not reported')
  assert.equal(items[1].flags, 'Mode override unknown · Light override unknown')
  assert.deepEqual(inspectMoment(items, bounds.last).selected, [[items[2]]])
  const partial = timelineBounds(date, Date.parse('2026-11-01T06:00:00Z'))
  assert.deepEqual(timeline([], data, partial).items, [items[0]])
})

test('rejects wrong dates, malformed instants and over-limit feeds, flags truncated or shuffled results', () => {
  const body = makeBody([{timestamp: stamp, state}, {timestamp: stamp + '.000001Z', state}])
  body.scenes.truncated = true
  assert.deepEqual(privateHistory(body, date)?.warnings, ['Scenes incomplete · up to 200 records', 'Checkpoints out of order'])
  assert.isNull(privateHistory({...body, date: '2026-10-31'}, date))
  assert.isNull(privateHistory(makeBody(new Array(501).fill(body.checkpoints.items[0])), date))
  for (const timestamp of ['2026-11-01T03:59:59Z', '2026-11-02T05:00:00Z', 'invalid', null]) {
    assert.isNull(privateHistory(makeBody([{timestamp, state}]), date))
  }
})

test('places unknown checkpoints in order and never uses raw status, source or earlier state as a fallback', () => {
  const data = privateHistory(makeBody([
    {timestamp: stamp, state},
    {timestamp: stamp + '.123001Z', state: {house: 'away', activity: 'working', source: 'secret'}},
    {timestamp: stamp + '.123002Z', state: null},
    {timestamp: stamp + '.123003Z', state: {...state, source: 'secret', light_override: 0, mode_override: 1}},
  ], [{timestamp: stamp, source: 'secret', scene_id: 'secret'}]), date)
  const { items } = timeline([], data, bounds)
  assert.notInclude(JSON.stringify(items), 'secret')
  assert.equal(items.at(-1)?.flags, 'Mode override unknown · Light override unknown')
  for (const micros of ['123001', '123002']) {
    const view = inspectMoment(items, instant(stamp + '.' + micros))
    assert.equal(view.selected[0][0].title, 'Unknown')
    assert.equal(view.earlier.length, 1)
    assert.equal(view.earlier[0][0].title, 'Unnamed scene')
  }
})

test('keeps simultaneous disputes, independent light identities, zero and omitted after settings', () => {
  const light = { light_name: 'Lamp', light_id: '1', timestamp: stamp }
  const lights = report('lights', [
    {...light, id: 1, timestamp: stamp + '.000003', trigger: 'ws', bri_before: 50, bri_after: 0, on_after: false},
    {...light, id: 2, timestamp: stamp + '.000003', trigger: 'automation', bri_after: 116},
    {...light, id: 3, light_id: '2', timestamp: stamp + '.000002', ct_before: 370},
    {...light, id: 4, trigger: 'scene', bri_after: 36},
  ])
  const music = report('sonos', [{ id: 3, timestamp: stamp + '.000003', event_type: 'volume', volume: 0 }])
  const { items, stops } = timeline([lights, music], null, bounds)
  assert.equal(stops.length, 3)
  const at = inspectMoment(items, instant(stamp + '.000003Z'))
  assert.equal(at.selected.length, 2)
  assert.deepEqual(at.selected[0].map(item => item.source), ['Dashboard request', 'Automation'])
  assert.equal(at.selected[0][0].settings?.[0].after, 0)
  assert.equal(at.selected[1][0].detail, 'Recorded volume: 0%')
  assert.equal(at.earlier[0][0].settings?.[0].after, null)
  assert.equal(at.previous?.subMillisecondMicros, 2)
  assert.isUndefined(at.next)
  assert.notInclude(JSON.stringify(items), 'on_after')
  const gap = inspectMoment(items, instant(stamp + '.000001Z'))
  assert.isEmpty(gap.selected)
  assert.equal(gap.earlier.length, 1)
  assert.equal(gap.next?.subMillisecondMicros, 2)
  assert.isEmpty(inspectMoment(items, {at: bounds.start, subMillisecondMicros: 0}).earlier)
})
