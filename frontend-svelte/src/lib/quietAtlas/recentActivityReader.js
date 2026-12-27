import {
  recentActivityConnectionChanged, invalidateRecentActivity,
  beginRecentActivityRead, acceptRecentActivityRead, failRecentActivityRead,
} from './recentActivityLog.js'

/** @typedef {ReturnType<typeof import('./recentActivityLog.js').newRecentActivityLog>} ActivityLog */

/**
 * Each mount owns its reads. The page keeps its existing age and poll timers
 * so Home can tick its context, light palette and history together.
 * @param {ActivityLog} log
 * @param {(log: ActivityLog, now?: number) => void} report
 */
export function createRecentActivityReader(log, report) {
  /** @type {AbortController | null} */
  let controller = null
  let failures = 0
  let nextPollAt = 0
  let disposed = false

  function abort() {
    controller?.abort()
    controller = null
  }

  /** @param {ActivityLog} result */
  function settle(result) {
    if (disposed || result === log) return
    log = result
    const now = Date.now()
    failures = log.failed ? Math.min(3, failures + 1) : 0
    nextPollAt = now + (failures ? 30000 * failures : 60000)
    report(log, now)
  }

  async function refresh() {
    if (disposed || document.visibilityState !== 'visible') return
    const { state, ticket } = beginRecentActivityRead(log)
    if (!ticket) return
    log = state
    report(log)
    const request = new AbortController()
    controller = request
    const timeout = window.setTimeout(() => request.abort(), 8000)
    nextPollAt = Date.now() + 60000
    try {
      const response = await fetch('/api/events/activity?days=1&limit=6&offset=0', {
        signal: request.signal, cache: 'no-store',
      })
      if (!response.ok) throw new Error('Activity history unavailable')
      const body = await response.json()
      settle(acceptRecentActivityRead(log, ticket, body, Date.now()))
    } catch {
      settle(failRecentActivityRead(log, ticket))
    } finally {
      window.clearTimeout(timeout)
      if (controller === request) controller = null
    }
  }

  return {
    /** @param {boolean} available */
    connectionChanged(available) {
      if (disposed) return
      abort()
      const wasConnected = log.connected
      log = recentActivityConnectionChanged(log, available)
      report(log, Date.now())
      if (available && !wasConnected && document.visibilityState === 'visible') {
        failures = 0
        void refresh()
      }
    },
    visibilityChanged() {
      if (disposed) return
      abort()
      log = invalidateRecentActivity(log)
      report(log, Date.now())
      if (log.connected) void refresh()
    },
    poll() {
      if (log.connected && !log.pending && Date.now() >= nextPollAt) void refresh()
    },
    dispose() {
      disposed = true
      abort()
      log = invalidateRecentActivity(log)
    },
  }
}
