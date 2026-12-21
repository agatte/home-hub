import { expect, it, vi } from 'vitest'
import { roomPose, loadRoom } from '../../src/lib/quietAtlas/apartmentRelight.js'
import { panAppearance, stillAppearance } from '../../src/lib/quietAtlas/apartmentMotionState.js'

const desk = { view: 'desk', desk: true, cinema: false }
const cinema = { view: 'cinema', desk: false, cinema: true }
const rest = { view: 'rest', desk: false, cinema: false }
for (const [from, to] of [[desk, cinema], [cinema, desk], [rest, desk], [desk, rest], [rest, cinema], [cinema, rest]]) {
  it('maintains lens continuity from ' + from.view + ' to ' + to.view, () => {
    const phase = to.view + '-switch'
    const move = { from, to, phase, ignition: to === cinema }
    const frame = slot => roomPose({ appearance: panAppearance(from, to, phase, slot), move, slot }, to.view)
    for (const slot of [0, 210]) {
      const target = slot === 0 ? from : to
      const still = roomPose({ appearance: stillAppearance(target), move: null, slot: 210 }, target.view)
      for (const field of ['lens', 'shift', 'yaw']) expect(frame(slot)[field]).toBeCloseTo(still[field], 6)
      expect(still.lens).toBe(target === desk ? 36 : 24)
    }
    expect(frame(105).overlay).toBe(to === rest ? null : to.view)
    expect(frame(210).overlay).toBeNull()
  })
}

it('never starts Hue when a layer fetch is cancelled', async () => {
  const fetch = vi.fn((_url, init) => new Promise((_, reject) => {
    init.signal.addEventListener('abort', () => reject(new Error('closed')))
  }))
  vi.stubGlobal('fetch', fetch)
  vi.stubGlobal('document', { createElement: () => ({}) })
  vi.stubGlobal('createImageBitmap', vi.fn())
  vi.stubGlobal('WebGL2RenderingContext', class {})
  try {
    const called = vi.fn()
    const close = loadRoom('/fixture', [864, 486], called, called, called)
    close()
    await Promise.resolve()
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(fetch.mock.calls[0][1].signal.aborted).toBe(true)
    expect(called).not.toHaveBeenCalled()
  } finally {
    vi.unstubAllGlobals()
  }
})
