import { beforeEach, describe, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'

const socket = vi.hoisted(() => ({
  message: (packet) => { throw new Error('Socket not initialized') },
  connection: (connected) => { throw new Error('Socket not initialized') },
}))
vi.mock('$lib/ws.js', () => ({
  HubSocket: class {
    constructor(message, connection) { socket.message = message; socket.connection = connection }
    connect() { socket.connection(false) }
    close() {}
  },
}))
vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))

import { apiGet } from '$lib/api.js'
import { dispatchGamedayMessage, fetchGamedayInitial, initGamedayFeed, gameday } from '$lib/stores/gameday.js'

beforeEach(() => {
  vi.mocked(apiGet).mockReset()
  gameday.set({
    state: null,
    lastPlay: null,
    commentary: null,
    viewerState: null,
    viewerSync: null,
    viewerSyncLoaded: false,
    lastCelebration: null,
    schedule: [],
    scheduleLoaded: false,
    scheduleFailed: false,
  })
})

describe('Game Day viewer sync store', () => {
  it.each([null, { games: [] }, new Error('offline')])('marks an invalid or failed schedule unavailable', async (result) => {
    vi.mocked(apiGet).mockResolvedValueOnce({}).mockResolvedValueOnce({ status: 'no-game' })
    if (result instanceof Error) vi.mocked(apiGet).mockRejectedValueOnce(result)
    else vi.mocked(apiGet).mockResolvedValueOnce(result)
    await fetchGamedayInitial()
    expect(get(gameday)).toMatchObject({ schedule: [], scheduleLoaded: true, scheduleFailed: true })
  })

  it('accepts an empty schedule as a successful read', async () => {
    vi.mocked(apiGet).mockResolvedValueOnce({}).mockResolvedValueOnce({ status: 'no-game' }).mockResolvedValueOnce([])
    await fetchGamedayInitial()
    expect(get(gameday)).toMatchObject({ schedule: [], scheduleLoaded: true, scheduleFailed: false })
  })
  it('cannot show a previous game on re-entry when the current read fails', async () => {
    dispatchGamedayMessage('gameday_state', { status: 'final', score_colts: 31, score_opp: 17 })
    dispatchGamedayMessage('gameday_play', { description: 'Final play' })
    vi.mocked(apiGet).mockResolvedValueOnce({ enabled: false }).mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce([])
    const stop = initGamedayFeed()
    try {
      expect(get(gameday).state).toBeNull()
      socket.connection(true)
      await vi.waitFor(() => expect(get(gameday).scheduleLoaded).toBe(true))
      expect(get(gameday)).toMatchObject({ state: null, lastPlay: null, viewerSyncLoaded: true })
      dispatchGamedayMessage('gameday_state', { status: 'in-progress', clock: '9:00' })
      expect(get(gameday).state.clock).toBe('9:00')
    } finally {
      stop()
    }
    expect(get(gameday).state).toBeNull()
  })

  it('rechecks missed expiry once on reconnect and rejects late reads from prior connections', async () => {
    const oldRead = Promise.withResolvers()
    const reconnect = Promise.withResolvers()
    const getState = vi.mocked(apiGet)
    getState.mockResolvedValueOnce({ enabled: false }).mockReturnValueOnce(oldRead.promise)
      .mockResolvedValueOnce({ enabled: false }).mockResolvedValueOnce({ status: 'no-game' }).mockResolvedValueOnce([])
      .mockReturnValueOnce(reconnect.promise).mockResolvedValueOnce({ status: 'final' }).mockResolvedValueOnce([])
    const stop = initGamedayFeed()
    try {
      socket.connection(true)
      await vi.waitFor(() => expect(getState).toHaveBeenCalledTimes(2))
      dispatchGamedayMessage('gameday_state', { status: 'final', score_colts: 31 })
      socket.connection(false)
      socket.connection(false)
      expect(get(gameday).state).toBeNull()
      socket.connection(true)
      await vi.waitFor(() => expect(get(gameday).scheduleLoaded).toBe(true))
      oldRead.resolve({ status: 'final', score_colts: 31 })
      await Promise.resolve()
      expect(getState).toHaveBeenCalledTimes(5)
      expect(get(gameday).state).toBeNull()

      socket.connection(false)
      socket.connection(true)
      dispatchGamedayMessage('gameday_state', { status: 'in-progress', clock: '7:01' })
      reconnect.resolve({ enabled: false })
      await vi.waitFor(() => expect(get(gameday).scheduleLoaded).toBe(true))
      expect(get(gameday).state.clock).toBe('7:01')
    } finally {
      stop()
    }
    socket.connection(false)
    socket.connection(true)
    expect(getState).toHaveBeenCalledTimes(8)
  })

  it('expires a canonical game without interrupting delayed viewing', () => {
    dispatchGamedayMessage('gameday_state', { status: 'final' })
    dispatchGamedayMessage('gameday_viewer_sync', { enabled: true, presentation_active: true })
    dispatchGamedayMessage('gameday_viewer_state', { status: 'in-progress', clock: '2:04' })
    dispatchGamedayMessage('gameday_state', { status: 'no-game' })
    expect(get(gameday)).toMatchObject({ state: null, viewerState: { clock: '2:04' }, viewerSyncLoaded: true })
  })

  it('keeps canonical and viewer-aligned state separate', () => {
    dispatchGamedayMessage('gameday_state', { status: 'in-progress', clock: '8:00' })
    dispatchGamedayMessage('gameday_viewer_state', { status: 'in-progress', clock: '8:30' })

    const current = get(gameday)
    expect(current.state.clock).toBe('8:00')
    expect(current.viewerState.clock).toBe('8:30')
  })

  it('tracks viewer-clock authority independently of canonical state', () => {
    dispatchGamedayMessage('gameday_state', { status: 'in-progress', clock: '7:12' })
    dispatchGamedayMessage('gameday_viewer_sync', {
      enabled: true,
      active: true,
      authoritative: false,
      reason: 'forward_seek',
    })

    const current = get(gameday)
    expect(current.state.clock).toBe('7:12')
    expect(current.viewerSync.active).toBe(true)
    expect(current.viewerSync.authoritative).toBe(false)
    expect(current.viewerSync.reason).toBe('forward_seek')
  })

  it('collapses viewer no-game sentinel to null without changing canonical state', () => {
    dispatchGamedayMessage('gameday_state', { status: 'in-progress', clock: '2:00' })
    dispatchGamedayMessage('gameday_viewer_state', { status: 'no-game' })

    const current = get(gameday)
    expect(current.state.clock).toBe('2:00')
    expect(current.viewerState).toBeNull()
  })

  it('marks viewer-sync knowledge resolved without exposing retained viewer state', () => {
    dispatchGamedayMessage('gameday_state', { status: 'in-progress', clock: '6:10' })
    dispatchGamedayMessage('gameday_viewer_state', { status: 'in-progress', clock: '7:02' })
    dispatchGamedayMessage('gameday_viewer_sync', {
      enabled: true,
      presentation_active: true,
      reason: 'backward_seek',
    })

    // The sync status arrives before the backend's explicit null frame. Clear
    // locally in the same dispatch so Svelte cannot paint the stale future frame.
    const afterStatus = get(gameday)
    expect(afterStatus.viewerState).toBeNull()

    dispatchGamedayMessage('gameday_viewer_state', null)
    const current = get(gameday)
    expect(current.viewerSyncLoaded).toBe(true)
    expect(current.state.clock).toBe('6:10')
    expect(current.viewerState).toBeNull()
  })

  it('does not restore a stale REST viewer frame after newer WS invalidation', async () => {
    dispatchGamedayMessage('gameday_viewer_state', { status: 'in-progress', clock: '7:02' })
    dispatchGamedayMessage('gameday_viewer_sync', {
      enabled: true,
      presentation_active: true,
      reason: 'normal',
    })

    /** @type {(value: any) => void} */
    let resolveViewerSync = () => {}
    const viewerSyncResponse = new Promise((resolve) => { resolveViewerSync = resolve })
    vi.mocked(apiGet)
      .mockReturnValueOnce(viewerSyncResponse)
      .mockResolvedValueOnce({ status: 'in-progress', clock: '6:10' })
      .mockResolvedValueOnce([])

    const prime = fetchGamedayInitial()
    dispatchGamedayMessage('gameday_viewer_sync', {
      enabled: true,
      presentation_active: true,
      reason: 'backward_seek',
    })
    expect(get(gameday).viewerState).toBeNull()

    resolveViewerSync({
      enabled: true,
      presentation_active: true,
      reason: 'normal',
      viewer_state: { status: 'in-progress', clock: '7:02' },
    })
    await prime

    const current = get(gameday)
    expect(current.viewerSync.reason).toBe('backward_seek')
    expect(current.viewerState).toBeNull()
  })

})

