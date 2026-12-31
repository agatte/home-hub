import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/svelte'
import { tick } from 'svelte'
import { apiGet } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'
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
    const dismiss = vi.fn()
    const failure = requestFailure('GET', '/api/pihole/stats', 'timeout')
    failure.dismissToast = dismiss
    if (kind === 'failure') request.mockRejectedValueOnce(failure)
    else request.mockResolvedValueOnce(null)
    request.mockResolvedValueOnce({ status: 'ok', pihole: { total_queries: 43 } })
    render(PiholeCard)
    await Promise.resolve()
    await tick()
    expect(screen.getByText('42')).toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(60000)
    await tick()
    expect(screen.getByText(/Pi-hole stats unavailable/)).toHaveTextContent(kind === 'failure' ? 'timed out' : 'missing or incomplete')
    expect(dismiss).toHaveBeenCalledTimes(kind === 'failure' ? 1 : 0)
    expect(screen.queryByText('42')).not.toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(60000)
    expect(screen.getByText('43')).toBeInTheDocument()
    expect(screen.queryByText(/Pi-hole stats unavailable/)).toBeNull()
  })

  it('marks only a true stale flag and keeps missing readings unknown until refresh', async () => {
    vi.useFakeTimers()
    vi.mocked(apiGet).mockResolvedValueOnce({ status: 'ok', pihole: {
      stale: true, total_queries: 19, percent_blocked: null, blocked: null, domains_on_blocklist: null, active_clients: null,
    } }).mockResolvedValueOnce({ status: 'ok', pihole: { stale: 'true', total_queries: 20 } })
    render(PiholeCard)
    await vi.advanceTimersByTimeAsync(0)
    expect(screen.getByRole('status')).toHaveTextContent('Last report only')
    expect(screen.getByText('19')).toBeInTheDocument()
    expect(screen.getAllByText('Unknown')).toHaveLength(4)
    await vi.advanceTimersByTimeAsync(60000)
    expect(screen.queryByText(/Last report only/)).toBeNull()
    expect(screen.getByText('20')).toBeInTheDocument()
  })

  it('dismisses an obsolete failure without replacing newer stats', async () => {
    vi.useFakeTimers()
    const older = Promise.withResolvers()
    vi.mocked(apiGet).mockReturnValueOnce(older.promise).mockResolvedValueOnce({ status: 'ok', pihole: { total_queries: 99 } })
    render(PiholeCard)
    await vi.advanceTimersByTimeAsync(60000)
    const dismiss = vi.fn()
    older.reject(Object.assign(requestFailure('GET', '/api/pihole/stats', 503), { dismissToast: dismiss }))
    await vi.advanceTimersByTimeAsync(0)
    expect(dismiss).toHaveBeenCalledOnce()
    expect(screen.getByText('99')).toBeInTheDocument()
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
