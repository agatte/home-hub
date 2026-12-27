// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { createHighlightsLoader, emptyHighlights, parseHighlights } from '$lib/analytics/highlights.js'
const now = new Date('2026-12-01T04:59:00Z')
const sidecar = (date = '2026-11-30') => ({ date, highlights: { date, headline_input: 'camera', headline_reason: 'Recorded reason', anomaly_inputs: ['audio', 'audio'] } })
describe('dated narrator highlights', () => {
  it('preserves report provenance, reason and unique inputs at Indianapolis midnight', () => {
    expect(parseHighlights(sidecar(), now)).toEqual({ date: '2026-11-30', headline_input: 'camera', headline_reason: 'Recorded reason', anomaly_inputs: ['audio'] })
    expect(parseHighlights(sidecar('2024-02-29'), now).date).toBe('2024-02-29')
    expect(() => parseHighlights(sidecar('2026-12-01'), now)).toThrow()
    expect(parseHighlights(sidecar('2026-12-01'), new Date('2026-12-01T05:00:00Z')).date).toBe('2026-12-01')
    expect(parseHighlights({ date: null, highlights: {} }, now)).toEqual(emptyHighlights())
  })
  it('rejects malformed dates, conflicting dates, invalid inputs and partial envelopes', () => {
    for (const value of [null, [], {}, sidecar('2025-02-29'), { date: '2026-11-30', highlights: {} }, { ...sidecar(), highlights: { ...sidecar().highlights, date: '2026-11-29' } }, { ...sidecar(), highlights: { ...sidecar().highlights, headline_input: 'unknown' } }, { ...sidecar(), highlights: { ...sidecar().highlights, anomaly_inputs: ['audio', 1] } }, { ...sidecar(), highlights: { ...sidecar().highlights, headline_reason: 4 } }]) expect(() => parseHighlights(value, now)).toThrow()
  })
  it('refreshes and clears on failure; older success or failure cannot win', async () => {
    const requests = []
    let state = emptyHighlights()
    const load = createHighlightsLoader(() => new Promise((resolve, reject) => requests.push({ resolve, reject })), value => { state = value })
    const first = load(), second = load()
    requests[1].resolve(sidecar('2020-01-02')); await second
    requests[0].resolve(sidecar('2020-01-01')); await first
    expect(state.date).toBe('2020-01-02')
    const third = load(), fourth = load()
    expect(state).toEqual(emptyHighlights())
    requests[3].resolve(sidecar('2020-01-03')); await fourth
    requests[2].reject(new Error('older request')); await third
    expect(state.date).toBe('2020-01-03')
    const fifth = load(); requests[4].reject(new Error('offline')); await fifth
    expect(state).toEqual(emptyHighlights())
    const sixth = load(); requests[5].resolve({ date: null, highlights: { headline_input: 'camera' } }); await sixth
    expect(state).toEqual(emptyHighlights())
  })
})
