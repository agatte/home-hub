// Game Day store — fed by the central WS dispatcher (init.js) and primed
// from REST on page mount. Slice C of the Phase B fleet (docs/GAMEDAY_SPEC.md
// §4.4 / §4.5). Backend shape mirrors GameDayService's GameDayState +
// PlayEvent dataclasses serialized via dataclasses.asdict.

import { writable } from 'svelte/store'
import { apiGet } from '$lib/api.js'
import { HubSocket } from '$lib/ws.js'

/**
 * @typedef {Object} GamedayStoreState
 * @property {any | null} state          — GameDayState dict, or null when no game today
 * @property {any | null} lastPlay        — most recent PlayEvent dict (from gameday_play WS)
 * @property {any | null} viewerState     - media-clock-aligned GameDayState snapshot
 * @property {{kind: string, text: string, anchor: string} | null} commentary
 * @property {any | null} viewerSync      - viewer-clock authority/diagnostic status
 * @property {boolean} viewerSyncLoaded    - viewer-sync authority status has been resolved
 * @property {any | null} lastCelebration — {sequence_key, started_at} from gameday_celebration WS
 * @property {Array<any>} schedule        — next-N upcoming game dicts from /api/gameday/schedule
 * @property {boolean} scheduleLoaded     — false until first /schedule REST call resolves
 * @property {boolean} scheduleFailed     — schedule read failed or returned an invalid shape
 */

/** @type {GamedayStoreState} */
const initial = {
  state: null,
  lastPlay: null,
  viewerState: null,
  commentary: null,
  viewerSync: null,
  viewerSyncLoaded: false,
  lastCelebration: null,
  schedule: [],
  scheduleLoaded: false,
  scheduleFailed: false,
}

/** @type {import('svelte/store').Writable<GamedayStoreState>} */
export const gameday = writable(initial)

// REST priming and WebSocket delivery can race on mount. Revisions ensure a
// slower REST response never overwrites a newer live frame/status.
let stateRevision = 0
let commentaryRevision = 0
let viewerAuthorityRevision = 0
let feedGeneration = 0

/**
 * Route a `gameday_*` WebSocket message into the store. Called from the
 * central dispatcher in src/lib/stores/init.js once main session wires it
 * up post-merge. Slice C does not modify init.js.
 * @param {string} type
 * @param {any} data
 */
export function dispatchGamedayMessage(type, data) {
  if (type === 'gameday_state') {
    stateRevision += 1
    // Backend emits {"status": "no-game"} sentinel when no game is scheduled;
    // collapse that to null so consumers can `$gameday.state ?? fallback`.
    gameday.update((prev) => ({
      ...prev,
      state: data?.status === 'no-game' ? null : data,
      commentary: data?.status === 'no-game' ? null : prev.commentary,
    }))
  } else if (type === 'gameday_viewer_state') {
    viewerAuthorityRevision += 1
    gameday.update((prev) => ({
      ...prev,
      viewerState: data?.status === 'no-game' ? null : data,
      commentary: !data || data.status === 'no-game' ? null : prev.commentary,
    }))
  } else if (type === 'gameday_viewer_sync') {
    viewerAuthorityRevision += 1
    const invalidatesFrame = data?.reason === 'new_session' || data?.reason === 'backward_seek'
    gameday.update((prev) => ({
      ...prev,
      viewerSync: data,
      viewerSyncLoaded: true,
      viewerState: invalidatesFrame ? null : prev.viewerState,
      commentary: invalidatesFrame || data?.reason === 'forward_seek' ? null : prev.commentary,
    }))
  } else if (type === 'gameday_commentary') {
    commentaryRevision += 1
    gameday.update((prev) => ({ ...prev, commentary: data ?? null }))
  } else if (type === 'gameday_play') {
    gameday.update((prev) => ({ ...prev, lastPlay: data }))
  } else if (type === 'gameday_celebration') {
    gameday.update((prev) => ({ ...prev, lastCelebration: data }))
  }
}

/**
 * Start a Game-Day-only live feed for isolated presentation surfaces.
 * Avoids bootstrapping unrelated kiosk stores while preserving live WS state.
 */
