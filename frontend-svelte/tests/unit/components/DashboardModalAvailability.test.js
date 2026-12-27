import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/svelte'
import { apiGet } from '$lib/api.js'

import PlantWidget from '$lib/components/PlantWidget.svelte'
import PiholeCard from '$lib/components/PiholeCard.svelte'

vi.mock('$lib/api.js', () => ({
  apiGet: vi.fn(),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('dashboard modal availability', () => {
  it('opens Plants even when its status refresh fails', async () => {
    vi.mocked(apiGet).mockRejectedValue(new Error('plant status unavailable'))
    const { component } = render(PlantWidget, { cardClickable: true })

    expect(await screen.findByText('Plant app unavailable')).toBeVisible()
    expect(apiGet).toHaveBeenCalledWith('/api/plants/status')
    await component.openModal()

    expect(screen.getByTitle('Plant Care App')).toBeInTheDocument()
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
