import { writable } from 'svelte/store'
import { apiGet } from '$lib/api.js'
import { createHighlightsLoader, emptyHighlights } from '../analytics/highlights.js'

export const narratorHighlights = writable(emptyHighlights())
export const loadNarratorHighlights = createHighlightsLoader(
  () => apiGet('/api/analytics/digest/highlights'),
  value => narratorHighlights.set(value),
)