const reportAnchor = '2026-12-20T18:00:00+00:00'
const report = { kind: 'celebration', anchor: reportAnchor, text: 'Colts touchdown!' }
const viewer = { status: 'in-progress', kickoff_utc: reportAnchor }

describe('viewer commentary', () => {
  it('primes with the clock and clears the report on rewind', async () => {
    vi.mocked(apiGet).mockResolvedValueOnce({ commentary: report, viewer_state: viewer })
      .mockResolvedValueOnce(viewer).mockResolvedValueOnce([])
    await fetchGamedayInitial()
    expect(get(gameday).commentary).toEqual(report)
    dispatchGamedayMessage('gameday_viewer_sync', { reason: 'backward_seek' })
    expect(get(gameday).commentary).toBeNull()
  })

  it.each([report, null])('keeps the latest socket update over a stale prime %#', async (data) => {
    const pending = Promise.withResolvers()
    vi.mocked(apiGet).mockReturnValueOnce(pending.promise).mockResolvedValueOnce(viewer).mockResolvedValueOnce([])
    const stop = initGamedayFeed()
    try {
      socket.connection(true)
      socket.message({ type: 'gameday_commentary', data })
      pending.resolve({ viewer_state: viewer, commentary: { ...report, text: 'Old report' } })
      await vi.waitFor(() => expect(get(gameday).scheduleLoaded).toBe(true))
      expect(get(gameday).commentary).toEqual(data)
      expect(get(gameday).viewerState).toEqual(viewer)
      socket.connection(false)
      expect(get(gameday).commentary).toBeNull()
    } finally {
      stop()
    }
  })
})
