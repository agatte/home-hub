import { describe, expect, it } from 'vitest'
import { compile } from 'svelte/compiler'
import home from '../../src/routes/quiet-atlas/home/+page.svelte?raw'
import control from '../../src/routes/quiet-atlas/control/+page.svelte?raw'
import insights from '../../src/routes/quiet-atlas/insights/+page.svelte?raw'
import settings from '../../src/routes/quiet-atlas/settings/+page.svelte?raw'

describe('Quiet Atlas task-first route hierarchy (#157)', () => {
  it('shows the room controls before the Apartment entry on phones', () => {
    const phone = home.slice(home.indexOf('<section class="phone-actions"'), home.indexOf('<section class="phone-apartment-entry"'))
    expect(phone.indexOf('id="phone-lighting-title"')).toBeGreaterThan(-1)
    expect(phone.indexOf('<div class="phone-rooms"')).toBeGreaterThan(-1)
    expect(phone.indexOf('id="phone-lighting-title"')).toBeLessThan(phone.indexOf('<div class="phone-rooms"'))
    expect(phone).toContain('Choose a room to adjust its lights.')
    expect(phone).toContain('on:click={() => toggleRoom(group.id)}')
    expect(phone).toContain('aria-expanded={selectedRoom === group.id}')
    expect(phone).not.toContain("href={lightingDetailHref(group.id, 'home')}")
    expect(phone).toContain('href={CONTROL_SCENES_HREF}')
  })

  it('keeps future explanation closed on desktop too, with real reports outside it', () => {
    expect(insights).toContain('Future explanation layers')
    expect(insights).toContain('Proposed model · not a live decision trace.')
    const beforeStudy = insights.slice(0, insights.indexOf('<aside class="mechanism"'))
    expect(beforeStudy).toContain('<InsightsContextReadout />')
    expect(beforeStudy).toContain('{activity.message}')
    expect(beforeStudy).toContain('Receipt freshness applies to this request')
    const css = compile(insights, { css: 'external' }).css.code
    // The default rule must precede all media queries, so hiding is not phone-only.
    expect(css.indexOf('.study-content.phone-collapsed')).toBeLessThan(css.indexOf('@media'))
  })

  it('preserves all eleven original settings destinations and grouped navigation', () => {
    for (const id of ['automation','dnd','schedule','modes','music','audio','learning','gameday','overview','host','network']) expect(settings).toContain("id: '"+id+"'")
    for (const group of ['How HomeHub behaves','Listening & experiences','Systems & access']) expect(settings).toContain(group)
    expect(settings).toContain('<h1>Settings</h1>')
  })

  it('keeps route-level writers delegated to existing components and compiles without warnings', () => {
    for (const [name, source] of Object.entries({ home, control, insights, settings })) {
      expect(source.match(/<h1[> ]/g), name).toHaveLength(1)
      expect(source, name).not.toMatch(/\b(apiPost|apiPut|setLight|activateScene|hueWrite)\s*\(/)
      expect(source, name).not.toMatch(/method:\s*['"](?:POST|PUT|PATCH|DELETE)/i)
      expect(compile(source, { filename: name + '.svelte', css: 'external' }).warnings, name).toEqual([])
    }
  })
})
