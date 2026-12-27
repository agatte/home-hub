import { cleanup, render, screen } from '@testing-library/svelte'
import { afterEach, expect, it, vi } from 'vitest'
import { apiGet } from '$lib/api.js'
import { initGamedayFeed } from '$lib/stores/gameday.js'
import GameDayPage from '../../src/routes/gameday/+page.svelte'

const socket = vi.hoisted(() => ({
  connection: (connected) => { throw new Error('Socket not initialized') },
}))
vi.mock('$lib/ws.js', () => ({
  HubSocket: class {
    constructor(message, connection) { socket.connection = connection }
    connect() { socket.connection(false) }
    close() {}
  },
}))
vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.resetAllMocks()
})

it.each(['delayed', 'failed'])('rechecks an expired final after a %s first socket attempt', async opening => {
  vi.useFakeTimers()
  vi.mocked(apiGet)
    .mockResolvedValueOnce({ enabled: false })
    .mockResolvedValueOnce({ status: 'final', score_colts: 31, score_opp: 17 })
    .mockResolvedValueOnce([])
    .mockResolvedValueOnce({ enabled: false })
    .mockResolvedValueOnce({ status: 'no-game' })
    .mockResolvedValueOnce([])
  const stop = initGamedayFeed()
  try {
    render(GameDayPage)
    await vi.advanceTimersByTimeAsync(1000)
    expect(screen.getByText('31')).toBeInTheDocument()
    expect(screen.getByText('17')).toBeInTheDocument()
    if (opening === 'failed') {
      socket.connection(false)
      socket.connection(false)
    }
    expect(apiGet).toHaveBeenCalledTimes(3)
    socket.connection(true)
    await vi.advanceTimersByTimeAsync(1000)
    expect(screen.getByText('NO GAME')).toBeInTheDocument()
    expect(screen.queryByText('31')).toBeNull()
    expect(apiGet).toHaveBeenCalledTimes(6)
  } finally {
    stop()
  }
})

it('cancels provisional reads on a prompt connection or early teardown', async () => {
  vi.useFakeTimers()
  const leaveEarly = initGamedayFeed()
  leaveEarly()
  await vi.advanceTimersByTimeAsync(1000)
  expect(apiGet).not.toHaveBeenCalled()
  vi.mocked(apiGet).mockResolvedValueOnce({ enabled: false })
    .mockResolvedValueOnce({ status: 'no-game' }).mockResolvedValueOnce([])
  const stop = initGamedayFeed()
  try {
    socket.connection(true)
    await vi.advanceTimersByTimeAsync(1000)
    expect(apiGet).toHaveBeenCalledTimes(3)
  } finally {
    stop()
  }
})
