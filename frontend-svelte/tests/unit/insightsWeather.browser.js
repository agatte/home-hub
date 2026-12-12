import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render } from '@testing-library/svelte'
import { get } from 'svelte/store'
import { apiGet } from '$lib/api.js'
import { initStores } from '$lib/stores/init.js'
import { weather } from '$lib/stores/weather.js'
import SectorBoard from '$lib/components/sector-board/SectorBoard.svelte'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiDelete: vi.fn() }))
vi.mock('$lib/ws.js', () => ({ HubSocket: class { connect() {} close() {} } }))

const period = 300_000
const sample = (description) => ({ status: 'ok', weather: { city: 'Home', temp: 0, description } })
const reads = []

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  reads.length = 0
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path !== '/api/weather') return path === '/api/lights' ? [] : {}
    const read = Promise.withResolvers()
    reads.push(read)
    return read.promise
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('keeps the general bootstrap free of diagnostic weather reads', async () => {
  const stop = initStores()
  try {
    await vi.advanceTimersByTimeAsync(period)
    expect(reads).toHaveLength(0)
  } finally {
    stop()
  }
})

it.each([false, true])('owns one weather poll only while the board is mounted (mobile %s)', async mobile => {
  vi.stubGlobal('matchMedia', () => ({ matches: mobile, addEventListener() {}, removeEventListener() {} }))
  const first = render(SectorBoard)
  expect(reads).toHaveLength(1)
  reads[0].resolve(sample('Snow'))
  await vi.advanceTimersByTimeAsync(period - 1)
  expect(first.container).toHaveTextContent('Snow')
  expect(reads).toHaveLength(1)
  await vi.advanceTimersByTimeAsync(1)
  expect(reads).toHaveLength(2)
  first.unmount()
  expect(get(weather)).toBeNull()

  const next = render(SectorBoard)
  expect(next.container).not.toHaveTextContent('Snow')
  expect(reads).toHaveLength(3)
  reads[2].resolve(sample('Clear'))
  await vi.advanceTimersByTimeAsync(200)
  reads[1].resolve(sample('Rain'))
  await vi.advanceTimersByTimeAsync(200)
  expect(next.container).toHaveTextContent('Clear')
  expect(next.container).not.toHaveTextContent('Rain')
  next.unmount()
  await vi.advanceTimersByTimeAsync(period)
  expect(reads).toHaveLength(3)
})
