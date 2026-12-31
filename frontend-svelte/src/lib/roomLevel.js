// Relative levels in dBFS only. No calibrated loudness or speech inference.
/** @param {number[]} levels */
export function sustainedRise(levels) {
  if (levels.length < 44) return false
  const baseline = levels.slice(0,20).sort((a,b) => a-b)
  const current = levels.slice(-24)
  const reference = baseline[10]
  if (![...baseline,...current].every(Number.isFinite) || reference < -75 || reference > -18 ||
      baseline[16] - baseline[3] > 10 || current.some(v => v > -3)) return false
  return current.filter(level => level >= reference + 8).length >= 21
}
