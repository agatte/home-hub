// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { matchingFusionConfidence, decisionDisplayMode, decisionModeLabel, fusionConfidenceLabel } from '../../src/lib/components/sector-board/decisionPresentation.js'

describe('decision board presentation', () => {
  const report = { evidence_status: 'sufficient', fused_mode: 'working', fused_confidence: 0.85 }

  it('attributes a matching reported score to fusion, not execution', () => {
    expect(fusionConfidenceLabel(matchingFusionConfidence('working', report))).toBe('Fusion 85%')
    expect(matchingFusionConfidence('watching', report)).toBeNull()
    expect(fusionConfidenceLabel(matchingFusionConfidence('watching', report))).toBe('No matching fusion')
  })

  it('distinguishes missing and insufficient evidence from a reported zero', () => {
    expect(matchingFusionConfidence('working', null)).toBeNull()
    expect(matchingFusionConfidence('working', { ...report, evidence_status: 'insufficient', fused_confidence: 0 })).toBeNull()
    expect(matchingFusionConfidence('working', { ...report, evidence_status: undefined })).toBeNull()
    expect(fusionConfidenceLabel(matchingFusionConfidence('working', { ...report, fused_confidence: 0 }))).toBe('Fusion 0%')
  })

  it.each([undefined, null, NaN, Infinity, -0.01, 1.01, '0.85'])('rejects invalid scores %s', (score) => {
    expect(matchingFusionConfidence('working', { ...report, fused_confidence: score })).toBeNull()
  })

  it('does not expose startup idle as an actual visible state', () => {
    expect(decisionModeLabel(decisionDisplayMode('idle', null))).toBe('Unknown')
    expect(decisionModeLabel(decisionDisplayMode('idle', 'away'))).toBe('Away')
    expect(decisionModeLabel(decisionDisplayMode('idle', 'home'))).toBe('General')
    expect(decisionModeLabel(decisionDisplayMode('idle', 'sleeping'))).toBe('Sleeping')
    expect(decisionModeLabel(decisionDisplayMode('idle', 'winding_down'))).toBe('Winding Down')
    expect(decisionDisplayMode('working', 'home')).toBe('working')
    expect(decisionModeLabel(decisionDisplayMode(null, null))).toBe('Unknown')
  })
})
