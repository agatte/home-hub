import { afterEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/svelte'
import { connected } from '$lib/stores/connection.js'
import LightingExperience from '$lib/components/QuietAtlasLightingExperience.svelte'

vi.mock('$lib/api.js', () => ({ apiGet: async () => ({ scenes: [] }) }))

afterEach(() => {
  connected.set(false)
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('keeps the next scheduled light read after a manual refresh and only reads in review', async () => {
  vi.useFakeTimers()
  connected.set(true)
  const fetcher = vi.fn(async (url, options) => ({ ok: true, json: async () => [] }))
  vi.stubGlobal('fetch', fetcher)
  const { unmount } = render(LightingExperience)
  await vi.advanceTimersByTimeAsync(1100)
  expect(fetcher).toHaveBeenCalledTimes(1)
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh light status' }))
  await vi.advanceTimersByTimeAsync(13899)
  expect(fetcher).toHaveBeenCalledTimes(2)
  await vi.advanceTimersByTimeAsync(1)
  expect(fetcher).toHaveBeenCalledTimes(3)
  for (const [url, options] of fetcher.mock.calls) {
    expect(url).toBe('/api/lights')
    expect(options?.method ?? 'GET').toBe('GET')
  }
  unmount()
  await vi.advanceTimersByTimeAsync(15000)
  expect(fetcher).toHaveBeenCalledTimes(3)
})
