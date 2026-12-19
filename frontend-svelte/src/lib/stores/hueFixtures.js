import { derived, get, writable } from 'svelte/store'
import { connected } from './connection.js'
import { ownerLoginTransport } from '../quietAtlas/brightnessSuggestionReview.js'
import { ownerLockChannelName, ownerLockEvent } from '../quietAtlas/ownerLockEvents.js'
import { bedroomReport, readHueFixtures, validHueAction } from '../quietAtlas/gradientLights.js'

const INVENTORY = '/api/lighting/fixtures'
const ROLE = INVENTORY + '/bedroom-gradient'
const POLL_MS = 15000
const MAX_AGE = 30000
const TIMEOUT = 8000

/** @typedef {import('../quietAtlas/gradientLights.js').HueFixture} HueFixture */
/** @typedef {{phase:string, fixtures:HueFixture[], lamp:HueFixture|null, missing:boolean,
 *    roleId:string|null, received:number, pending:boolean, note:string}} Snapshot */

/** @param {string|null} [roleId] @returns {Snapshot} */
function empty(phase = 'inactive', note = '', roleId = null) {
  return { phase, fixtures: [], lamp: null, missing: false, received: 0, pending: false, note, roleId }
}

const state = writable(empty())
export const hueFixtures = { subscribe: state.subscribe }
// After a failed refresh, keep only a slot in this owner's room total.
// A missing report must not turn two dark desk lamps into "All off".
export const bedroomGradient = derived(state, ({ lamp, roleId }) => lamp ? bedroomReport(lamp) :
  roleId ? { light_id: roleId, name: 'Bedroom Gradient', on: undefined, reachable: undefined } : null)
let active = null

export function refreshHueFixtures() { return active?.read() }

/** @param {HueFixture} fixture @param {Record<string, unknown>} action */
export function changeHueFixture(fixture, action) {
  return active?.send(fixture, action)
}

/** Subscribe once in the owner shell. The two responsive Home reveals share
 * the same inventory and single in-flight action. No guest or review startup. */
export function watchHueFixtures(page) {
  let stop = null
  const unsubscribe = page.subscribe(({ url }) => {
    const enabled = ['/', '/quiet-atlas/home', '/quiet-atlas/control', '/quiet-atlas/lighting/bedroom',
      '/quiet-atlas/settings', '/settings'].includes(url.pathname)
    if (enabled && !stop) stop = start()
    if (!enabled && stop) { stop(); stop = null }
  })
  return () => { unsubscribe(); stop?.() }
}

/** @param {string} path @param {AbortSignal} signal @param {object} [body] */
function request(path, signal, body) {
  return fetch(path, {
    mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal,
    ...(body ? { method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body) } : { method: 'GET' }),
  })
}

