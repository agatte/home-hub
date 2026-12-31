import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/svelte'
import { connected } from '$lib/stores/connection.js'
import * as motion from '$lib/quietAtlas/apartmentMotionPlayer.js'
import * as assets from '$lib/quietAtlas/apartmentMotionAssets.js'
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
    if (path === '/api/automation/status?require_live=true') return Response.json({ house_state: 'home', activity: 'general' })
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
      expect(calls.filter(([url]) => url === '/api/automation/status?require_live=true')).toHaveLength(3)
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

for (const [name, mount] of Object.entries(pages)) {
  it.each(['denied','unavailable','offline','invalid','incomplete','timeout'])(
    name + ' explains a %s status read without guessing the house state', async reason => {
      const request = vi.fn(async (url, init) => {
        if (url === '/api/automation/status?require_live=true') {
          if (reason === 'offline') throw new Error('private error')
          if (reason === 'invalid') return new Response('private broken response')
          if (reason === 'incomplete') return Response.json({ house_state: 'home', note: 'private data' })
          if (reason === 'timeout') return new Promise((_, reject) =>
            init.signal.addEventListener('abort', () => reject(new Error('private timeout'))))
          return Response.json({ detail: 'private data' }, { status: reason === 'denied' ? 403 : 503 })
        }
        if (url === '/api/lights') return Response.json([])
        return Response.json({})
      })
      vi.stubGlobal('fetch', request)
      mount()
      await advance(8100)
      const text = document.body.textContent
      const expected = {
        denied: /Access denied.*403/, unavailable: /unavailable.*503/,
        offline: /connection to HomeHub failed/i, invalid: /reply was unreadable/i,
        incomplete: /house state or activity was missing or invalid/i, timeout: /request timed out/i,
      }
      expect(text).toMatch(expected[reason])
      expect(text).not.toMatch(/private|\/api\/automation\/status|require_live/)
      const reads = request.mock.calls.filter(([url]) => url.startsWith('/api/automation/status'))
      expect(reads).toHaveLength(1)
      expect(reads[0][0]).toBe('/api/automation/status?require_live=true')
      expect(reads[0][1].cache).toBe('no-store')
    },
  )
}

it('keeps a failed Home refresh visible with the apartment running, then clears it after recovery', async () => {
  vi.spyOn(assets, 'validCatalog').mockReturnValue(true)
  vi.spyOn(motion, 'ApartmentMotionPlayer').mockImplementation(/** @this {motion.ApartmentMotionPlayer} */ function (...args) {
    const ready = args[7]
    return Object.assign(this, { close() {}, setReduced() {}, observe() {}, schedule() { ready() } })
  })
  let reads = 0
  vi.stubGlobal('fetch', vi.fn(async path => {
    if (path === assets.MOTION_URL) return Response.json({ version: 'a'.repeat(64), now: 1 })
    if (path === '/api/automation/status?require_live=true') {
      if (++reads === 2) return new Response('private', { status: 503 })
      return Response.json({ house_state: 'home', activity: 'general' })
    }
    if (path === endpoint) return page('gaming')
    if (path === '/api/lights') return Response.json([])
    return Response.json({})
  }))
  render(Home)
  await advance(0)
  const notice = () => screen.queryByRole('status', { name: 'Home status' })
  expect(screen.getByLabelText('HomeHub Home')).toHaveClass('motion-ready')
  expect(notice()).toBeNull()
  await advance(30000)
  expect(notice()).toBeVisible()
  expect(notice()).toHaveTextContent(/out of date.*unavailable.*503/)
  expect(notice()).not.toHaveTextContent(/private|require_live/)
  expect(notice()?.closest('details')).toBeNull()
  await advance(30000)
  expect(reads).toBe(3)
  expect(notice()).toBeNull()
})
