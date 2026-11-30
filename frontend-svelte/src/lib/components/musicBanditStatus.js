/** @typedef {{ title: string, period: string, alpha: number, beta: number, mean: number }} Arm */
/** @typedef {{ arm_count: number, total_selections: number, top_arms: Record<string, Record<string, Arm[]>> }} BanditStatus */

/** @param {unknown} value @returns {value is Record<string, unknown>} */
function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

/** @param {unknown} value @returns {value is number} */
function isCount(value) {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

/** @param {unknown} value @returns {value is string} */
function isText(value) {
  return typeof value === 'string' && value.trim().length > 0
}

/** @param {unknown} value @returns {value is BanditStatus} */
export function isBanditStatus(value) {
  if (!isRecord(value) || !isCount(value.arm_count) || !isCount(value.total_selections) || !isRecord(value.top_arms)) return false
  let rows = 0
  for (const [mode, byWeather] of Object.entries(value.top_arms)) {
    if (!isText(mode) || !isRecord(byWeather) || Object.keys(byWeather).length === 0) return false
    for (const [weather, arms] of Object.entries(byWeather)) {
      if (!isText(weather) || !Array.isArray(arms) || arms.length === 0 || arms.length > 5) return false
      rows += arms.length
      for (const arm of arms) {
        if (!isRecord(arm) || !isText(arm.title) || !isText(arm.period) ||
            typeof arm.alpha !== 'number' || !Number.isFinite(arm.alpha) || arm.alpha <= 0 ||
            typeof arm.beta !== 'number' || !Number.isFinite(arm.beta) || arm.beta <= 0 ||
            typeof arm.mean !== 'number' || !Number.isFinite(arm.mean) || arm.mean < 0 || arm.mean > 1) return false
      }
    }
  }
  return rows <= value.arm_count && (rows > 0 || value.arm_count === 0)
}
