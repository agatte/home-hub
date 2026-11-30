import { describe, expect, it } from 'vitest'
import { compile } from 'svelte/compiler'
import board from '../../src/lib/components/sector-board/SectorBoard.svelte?raw'
import link from '../../src/lib/components/sector-board/PulseLink.svelte?raw'

describe('Insights timing association presentation', () => {
  it('shows matching neutral marks without a directional or nucleus route', () => {
    expect(link.match(/<circle /g)).toHaveLength(2)
    expect(link).toContain('cx={from.x} cy={from.y}')
    expect(link).toContain('cx={to.x} cy={to.y}')
    expect(link).toContain('aria-hidden="true"')
    expect(link).toContain('prefers-reduced-motion: reduce')
    expect(link).not.toMatch(/animateMotion|<path|marker-end|through|--pulse-color/)
    expect(board).not.toMatch(/pulseColor|through=|color=\{pulseColor|\?\.pos \|\|/)
    expect(board).toContain('{#if inputPos && lightPosById[pulse.toLightId]}')
    expect(board).toContain('from={inputPos}')
  })

  it('explains the desktop marks without labeling the mobile branch', () => {
    const mobile = board.indexOf('<SectorBoardMobile />')
    const desktop = board.indexOf('{:else}', mobile)
    const desktopLegend = board.indexOf('{#if !isMobile}', desktop)
    const legend = board.indexOf('Matching rings indicate timing associations only: reports changed close together; cause and physical actuation are not verified.')
    const end = board.indexOf('{/if}', legend)
    expect(mobile).toBeGreaterThan(-1)
    expect(desktop).toBeGreaterThan(mobile)
    expect(desktopLegend).toBeGreaterThan(desktop)
    expect(legend).toBeGreaterThan(desktopLegend)
    expect(board.slice(desktop, desktopLegend)).not.toContain('association-legend')
    expect(end).toBeGreaterThan(legend)
    expect(board).toContain('aria-label="Reported mode, inputs and lights"')
    for (const [filename, source] of [['SectorBoard.svelte', board], ['PulseLink.svelte', link]]) {
      expect(compile(source, { filename, generate: 'dom', css: 'external' }).warnings).toEqual([])
    }
  })
})
