import { describe, it, expect } from 'vitest'
import { sendLight } from '../../static/night-mail/channel.js'
import { driftView, frame } from '../../static/night-mail/scene.js'
import home from '../../src/routes/quiet-atlas/home/+page.svelte?raw'
import household from '../../src/routes/quiet-atlas/household/+page.svelte?raw'
import cover from '../../static/night-mail/index.html?raw'
import {
  advance, bearing, checkpoint, choose, count, dock, duration, letters, lights, next,
  progress, readBook, tally, voyage
} from '../../static/night-mail/voyage.js'

describe('Night Mail', () => {
  it('is a separate document off More tools and starts with sound off', () => {
    expect(home).toContain('href="/quiet-atlas/household"')
    expect(household).toContain('href="/night-mail/travels/index.html" data-sveltekit-reload')
    const page = new DOMParser().parseFromString(cover, 'text/html')
    expect(page.querySelector('#home')?.getAttribute('href')).toBe('/quiet-atlas/household')
    expect(page.querySelector('script[type=module]')?.getAttribute('src')).toBe('./game.js')
    const score = page.querySelector('audio')
    expect(score?.hasAttribute('autoplay')).toBe(false)
    expect(score?.getAttribute('preload')).toBe('none')
    expect(page.querySelector('#sound')?.getAttribute('aria-pressed')).toBe('false')
  })

  it.each([10, 24, 30, 60])('lets Fig guide every crossing at %i updates per second', rate => {
    const run = voyage()
    for (const [i, letter] of letters.entries()) {
      next(run)
      expect(run.leg).toBe(i)
      expect(bearing(run)).toBe(i)
      const caught = []
      for (let j = 0; j <= duration * rate; j++) {
        const found = advance(run, 1 / rate, 0, true)
        if (found !== undefined) caught.push(found)
      }
      expect(caught).toEqual([0, 1, 2, 3, 4])
      expect(count(run.mask)).toBe(lights.length)
      expect(bearing(run)).toBe(i + 1)
      expect(run.phase).toBe('letter')
      expect(letter.people).toHaveLength(3)
      for (let choice = 0; choice < letter.people.length; choice++) {
        if (choice === letter.to) continue
        expect(letter.hints[choice]).toBeTruthy()
        choose(run, choice)
        choose(run, choice)
        expect(run.phase).toBe('letter')
        expect(run.log.stamps).toHaveLength(i)
      }
      expect(run.missed).toHaveLength(2)
      choose(run, letter.to)
      choose(run, letter.to)
      expect(run.log.stamps).toHaveLength(i + 1)
      expect(run.phase).toBe('reply')
      expect(run.log.dock).toBeNull()
    }
    next(run)
    expect(run.phase).toBe('finish')
    expect(run.log.stamps).toEqual([31, 31, 31, 31, 31])
  })

  it('resumes an unanswered letter, including a zero-star trip, without repeating the crossing', () => {
    for (const mask of [0, 13, 31]) {
      const saved = { stamps: [7], dock: mask }
      const run = voyage(saved)
      next(run)
      expect(run.phase).toBe('letter')
      expect(run.leg).toBe(1)
      choose(run, letters[1].to)
      expect(run.log).toEqual({ stamps: [7, mask], dock: null })
      expect(saved).toEqual({ stamps: [7], dock: mask })
      const reopened = voyage(run.log)
      next(reopened)
      expect(reopened.phase).toBe('sail')
      expect(bearing(reopened)).toBe(2)
    }
  })

  it('never requires stars to finish, whether docking early or steering past them', () => {
    const run = voyage()
    for (const [i, letter] of letters.entries()) {
      next(run)
      for (let j = 0; j < 55; j++)advance(run, .1, -1, false)
      expect(run.aim).toBe(0)
      for (let j = 0; j < 20; j++)advance(run, .1, 1, false)
      expect(run.depth).toBeGreaterThan(.97)
      const mask = run.mask
      dock(run)
      expect(run.log.dock).toBe(mask)
      choose(run, letter.to)
      expect(run.log.stamps).toHaveLength(i + 1)
    }
    const again = voyage(run.log)
    next(again)
    expect(again.phase).toBe('finish')
  })

  it('starts safely if a saved book is corrupt or has an impossible next stop', () => {
    for (const bad of [
      undefined, 'text', { stamps: null }, { stamps: [-1], dock: null },
      { stamps: [0.5], dock: null }, { stamps: [1, '0'], dock: null },
      { stamps: [1], dock: 32 }, { stamps: Array(5).fill(7), dock: 1 },
      { stamps: Array(6).fill(2), dock: null }
    ]) expect(readBook(bad)).toEqual({ stamps: [], dock: null })
  })

  it('retains another tab’s later dock and best scores, including on an intentional replay', () => {
    const saved = { stamps: [31, 31, 31, 31, 31], dock: null }
    const stale = { stamps: [], dock: 0 }
    const book = checkpoint(stale, [], saved)
    expect(book).toEqual({ ...saved, collection: saved.stamps })
    const replay = checkpoint(stale, [], book, true)
    expect(replay).toEqual({ ...stale, collection: saved.stamps })
    const blank = checkpoint({ stamps: [0, 0, 0, 0, 0], dock: null }, [], replay)
    expect(tally(blank.stamps)).toBe('0 of 25 stars aboard.')
    expect(tally(blank.collection)).toBe('Every star aboard.')
    expect(checkpoint({ stamps: [24], dock: null }, [7], null).collection).toEqual([7])
  })

  it('keeps the beacon and moon clear of the stacked cover, including square displays', () => {
    for (const width of [360, 440, 650, 800]) {
      const view = frame(width, 0)
      expect(view.moonY).toBeGreaterThan(300)
      expect(511 - 409 * view.size).toBeGreaterThan(245)
    }
    expect(frame(1180, 0).moonX).toBeGreaterThan(590)
  })

  it('sails past dawn without changing the trip and bounds lights from repeated taps', () => {
    const final = driftView(5)
    expect(final.position).toBe(5)
    expect(final.speed).toBe(0)
    expect(driftView(5.2799).twilight).toBeCloseTo(1)
    const nextLap = driftView(5.28)
    expect(nextLap).toMatchObject({ lap: 1, position: 0, speed: 0 })
    const lanterns = []
    expect(sendLight(lanterns, 0, 0)).toBe(true)
    expect(sendLight(lanterns, .1, .3)).toBe(false)
    for (let t = 1; t <= 75; t++) sendLight(lanterns, t, 1)
    expect(lanterns).toHaveLength(12)
    expect(lanterns[0].start).toBe(64)
    expect(lanterns[11].x).toBeLessThan(1)
  })

  it('uses the same monotone route for rendering and pickups', () => {
    let last = 0
    for (let j = 0; j <= 100; j++) {
      const p = progress(duration * j / 100)
      expect(p).toBeGreaterThanOrEqual(last)
      expect(p + progress(duration * (100 - j) / 100)).toBeCloseTo(1)
      last = p
    }
    expect(last).toBe(1)
  })
})
