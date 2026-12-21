import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { hueLayers, watchHue } from '../../src/lib/quietAtlas/apartmentHue.js'

const zero = [0, 0, 0]
const dark = { shade: zero, glass: zero, low: zero, high: zero }
const ct = { on: true, brightness_pct: 50, color: { kind: 'ct', mirek: 250 } }
const gradient = { on: true, brightness_pct: 100, color: { kind: 'srgb', stops: ['#ff0000', '#0000ff'] } }

describe('readback lighting layers', () => {
  it('scales linear whites independently and ignores retained color on Off', () => {
    const layers = hueLayers({ shade: ct, glass: { ...ct, on: false }, gradient })
    expect(layers.shade[0]).toBe(.5)
    expect(layers.shade[1]).toBeCloseTo(.327)
    expect(layers.shade[2]).toBeCloseTo(.189)
    expect(layers.glass).toEqual(zero)
    expect(layers.low).toEqual([1, 0, 0])
    expect(layers.high).toEqual([0, 0, 1])
  })

  it('shares the middle stop, linearizes sRGB and supports a single XY swatch', () => {
    const layers = hueLayers({
      glass: { ...gradient, color: { kind: 'srgb', stops: ['#808080'] } },
      gradient: { ...gradient, color: { kind: 'srgb', stops: ['#FF0000', '#00FF00', '#0000FF'] } },
    })
    expect(layers.glass[0]).toBeCloseTo(.216)
    expect(layers.low).toEqual([2/3, 1/3, 0])
    expect(layers.high).toEqual([0, 1/3, 2/3])
  })

  it('represents native Fire without stale stops or projector control', () => {
    const layers = hueLayers({ gradient: { ...gradient, color: { ...gradient.color, kind: 'fire' } } })
    expect(layers.low[0]).toBe(1)
    expect(layers.high[2]).toBeLessThan(.1)
    expect(layers.shade).toEqual(zero)
    expect(layers.glass).toEqual(zero)
  })

  it.each([null, { kind: 'ct', mirek: 501 }, { kind: 'srgb', stops: ['#fff'] }, { kind: 'unknown' }])(
    'drops unknown color %j and invalid readings', color => {
      expect(hueLayers({ gradient: { ...gradient, color }, shade: { ...ct, brightness_pct: 101 }, glass: null })).toEqual(dark)
    })
})

const response = age_ms => new Response(JSON.stringify({ lighting: { age_ms, lamps: { shade: ct } } }))
const tick = ms => vi.advanceTimersByTimeAsync(ms)
describe('private Hue polling', () => {
  let fetcher, update, denied, close
  beforeEach(() => {
    vi.useFakeTimers()
    fetcher = vi.fn()
    vi.stubGlobal('fetch', fetcher)
    update = vi.fn()
    denied = vi.fn()
    close = () => {}
  })
  afterEach(() => {
    close()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('measures the interval from request start and cancels later reads', async () => {
    fetcher.mockImplementation(() => new Promise(resolve => setTimeout(() => resolve(response(0)), 210)))
    close = watchHue(update, denied)
    await tick(1999)
    expect(fetcher).toHaveBeenCalledExactlyOnceWith('/api/owner/apartment-motion/lighting',
      expect.objectContaining({ cache: 'no-store', credentials: 'same-origin' }))
    expect(update.mock.calls[0][0].shade[0]).toBe(.5)
    await tick(1)
    expect(fetcher).toHaveBeenCalledTimes(2)
    close()
    expect(fetcher.mock.calls[1][1].signal.aborted).toBe(true)
    await tick(5000)
    expect(update).toHaveBeenCalledTimes(1)
  })

  it('clears while a read hangs and never accepts its late completion', async () => {
    /** @type {(response: Response) => void} */
    let finish = () => { throw new Error('No pending read') }
    fetcher.mockResolvedValueOnce(response(1500)).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    close = watchHue(update, denied)
    await tick(2999)
    expect(update).toHaveBeenCalledTimes(1)
    await tick(1)
    expect(update).toHaveBeenLastCalledWith(dark)
    await tick(2000)
    expect(fetcher).toHaveBeenCalledTimes(2)
    expect(fetcher.mock.calls[1][1].signal.aborted).toBe(true)
    finish(response(0))
    await tick(0)
    expect(update).toHaveBeenLastCalledWith(dark)
  })

  it('includes round trip time in the freshness budget', async () => {
    fetcher.mockImplementation(() => new Promise(resolve => setTimeout(() => resolve(response(1900)), 2700)))
    close = watchHue(update, denied)
    await tick(2700)
    expect(update).toHaveBeenLastCalledWith(dark)
  })

  it('clears transient failures with bounded retry then stops on owner denial', async () => {
    fetcher.mockResolvedValueOnce(new Response('', { status: 503 })).mockResolvedValueOnce(new Response('', { status: 404 }))
    close = watchHue(update, denied)
    await tick(3999)
    expect(update).toHaveBeenLastCalledWith(dark)
    expect(fetcher).toHaveBeenCalledTimes(1)
    await tick(30000)
    expect(denied).toHaveBeenCalledTimes(1)
    expect(fetcher).toHaveBeenCalledTimes(2)
  })
})
