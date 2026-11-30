import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'
import { apiGet } from '$lib/api.js'
import { weather, startWeatherPolling, stopWeatherPolling } from '$lib/stores/weather.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))

const good = { status: 'ok', weather: { temp: 0, feels_like: 0, city: 'Home', description: 'Clear', icon: '01n' } }
const tick = async () => { await Promise.resolve() }
const refresh = () => vi.advanceTimersByTime(5 * 60 * 1000)
/** @type {{path:string, init:RequestInit|undefined, resolve:(value:any)=>void, reject:(reason?:any)=>void}[]} */
const reads = []

beforeEach(() => {
  vi.useFakeTimers()
  reads.length = 0
  vi.mocked(apiGet).mockReset()
  vi.mocked(apiGet).mockImplementation((path, init) => new Promise((resolve, reject) => {
    reads.push({ path, init, resolve, reject })
  }))
})

afterEach(() => {
  stopWeatherPolling()
  vi.useRealTimers()
})

describe('Insights weather report store', () => {
  it('preserves actual zero temperatures and clears on a failed refresh', async () => {
    startWeatherPolling()
    startWeatherPolling()
    expect(reads).toHaveLength(1)
    expect(reads[0].path).toBe('/api/weather')
    expect(reads[0].init?.cache).toBe('no-store')
    reads[0].resolve(good)
    await tick()
    expect(get(weather)?.temp).toBe(0)
    expect(get(weather)?.feels_like).toBe(0)
    refresh()
    reads[1].reject(new Error('unavailable'))
    await tick()
    expect(get(weather)).toBeNull()
  })

  it('refuses malformed and unwrapped payloads after a valid report', async () => {
    startWeatherPolling()
    for (const invalid of [good.weather, { status: 'ok', weather: { ...good.weather, temp: '42' } }, { status: 'ok', weather: { ...good.weather, description: 123 } }, null]) {
      reads[reads.length - 1].resolve(good)
      await tick()
      expect(get(weather)?.temp).toBe(0)
      refresh()
      reads[reads.length - 1].resolve(invalid)
      await tick()
      expect(get(weather)).toBeNull()
      refresh()
    }
  })

  it('ignores superseded successes and failures and late responses after stop', async () => {
    startWeatherPolling()
    refresh()
    reads[1].resolve(good)
    await tick()
    reads[0].resolve({ ...good, weather: { ...good.weather, temp: 99 } })
    await tick()
    expect(get(weather)?.temp).toBe(0)
    refresh()
    refresh()
    reads[3].resolve(good)
    await tick()
    reads[2].reject(new Error('old failure'))
    await tick()
    expect(get(weather)?.temp).toBe(0)
    refresh()
    stopWeatherPolling()
    expect(get(weather)).toBeNull()
    startWeatherPolling()
    reads[5].resolve(good)
    await tick()
    reads[4].resolve({ ...good, weather: { ...good.weather, temp: 99 } })
    await tick()
    expect(get(weather)?.temp).toBe(0)
    stopWeatherPolling()
    expect(get(weather)).toBeNull()
  })
})
