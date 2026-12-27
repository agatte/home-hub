import { expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/svelte'
import NetworkSection from '../../src/routes/settings/sections/NetworkSection.svelte'
import { apiGet } from '$lib/api.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiDelete: vi.fn() }))

it.each([
  [[], 'No individually-allowed domains yet.'],
  [[{ domain: 'example.test' }], 'example.test'],
])('shows the allowlist when the other requests failed (%j)', async (allow, expected) => {
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === '/api/pihole/allow') return { allow }
    throw new Error('Unavailable')
  })
  render(NetworkSection)
  expect(await screen.findByText(expected)).toBeVisible()
  expect(screen.queryByText(/Pi-hole not detected/)).toBeNull()
  expect(screen.queryByText('Seed curated lists')).toBeNull()
  expect(screen.queryByText('Hostname')).toBeNull()
})
