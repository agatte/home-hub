import { describe, expect, it } from 'vitest'
import home from '../../src/routes/quiet-atlas/home/+page.svelte?raw'
import household from '../../src/routes/quiet-atlas/household/+page.svelte?raw'
import { MORE_DESTINATIONS, activeQuietAtlasSection, shouldUseQuietAtlasShell, isQuietAtlasReadOnlyPreview, shouldShowGlobalErrorToast } from '../../src/lib/quietAtlas/navigation.js'
import { rootRuntimeTargets } from '../../src/lib/quietAtlas/runtimeRoutePolicy431.js'

describe('Functional household migration (#461)', () => {
  it('sends both Home entries and More to the same functional route', () => {
    expect(home.split('href="/quiet-atlas/household"').length - 1).toBe(2)
    expect(MORE_DESTINATIONS.find(x => x.id === 'apartment')?.href).toBe('/quiet-atlas/household')
    expect(activeQuietAtlasSection('/quiet-atlas/household')).toBe('more')
    expect(shouldUseQuietAtlasShell('/quiet-atlas/household',new URLSearchParams())).toBe(true)
    expect(isQuietAtlasReadOnlyPreview('/quiet-atlas/household')).toBe(false)
    expect(shouldShowGlobalErrorToast('/quiet-atlas/household',new URLSearchParams())).toBe(true)
    expect(rootRuntimeTargets('/quiet-atlas/household')).toEqual({general:true,gameday:false})
  })
  it('gives Plants and Home Bar independent full-width sections', () => {
    for (const [id, widget] of [['household-care','PlantWidget'], ['household-bar','BarWidget']]) {
      expect(household).toContain('href="#' + id + '"')
      const section = household.split('id="' + id + '"')[1].split('</section>')[0]
      expect(section).toContain('<' + widget)
      expect(section).not.toContain('class="cards"')
    }
  })
  it('preserves existing household widgets and links to Control and scenes', () => {
    for (const component of ['PlantWidget','RoutineCard','AmbientSoundWidget','PiholeCard','ApartmentViz']) expect(household).toContain('<'+component+' />')
    expect(household).toContain('<BarWidget {hosting} />')
    expect(household).toContain('<BarHosting on:hosting={event => hosting = event.detail}')
    expect(household).toContain('<GuestWifiWidget quietAtlas />')
    expect(household).toContain('href="/quiet-atlas/control"')
    expect(household).toContain('href={CONTROL_SCENES_HREF}')
    expect(household).not.toContain('Temporary compatibility tools')
    expect(household).not.toContain('href="/classic"')
    for (const forbidden of ['apiPost(','apiPut(','fetch(','setLight(','<ApartmentWidget','<LightGrid','<SceneBrowser']) expect(household).not.toContain(forbidden)
  })
})
