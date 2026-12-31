import { afterEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { apiGet } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'
import AutonomyGateCard from '$lib/components/AutonomyGateCard.svelte'
import RemediationStatusCard from '$lib/components/RemediationStatusCard.svelte'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))
afterEach(() => vi.resetAllMocks())

const get = vi.mocked(apiGet)
const ratePath = '/api/learning/override-rate'
const comparisonPath = '/api/learning/compare?days=14'
const zero = { overrides: 0, total_manual: 0, cold_switches: 0, overrides_per_day: 0 }
const rates = { status: 'ok', '7d': zero, '30d': zero }
const empty = { total: 0, correct: 0, accuracy: null }
const comparison = {
  status: 'ok', window_days: 14,
  strategies: { fusion: { total: 20, correct: 17, accuracy: 0.85 }, process: empty, rule_engine: empty },
}

function failed(path, reason) {
  const error = requestFailure('GET', path, reason)
  const dismiss = vi.fn()
  error.dismissToast = dismiss
  return { error, dismiss }
}

it('shows the valid side while a read is pending and clears stale data after each failed refresh', async () => {
  const held = Promise.withResolvers()
  const denied = failed(ratePath, 403)
  const unavailable = failed(comparisonPath, 503)
  get.mockReturnValueOnce(held.promise).mockResolvedValueOnce(comparison)
  render(AutonomyGateCard)
  expect(await screen.findByText('85.0%')).toBeVisible()
  expect(screen.getByText('BEST')).toBeVisible()
  held.reject(denied.error)
  expect(await screen.findByRole('status')).toHaveTextContent(/Override rates unavailable.*owner session.*403/)
  expect(denied.dismiss).toHaveBeenCalledOnce()
  expect(screen.getByText('85.0%')).toBeVisible()

  get.mockResolvedValueOnce(rates).mockRejectedValueOnce(unavailable.error)
  await fireEvent.click(await screen.findByRole('button', { name: 'Refresh' }))
  expect(await screen.findAllByText(/0 overrides/)).toHaveLength(2)
  expect(screen.getByRole('status')).toHaveTextContent(/Strategy comparison unavailable.*503/)
  expect(document.body).not.toHaveTextContent(/85\.0%|BEST|No eligible samples|403/)
  expect(unavailable.dismiss).toHaveBeenCalledOnce()

  get.mockRejectedValueOnce(new Error('private exception')).mockResolvedValueOnce(comparison)
  await fireEvent.click(await screen.findByRole('button', { name: 'Refresh' }))
  expect(await screen.findByText('85.0%')).toBeVisible()
  expect(screen.getByRole('status')).toHaveTextContent(/Override rates unavailable.*connection to HomeHub/)
  expect(document.body).not.toHaveTextContent(/private exception|0 overrides|503/)
  expect(get.mock.calls.map(([path]) => path)).toEqual(Array(3).fill([ratePath, comparisonPath]).flat())
})

it('groups matching failures, then distinguishes real zero rates and zero samples on recovery', async () => {
  const ratesError = failed(ratePath, 'timeout')
  const comparisonError = failed(comparisonPath, 'timeout')
  get.mockRejectedValueOnce(ratesError.error).mockRejectedValueOnce(comparisonError.error)
  render(AutonomyGateCard)
  await screen.findByRole('button', { name: 'Refresh' })
  expect(screen.getByRole('status')).toHaveTextContent(/override rates or strategy comparison.*timed out/i)
  expect(ratesError.dismiss).toHaveBeenCalledOnce()
  expect(comparisonError.dismiss).toHaveBeenCalledOnce()
  expect(screen.queryByText(/No eligible samples/)).toBeNull()

  get.mockResolvedValueOnce(rates).mockResolvedValueOnce({
    ...comparison, strategies: { ...comparison.strategies, fusion: empty },
  })
  await fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
  expect(await screen.findByText(/No eligible samples/)).toBeVisible()
  expect(screen.getAllByText(/0 overrides/)).toHaveLength(2)
  expect(screen.queryByRole('status')).toBeNull()
  expect(screen.queryByText('BEST')).toBeNull()
  expect(screen.getByText(/fusion cannot apply or override modes/)).toBeVisible()
})

it('does not mistake missing measurements or an empty object for an empty comparison', async () => {
  get.mockResolvedValueOnce({ ...rates, '7d': { ...zero, total_manual: 'private response' } })
    .mockResolvedValueOnce({ ...comparison, strategies: {} })
  render(AutonomyGateCard)
  await screen.findByRole('button', { name: 'Refresh' })
  expect(screen.getByRole('status')).toHaveTextContent(/incomplete data.*Refresh/)
  expect(document.body).not.toHaveTextContent(/private response|0 overrides|No eligible samples/)
})

it('dismisses each late read toast after the cards close without issuing more requests', async () => {
  const late = [ratePath, comparisonPath, '/api/remediation/status'].map(path => ({
    ...Promise.withResolvers(), ...failed(path, 403),
  }))
  for (const read of late) get.mockReturnValueOnce(read.promise)
  const insights = render(AutonomyGateCard)
  const learning = render(RemediationStatusCard)
  insights.unmount()
  learning.unmount()
  for (const read of late) read.reject(read.error)
  await waitFor(() => {
    for (const read of late) expect(read.dismiss).toHaveBeenCalledOnce()
  })
  expect(get).toHaveBeenCalledTimes(3)
})
