/** Validate reported counts without inferring missing health or watering data. */
export function plantSummary(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const keys = ['total', 'needs_water', 'overdue', 'healthy', 'needs_attention']
  for (const key of keys) {
    const count = value[key]
    if (count == null && key !== 'total') continue
    if (!Number.isSafeInteger(count) || count < 0) return null
  }
  const { total, needs_water, overdue, healthy, needs_attention } = value
  if (keys.slice(1).some((key) => value[key] != null && value[key] > total)) return null
  if (overdue != null && needs_water != null && overdue > needs_water) return null
  if (healthy != null && needs_attention != null && healthy + needs_attention > total) return null
  const next = value.next_watering
  const nextWatering = next && typeof next.plant === 'string' && next.plant.trim() &&
    typeof next.label === 'string' && next.label.trim()
    ? { plant: next.plant, label: next.label } : null
  return { total, needs_water: needs_water ?? null, overdue: overdue ?? null, healthy: healthy ?? null, needs_attention: needs_attention ?? null, next_watering: nextWatering }
}

export function allPlantsHappy(summary) {
  return summary.total > 0 && summary.healthy === summary.total &&
    summary.needs_attention === 0 && summary.needs_water === 0 && summary.overdue === 0
}
