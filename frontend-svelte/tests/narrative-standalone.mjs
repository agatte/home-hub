import assert from 'assert/strict'
import { parseNarrative, narrativeHeading, formatNarrativeDate } from '../src/lib/analytics/narrative.js'

assert.deepEqual(parseNarrative({ date: null, markdown: 'synthetic', is_today: false }), { date: null, markdown: 'synthetic' })
assert.deepEqual(parseNarrative({ date: null, markdown: '', is_today: false }), { date: null, markdown: '' })
for (const value of [null, {}, { date: '2026-02-29', markdown: '', is_today: false }, { date: '2024-2-29', markdown: '', is_today: false }, { date: null, markdown: 1, is_today: false }, { date: null, markdown: '', is_today: 0 }]) {
  assert.throws(() => parseNarrative(value), /Invalid narrative response/)
}
assert.equal(parseNarrative({ date: '2024-02-29', markdown: '', is_today: true }).date, '2024-02-29')
for (const [instant, date, expected] of [
  ['2026-03-08T05:30:00Z', '2026-03-07', "Yesterday's narrative"],
  ['2026-03-09T04:30:00Z', '2026-03-08', "Yesterday's narrative"],
  ['2026-11-02T05:30:00Z', '2026-11-01', "Yesterday's narrative"],
  ['2026-01-01T04:59:00Z', '2025-12-31', "Today's narrative"],
  ['2026-01-01T05:00:00Z', '2025-12-31', "Yesterday's narrative"],
  ['2026-01-01T05:00:00Z', '2025-12-30', 'Recent narrative'],
]) assert.equal(narrativeHeading(date, new Date(instant)), expected)
assert.equal(narrativeHeading('2026-02-30', new Date()), 'Narrative')
assert.equal(narrativeHeading('2026-01-01', new Date(NaN)), 'Recent narrative')
assert.equal(narrativeHeading(null), 'Narrative')
assert.equal(narrativeHeading('2026-01-02', new Date('2026-01-01T05:00:00Z')), 'Narrative')
assert.ok(formatNarrativeDate('2024-02-29'))
console.log('Narrative standalone checks passed')
