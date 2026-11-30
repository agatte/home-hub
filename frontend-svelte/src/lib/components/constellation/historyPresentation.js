import { parseEventTimestamp } from '../../quietAtlas/eventTimestamp.js'
import { decisionDisplayMode, decisionModeLabel } from '../sector-board/decisionPresentation.js'

/** @param {unknown} value @returns {value is Record<string, any>} */
function record(value) { return value !== null && typeof value === 'object' && !Array.isArray(value) }
/** @param {unknown} value @returns {value is string} */
function mode(value) { return typeof value === 'string' && value.trim().length > 0 }
const reportedModes = new Set(['general', 'away', 'winding_down', 'sleeping', 'gaming', 'working', 'watching', 'social', 'relax', 'cooking', 'gameday', 'idle'])
/** @param {unknown} value */
function displayMode(value) {
  return typeof value === 'string' && reportedModes.has(value) ? decisionDisplayMode(value, null) : 'unknown'
}
/** @param {unknown} value */
function percent(value) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1
    ? `${Math.round(value * 100)}%` : null
}

// Resolution and output are both built from effective_mode; resolution takes precedence.
/** @param {unknown} entry */
function rawHistoricalMode(entry) {
  if (!record(entry)) return 'unknown'
  const resolved = record(entry.resolution) ? entry.resolution.effective_mode : null
  const output = record(entry.output) ? entry.output.mode : null
  return mode(resolved) ? resolved : output
}

/** @param {unknown} entry */
export function historicalMode(entry) {
  return displayMode(rawHistoricalMode(entry))
}

/** @param {unknown} entry */
export function historicalDescription(entry) {
  if (!record(entry)) return 'History entry unavailable'
  const actual = decisionModeLabel(historicalMode(entry))
  const parts = [`Actual: ${actual}`]
  const fusion = entry.fusion
  if (record(fusion)) {
    if (fusion.evidence_status === 'sufficient' && displayMode(fusion.fused_mode) !== 'unknown') {
      const candidate = decisionModeLabel(displayMode(fusion.fused_mode))
      const confidence = percent(fusion.fused_confidence)
      parts.push(`Shadow fusion candidate: ${candidate}${confidence ? ` (${confidence})` : ''}`)
      if (fusion.schema_version === 2 && fusion.agreement_semantics === 'support_consensus_v2') {
        const consensus = percent(fusion.consensus), coverage = percent(fusion.coverage)
        if (consensus) parts.push(`Weighted consensus ${consensus}`)
        if (coverage) parts.push(`Coverage ${coverage}`)
      }
    } else parts.push('Shadow fusion evidence unavailable')
  } else if (fusion != null) parts.push('Shadow fusion evidence unavailable')
  // Preserve the recorded input as a report, not a claim that it caused the effective mode.
  const input = record(entry.resolution) ? entry.resolution.winning_input : null
  if (input === 'manual_override' || input === 'activity' || input === 'time_of_day') {
    parts.push('Reported input: ' + input.replace(/_/g, ' '))
  }
  return parts.join(' \u00b7 ')
}

/** @param {unknown} value */
export function historyRows(value) {
  if (!Array.isArray(value)) return { status: 'invalid', rows: [] }
  if (!value.length) return { status: 'empty', rows: [] }
  return { status: value.some((entry) => !record(entry) || !reportedModes.has(rawHistoricalMode(entry))) ? 'partial' : 'available', rows: [...value].reverse() }
}

// PipelineBroadcaster emits aware Indianapolis timestamps, unlike naive UTC event timestamps.
/** @param {unknown} value @param {number} [now] */
export function historyTime(value, now = Date.now()) {
  const at = typeof value === 'string' && /(?:Z|[+-]\d\d:\d\d)$/.test(value) ? parseEventTimestamp(value) : null
  if (at === null || at > now) return { time: 'Time unavailable', ago: '' }
  const seconds = (now - at) / 1000
  const ago = seconds < 60 ? 'just now' : seconds < 3600 ? `${Math.floor(seconds / 60)}m ago` : seconds < 86400 ? `${Math.floor(seconds / 3600)}h ago` : `${Math.floor(seconds / 86400)}d ago`
  return { time: new Date(at).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'America/Indiana/Indianapolis' }), ago }
}
