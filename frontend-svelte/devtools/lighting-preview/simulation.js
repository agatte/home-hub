import { writable, get } from 'svelte/store'

export const connected = writable(true)
export const deviceStatus = writable({ light_command_results: true })
export const lightCommandResults = writable({})
export const lights = writable({})
export const lastChange = writable('')

export function reset() {
  connected.set(true)
  lastChange.set('')
  const names = ['Living room', 'Bedside', 'Kitchen front', 'Kitchen back', 'Desk', 'Plant']
  lights.set(Object.fromEntries(names.map((name, index) => {
    const light_id = String(index + 1)
    return [light_id, {
      light_id, name, reachable: true, on: index !== 4, bri: 160 - index * 12,
      colormode: 'ct', ct: 350, hue: 7500, sat: 150,
    }]
  })))
}

reset()

export function setLight(id, patch) {
  const previous = get(lights)[id]
  if (!get(connected) || !previous?.reachable) return
  const colormode = 'ct' in patch ? 'ct' : 'hue' in patch ? 'hs' : previous.colormode
  const next = { ...previous, ...patch, colormode }
  lights.update(all => ({ ...all, [id]: next }))
  lastChange.set(next.name + ' · ' + (next.on ? Math.round(next.bri / 254 * 100) + '%' : 'Off'))
}
