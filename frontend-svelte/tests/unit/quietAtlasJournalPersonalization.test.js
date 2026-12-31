import { describe, expect, it } from 'vitest'
import { compile } from 'svelte/compiler'
import journal from '../../src/routes/journal/+page.svelte?raw'
import personality from '../../src/routes/personality/+page.svelte?raw'
import journalRoute from '../../src/routes/quiet-atlas/journal/+page.svelte?raw'
import personalizationRoute from '../../src/routes/quiet-atlas/personalization/+page.svelte?raw'
import { MORE_DESTINATIONS, activeQuietAtlasSection, shouldUseQuietAtlasShell, isQuietAtlasReadOnlyPreview, shouldShowGlobalErrorToast } from '../../src/lib/quietAtlas/navigation.js'
import { rootRuntimeTargets } from '../../src/lib/quietAtlas/runtimeRoutePolicy431.js'

describe('Functional Journal and Personalization (#461)', () => {
  it('uses one implementation per feature, and both native and bookmarked paths use the redesigned owner shell', () => {
    expect(journalRoute).toContain('<JournalWorkspace />')
    expect(personalizationRoute).toContain('<PersonalizationWorkspace />')
    expect(MORE_DESTINATIONS.find(x=>x.id==='journal')).toMatchObject({href:'/quiet-atlas/journal',shell:false})
    expect(MORE_DESTINATIONS.find(x=>x.id==='personality')).toMatchObject({href:'/quiet-atlas/personalization',shell:false})
    for (const path of ['/journal','/personality','/quiet-atlas/journal','/quiet-atlas/personalization']) {
      expect(shouldUseQuietAtlasShell(path,new URLSearchParams())).toBe(true)
      expect(activeQuietAtlasSection(path)).toBe('more')
      expect(isQuietAtlasReadOnlyPreview(path)).toBe(false)
      expect(shouldShowGlobalErrorToast(path,new URLSearchParams())).toBe(true)
      expect(rootRuntimeTargets(path)).toEqual({general:true,gameday:false})
    }
  })
  it('keeps Journal date reads, generated summaries, escaping and explicit generation actions', () => {
    for (const token of ["apiGet('/api/journal/entries')","apiGet(`/api/journal/${date}`)","apiPost(`/api/journal/generate/${date}`)","escapeHtml(s)","{@html renderMarkdown(markdown)}","on:click={regenerateActive}","on:click={generateYesterday}","on:change={(event) => selectDate(event.currentTarget.value)}","disabled={busy}","journalYesterday()"]) expect(journal).toContain(token)
    expect(journal).toContain('The summary archive is unavailable')
  })
  it('keeps camera experiments optional on the shared Personalization page', () => {
    expect(personality).toContain('on:click={submitCalibration}')
    expect(personality).toContain('on:click={checkEstimate}')
    expect(personality).toContain('bind:checked={pairEstimate}')
    expect(personality).toContain('This old preference cannot control a light')
    expect(personality).not.toContain('setInterval(')
    expect(personality).not.toContain('preview_hsv')
  })
  it('compiles all redesigned pages and wrappers without warnings', () => {
    for(const source of [journal,personality,journalRoute,personalizationRoute]) expect(compile(source,{generate:'dom',css:'external'}).warnings).toEqual([])
  })
})
