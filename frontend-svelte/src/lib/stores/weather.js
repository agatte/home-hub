// Read-only weather reports for the diagnostic views.
// A successful backend receipt is not proof of station-observation freshness.
import { writable } from 'svelte/store'
import { apiGet } from '$lib/api.js'
import { validateWeatherReport } from '$lib/quietAtlas/weatherSnapshot.js'

/** @type {import('svelte/store').Writable<any | null>} */
export const weather = writable(null)

/** @type {ReturnType<typeof setInterval> | null} */
let refreshTimer = null
let readId = 0

async function refreshWeather() {
  const id = ++readId
  try {
    const data = /** @type {any} */ (await apiGet('/api/weather', { cache: 'no-store' }))
    if (id !== readId) return
    const report = validateWeatherReport(data)
    weather.set(report ? {
      ...data.weather,
      temp: report.temp,
      feels_like: report.feelsLike,
      description: report.description,
      city: report.city,
      icon: report.icon ?? null,
    } : null)
  } catch {
    if (id === readId) weather.set(null)
  }
}

export function startWeatherPolling() {
  if (refreshTimer !== null) return
  refreshWeather()
  refreshTimer = setInterval(refreshWeather, 5 * 60 * 1000)
}

export function stopWeatherPolling() {
  ++readId
  if (refreshTimer !== null) {
    clearInterval(refreshTimer)
    refreshTimer = null
  }
  weather.set(null)
}