export function initGamedayFeed() {
  // A newly owned feed must not paint a retained frame from an earlier route
  // visit before current viewer authority is resolved. Invalidate any older
  // in-flight REST prime at the same time.
  let generation = ++feedGeneration
  let connected = false
  gameday.set({ ...initial })

  // Prefer a snapshot taken after subscription. If opening the socket is
  // slow or fails, still let the page show a provisional REST snapshot.
  const fallback = setTimeout(() => fetchGamedayInitial(generation), 1000)

  const socket = new HubSocket(
    (msg) => {
      if (generation !== feedGeneration) return
      const { type, data } = /** @type {{ type: string, data: any }} */ (msg)
      if (['gameday_state', 'gameday_viewer_state', 'gameday_viewer_sync', 'gameday_play', 'gameday_celebration', 'gameday_commentary'].includes(type)) {
        dispatchGamedayMessage(type, data)
      }
    },
    (online) => {
      if (generation !== feedGeneration || connected === online) return
      connected = online
      clearTimeout(fallback)
      generation = ++feedGeneration
      gameday.set({ ...initial })
      if (online) fetchGamedayInitial(generation)
    },
  )
  socket.connect()
  return () => {
    clearTimeout(fallback)
    if (feedGeneration === generation) {
      feedGeneration += 1
      gameday.set({ ...initial })
    }
    socket.close()
  }
}

/**
 * Best-effort REST priming. Failures are swallowed because the WebSocket
 * feed may still provide state once the backend is available.
 */
export async function fetchGamedayInitial(generation = feedGeneration) {
  if (generation !== feedGeneration) return
  // Resolve viewer authority before canonical score/clock. Pages fail safe
  // while this is unknown, preventing a canonical future-state flash on mount.
  const stateRevisionAtStart = stateRevision
  const commentaryRevisionAtStart = commentaryRevision
  const viewerAuthorityRevisionAtStart = viewerAuthorityRevision
  try {
    const viewerSync = /** @type {any} */ (await apiGet('/api/gameday/viewer-sync'))
    if (generation !== feedGeneration) return
    // /viewer-sync returns status + frame as one authority snapshot. If any
    // newer WS viewer status OR frame arrived while REST was in flight, keep
    // both live values together; never combine new authority with an old frame.
    if (viewerAuthorityRevision === viewerAuthorityRevisionAtStart) {
      gameday.update((prev) => ({
        ...prev,
        viewerSync,
        viewerSyncLoaded: true,
        viewerState: viewerSync?.viewer_state ?? null,
        // A live report or explicit clear wins without discarding the REST clock.
        commentary: commentaryRevision === commentaryRevisionAtStart
          ? (viewerSync?.commentary ?? null)
          : prev.commentary,
      }))
    }
  } catch (_) {
    /* WS may still resolve viewer authority; leave fail-safe status unknown. */
  }
  // Cleanup can happen while an API request is pending or failing. Never
  // chain another request after this feed loses ownership.
  if (generation !== feedGeneration) return

  try {
    const state = /** @type {any} */ (await apiGet('/api/gameday/state'))
    if (generation !== feedGeneration) return
    gameday.update((prev) => ({
      ...prev,
      state: stateRevision === stateRevisionAtStart
        ? (state?.status === 'no-game' ? null : state)
        : prev.state,
    }))
  } catch (_) {
    /* swallow ? WS will fill in */
  }
  if (generation !== feedGeneration) return

  try {
    const schedule = /** @type {any} */ (await apiGet('/api/gameday/schedule'))
    if (generation !== feedGeneration) return
    if (!Array.isArray(schedule)) throw new Error('Invalid schedule response')
    gameday.update((prev) => ({
      ...prev,
      schedule,
      scheduleLoaded: true,
      scheduleFailed: false,
    }))
  } catch (_) {
    if (generation !== feedGeneration) return
    gameday.update((prev) => ({ ...prev, schedule: [], scheduleLoaded: true, scheduleFailed: true }))
  }
}
