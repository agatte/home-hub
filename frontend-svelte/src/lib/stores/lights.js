import { writable } from 'svelte/store'

/**
 * @typedef {Object} Light
 * @property {string} light_id
 * @property {string} name
 * @property {boolean} on
 * @property {number} bri
 * @property {number} hue
 * @property {number} sat
 * @property {number} [ct] - Color temperature in mirek (153=6500K, 500=2000K)
 * @property {string} [colormode] - Active color mode: 'hs' or 'ct'
 * @property {boolean} reachable
 */

/** @type {import('svelte/store').Writable<Record<string, Light>>} */
export const lights = writable({})

/**
 * Merge a single light update into the store (from WebSocket light_update).
 * @param {Light} light
 */
export function applyLightUpdate(light) {
  lights.update((prev) => ({ ...prev, [light.light_id]: light }))
}

/**
 * Load the REST snapshot, optionally preserving newer socket reports.
 * @param {Light[]} list
 * @param {{keepCurrent?: boolean}} [options]
 */
export function setLightsFromList(list, { keepCurrent = false } = {}) {
  /** @type {Record<string, Light>} */
  const map = {}
  for (const light of list) map[light.light_id] = light
  if (keepCurrent) lights.update(current => ({ ...map, ...current }))
  else lights.set(map)
}

/**
 * Optimistic partial update applied immediately, before the WS round-trip.
 * @param {string} lightId
 * @param {Partial<Light>} patch
 */
export function optimisticLightPatch(lightId, patch) {
  lights.update((prev) => ({
    ...prev,
    [lightId]: { ...prev[lightId], ...patch },
  }))
}
