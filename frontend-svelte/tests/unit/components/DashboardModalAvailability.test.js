import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/svelte'
import { apiGet } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'

import PlantWidget from '$lib/components/PlantWidget.svelte'
import PiholeCard from '$lib/components/PiholeCard.svelte'

vi.mock('$lib/api.js', () => ({
  apiGet: vi.fn(),
}))

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.clearAllMocks()
})

describe('dashboard modal availability', () => {
  it('opens Plants even when its status refresh fails', async () => {
    const dismiss = vi.fn()
    const failure = requestFailure('GET', '/api/plants/status', 403, 'private reply')
    failure.dismissToast = dismiss
    vi.mocked(apiGet).mockRejectedValue(failure)
    const { component } = render(PlantWidget, { cardClickable: true })

    expect(await screen.findByText(/Plant summary unavailable.*Access denied.*403/)).toBeVisible()
    expect(document.body).not.toHaveTextContent('private reply')
    expect(dismiss).toHaveBeenCalledOnce()
    expect(apiGet).toHaveBeenCalledWith('/api/plants/status')
    await component.openModal()

    expect(screen.getByTitle('Plant Care App')).toBeInTheDocument()
  })

  it('keeps Plants openable without making current care claims from an old report', async () => {
    vi.useFakeTimers()
    const plants = {
      total: 4, healthy: 4, needs_water: 0, needs_attention: 0, overdue: 0,
      next_watering: { plant: 'Fixture plant', label: 'today' },
    }
    vi.mocked(apiGet).mockResolvedValueOnce({ plant_summary: { ...plants, stale: true } })
      .mockResolvedValueOnce({ plant_summary: { ...plants, stale: 'true' } })
    const { component } = render(PlantWidget, { cardClickable: true })
    await vi.advanceTimersByTimeAsync(0)
    expect(screen.getByRole('status')).toHaveTextContent('Last report only')
    expect(screen.getByText('4')).toBeInTheDocument()
    expect(document.body).not.toHaveTextContent(/All plants happy|Fixture plant/)
    await component.openModal()
    expect(screen.getByTitle('Plant Care App')).toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(600000)
    expect(screen.queryByText(/Last report only/)).toBeNull()
    expect(screen.getByText('All plants happy')).toBeInTheDocument()
    expect(screen.getByText('Fixture plant')).toBeInTheDocument()
  })

  it('does not expose the retired Pi-hole admin proxy', async () => {
    vi.mocked(apiGet).mockResolvedValue({ status: 'ok', pihole: { total_queries: 42 } })
    const { container } = render(PiholeCard)

    expect(screen.getByText('Loading...')).toBeInTheDocument()
    expect(await screen.findByText('42')).toBeVisible()
    expect(apiGet).toHaveBeenCalledWith('/api/pihole/stats')
    expect(screen.queryByText('Open Admin')).not.toBeInTheDocument()
    expect(container.querySelector('iframe')).toBeNull()
  })
})
