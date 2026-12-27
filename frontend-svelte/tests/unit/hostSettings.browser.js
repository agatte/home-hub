import { afterEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/svelte'
import HostSection from '../../src/routes/settings/sections/HostSection.svelte'
import { apiGet, apiPost } from '$lib/api.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn() }))
afterEach(() => vi.restoreAllMocks())

it('never marks a pending or failed host read as running', async () => {
  const read = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(read.promise)
  render(HostSection)
  expect(screen.getByText('Checking host…')).toBeVisible()
  expect(screen.queryByText(/HomeHub is running/)).toBeNull()
  read.reject(new Error('Unavailable'))
  await screen.findByText('Host status unavailable.')
  expect(document.querySelector('.status-dot')).not.toHaveClass('home')
  expect(screen.queryByRole('button')).toBeNull()
})

it.each([
  ['already_returning_home', 'RETURNING_HOME', false],
  ['already_travel', 'TRAVEL', false],
  ['arming', 'TRAVEL', true],
])('shows the actual travel response for %s', async (status, mode, shutdown) => {
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  vi.mocked(apiGet).mockResolvedValueOnce({ mode: 'HOME', can_control: true })
  vi.mocked(apiPost).mockResolvedValueOnce({ status, mode })
  render(HostSection)
  const button = await screen.findByText('Enter Travel Mode')
  expect(document.querySelector('.status-dot')).toHaveClass('home')
  await fireEvent.click(button)
  await screen.findByText('Host mode: ' + mode)
  expect(!!screen.queryByText(/HomeHub is shutting down/)).toBe(shutdown)
  expect(screen.queryByText('Enter Travel Mode')).toBeNull()
})
