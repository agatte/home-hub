import { describe, expect, it } from 'vitest'
import card from '../../src/lib/components/AutonomyGateCard.svelte?raw'
import { validAccuracy, validRate, bestStrategyKey } from '../../src/lib/quietAtlas/autonomyDiagnostics.js'

describe('autonomy diagnostic presentation', () => {
  it('does not present missing or invalid metrics as measurements or a winner', () => {
    for (const value of [null, undefined, NaN, Infinity, -1, '0.5']) {
      expect(validAccuracy(value)).toBe(false)
      expect(validRate(value)).toBe(false)
    }
    expect(validAccuracy(1.1)).toBe(false)
    expect(validAccuracy(0)).toBe(true)
    expect(bestStrategyKey([{ key: 'fusion', total: 20, accuracy: null }])).toBeNull()
    expect(bestStrategyKey([{ key: 'fusion', total: 20, accuracy: 0 }, { key: 'process', total: 19, accuracy: 1 }])).toBe('fusion')
  })

  it('distinguishes failed reads and describes shadow-only eligibility', () => {
    expect(card).toContain('Autonomy diagnostics unavailable. Try refreshing.')
    expect(card).toContain('{:else if !loading && !loadError}')
    expect(card).toContain('Comparison data unavailable or not yet recorded.')
    expect(card).toContain('Only mode changes tagged “manual” count here.')
    expect(card).toContain('Historical target')
    expect(card).toContain('fusion cannot apply or override modes')
    expect(card).toContain('missing or stale signal votes are skipped')
    expect(card).toContain('validAccuracy(s.accuracy) ? s.accuracy * 100 : 0')
  })
})
