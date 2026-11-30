/** Presentation helpers for the read-only /api/vitals projection. */
const unknown = '—'

/** @param {unknown} status */
export function vitalStatus(status) {
  return status === 'ok' || status === 'warn' || status === 'error' ? status : 'unknown'
}

/** @param {unknown} value @param {number} min @param {number} max */
function validNumber(value, min, max) {
  return typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max
}

/** @param {unknown} value */
function count(value) {
  if (!validNumber(value, 0, Number.MAX_SAFE_INTEGER) || !Number.isInteger(value)) return unknown
  const n = /** @type {number} */ (value)
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`
  return String(n)
}

/** @param {unknown} value */
function connectivity(value) {
  return value === true ? 'on' : value === false ? 'off' : unknown
}

/** @param {any} metrics */
export function buildVitalChips(metrics) {
  const m = metrics && typeof metrics === 'object' && !Array.isArray(metrics) ? metrics : {}
  /** @type {{key: string, label: string, value: string, status: string, icon: 'radio' | 'activity' | 'shield' | 'thermometer' | 'memory' | 'disk' | 'wifi'}[]} */
  const chips = []
  /** @param {string} key @param {string} label @param {string} value @param {unknown} status @param {'radio' | 'activity' | 'shield' | 'thermometer' | 'memory' | 'disk' | 'wifi'} icon */
  const add = (key, label, value, status, icon) => chips.push({ key, label, value, status: vitalStatus(status), icon })
  if (m.hue) add('hue', 'Hue', connectivity(m.hue.connected), m.hue.status, 'radio')
  if (m.sonos) add('sonos', 'Sonos', connectivity(m.sonos.connected), m.sonos.status, 'radio')
  if (m.fusion) {
    const c = m.fusion.confidence
    const value = m.fusion.evidence_status === 'sufficient' && typeof m.fusion.mode === 'string' && m.fusion.mode.trim() !== '' && validNumber(c, 0, 1)
      ? `${Math.round(c * 100)}%` : unknown
    add('fusion', 'ML', value, m.fusion.status, 'activity')
  }
  if (m.pihole) add('pihole', 'PiHole', count(m.pihole.blocked), m.pihole.status, 'shield')
  if (m.cpu_temp) add('cpu', 'CPU', validNumber(m.cpu_temp.celsius, -Infinity, Infinity) ? `${m.cpu_temp.celsius}°` : unknown, m.cpu_temp.status, 'thermometer')
  if (m.memory) add('memory', 'Mem', validNumber(m.memory.percent, 0, 100) ? `${m.memory.percent}%` : unknown, m.memory.status, 'memory')
  if (m.disk) add('disk', 'Disk', validNumber(m.disk.percent, 0, 100) ? `${m.disk.percent}%` : unknown, m.disk.status, 'disk')
  if (m.websocket_clients !== undefined) {
    const valid = validNumber(m.websocket_clients, 0, Number.MAX_SAFE_INTEGER) && Number.isInteger(m.websocket_clients)
    add('ws', 'WS', valid ? String(m.websocket_clients) : unknown, valid ? 'ok' : 'unknown', 'wifi')
  }
  return chips
}

/** @param {any} report */
export function normalizeVitalReport(report) {
  if (!report || typeof report !== 'object' || Array.isArray(report) ||
      vitalStatus(report.status) === 'unknown' || !report.metrics ||
      typeof report.metrics !== 'object' || Array.isArray(report.metrics)) {
    return { status: 'unknown', metrics: {} }
  }
  return { status: report.status, metrics: report.metrics }
}
/** Ensure only the latest started request can publish its result. */
export function latestVitalRefresh() {
  let sequence = 0
  return {
    /** @param {() => Promise<any>} read @param {(value: any) => void} publish */
    async refresh(read, publish) {
      const current = ++sequence
      try {
        const value = await read()
        if (current === sequence) publish(normalizeVitalReport(value))
      } catch {
        if (current === sequence) publish({ status: 'error', metrics: {} })
      }
    },
    invalidate() { sequence++ },
  }
}
