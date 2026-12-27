import { afterEach, expect, it, vi } from 'vitest'
import { render } from '@testing-library/svelte'
import { tick } from 'svelte'
import * as stores from '$lib/stores/init.js'
import * as activity from '$lib/stores/activity.js'
import * as gameday from '$lib/stores/gameday.js'
import { page } from './mocks/kitStores.js'
import Layout from '../../src/routes/+layout.svelte'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const preview = '/quiet-atlas/music/artist-review'
const navigate = async path => {
  page.set({ url: new URL(path, 'https://homehub.invalid'), params: { groupId: '' } })
  await tick()
}

it('owns one runtime per active route and releases every subscription on preview and unmount', async () => {
  vi.stubGlobal('matchMedia', () => Object.assign(new EventTarget(), { matches: false }))
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}')))
  vi.stubGlobal('WebSocket', vi.fn())
  const stopGeneral = vi.fn()
  const stopActivity = vi.fn()
  const stopGame = vi.fn()
  const general = vi.spyOn(stores, 'initStores').mockReturnValue(stopGeneral)
  const tracking = vi.spyOn(activity, 'initActivityTracking').mockReturnValue(stopActivity)
  const game = vi.spyOn(gameday, 'initGamedayFeed').mockReturnValue(stopGame)
  const counts = () => [general, stopGeneral, tracking, stopActivity, game, stopGame]
    .map(spy => spy.mock.calls.length)

  await navigate(preview)
  const { unmount } = render(Layout)
  await tick()
  expect(counts()).toEqual([0, 0, 0, 0, 0, 0])
  expect(fetch).not.toHaveBeenCalled()
  await navigate('/quiet-atlas/music')
  await navigate('/quiet-atlas/control')
  expect(counts()).toEqual([1, 0, 1, 0, 0, 0])
  await navigate(preview)
  await navigate(preview)
  expect(counts()).toEqual([1, 1, 1, 1, 0, 0])
  await navigate('/gameday')
  await navigate('/gameday')
  expect(counts()).toEqual([2, 1, 2, 1, 1, 0])
  await navigate(preview)
  expect(counts()).toEqual([2, 2, 2, 2, 1, 1])
  await navigate('/gameday')
  unmount()
  await navigate('/quiet-atlas/control')
  expect(counts()).toEqual([3, 3, 3, 3, 2, 2])
})
