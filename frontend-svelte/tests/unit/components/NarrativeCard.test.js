import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/svelte'
import { apiGet } from '$lib/api.js'
import NarrativeCard from '$lib/components/analytics/NarrativeCard.svelte'
import { narrativeHeading, formatNarrativeDate } from '$lib/analytics/narrative.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))
afterEach(() => { cleanup(); vi.resetAllMocks() })

describe('narrative card', () => {
  it('uses the Indianapolis calendar at midnight and across both DST transitions', () => {
    expect(narrativeHeading('2026-03-07', new Date('2026-03-08T05:30:00Z'))).toBe("Yesterday's narrative")
    expect(narrativeHeading('2026-03-08', new Date('2026-03-09T04:30:00Z'))).toBe("Yesterday's narrative")
    expect(narrativeHeading('2026-11-01', new Date('2026-11-02T05:30:00Z'))).toBe("Yesterday's narrative")
    expect(narrativeHeading('2025-12-31', new Date('2026-01-01T04:59:00Z'))).toBe("Today's narrative")
    expect(narrativeHeading('2025-12-31', new Date('2026-01-01T05:00:00Z'))).toBe("Yesterday's narrative")
    expect(narrativeHeading('2026-01-02', new Date('2026-01-01T05:00:00Z'))).toBe('Narrative')
    expect(formatNarrativeDate('2026-02-30')).toBe('')
  })

  it('shows the explicit empty report', async () => {
    vi.mocked(apiGet).mockResolvedValue({ date: null, markdown: '', is_today: false })
    render(NarrativeCard)
    await waitFor(() => expect(screen.getByText('No narrative written yet.')).toBeInTheDocument())
  })

  it.each([new Error('HTTP 404'), new Error('network unavailable')])('shows request failures', async (error) => {
    vi.mocked(apiGet).mockRejectedValue(error)
    render(NarrativeCard)
    await waitFor(() => expect(screen.getByText(error.message)).toBeInTheDocument())
    expect(screen.queryByText('No narrative written yet.')).not.toBeInTheDocument()
  })

  it('shows malformed responses as errors', async () => {
    vi.mocked(apiGet).mockResolvedValue({ date: '2026-02-30', markdown: 'text', is_today: true })
    render(NarrativeCard)
    await waitFor(() => expect(screen.getByText('Invalid narrative response')).toBeInTheDocument())
  })

  it('preserves undated content and escapes markup', async () => {
    vi.mocked(apiGet).mockResolvedValue({ date: null, markdown: '<script>synthetic</script> **safe**', is_today: false })
    const { container } = render(NarrativeCard)
    await waitFor(() => expect(screen.getByText('safe')).toBeInTheDocument())
    expect(screen.getByText('Narrative')).toBeInTheDocument()
    expect(container.querySelector('script')).toBeNull()
    expect(container.textContent).toContain('<script>synthetic</script>')
  })
})
