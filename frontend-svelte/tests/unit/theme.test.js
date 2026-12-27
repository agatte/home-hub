import { describe, expect, it } from 'vitest'
import { MODE_CONFIG } from '$lib/theme.js'

const EXPECTED_MODES = [
  'gaming', 'working', 'watching', 'social',
  'relax', 'cooking', 'sleeping', 'idle', 'auto', 'gameday',
]

describe('MODE_CONFIG', () => {
  it.each(EXPECTED_MODES)(
    '%s entry has the required shape', (mode) => {
      const cfg = MODE_CONFIG[mode]
      expect(cfg.label).toMatch(/\S/)
      expect(cfg.color).toMatch(/^#[0-9a-f]{6}$/i)
      expect(cfg.lucide).toMatch(/^[a-z][a-z0-9-]*$/)
      expect(['dots', 'embers', 'streaks', 'none']).toContain(cfg.generative.particleStyle)
    },
  )
  it('covers every supported mode', () => {
    expect(Object.keys(MODE_CONFIG).sort()).toEqual([...EXPECTED_MODES].sort())
  })
})
