import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/svelte'
import { connected } from '$lib/stores/connection.js'
import Home from '../../src/routes/quiet-atlas/home/+page.svelte'
import Insights from '../../src/routes/quiet-atlas/insights/+page.svelte'

const endpoint = '/api/events/activity?days=1&limit=6&offset=0'
const page = mode => Response.json({
  total: 1, events: [{ id: 1, timestamp: '2026-10-01T12:00:00Z', mode }],
})
/** @type {Array<PromiseWithResolvers<Response> & {signal: AbortSignal, at: number}>} */
const reads = []
const advance = ms => vi.advanceTimersByTimeAsync(ms)
let visible = true
function visibility(value) {
  visible = value
  document.dispatchEvent(new Event('visibilitychange'))
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(0)
  visible = true
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visible ? 'visible' : 'hidden')
  vi.stubGlobal('matchMedia', () => new EventTarget())
  vi.stubGlobal('BroadcastChannel', undefined)
  reads.length = 0
  vi.stubGlobal('fetch', vi.fn(async (path, init) => {
    if (path === endpoint) {
      /** @type {PromiseWithResolvers<Response>} */
      const read = Promise.withResolvers()
      reads.push({ ...read, signal: init.signal, at: Date.now() })
      return read.promise
    }
    if (path === '/api/lights') return Response.json([])
    if (path === '/api/automation/status') return Response.json({ house_state: 'home', activity: 'general' })
    return new Response(null, { status: 403 })
  }))
  connected.set(true)
})

afterEach(() => {
  cleanup()
  connected.set(false)
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

it('gives Home a single level-one heading', () => {
  render(Home)
  expect(screen.getByRole('heading', { level: 1 })).toHaveAccessibleName('Home')
})

const pages = { Home: () => render(Home), Insights: () => render(Insights) }
for (const [name, mount] of Object.entries(pages)) {
  describe(name + ' activity', () => {
    it('reads the bounded history once, then refreshes after a minute', async () => {
      mount()
      expect(screen.getByText('Reading activity log…')).toBeVisible()
      expect(fetch).toHaveBeenCalledWith(endpoint, { cache: 'no-store', signal: reads[0].signal })
      reads[0].resolve(page('gaming'))
      await advance(59999)
      expect(reads).toHaveLength(1)
      expect(screen.getByLabelText('Recent recorded activities')).toHaveTextContent('Gaming')
      await advance(1)
      expect(reads).toHaveLength(2)
      reads[1].resolve(Response.json({ total: 0, events: [] }))
      await advance(0)
      expect(screen.getByText('No activity recorded in the past 24 hours')).toBeVisible()
      const calls = vi.mocked(fetch).mock.calls
      expect(calls.filter(([url]) => url === '/api/automation/status')).toHaveLength(3)
      expect(calls.filter(([url]) => url === '/api/lights')).toHaveLength(name === 'Home' ? 5 : 0)
    })

    it('expires a receipt after a clock jump before the next poll', async () => {
      mount()
      reads[0].resolve(page('social'))
      await advance(0)
      expect(screen.getByLabelText('Recent recorded activities')).toHaveTextContent('Social')
      vi.setSystemTime(90000)
      await advance(1000)
      expect(screen.getByText('Activity reading expired')).toBeVisible()
      expect(reads).toHaveLength(1)
    })

    it('aborts at 8 seconds, backs off on failures and resets after success', async () => {
      mount()
      const first = reads[0]
      first.signal.addEventListener('abort', () => first.reject(new Error('timeout')))
      await advance(7999)
      expect(first.signal.aborted).toBe(false)
      await advance(1)
      expect(first.signal.aborted).toBe(true)
      expect(screen.getByText('Activity log unavailable')).toBeVisible()
      // The first 15-second polling tick after the 30-second delay is at 45s.
      await advance(37000)
      reads[1].resolve(Response.json({ events: null }))
      await advance(60000)
      reads[2].resolve(new Response(null, { status: 503 }))
      await advance(90000)
      reads[3].resolve(page('relax'))
      await advance(60000)
      expect(reads.map(read => read.at)).toEqual([0, 45000, 105000, 195000, 255000])
      expect(screen.getByLabelText('Recent recorded activities')).toHaveTextContent('Relaxing')
    })

    it('rejects late responses across visibility, reconnect and disposal', async () => {
      connected.set(false)
      const added = vi.spyOn(document, 'addEventListener')
      const removed = vi.spyOn(document, 'removeEventListener')
      const view = mount()
      visibility(false)
      connected.set(true)
      await advance(120000)
      expect(reads).toHaveLength(0)
      visibility(true)
      visibility(false)
      expect(reads[0].signal.aborted).toBe(true)
      visibility(true)
      connected.set(false)
      expect(reads[1].signal.aborted).toBe(true)
      connected.set(true)
      reads[2].resolve(page('cooking'))
      await advance(0)
      reads[0].resolve(page('watching'))
      reads[1].reject(new Error('stale'))
      await advance(60000)
      expect(screen.getByLabelText('Recent recorded activities')).toHaveTextContent('Cooking')
      view.unmount()
      expect(reads[3].signal.aborted).toBe(true)
      for (const [type, listener] of added.mock.calls) {
        if (type !== 'visibilitychange') continue
        expect(removed.mock.calls.some(([event, fn]) => event === type && fn === listener)).toBe(true)
      }
      reads[3].resolve(page('gaming'))
      visibility(false)
      visibility(true)
      connected.set(false)
      connected.set(true)
      await advance(120000)
      expect(reads).toHaveLength(4)
      expect(vi.getTimerCount()).toBe(0)
      expect(screen.queryByLabelText('Recent recorded activities')).toBeNull()
    })
  })
}
