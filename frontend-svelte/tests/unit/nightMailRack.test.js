import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../src/routes/quiet-atlas/household/+page.svelte?raw'
import { letterRack, readLetterRack } from '../../src/routes/quiet-atlas/household/nightMailRack.js'
import { checkpoint, letters, readBook, saveKey } from '../../static/night-mail/voyage.js'

afterEach(() => vi.unstubAllGlobals())

describe('Household Night Mail welcome', () => {
  it('opens the shared book in one step and keeps the household shortcuts', () => {
    const doc = new DOMParser().parseFromString(page, 'text/html')
    const links = [...doc.querySelectorAll('nav.mail a')]
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute('href')).toBe('/night-mail/travels/index.html')
    expect(links[0].hasAttribute('data-sveltekit-reload')).toBe(true)
    expect(links[0].textContent).toContain('Night Mail')
    const shortcuts = [...doc.querySelectorAll('nav.jump a[href^="#household-"]')]
    const destinations = [
      '#household-care', '#household-bar', '#household-routines', '#household-guests', '#household-apartment',
    ]
    expect(shortcuts.map(link => link.getAttribute('href'))).toEqual(destinations)
    for (const target of destinations) expect(doc.querySelector(target)).not.toBeNull()
  })

  it('uses the current crossing for the caption even at an unanswered zero-star dock', () => {
    for (const [i, port] of letters.entries()) {
      const stamps = Array(i).fill(0)
      expect(letterRack({stamps, dock:0}).caption).toBe('A letter waits at ' + port.port + '.')
      if (i) expect(letterRack({stamps, dock:null}).caption).toBe('Next stop, ' + port.port + '.')
    }
  })

  it('matches the original retained stamps and never adds two partial crossings', () => {
    const full = [31,31,31,31,31]
    for (const saved of [
      { stamps:[], dock:null, collection:full },
      { stamps:[0,0,0,0,0], dock:null },
      { stamps:[3], dock:null, collection:[28,31,31,31,31] },
      { stamps:[31], dock:null, collection:[0,31,31,31,31] },
      { stamps:[31], dock:32, collection:[4,8] }
    ]) {
      const { collection, stamps } = checkpoint(readBook(saved),[],saved)
      const rack = letterRack(saved)
      expect(rack.delivered).toBe(stamps.length)
      expect(rack.kept).toBe(collection.length)
      expect(rack.perfect).toBe(collection.length === 5 && collection.every(n => n === 31))
    }
  })

  it('reads just the game key on entry or return and falls back when storage fails', () => {
    const getItem = vi.fn()
      .mockReturnValueOnce(JSON.stringify({stamps:[0],dock:null}))
      .mockReturnValueOnce(JSON.stringify({stamps:[0,7],dock:0}))
      .mockReturnValueOnce('bad JSON')
      .mockImplementationOnce(() => { throw new Error('Storage denied') })
    vi.stubGlobal('localStorage', {getItem})
    expect(readLetterRack().caption).toBe('Next stop, Ribbon Narrows.')
    expect(readLetterRack().caption).toBe('A letter waits at Glassmere.')
    expect(readLetterRack()).toEqual(letterRack(null))
    expect(readLetterRack()).toEqual(letterRack(null))
    expect(getItem.mock.calls).toEqual([[saveKey],[saveKey],[saveKey],[saveKey]])
  })
})
