import { afterEach, describe, expect, it, vi } from 'vitest'
import page from '../../src/routes/quiet-atlas/household/+page.svelte?raw'
import { letterRack, readLetterRack } from '../../src/routes/quiet-atlas/household/nightMailRack.js'
import { checkpoint, letters, readBook, saveKey } from '../../static/night-mail/voyage.js'

afterEach(() => vi.unstubAllGlobals())

describe('Household Night Mail welcome', () => {
  it('uses nine fixed document links and keeps the household shortcuts', () => {
    const doc = new DOMParser().parseFromString(page, 'text/html')
    const links = [...doc.querySelectorAll('nav.mail a')]
    expect(links.map(a => a.getAttribute('href'))).toEqual([
      '/night-mail/index.html', '/night-mail/post/index.html#two-knocks', '/night-mail/post/index.html',
      '/night-mail/post/index.html#night-watch', '/night-mail/post/index.html#midnight-local',
      '/night-mail/post/index.html#starling', '/night-mail/post/index.html#harbor',
      '/night-mail/post/index.html#my-travels', '/night-mail/post/index.html#letter-home'
    ])
    for (const a of links) expect(a.hasAttribute('data-sveltekit-reload')).toBe(true)
    expect(links.map(a => a.textContent.trim().split(/\s{2,}/)[0])).toEqual(['Night Mail', 'Two Knocks', 'Listening Post', 'Night Watch', 'Midnight Local', 'The Starling', 'Gannet Harbour', 'My travels', 'A Letter Home'])
    expect(doc.querySelectorAll('nav.jump a[href^="#household-"]')).toHaveLength(4)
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
