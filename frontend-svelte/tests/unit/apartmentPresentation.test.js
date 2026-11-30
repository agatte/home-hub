import { describe, expect, it } from 'vitest'
import { compile } from 'svelte/compiler'
import apartment from '../../src/lib/components/ApartmentViz.svelte?raw'
import household from '../../src/routes/quiet-atlas/household/+page.svelte?raw'
import { apartmentFixture } from '../../src/lib/components/apartmentPresentation.js'

describe('Apartment schematic presentation', () => {
  it('distinguishes unknown and unreachable from off, including preview fallback', () => {
    expect(apartmentFixture('1', {}, null).on).toBeNull()
    expect(apartmentFixture('1', { 1: { reachable: false, on: true } }, null).status).toBe('Unreachable')
    expect(apartmentFixture('1', { 1: { reachable: true, on: false } }, {}).status).toBe('Off')
    expect(apartmentFixture('1', {}, { 1: { on: true } }).source).toBe('Preview')
    expect(apartmentFixture('1', {}, { 1: { on: true } }).appearanceKnown).toBe(false)
    expect(apartmentFixture('1', {}, { 1: { on: true, bri: 150, ct: 300 } }).appearanceKnown).toBe(true)
    expect(apartmentFixture('1', { 1: { reachable: true, on: true, bri: 150, colormode: 'xy', hue: 0, sat: 20 } }, null).appearanceKnown).toBe(false)
  })
  it('keeps route gating, fixture marks, preview and badge in the real components', () => {
    expect(household).toContain('$connected && $deviceStatus.hue')
    expect(household).toContain('<ApartmentViz />')
    expect(household).not.toContain('Missing values may appear unlit')
    expect(apartment).toContain('stroke-dasharray={state.on === null')
    expect(apartment).toContain('aria-label="Fixture states"')
    expect(apartment).toContain('Preview entries are desired')
    expect(apartment).toContain('{#if tryItActive}')
    expect(apartment).toContain('LIVE TRY')
    expect(apartment).not.toContain('{ on: false }')
    expect(compile(apartment, { generate: 'dom', css: 'external' }).warnings).toEqual([])
    expect(compile(household, { generate: 'dom', css: 'external' }).warnings).toEqual([])
  })
})
