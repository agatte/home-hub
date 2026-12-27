import { parseEventTimestamp } from '../quietAtlas/eventTimestamp.js'

/** @param {unknown} value */
export function remediationMode(value) {
  return value === 'disabled' || value === 'autonomous' || value === 'propose_only' ? value : 'unknown'
}

/** @param {unknown} value */
export function remediationCount(value) {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? String(value) : 'Unknown'
}

/** @param {unknown} value */
export function remediationHistory(value) {
  if (!Array.isArray(value)) return null
  const ids = new Set()
  for (const row of value) {
    if (!row || typeof row !== 'object' || !Number.isSafeInteger(row.id) || row.id <= 0 ||
      ids.has(row.id) || typeof row.action !== 'string' || !row.action.trim() ||
      !['pending', 'executed', 'proposed', 'skipped', 'error'].includes(row.result)) return null
    ids.add(row.id)
  }
  return value.map(row => ({ id: row.id, action: row.action, result: row.result,
      detail: typeof row.detail === 'string' ? row.detail : '', timestamp: row.timestamp }))
}
/** @param {unknown} value @param {number} [now] */
export function remediationTimeAgo(value, now = Date.now()) {
  const then = parseEventTimestamp(value)
  if (then === null || !Number.isFinite(now) || then > now) return 'Time unknown'
  const seconds = Math.floor((now - then) / 1000)
  if (seconds < 60) return `${seconds}s ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}
