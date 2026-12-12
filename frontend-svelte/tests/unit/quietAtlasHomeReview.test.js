import { describe, expect, it } from 'vitest'
import homeRoute from '../../src/routes/quiet-atlas/home/+page.svelte?raw'
import insightsRoute from '../../src/routes/quiet-atlas/insights/+page.svelte?raw'
import reveal from '../../src/lib/components/QuietAtlasHomeLightingReveal.svelte?raw'

describe('HomeHub Home composition contract', () => {
  it('separates qualified live REST context from illustrative design examples', () => {
    expect(homeRoute).not.toMatch(/QUIET ATLAS|design study|event rail/i)
    expect(homeRoute).toContain('Example reports do not show current status or change your devices.')
    expect(homeRoute).toContain('HOUSE STATE')
    expect(homeRoute).toContain('ACTIVITY')
    expect(homeRoute).toContain('{contextDisplay.house}')
    expect(homeRoute).toContain('{contextDisplay.activity}')
    expect(homeRoute).toContain('EXAMPLE REPORT')
    expect(homeRoute).toContain('EXAMPLE · {example.kind}')
    expect(homeRoute).toContain('HOMEHUB CONTEXT')
    expect(homeRoute).toContain('let reviewExamples = false')
    expect(homeRoute).toContain("{#if contextDisplay.status === 'recent'}")
    expect(homeRoute).toContain('Current context not verified')
    expect(homeRoute).toContain('UPDATED RECENTLY')
    expect(homeRoute).toContain('HomeHub status is a report, not a live room sensor reading.')
    expect(homeRoute).toContain('aria-pressed={reviewExamples}')
    expect(homeRoute).toContain('At a glance')
  })

  it('keeps lighting groups and scene browsing discoverable', () => {
    for (const group of ['Living', 'Bedroom', 'Kitchen', 'Plant']) {
      expect(homeRoute).toContain("name: '" + group + "'")
    }
    expect(homeRoute).toContain('href="/quiet-atlas/control"') // overview entry
    expect(homeRoute).not.toContain('lightingDetailHref')
    expect(homeRoute.match(/aria-expanded=\{selectedRoom === group.id\}/g)).toHaveLength(2)
    expect(homeRoute.match(/<QuietAtlasHomeLightingReveal /g)).toHaveLength(2)
    expect(homeRoute).toContain('href={CONTROL_SCENES_HREF}')
    expect(homeRoute).not.toContain('href="/quiet-atlas"') // obsolete preview link removed
    expect(homeRoute).toContain('Browse scenes')
    expect(homeRoute).toContain("detail: '2 lights'")
    expect(reveal).toContain('QuietAtlasRoomControls')
  })

  it('reveals real existing room controls in place, not a fabricated second writer', () => {
    expect(reveal).toContain("import QuietAtlasRoomControls from './QuietAtlasRoomControls.svelte'")
    expect(reveal).toContain('<QuietAtlasRoomControls room={group.id}')
    expect(reveal).toContain('prefers-reduced-motion:reduce')
    expect(reveal).toContain('animation:none')
    expect(reveal).not.toMatch(/fetch\(|apiPost|apiPut|goto\(|pushState|role="dialog"|aria-modal/)
    expect(reveal).not.toContain('Preview on')
    expect(homeRoute).toContain('selectedRoom === id ? null : id')
    expect(homeRoute).toContain("event.key !== 'Escape'")
    expect(homeRoute).toContain('event.defaultPrevented')
    expect(homeRoute).toContain('const focused = document.activeElement')
    expect(homeRoute).toContain('focused !== trigger && !reveal?.contains(focused)')
    expect(homeRoute).toContain('trigger?.focus()')
    expect(homeRoute).not.toMatch(/goto\(|pushState|role="dialog"|aria-modal/)
  })

  it('keeps Apartment separate and introduces no light/scene writer', () => {
    expect(homeRoute).toContain('href="/quiet-atlas/household"')
    expect(homeRoute).not.toContain('href="/classic"')
    expect(homeRoute).not.toMatch(/\b(apiPost|setLight|activateScene|setScene|hueWrite)\s*\(/)
    expect(homeRoute).toContain("fetch('/api/automation/status'")
  })

  it('supports multiple illustrative states and accessible review modes', () => {
    for (const state of ['unavailable', 'stale', 'empty', 'attention']) {
      expect(homeRoute).toContain(state + ': {')
    }
    expect(homeRoute).toContain("reviewExamples ? 'Return to HomeHub report' : 'View examples'")
    expect(homeRoute.match(/\{exampleToggle\}/g)).toHaveLength(2)
    expect(homeRoute.match(/#each exampleOptions as/g)).toHaveLength(2)
    expect(homeRoute).toContain('min-height:44px')
    expect(homeRoute).toContain('prefers-reduced-motion:reduce')
    expect(homeRoute).toContain(':focus-visible')
    expect(homeRoute).toContain('max-width:700px')
    expect(homeRoute).toContain('max-width:360px')
  })

  it('routes all Home Insights entry points to the redesigned opt-in review', () => {
    // Desktop source rail, recent activity section, and mobile summary agree.
    expect(homeRoute.match(/href="\/quiet-atlas\/insights"/g)).toHaveLength(3)
    expect(homeRoute).not.toContain('href="/analytics?shell=quiet-atlas"')
    expect(homeRoute).toContain('View Insights')
    expect(homeRoute).toContain('Open Insights')
    // Advanced tools are still one clearly labeled link away from Insights.
    expect(insightsRoute).not.toContain('href="/analytics?shell=quiet-atlas"')
    expect(insightsRoute).toContain('<SectorBoard />')
    expect(insightsRoute).toContain('href="/"')
  })
})
