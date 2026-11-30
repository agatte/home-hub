import { modeLabel } from '../../theme.js'

// Only the displayed actual mode can receive a matching fusion score.
// Fusion is advisory evidence, not the engine's execution confidence.
/** @param {unknown} mode @param {any} fusion @returns {number | null} */
export function matchingFusionConfidence(mode, fusion) {
  const score = fusion?.fused_confidence
  if (typeof mode !== 'string' || !mode || mode === 'unknown' ||
    fusion?.evidence_status !== 'sufficient' || fusion?.fused_mode !== mode ||
    typeof score !== 'number' || !Number.isFinite(score) || score < 0 || score > 1) return null
  return score
}

/** @param {unknown} mode @param {unknown} houseState @returns {string} */
export function decisionDisplayMode(mode, houseState) {
  if (typeof mode !== 'string' || !mode) return 'unknown'
  if (mode !== 'idle') return mode
  if (houseState === 'away' || houseState === 'sleeping' || houseState === 'winding_down') return houseState
  return houseState === 'home' ? 'general' : 'unknown'
}

/** @param {string} mode */
export function decisionModeLabel(mode) {
  if (mode === 'winding_down') return 'Winding Down'
  if (mode === 'general') return 'General'
  if (mode === 'away') return 'Away'
  if (mode === 'sleeping') return 'Sleeping'
  if (mode === 'unknown' || mode === 'idle') return 'Unknown'
  return modeLabel(mode)
}

/** @param {number | null} score */
export function fusionConfidenceLabel(score) {
  return typeof score === 'number' && Number.isFinite(score) && score >= 0 && score <= 1
    ? 'Fusion ' + Math.round(score * 100) + '%' : 'No matching fusion'
}
