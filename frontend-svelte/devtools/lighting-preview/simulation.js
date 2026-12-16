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

// No audio streams, external artwork, speaker discovery or transport.
function cover(sky, sun, water) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300">
    <defs><linearGradient id="sky" x2="0" y2="1">
      <stop stop-color="${sky}"/><stop offset="1" stop-color="${sun}"/>
    </linearGradient></defs>
    <path fill="url(#sky)" d="M0 0h300v300H0z"/>
    <circle cx="186" cy="127" r="59" fill="${sun}"/>
    <path fill="${water}" d="M0 121L64 94 199 170 300 133V300H0z"/>
    <path fill="${sky}" d="M0 207L128 160 234 190 300 145V300H0z"/>
    <path fill="${sun}" opacity=".5" d="M0 224h300v2H0zM60 239h148v2H60zM98 255h72v2H98z"/>
  </svg>`
  return 'data:image/svg+xml,' + encodeURIComponent(svg)
}

const queue = [
  { track: 'Afterglow', artist: 'Juniper Field', art_url: cover('#402649', '#ffbf76', '#aa5049') },
  { track: 'Northbound', artist: 'Polar Sound', art_url: cover('#102c44', '#a9efd7', '#288086') },
  { track: 'Soft Focus', artist: 'Evening Atlas', art_url: cover('#291e57', '#fac2fa', '#735baf') },
]
const initial = { ...queue[0], index: 0, state: 'PAUSED_PLAYBACK', volume: 36 }
export const sonos = writable(initial)

export function resetMusic() {
  connected.set(true)
  sonos.set(initial)
}

export function sonosCommand(action, { volume } = {}) {
  if (!get(connected)) return
  sonos.update(current => {
    if (action === 'play') return { ...current, state: 'PLAYING' }
    if (action === 'pause') return { ...current, state: 'PAUSED_PLAYBACK' }
    if (action === 'volume' && Number.isFinite(volume)) {
      return { ...current, volume: Math.max(0, Math.min(100, volume)) }
    }
    if (action === 'next' || action === 'previous') {
      const index = (current.index + queue.length + (action === 'next' ? 1 : -1)) % queue.length
      return { ...current, index, ...queue[index] }
    }
    return current
  })
}
