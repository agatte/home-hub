/** @param {unknown} value
 * @returns {number | null}
 */
export function reportedCount(value) {
  return typeof value === 'number' && Number.isFinite(value) && Number.isInteger(value) && value >= 0 ? value : null
}
