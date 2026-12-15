import { assert, test } from 'vitest'
import { JOURNAL_LIMIT, JOURNAL_MAX_PAGES, journalDayBounds, journalLocalDate, journalYesterday, parseJournalFeed, readJournalDay } from '../../src/lib/quietAtlas/journalMoments.js'

const date = '2026-11-28'
const stamp = '2026-11-28T15:00:00'
const clock = () => Date.parse('2026-11-30T18:00:00Z')
const bounds = journalDayBounds(date)
const event = (id, mode = 'working', timestamp = stamp) => ({ id, mode, source: 'automation', timestamp })
const page = (events, total = events.length, offset = 0) => ({ events, total, offset, limit: JOURNAL_LIMIT })
const series = (length, start) => Array.from({ length }, (_, i) => event(i + 1, 'working', new Date(start - i * 1000).toISOString()))
const offsetOf = path => Number(new URL(path, 'http://fixture.invalid').searchParams.get('offset'))
const load = (get, kind = 'activity', selected = bounds, current, now = clock) => readJournalDay(get, kind, selected, current, now)
const paged = rows => async path => page(rows.slice(offsetOf(path), offsetOf(path) + JOURNAL_LIMIT), rows.length, offsetOf(path))

test('uses half-open Indianapolis dates and UTC event timestamps across DST', () => {
  for (const [local, start, end] of [
    ['2026-03-08', '2026-03-08T05:00:00Z', '2026-03-09T04:00:00Z'],
    ['2026-11-01', '2026-11-01T04:00:00Z', '2026-11-02T05:00:00Z'],
  ]) {
    assert.deepEqual(journalDayBounds(local), { start: Date.parse(start), end: Date.parse(end) })
    assert.equal(journalLocalDate(Date.parse(start)), local)
    assert.notEqual(journalLocalDate(Date.parse(end)), local)
  }
  const result = parseJournalFeed('activity', page([event(1, 'working', '2026-11-29T02:00:00')]))
  assert.equal(result?.items[0].date, date)
  assert.equal(result?.items[0].at, Date.parse('2026-11-29T02:00:00Z'))
  assert.equal(journalYesterday(new Date('2026-03-09T04:30:00Z')), '2026-03-08')
})

test('gives recorded modes distinct labels while preserving unknown values', () => {
  const result = parseJournalFeed('activity', page([
    { ...event(1, 'gaming'), previous_mode: 'working', source: 'manual', duration_seconds: 3600 },
    event(2, 'idle'), event(3, 'away'), event(4, 'sleeping'), event(5, 'winding_down'), event(6, 'future_mode'), event(7, 'gameday'),
  ]))
  assert.deepEqual(result?.items.map(item => item.title), [
    'Recorded mode · Gaming', 'Recorded mode · Inactive', 'Recorded mode · Away', 'Recorded mode · Sleeping',
    'Recorded mode · Unknown (winding_down)', 'Recorded mode · Unknown (future_mode)', 'Recorded mode · Game Day',
  ])
  assert.equal(result?.items[0].detail, 'Previous recorded mode · Working')
  assert.equal(result?.items[0].source, 'Manual')
  assert.equal(result?.items[1].detail, 'Previous mode not recorded')
  assert.equal(result && Object.hasOwn(result.items[0], 'duration'), false)
  assert.equal(parseJournalFeed('activity', page([{ ...event(1), source: 'api:192.0.2.1' }]))?.items[0].source, 'API request')
})

