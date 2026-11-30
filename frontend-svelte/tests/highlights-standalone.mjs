import assert from 'node:assert/strict'
import { parseHighlights, createHighlightsLoader } from '../src/lib/analytics/highlights.js'
const now = new Date('2026-12-01T04:30:00Z') // still November 30 in Indianapolis
const sidecar = (date = '2026-11-30') => ({ date, highlights: { date, headline_input: 'camera', headline_reason: 'A report', anomaly_inputs: ['audio'] } })
assert.equal(parseHighlights(sidecar(), now).date, '2026-11-30')
assert.equal(parseHighlights(sidecar('2024-02-29'), now).date, '2024-02-29')
assert.deepEqual(parseHighlights({ date: null, highlights: {} }, now), { date: null, headline_input: null, headline_reason: '', anomaly_inputs: [] })
for (const bad of [null, [], {}, {date: null, highlights: []}, sidecar('2026-12-01'), sidecar('2025-02-29'), { ...sidecar(), highlights: { ...sidecar().highlights, date: '2026-11-29' } }, { ...sidecar(), highlights: { ...sidecar().highlights, headline_input: 'bogus' } }, { ...sidecar(), highlights: { ...sidecar().highlights, anomaly_inputs: ['camera', 1] } }, { ...sidecar(), highlights: { ...sidecar().highlights, headline_reason: 4 } }]) assert.throws(() => parseHighlights(bad, now))
let requests = []
let state
const load = createHighlightsLoader(() => new Promise((resolve, reject) => requests.push({ resolve, reject })), value => { state = value })
const first = load(); const second = load()
requests[1].resolve(sidecar('2020-01-02')); await second
requests[0].resolve(sidecar('2020-01-01')); await first
assert.equal(state.date, '2020-01-02')
const failed = load(); assert.equal(state.date, null); requests[2].reject(new Error('offline')); await failed; assert.equal(state.date, null)
const invalid = load(); requests[3].resolve({ date: null, highlights: { headline_input: 'camera' } }); await invalid; assert.equal(state.date, null)
console.log('highlights standalone: passed')
