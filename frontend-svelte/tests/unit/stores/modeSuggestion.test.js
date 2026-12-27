import { beforeEach, describe, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'

import {
  modeSuggestion,
  showModeSuggestion,
  dismissModeSuggestion,
} from '$lib/stores/modeSuggestion.js'

const sample = {
  suggestion_id: 7, rule_id: 1, predicted_mode: 'relax', confidence: 0.8,
  sample_count: 12, message: 'Try relax?',
}

beforeEach(() => {
  modeSuggestion.set(null)
})

describe('showModeSuggestion', () => {
  it('sets the store value', () => {
    showModeSuggestion(sample)
    expect(get(modeSuggestion)).toEqual(sample)
  })

  it('does not auto-dismiss — expiry is server-driven', () => {
    vi.useFakeTimers()
    try {
      showModeSuggestion(sample)
      vi.advanceTimersByTime(60 * 60 * 1000)
      expect(get(modeSuggestion)).toEqual(sample)
      dismissModeSuggestion()
      expect(get(modeSuggestion)).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })

  it('a second call replaces the value', () => {
    showModeSuggestion(sample)
    showModeSuggestion({ ...sample, predicted_mode: 'gaming' })
    expect(get(modeSuggestion)?.predicted_mode).toBe('gaming')
  })
})

describe('dismissModeSuggestion', () => {
  it('clears the value immediately', () => {
    showModeSuggestion(sample)
    dismissModeSuggestion()
    expect(get(modeSuggestion)).toBeNull()
  })

  it('a show after dismiss keeps the new value', () => {
    showModeSuggestion(sample)
    dismissModeSuggestion()
    showModeSuggestion(sample)
    expect(get(modeSuggestion)).toEqual(sample)
  })
})
