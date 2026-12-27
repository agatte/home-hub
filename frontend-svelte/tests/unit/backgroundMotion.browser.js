import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render } from '@testing-library/svelte'
import Canvas from '$lib/backgrounds/GenerativeCanvas.svelte'
import Parallax from '$lib/backgrounds/ParallaxScene.svelte'
import { apiGet } from '$lib/api.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))
let media, visibility, frames, fillRect

function hide(hidden) {
  visibility.mockReturnValue(hidden)
  document.dispatchEvent(new Event('visibilitychange'))
}

function reduce(matches) {
  media.matches = matches
  media.dispatchEvent(new Event('change'))
}

beforeEach(() => {
  vi.useFakeTimers()
  media = Object.assign(new EventTarget(), { matches: false })
  visibility = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
  vi.stubGlobal('matchMedia', () => media)
  frames = new Set()
  let nextId = 1
  vi.stubGlobal('requestAnimationFrame', () => { frames.add(nextId); return nextId++ })
  vi.stubGlobal('cancelAnimationFrame', id => frames.delete(id))
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(640)
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(480)
  fillRect = vi.fn()
  /** @type {Partial<CanvasRenderingContext2D>} */
  const context = new Proxy({
    fillRect,
    createRadialGradient: () => ({ addColorStop() {} }),
  }, { get: (obj, key) => obj[key] ?? (() => {}) })
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(/** @type {CanvasRenderingContext2D} */ (context))
  vi.mocked(apiGet).mockReset().mockResolvedValue({})
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it.each([['canvas', () => render(Canvas)], ['parallax', () => render(Parallax)]])('keeps %s motion in sync through visibility and preference changes', async (_, mount) => {
  hide(true)
  const { unmount } = mount()
  await Promise.resolve()
  expect(frames.size).toBe(0)
  reduce(true)
  hide(false)
  expect(frames.size).toBe(0)
  reduce(false)
  hide(false)
  expect(frames.size).toBe(1)
  reduce(true)
  expect(frames.size).toBe(0)
  hide(true)
  reduce(false)
  expect(frames.size).toBe(0)
  hide(false)
  expect(frames.size).toBe(1)
  unmount()
  reduce(true)
  reduce(false)
  hide(false)
  expect(frames.size).toBe(0)
})

it('draws a visible static canvas again on resize, deferring hidden redraws until resume', () => {
  reduce(true)
  render(Canvas)
  expect(fillRect).toHaveBeenCalled()
  fillRect.mockClear()
  window.dispatchEvent(new Event('resize'))
  expect(fillRect).toHaveBeenCalled()
  hide(true)
  fillRect.mockClear()
  window.dispatchEvent(new Event('resize'))
  expect(fillRect).not.toHaveBeenCalled()
  hide(false)
  expect(fillRect).toHaveBeenCalled()
  expect(frames.size).toBe(0)
})

it('never starts a timer or loop from a weather response after teardown', async () => {
  const weather = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(weather.promise)
  const { unmount } = render(Parallax)
  unmount()
  weather.resolve({ weather: { description: 'rain' } })
  await vi.advanceTimersByTimeAsync(600_001)
  hide(false)
  expect(apiGet).toHaveBeenCalledTimes(1)
  expect(frames.size).toBe(0)
})
