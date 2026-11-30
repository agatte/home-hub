import { describe, it } from 'vitest'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { validateWeatherReport } from '../../src/lib/quietAtlas/weatherSnapshot.js'

const source = readFileSync(new URL('../../src/lib/stores/weather.js', import.meta.url), 'utf8')
  .replace(/^import .*$/gm, '').replace(/export /g, '')
const good = { status: 'ok', weather: { temp: 0, feels_like: 0, city: 'Home', description: 'Clear', icon: '01n' } }
const tick = () => new Promise(resolve => setImmediate(resolve))

function setup() {
  const reads = []
  let timer
  const api = runInNewContext(source + '\n;({weather, startWeatherPolling, stopWeatherPolling})', {
    validateWeatherReport,
    writable: value => ({ value, set(v) { this.value = v } }),
    apiGet: (path, init) => new Promise((resolve, reject) => reads.push({ path, init, resolve, reject })),
    setInterval: fn => { timer = fn; return 1 },
    clearInterval: () => { timer = undefined },
  })
  return { ...api, reads, refresh: () => timer() }
}

describe('Insights weather report store', () => {
  it('preserves actual zero temperatures and clears on a failed refresh', async () => {
    const h = setup()
    h.startWeatherPolling()
    h.startWeatherPolling()
    assert.equal(h.reads.length, 1)
    assert.equal(h.reads[0].path, '/api/weather')
    assert.equal(h.reads[0].init.cache, 'no-store')
    h.reads[0].resolve(good)
    await tick()
    assert.equal(h.weather.value.temp, 0)
    assert.equal(h.weather.value.feels_like, 0)
    h.refresh()
    h.reads[1].reject(new Error('unavailable'))
    await tick()
    assert.equal(h.weather.value, null)
  })

  it('refuses malformed and unwrapped payloads after a valid report', async () => {
    const h = setup()
    h.startWeatherPolling()
    for (const invalid of [good.weather, { status: 'ok', weather: { ...good.weather, temp: '42' } }, { status: 'ok', weather: { ...good.weather, description: 123 } }, null]) {
      h.reads.at(-1).resolve(good)
      await tick()
      assert.equal(h.weather.value.temp, 0)
      h.refresh()
      h.reads.at(-1).resolve(invalid)
      await tick()
      assert.equal(h.weather.value, null)
      h.refresh()
    }
  })

  it('ignores superseded successes and failures and late responses after stop', async () => {
    const h = setup()
    h.startWeatherPolling()
    h.refresh()
    h.reads[1].resolve(good)
    await tick()
    h.reads[0].resolve({ ...good, weather: { ...good.weather, temp: 99 } })
    await tick()
    assert.equal(h.weather.value.temp, 0)
    h.refresh()
    h.refresh()
    h.reads[3].resolve(good)
    await tick()
    h.reads[2].reject(new Error('old failure'))
    await tick()
    assert.equal(h.weather.value.temp, 0)
    h.refresh()
    h.stopWeatherPolling()
    assert.equal(h.weather.value, null)
    h.startWeatherPolling()
    h.reads[5].resolve(good)
    await tick()
    h.reads[4].resolve({ ...good, weather: { ...good.weather, temp: 99 } })
    await tick()
    assert.equal(h.weather.value.temp, 0)
    h.stopWeatherPolling()
    assert.equal(h.weather.value, null)
  })
})
