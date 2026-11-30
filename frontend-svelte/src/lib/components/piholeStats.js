/** @param {unknown} value @returns {value is number} */
export function isCount(value) {
  return typeof value === 'number' && Number.isFinite(value) && Number.isInteger(value) && value >= 0
}

/** @param {unknown} value */
export function formatCount(value) {
  if (!isCount(value) || typeof value !== 'number') return 'Unknown'
  if (value >= 1_000_000) return (value / 1_000_000).toFixed(1) + 'M'
  if (value >= 1_000) return (value / 1_000).toFixed(1) + 'K'
  return value.toLocaleString()
}

/** @param {unknown} value */
export function formatPercent(value) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100
    ? `${value}%` : 'Unknown'
}

/** @param {unknown} response */
export function summaryFromResponse(response) {
  if (!response || typeof response !== 'object' || !('status' in response) || response.status !== 'ok' || !('pihole' in response)) return null
  const summary = response.pihole
  return summary && typeof summary === 'object' && !Array.isArray(summary)
    ? /** @type {Record<string, unknown>} */ (summary) : null
}
