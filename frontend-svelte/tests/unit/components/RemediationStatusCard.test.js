import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/svelte'
import { apiGet } from '$lib/api.js'
import RemediationStatusCard from '$lib/components/RemediationStatusCard.svelte'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))
afterEach(() => { cleanup(); vi.resetAllMocks() })

describe('remediation status', () => {
  it('preserves the no-service disabled response and reports missing counts', async () => {
    vi.mocked(apiGet).mockResolvedValue({ mode: 'disabled', recent: [] })
    render(RemediationStatusCard)
    await waitFor(() => expect(screen.getByText('Disabled')).toBeInTheDocument())
    expect(screen.getByText('No recent remediation entries reported.')).toBeInTheDocument()
  })

  it('shows unavailable status on request failure', async () => {
    vi.mocked(apiGet).mockRejectedValue(new Error('offline'))
    render(RemediationStatusCard)
    await waitFor(() => expect(screen.getByText('Status unavailable.')).toBeInTheDocument())
    expect(screen.getByText('Unknown')).toBeInTheDocument()
  })

  it('distinguishes unknown mode, missing counts and malformed history', async () => {
    vi.mocked(apiGet).mockResolvedValue({ mode: 'future', recent: [null] })
    render(RemediationStatusCard)
    await waitFor(() => expect(screen.getByText('Remediation mode unavailable.')).toBeInTheDocument())
    expect(screen.getByText('Recent history unavailable.')).toBeInTheDocument()
  })

  it('counts a reserved slot without reporting a completed action', async () => {
    vi.mocked(apiGet).mockResolvedValue({ mode: 'autonomous', auto_executed_last_24h: 0,
      auto_attempted_last_24h: 1, max_auto_per_day: 6,
      recent: [{ id: 1, action: 'recover_camera', result: 'pending', timestamp: null }] })
    render(RemediationStatusCard)
    expect(await screen.findByText(/1\/6 used in the last 24h/)).toBeInTheDocument()
    expect(screen.getByText('pending')).toBeInTheDocument()
  })

  it('shows zero counts and handles invalid times', async () => {
    vi.mocked(apiGet).mockResolvedValue({ mode: 'propose_only', auto_executed_last_24h: 0, max_auto_per_day: 0,
      recent: [{ id: 1, action: 'recover_camera', result: 'proposed', timestamp: null },
        { id: 2, action: 'other_action', result: 'error', timestamp: 'invalid' }] })
    render(RemediationStatusCard)
    await waitFor(() => expect(screen.getByText(/0\/0 auto-fixes used in the last 24h/)).toBeInTheDocument())
    expect(screen.getAllByText('Time unknown')).toHaveLength(2)
    expect(screen.getByText('recover camera')).toBeInTheDocument()
  })

  it('does not present duplicate audit identities as distinct history', async () => {
    vi.mocked(apiGet).mockResolvedValue({ mode: 'propose_only', recent: [
      { id: 1, action: 'recover_camera', result: 'proposed', timestamp: null },
      { id: 1, action: 'other_action', result: 'error', timestamp: null },
    ] })
    render(RemediationStatusCard)
    await waitFor(() => expect(screen.getByText('Recent history unavailable.')).toBeInTheDocument())
    expect(screen.queryByText('recover camera')).toBeNull()
  })
  it('shows missing counts as unknown', async () => {
    vi.mocked(apiGet).mockResolvedValue({ mode: 'autonomous' })
    render(RemediationStatusCard)
    await waitFor(() => expect(screen.getByText(/Unknown\/Unknown used in the last 24h/)).toBeInTheDocument())
    expect(screen.getByText('Recent history unavailable.')).toBeInTheDocument()
  })
})