test('keeps light settings and provenance distinct, preserving zero and missing values', () => {
  const lights = parseJournalFeed('lights', page([{
    id: 1, timestamp: stamp, light_id: '2', light_name: 'Desk', trigger: 'ws',
    bri_before: 0, bri_after: 125, hue_after: 0, sat_before: 0, sat_after: null,
    ct_before: 400, ct_after: 300, mode_at_time: 'away',
  }]))
  const item = lights?.items[0]
  assert.equal(item?.title, 'Desk')
  assert.equal(item?.source, 'Dashboard request')
  assert.equal(item?.detail, 'Recorded mode at time · Away')
  assert.deepEqual(item?.settings, [
    { label: 'Brightness (0–254)', before: 0, after: 125 },
    { label: 'Hue (0–65535)', before: null, after: 0 },
    { label: 'Saturation (0–254)', before: 0, after: null },
    { label: 'Color temperature (mirek)', before: 400, after: 300 },
  ])
  assert.equal(parseJournalFeed('lights', page([{ id: 1, timestamp: stamp, light_id: '2' }]))?.items[0].source, 'Trigger not reported')
  assert.equal(parseJournalFeed('lights', page([{ id: 1, timestamp: stamp, light_id: '2', trigger: 'new' }]))?.items[0].source, 'Unrecognized trigger')
  for (const [trigger, label] of [
    ['screen_sync', 'ScreenSync color'],
    ['screen_sync_daylight', 'ScreenSync daylight'],
    ['rust_brightness_sync', 'ScreenSync brightness (Rust)'],
  ]) {
    const light = parseJournalFeed('lights', page([{ id: 1, timestamp: stamp, light_id: '2', trigger, mode_at_time: 'sleeping' }]))
    assert.equal(light?.items[0].source, label)
    assert.equal(light?.items[0].detail, 'Recorded mode at time · Sleeping')
  }
})

test('finds an older selected day beyond the latest page, keeps over 50 rows and stops below midnight', async () => {
  const newer = series(201, bounds.end + 200_000)
  const selected = series(73, bounds.start + 72_000).map(row => ({ ...row, id: row.id + 1000 }))
  const older = series(300, bounds.start - 1).map(row => ({ ...row, id: row.id + 2000 }))
  const get = paged([...newer, ...selected, ...older])
  const offsets = []
  const report = await load(path => {
    offsets.push(offsetOf(path))
    assert.match(path, /^\/api\/events\/activity\?days=7&limit=200&offset=\d+$/)
    return get(path)
  })
  assert.deepEqual(offsets, [0, 199])
  assert.equal(report.coverage, 'bounded')
  assert.equal(report.recorded, 73)
  assert.deepEqual(report.items.map(item => item.at), selected.map(row => Date.parse(row.timestamp)))
})

test('accepts distinct timestamp ties within one page and reports a tie spanning pages as incomplete', async () => {
  const rows = series(201, bounds.end - 1000)
  rows[199].timestamp = '2026-11-28T15:00:00.123456'
  rows[200].timestamp = '2026-11-28T10:00:00.123456-05:00'
  assert.equal((await load(paged(rows.slice(-2)))).coverage, 'bounded')
  const report = await load(paged(rows))
  assert.equal(report.coverage, 'partial')
  assert.equal(report.recorded, 201)
})

test('uses fractional precision for page order and overlap even within one millisecond', async () => {
  const rows = series(202, bounds.end - 1000)
  rows[199] = event(300, 'working', '2026-11-28T15:00:00.123999')
  rows[200] = event(400, 'working', '2026-11-28T15:00:00.123002')
  rows[201] = event(200, 'working', '2026-11-28T15:00:00.123001')

  const report = await load(paged(rows))
  assert.equal(report.coverage, 'bounded')
  assert.deepEqual(report.items.slice(-3).map(item => item.key), ['activity:300', 'activity:400', 'activity:200'])

  const [overlap, next, last] = rows.slice(199)
  for (const second of [
    [{ ...overlap, timestamp: '2026-11-28T15:00:00.123998' }, next, last],
    [overlap, last, next],
  ]) {
    const result = await load(async path => offsetOf(path) ? page(second, 202, 199) : page(rows.slice(0, 200), 202))
    assert.equal(result.coverage, 'partial')
  }
})

test('detects changed totals, shifted offsets, unexpected repeated IDs and out-of-order pages', async () => {
  const rows = series(202, bounds.end - 1000)
  const [overlap, next, last] = rows.slice(199)
  for (const second of [
    page([overlap, next, last], 203, 199),
    page([next, last], 202, 199),
    page([overlap, { ...next, id: rows[0].id }, last], 202, 199),
    page([overlap, last, next], 202, 199),
    page([overlap, next, last], 202, 200),
  ]) {
    const report = await load(async path => offsetOf(path) ? second : page(rows.slice(0, 200), 202))
    assert.equal(report.coverage, 'partial')
    assert.equal(new Set(report.items.map(item => item.key)).size, report.items.length)
    assert.ok(report.recorded >= 200)
  }
})

