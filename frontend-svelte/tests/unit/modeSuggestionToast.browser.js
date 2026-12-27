import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { render, fireEvent, waitFor } from '@testing-library/svelte'
import { get } from 'svelte/store'
import { tick } from 'svelte'
import Toast from '$lib/components/ModeSuggestionToast.svelte'
import { modeSuggestion } from '$lib/stores/modeSuggestion.js'
import { addError } from '$lib/stores/errors.js'

vi.mock('$lib/stores/errors.js', () => ({ addError: vi.fn() }))

const first = { suggestion_id: 17, rule_id: 2, predicted_mode: 'gaming', confidence: 80, sample_count: 4, message: '' }
const next = { ...first, suggestion_id: 18, predicted_mode: 'watching' }

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  modeSuggestion.set(first)
})

afterEach(() => {
  modeSuggestion.set(null)
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

it.each([['Switch', 'accept'], ['Dismiss', 'dismiss']])(
  '%s sends only the displayed ID and a late expiry cannot dismiss a new toast',
  async (name, action) => {
    /** @type {PromiseWithResolvers<Response>} */
    const expiry = Promise.withResolvers()
    vi.mocked(fetch).mockReturnValue(expiry.promise)
    const view = render(Toast)
    const button = view.getByRole('button', { name })
    expect(fetch).not.toHaveBeenCalled()
    button.click()
    button.click()
    await tick()
    expect(fetch).toHaveBeenCalledExactlyOnceWith('/api/rules/suggestion/' + action + '/17', { method: 'POST' })
    modeSuggestion.set(next)
    expiry.resolve(new Response(null, { status: 410 }))
    await tick()
    expect(get(modeSuggestion)).toEqual(next)
    expect(view.getByText('Watching')).toBeVisible()
    expect(addError).not.toHaveBeenCalled()
  },
)

it('ignores clicks on the old button during and after a replacement render', async () => {
  const view = render(Toast)
  const old = view.getByRole('button', { name: 'Switch' })
  modeSuggestion.set(next)
  old.click()
  await tick()
  old.click()
  expect(fetch).not.toHaveBeenCalled()
  expect(get(modeSuggestion)).toEqual(next)
  const receipt = Response.json({ status: 'ok', applied_mode: 'watching' })
  const read = vi.spyOn(receipt, 'json')
  vi.mocked(fetch).mockResolvedValue(receipt)
  await fireEvent.click(view.getByRole('button', { name: 'Switch' }))
  expect(fetch).toHaveBeenCalledExactlyOnceWith('/api/rules/suggestion/accept/18', { method: 'POST' })
  expect(read).toHaveBeenCalledOnce()
  await read.mock.results[0].value
  expect(addError).not.toHaveBeenCalled()
})

it.each([
  [{ status: 'partial_failure', feedback: 'accepted', applied_mode: null }, /accepted. Mode change unconfirmed/],
  [{ status: 'ok', applied_mode: 'watching' }, /response unconfirmed/],
  [null, /response unconfirmed/],
])('does not offer a second write after an unconfirmed result', async (receipt, message) => {
  if (receipt) vi.mocked(fetch).mockResolvedValue(Response.json(receipt))
  else vi.mocked(fetch).mockRejectedValue(new Error('offline'))
  const view = render(Toast)
  await fireEvent.click(view.getByRole('button', { name: 'Switch' }))
  await waitFor(() => expect(addError).toHaveBeenCalledWith(expect.stringMatching(message)))
  modeSuggestion.set({ ...first })
  await tick()
  expect(view.queryByRole('button', { name: 'Switch' })).toBeNull()
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('ignores a malformed ID', () => {
  modeSuggestion.set({ ...first, suggestion_id: 0 })
  const view = render(Toast)
  expect(view.queryByRole('button')).toBeNull()
  expect(fetch).not.toHaveBeenCalled()
})
