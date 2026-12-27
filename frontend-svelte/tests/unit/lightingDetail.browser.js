import { afterEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, within } from '@testing-library/svelte'
import { connected } from '$lib/stores/connection.js'
import { setLight } from '$lib/stores/init.js'
import * as hue from '$lib/stores/hueFixtures.js'
import { HubSocket } from '$lib/ws.js'
import { page } from './mocks/kitStores.js'
import Detail from '../../src/routes/quiet-atlas/lighting/[groupId]/+page.svelte'

vi.mock('$lib/stores/init.js', () => ({ setLight: vi.fn() }))
afterEach(() => {
  connected.set(false)
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

it('keeps unmapped fixtures inline and read-only across refresh and keyboard input', async () => {
  page.set({ url: new URL('https://homehub.invalid/quiet-atlas/lighting/other'), params: { groupId: 'other' } })
  connected.set(true)
  const changeHueFixture = vi.spyOn(hue, 'changeHueFixture')
  const send = vi.spyOn(HubSocket.prototype, 'send').mockReturnValue(false)
  const socket = vi.fn()
  vi.stubGlobal('WebSocket', socket)
  const fetcher = vi.fn(async (url, options) => new Response(JSON.stringify([
    { light_id: '2', name: 'Known lamp', reachable: true, on: true, bri: 80 },
    { light_id: '19', name: 'Extra lamp', reachable: true, on: true, bri: 178 },
  ])))
  vi.stubGlobal('fetch', fetcher)
  render(Detail)
  const region = await screen.findByRole('region', { name: 'Other lights lighting details' })
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Close lighting details' })).toBeNull()
  expect(within(region).queryByText('Known lamp')).toBeNull()
  const slider = within(region).getByRole('slider', { name: /Extra lamp/ })
  expect(slider).toBeDisabled()
  await fireEvent.input(slider, { target: { value: '75' } })
  expect(within(region).getByRole('button', { name: 'Review adjustment' })).toBeDisabled()
  region.focus()
  expect(await fireEvent.keyDown(region, { key: 'Tab' })).toBe(true)
  expect(await fireEvent.keyDown(region, { key: 'Escape' })).toBe(true)
  expect(region).toHaveFocus()
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh report' }))
  expect(fetcher).toHaveBeenCalledTimes(2)
  for (const [path, options] of fetcher.mock.calls) {
    expect(path).toBe('/api/lights')
    expect(options?.method ?? 'GET').toBe('GET')
  }
  expect(setLight).not.toHaveBeenCalled()
  expect(changeHueFixture).not.toHaveBeenCalled()
  expect(socket).not.toHaveBeenCalled()
  expect(send).not.toHaveBeenCalled()
})
