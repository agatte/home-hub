import { test } from 'node:test'
import assert from 'node:assert/strict'
import { historicalMode, historicalDescription, historyRows, historyTime } from '../../src/lib/components/constellation/historyPresentation.js'

const row = { resolution: { effective_mode: 'working' }, output: { mode: 'watching' }, fusion: { schema_version: 2, agreement_semantics: 'support_consensus_v2', evidence_status: 'sufficient', fused_mode: 'gaming', fused_confidence: 0.4, consensus: 0.8, coverage: 0.5 } }
test('actual mode takes precedence over output and shadow fusion', () => {
  assert.equal(historicalMode(row), 'working')
  assert.equal(historicalMode({ output: { mode: 'watching' } }), 'watching')
  assert.equal(historicalMode({ resolution: { effective_mode: 'idle' } }), 'unknown')
  assert.equal(historicalMode({ resolution: { effective_mode: 'future-mode' } }), 'unknown')
  assert.equal(historicalMode({ resolution: { effective_mode: 'auto' } }), 'unknown')
  assert.match(historicalDescription({ ...row, fusion: { ...row.fusion, fused_mode: 'unsupported' } }), /evidence unavailable/)
  assert.match(historicalDescription(row), /Actual: Working \u00b7 Shadow fusion candidate: Gaming \(40%\) \u00b7 Weighted consensus 80% \u00b7 Coverage 50%/)
})
test('missing and insufficient evidence never becomes zero', () => {
  assert.match(historicalDescription({ ...row, fusion: { ...row.fusion, evidence_status: 'insufficient' } }), /evidence unavailable/)
  assert.doesNotMatch(historicalDescription({ ...row, fusion: { ...row.fusion, fused_confidence: null, consensus: NaN, coverage: 2 } }), /0%|consensus|Coverage/)
  assert.match(historicalDescription({ ...row, fusion: { ...row.fusion, fused_confidence: 0 } }), /0%/)
})
test('malformed history and timestamps are distinct from an empty ring', () => {
  assert.equal(historyRows(null).status, 'invalid')
  assert.equal(historyRows([]).status, 'empty')
  assert.equal(historyRows([null, {}]).status, 'partial')
  assert.equal(historyRows([{ resolution: {} }]).status, 'partial')
  assert.equal(historyRows([{ resolution: { effective_mode: 'idle' } }]).status, 'available')
  assert.match(historicalDescription({ resolution: { effective_mode: 'working', winning_input: 'activity' } }), /Reported input: activity/)
  assert.deepEqual(historyRows([row, null]).rows, [null, row])
  const now = Date.parse('2026-11-30T18:00:00Z')
  for (const value of ['bad', '2026-02-30T12:00:00-05:00', '2026-11-30T18:00:01Z', '2026-11-30T12:00:00']) assert.equal(historyTime(value, now).time, 'Time unavailable')
  assert.equal(historyTime('2026-11-30T12:59:00-05:00', now).ago, '1m ago')
  assert.equal(historyTime('2026-11-30T00:00:00-05:00', now).time, '00:00')
})