test('handles malformed or failed sources separately from empty bounded results', async () => {
  for (const body of [null, {}, page([event(1)], 0), page([event(1), event(1)]), page([event(1, 'working', 'bad')]), page(series(201, bounds.end - 1))]) {
    assert.equal((await load(async () => body)).coverage, 'unavailable')
  }
  const rows = series(201, bounds.end - 1)
  const [activity, lights, music] = await Promise.all([
    load(async path => {
      if (offsetOf(path)) throw Error('unavailable next page')
      return page(rows.slice(0, 200), rows.length)
    }),
    load(async () => { throw Error('unavailable source') }, 'lights'),
    load(paged([]), 'sonos'),
  ])
  assert.deepEqual([activity.coverage, lights.coverage, music.coverage], ['partial', 'unavailable', 'bounded'])
  assert.equal(activity.items.length, 200)
  assert.equal(music.recorded, 0)
  const hiddenMusic = await load(paged([{ id: 1, timestamp: stamp, event_type: 'unlisted' }]), 'sonos')
  assert.equal(hiddenMusic.recorded, 1)
  assert.deepEqual(hiddenMusic.items, [])
})

test('limits paging even when the selected day has not been reached', async () => {
  const get = paged(series(1300, bounds.end + 2_000_000))
  let calls = 0
  const report = await load(path => { calls++; return get(path) })
  assert.equal(calls, JOURNAL_MAX_PAGES)
  assert.equal(report.coverage, 'partial')
  assert.equal(report.recorded, 0)
})

test('labels a rolling cutoff inside a local date incomplete and skips dates fully outside it', async () => {
  const fall = journalDayBounds('2026-11-01')
  const nearCutoff = () => Date.parse('2026-11-08T04:30:00Z')
  assert.equal((await load(paged([]), 'activity', fall, undefined, nearCutoff)).coverage, 'partial')
  const outside = await load(async () => assert.fail('outside the query window'), 'activity', fall, undefined, () => Date.parse('2026-11-09T06:00:00Z'))
  assert.equal(outside.coverage, 'unavailable')
})

test('excludes future timestamps on the current date and rechecks the rolling cutoff after paging', async () => {
  const today = journalDayBounds('2026-11-30')
  const rows = [
    event(1,'working','2026-11-30T18:00:01Z'),
    event(3,'working','2026-11-30T18:00:00.000001Z'),
    event(2,'working','2026-11-30T18:00:00Z'),
  ]
  const report = await load(paged(rows), 'activity', today)
  assert.deepEqual(report.items.map(item=>item.key), ['activity:2'])
  assert.equal(report.coverage, 'bounded')

  let now = bounds.start + 7 * 86_400_000 - 1
  const result = await load(async () => { now += 2; return page([]) }, 'activity', bounds, undefined, () => now)
  assert.equal(result.coverage, 'partial')
})

test('stale reads stop issuing pages', async () => {
  let current = true
  let calls = 0
  const rows = series(201, bounds.end - 1)
  const report = await load(async () => {
    calls++
    current = false
    return page(rows.slice(0, 200), rows.length)
  }, 'activity', bounds, () => current)
  assert.equal(calls, 1)
  assert.deepEqual(report.items, [])
})

test('music moments show only valid recorded volume levels, including zero', () => {
  const detail = (event_type, volume, favorite_title = '') => parseJournalFeed('sonos', page([
    { id: 1, timestamp: stamp, event_type, volume, favorite_title },
  ]))?.items[0]?.detail
  assert.equal(detail('volume', 0), 'Recorded volume: 0%')
  assert.equal(detail('play', 100, 'Morning'), 'Morning · Recorded volume: 100%')
  for (const value of [null, undefined, '25', false, 3.5, -1, 101]) {
    assert.equal(detail('volume', value), 'Volume not recorded')
    assert.equal(detail('play', value, 'Morning'), 'Morning')
    assert.equal(detail('pause', value), '')
  }
})
