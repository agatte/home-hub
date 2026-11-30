import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/svelte'
import { tick } from 'svelte'
import { apiGet } from '$lib/api.js'
import PiholeCard from '$lib/components/PiholeCard.svelte'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.resetAllMocks()
})

describe('Pi-hole summary', () => {
  it('shows valid zero and unknown malformed fields', async () => {
    vi.mocked(apiGet).mockResolvedValue({ status: 'ok', pihole: {
      total_queries: 0, blocked: -1, percent_blocked: 101, active_clients: 1.5,
    } })
    render(PiholeCard)
    await waitFor(() => expect(screen.getByText('0')).toBeInTheDocument())
    expect(screen.getAllByText('Unknown')).toHaveLength(4)
  })

  it.each(['failure', 'missing'])('clears a previous summary after a %s refresh', async (kind) => {
    vi.useFakeTimers()
    const request = vi.mocked(apiGet).mockResolvedValueOnce({ status: 'ok', pihole: { total_queries: 42 } })
    if (kind === 'failure') request.mockRejectedValueOnce(new Error('unavailable'))
    else request.mockResolvedValueOnce(null)
    render(PiholeCard)
    await Promise.resolve()
    await tick()
    expect(screen.getByText('42')).toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(60000)
    await tick()
    expect(screen.getByText('Pi-hole unavailable')).toBeInTheDocument()
    expect(screen.queryByText('42')).not.toBeInTheDocument()
  })

  it('ignores an older response after a newer request completes', async () => {
    vi.useFakeTimers()
    /** @type {((value: unknown) => void) | undefined} */
    let resolveOlder
    vi.mocked(apiGet).mockImplementationOnce(() => new Promise(resolve => { resolveOlder = resolve }))
      .mockResolvedValueOnce({ status: 'ok', pihole: { total_queries: 99 } })
    render(PiholeCard)
    await vi.advanceTimersByTimeAsync(60000)
    await tick()
    expect(screen.getByText('99')).toBeInTheDocument()
    if (!resolveOlder) throw new Error('first request did not start')
    resolveOlder({ status: 'ok', pihole: { total_queries: 1 } })
    await Promise.resolve()
    await tick()
    expect(screen.getByText('99')).toBeInTheDocument()
  })
})
