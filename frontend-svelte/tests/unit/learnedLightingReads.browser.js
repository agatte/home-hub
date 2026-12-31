import { afterEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { apiGet } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'
import LearnedLightingCard from '$lib/components/LearnedLightingCard.svelte'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))
afterEach(() => {
  vi.unstubAllGlobals()
  vi.resetAllMocks()
})

const get = vi.mocked(apiGet)
const path = '/api/learning/lighting'
const key = 'working:day:any'
const stored = {
  status: 'ok', snapshot_format: 'version_2', persistence_blocked: false,
  preferences: { [key]: { '2': { bri: 110 } } },
  explicit_brightness: { [key]: { '2': 110 } },
}
const editable = { ...stored, confirmation_revision: 'a'.repeat(32) }

it('explains a failed read once, then shows real empty preferences after refresh', async () => {
  const reason = requestFailure('GET', path, 503, 'private')
  const dismiss = vi.fn()
  reason.dismissToast = dismiss
  get.mockRejectedValueOnce(reason).mockResolvedValueOnce({ status: 'ok', preferences: {} })
  render(LearnedLightingCard)
  expect(await screen.findByText(/Learned preferences unavailable.*503/)).toBeVisible()
  expect(screen.queryByText(/private/)).toBeNull()
  expect(dismiss).toHaveBeenCalledTimes(1)
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh preferences' }))
  expect(await screen.findByText('No lighting preferences are stored yet.')).toBeVisible()
  expect(screen.queryByText(/503/)).toBeNull()
  expect(get).toHaveBeenCalledTimes(2)
})

it.each([
  [{ status: 'disabled' }, /learning is off/i],
  [{ status: 'ok', persistence_blocked: true, preferences: {} }, /storage.*blocked/i],
  [{ status: 'ok', detail: 'private' }, /incomplete/i],
])('explains a withheld preferences report and offers no edits (%j)', async (payload, reason) => {
  get.mockResolvedValueOnce(payload)
  const fetcher = vi.fn()
  vi.stubGlobal('fetch', fetcher)
  render(LearnedLightingCard)
  await screen.findByRole('button', { name: 'Refresh preferences' })
  expect(screen.getByRole('status')).toHaveTextContent(reason)
  expect(screen.queryByText(/private|no lighting preferences/i)).toBeNull()
  expect(fetcher).not.toHaveBeenCalled()
})

it.each([
  [401, /sign in/i], [403, /Unlock owner controls/], [503, /503/],
  ['timeout', /timed out/i], ['invalid', /incomplete/i], ['network', /connection/i],
])('preserves the owner edit boundary and recovers after %s', async (failure, reason) => {
  get.mockResolvedValue(stored)
  const fetcher = vi.fn()
  if (typeof failure === 'number') {
    fetcher.mockResolvedValueOnce(new Response('private', { status: failure }))
  } else if (failure === 'invalid') {
    fetcher.mockResolvedValueOnce(new Response(JSON.stringify(stored)))
  } else {
    fetcher.mockRejectedValueOnce(new DOMException('private', failure === 'timeout' ? 'TimeoutError' : 'NetworkError'))
  }
  fetcher.mockResolvedValueOnce(new Response(JSON.stringify(editable)))
  vi.stubGlobal('fetch', fetcher)
  render(LearnedLightingCard)
  expect(await screen.findByText('Confirmed brightness')).toBeVisible()
  expect(screen.getByText(reason)).toBeVisible()
  expect(screen.queryByText(/private/)).toBeNull()
  expect(screen.queryByRole('button', { name: /Edit confirmed/ })).toBeNull()
  expect(fetcher).toHaveBeenCalledTimes(1)
  expect(fetcher).toHaveBeenCalledWith(path + '/confirmed/read', expect.objectContaining({
    method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store',
  }))
  if (failure !== 403) {
    await fireEvent.click(screen.getByRole('button', { name: 'Refresh preferences' }))
    expect(await screen.findByRole('button', { name: /Edit confirmed/ })).toBeEnabled()
    expect(screen.queryByText(reason)).toBeNull()
    expect(fetcher).toHaveBeenCalledTimes(2)
  }
})

it('dismisses only a late read failure when leaving Learning', async () => {
  const pending = Promise.withResolvers()
  const reason = requestFailure('GET', path, 502)
  const dismiss = vi.fn()
  reason.dismissToast = dismiss
  get.mockReturnValueOnce(pending.promise)
  const view = render(LearnedLightingCard)
  view.unmount()
  pending.reject(reason)
  await waitFor(() => expect(dismiss).toHaveBeenCalledTimes(1))
})
