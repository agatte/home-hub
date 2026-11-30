/** Diagnostic values must be finite and within their reported domains. */
export function validRate(value) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}

export function validAccuracy(value) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1
}

export function bestStrategyKey(strategies) {
  const eligible = strategies.filter(s => Number.isSafeInteger(s.total) && s.total >= 20 && validAccuracy(s.accuracy))
  return eligible.length ? eligible.reduce((a, b) => a.accuracy >= b.accuracy ? a : b).key : null
}
