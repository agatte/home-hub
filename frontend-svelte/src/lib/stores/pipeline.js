// Decision pipeline store — real-time snapshot of all automation inputs,
// priority resolution, and final output state.

import { writable } from 'svelte/store'
import { parseEventTimestamp } from '../quietAtlas/eventTimestamp.js'

/** @type {import('svelte/store').Writable<{ current: any, history: any[], historyIssue?: string, loading?: boolean }>} */
export const pipeline = writable({
  current: null,
  history: [],
})

// The live broadcast and the 30-entry snapshot can arrive in either order.
// The engine stamps a row before adding it to the ring and broadcasting it.
/** @param {any} snapshot */
function reportedAt(snapshot) {
  const mode = snapshot?.resolution?.effective_mode ?? snapshot?.output?.mode
  const stamp = snapshot?.timestamp
  if (typeof mode !== 'string' || !mode.trim() || typeof stamp !== 'string'
      || !/(?:Z|[+-]\d\d:\d\d)$/.test(stamp)) return null
  return parseEventTimestamp(stamp)
}

/** @param {any} data */
export function receivePipeline(data) {
  const at = reportedAt(data)
  if (at === null) return
  pipeline.update(prev => {
    const current = reportedAt(prev.current)
    if (current !== null && at <= current) return prev
    return { current: data, history: [...prev.history.slice(-29), data] }
  })
}

/** @param {any} report */
export function backfillPipeline(report) {
  const at = reportedAt(report?.current)
  if (at === null || !Array.isArray(report.history)) throw new Error()
  pipeline.update(live => {
    const rows = report.history.slice(-30)
    const latest = reportedAt(live.current)
    if (latest === null) return { current: report.current, history: rows }
    const unique = new Map()
    for (const row of [...rows, ...live.history]) {
      const time = reportedAt(row)
      if (time !== null) unique.set(time, row)
    }
    const history = [...unique].sort(([a], [b]) => a - b).slice(-30).map(([, row]) => row)
    return { current: at > latest ? report.current : live.current, history }
  })
}