function start() {
  let closed = false
  let owner = false
  let locked = false
  let interrupted = false
  let channel = null
  /** @type {AbortController|null} */
  let controller = null
  let refreshTimer = 0
  let expiryTimer = 0
  const visible = () => !closed && !locked && get(connected) &&
    document.visibilityState === 'visible' && ownerLoginTransport(window.location)

  function clear(phase = 'inactive', note = '') {
    window.clearTimeout(refreshTimer)
    window.clearTimeout(expiryTimer)
    controller?.abort()
    controller = null
    state.set(empty(phase, note, phase === 'unavailable' ? get(state).roleId : null))
  }
  function lock() {
    locked = true
    owner = false
    clear('denied')
  }
  function suspend() {
    interrupted ||= get(state).pending
    owner = false
    clear()
  }
  function check() {
    if (locked) return
    suspend()
    if (visible()) void read(interrupted ? 'Request interrupted. Check the reported state before trying again.' : '')
  }

  /** @param {string} [note] @param {((lamp: HueFixture|null) => string)|null} [confirmed] */
  async function read(note = '', confirmed = null) {
    if (!visible() || controller) return
    window.clearTimeout(refreshTimer)
    const task = controller = new AbortController()
    const timer = window.setTimeout(() => task.abort(), TIMEOUT)
    if (!get(state).received) state.set(empty('checking', note, get(state).roleId))
    try {
      if (!owner) {
        const session = await request('/api/owner/session', task.signal)
        if (!session.ok && ![401,403].includes(session.status)) throw new Error('Owner access unavailable')
        const authorized = session.ok && (await session.json())?.authenticated === true
        if (controller !== task || !visible()) return
        if (!authorized) { lock(); return }
        owner = true
      }
      const response = await request(INVENTORY, task.signal)
      if (controller !== task || !visible()) return
      if (response.status === 401 || response.status === 403) { lock(); return }
      const data = response.ok && await response.json()
      if (controller !== task || !visible()) return
      const snapshot = readHueFixtures(data)
      if (!snapshot || task.signal.aborted) {
        clear('unavailable', confirmed ? 'Request accepted, but Hue readback is unavailable.' : note || (data?.secure === false
          ? 'The secure Hue connection is unavailable.' : 'Hue discovery is unavailable.'))
        return
      }
      interrupted = false
      if (confirmed) note = confirmed(snapshot.lamp)
      const received = Date.now()
      const roleId = snapshot.lamp?.id ?? null
      window.clearTimeout(expiryTimer)
      expiryTimer = window.setTimeout(() => {
        if (get(state).received === received) state.set(empty('stale', 'The Hue report is out of date.', roleId))
      }, MAX_AGE)
      state.set({ ...snapshot, phase: 'ready', received, pending: false, note, roleId })
    } catch {
      if (controller === task) clear('unavailable', confirmed
        ? 'Request accepted, but Hue readback is unavailable.' : note || 'Couldn’t check Hue. Try refreshing.')
    } finally {
      window.clearTimeout(timer)
      if (controller === task) controller = null
      if (!controller && visible()) {
        window.clearTimeout(refreshTimer)
        refreshTimer = window.setTimeout(() => void read(), POLL_MS)
      }
    }
  }

  async function send(fixture, action) {
    const current = get(state)
    const age = Date.now() - current.received
    if (!owner || !visible() || current.phase !== 'ready' || current.pending ||
        !current.fixtures.includes(fixture) || !validHueAction(fixture, action) ||
        (action.enabled === true && current.lamp)) return
    if (age < 0 || age >= MAX_AGE) { check(); return }

    // A manual action supersedes a periodic read. Only fresh, authorized
    // readback may change the displayed lamp or enable another action.
    controller?.abort()
    window.clearTimeout(refreshTimer)
    window.clearTimeout(expiryTimer)
    const task = controller = new AbortController()
    const timer = window.setTimeout(() => task.abort(), TIMEOUT)
    state.set({ ...current, pending: true, note: 'Sending request…' })
    let note = 'Result uncertain. Check the lamp before trying again.'
    let confirmed = null
    try {
      const linking = 'enabled' in action
      const response = await request(linking ? ROLE : ROLE + '/state', task.signal,
        { token: fixture.token, ...action })
      if (controller !== task || !visible()) return
      if (response.status === 401 || response.status === 403) { lock(); return }
      const result = await response.json()
      if (controller !== task || !visible() || task.signal.aborted) return
      if (response.ok && result?.status === 'acknowledged') {
        confirmed = currentLamp => {
          if (linking) {
            if (!action.enabled && !currentLamp) return 'Lamp unlinked. It stays paired with Hue.'
            // Binding rotates the token. Only the new owner report defines the current role.
            if (action.enabled && currentLamp) return 'Link request accepted. Showing the latest Bedroom report.'
          } else if (currentLamp?.token === fixture.token && currentLamp.reachable) {
            if (action.resume && !currentLamp.manual) return 'Auto resumed. The next lighting change will apply.'
            if (typeof action.on === 'boolean' && currentLamp.on === action.on) return 'Hue reports the lamp is ' + (action.on ? 'on.' : 'off.')
            if (action.brightness && currentLamp.brightness === action.brightness) return 'Hue reports ' + action.brightness + '% brightness.'
            // xy conversion and the lamp gamut can change the reported hex values.
            if (action.color || action.points) return 'Color request accepted. Showing the latest Hue report.'
          }
          return 'Request accepted, but the latest Hue report differs. Check before trying again.'
        }
        if (!linking && !action.resume) {
          state.update(previous => ({ ...previous, note: 'Checking the latest Hue report…' }))
          await new Promise(resolve => window.setTimeout(resolve, 600))
        }
      } else if (response.status === 409 && result?.detail === 'changed') {
        note = 'The lamp changed. Check the latest report before adjusting it.'
      } else if (response.status === 409 && result?.detail === 'conflict') {
        note = 'Change blocked. Another control may be using this lamp.'
      } else if (response.status === 422) note = 'Hue rejected that setting. Check the available controls.'
      else if (response.status === 503) note = 'Lamp unavailable. Check its connection before trying again.'
    } catch { /* A lost reply must never trigger a second PUT. */ }
    finally {
      window.clearTimeout(timer)
      if (controller === task && visible()) {
        controller = null
        await read(note, confirmed)
      }
    }
  }

  active = { read, send }
  try {
    channel = new BroadcastChannel(ownerLockChannelName)
    channel.addEventListener('message', e => { if (e.data === 'locked') lock() })
  } catch { /* Each inventory read and action also checks direct owner access. */ }
  window.addEventListener(ownerLockEvent, lock)
  window.addEventListener('pagehide', suspend)
  window.addEventListener('pageshow', check)
  document.addEventListener('visibilitychange', check)
  const unsubscribe = connected.subscribe(check)
  return () => {
    closed = true
    unsubscribe()
    active = null
    suspend()
    channel?.close()
    window.removeEventListener(ownerLockEvent, lock)
    window.removeEventListener('pagehide', suspend)
    window.removeEventListener('pageshow', check)
    document.removeEventListener('visibilitychange', check)
  }
}
