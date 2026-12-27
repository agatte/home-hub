import { describe, expect, it } from 'vitest'
import { compile } from 'svelte/compiler'
import route from '../../src/routes/quiet-atlas/insights/+page.svelte?raw'
import context from '../../src/lib/components/InsightsContextReadout.svelte?raw'

describe('Quiet Atlas phone-native Insights activity review (#461)', () => {
  it('bounds the recent activity read and invalidates it on visibility changes', () => {
    expect(route).toContain("fetch('/api/events/activity?days=1&limit=6&offset=0'")
    expect(route).toContain('invalidateRecentActivity(activityLog)')
    expect(route).toContain('recentActivityPresentation(activityLog, nowMs)')
    expect(route).toContain("cache: 'no-store'")
    expect(route).toContain('document.visibilityState')
  })

  it('labels the recent activity record and its receipt time', () => {
    expect(route).toContain('aria-labelledby="record-title"')
    expect(route).toContain('aria-label="Recent recorded activities"')
    expect(route).toContain('Receipt freshness applies to this request')
    expect(route).toContain('bind:open={diagnosticsOpen}')
  })

  it('places unverified decision explanation behind an accessible disclosure at every width', () => {
    expect(route).toContain('let studyOpen = false')
    expect(route).toContain('aria-controls="insights-study-content"')
    expect(route).toContain('aria-expanded={studyOpen}')
    expect(route).toContain('on:click={() => studyOpen = !studyOpen}')
    expect(route).toContain('class:phone-collapsed={!studyOpen}')
    expect(route).toContain('id="insights-study-content"')
    expect(route).toContain('.study-content.phone-collapsed {display:none;}')
    expect(route).toContain('.phone-study-toggle:focus-visible')
    expect(route).toContain('min-height:52px')
    expect(route).not.toContain('.phone-study-toggle {display:none;}')
  })

  it('keeps context source and stale uncertainty readable on a small screen', () => {
    expect(context).toContain('data-status={report.status}')
    expect(context).toContain('.context-readout {margin:0 0 22px;padding:14px 0 16px;}')
    expect(context).toContain('.context-note {font-size:12px;line-height:1.55;}')
    expect(route).toContain('env(safe-area-inset-bottom, 0px)')
    expect(route).toContain('white-space:normal')
    expect(route).toContain('.event time {font-size:14px;}')
  })

  it('compiles the mobile Insights route without warnings', () => {
    const compiled = compile(route, { filename: 'QuietAtlasMobileInsights.svelte', generate: 'dom', css: 'external' })
    expect(compiled.warnings).toEqual([])
  })
})
