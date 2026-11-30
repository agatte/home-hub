import { describe, it, expect } from 'vitest'
import { compile } from 'svelte/compiler'
import { readFileSync } from 'node:fs'
import { voterWeightLabel, lightPresentation } from '../../src/lib/components/sector-board/presentation.js'

describe('sector board diagnostic presentation', () => {
  it('reports zero and suppresses stale and invalid weights', () => {
    expect(voterWeightLabel('voter', { hasData: true, weight: 0 })).toBe('0%*')
    expect(voterWeightLabel('voter', { hasData: true, weight: 0.7, stale: true })).toBe('Stale')
    expect(voterWeightLabel('voter', { hasData: true, weight: NaN })).toBe('Unavailable')
  })
  it('distinguishes unknown, unreachable and reported state', () => {
    expect(lightPresentation({ reachable: false, on: true }).status).toBe('Unreachable')
    expect(lightPresentation({ on: false }).status).toBe('Unknown')
    expect(lightPresentation({ reachable: true }).status).toBe('State unavailable')
    expect(lightPresentation({ reachable: true, on: false }).status).toBe('Off')
    expect(lightPresentation({ reachable: false, on: true }).reachable).toBe(false)
    expect(lightPresentation({ on: false }).reachable).toBeNull()
    expect(lightPresentation({ reachable: false, on: true }).color).toBe('rgba(80, 80, 90, 0.4)')
  })
  it.each(['InputWedge', 'LightWedge', 'SectorBoardMobile'])('compiles %s', (name) => {
    const filename = `src/lib/components/sector-board/${name}.svelte`
    expect(() => compile(readFileSync(filename, 'utf8'), { filename })).not.toThrow()
  })
})
