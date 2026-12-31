import { afterEach, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/svelte'
import HostSection from '../../src/routes/settings/sections/HostSection.svelte'
import { apiGet, apiPost } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'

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

it.each([null, {}, { mode: 'untrusted detail' }, { mode: 'HOME' }, {mode: 'HOME', can_control: 'false'}])(
  'withholds Travel when the host cannot confirm kiosk control %#', async report => {
    vi.mocked(apiGet).mockResolvedValueOnce(report)
    render(HostSection)
    await screen.findByRole('alert')
    expect(screen.queryByText('Enter Travel Mode')).toBeNull()
    expect(document.body.textContent).not.toContain('untrusted detail')
  }
)

it('explains kiosk-only control without offering the phone a live Travel button', async () => {
  vi.mocked(apiGet).mockResolvedValueOnce({ mode: 'HOME', can_control: false, dns_warning: 'untrusted detail' })
  render(HostSection)
  await screen.findByText(/only.*Latitude kiosk/i)
  expect(screen.getByText('Enter Travel Mode')).toBeDisabled()
  expect(document.body.textContent).not.toContain('untrusted detail')
  expect(document.body.textContent).not.toContain('September 4')
})

it.each([
  { status: 'arming', mode: 'HOME', message: 'untrusted detail' },
  { status: 'already_travel', mode: 'RETURNING_HOME' },
  { status: 'error', message: 'untrusted detail' },
  null,
  new Error('untrusted detail'),
])('makes an uncertain Travel result explicit without offering a second write %#', async result => {
  vi.clearAllMocks()
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  vi.mocked(apiGet).mockResolvedValueOnce({ mode: 'HOME', can_control: true })
  if (result instanceof Error) vi.mocked(apiPost).mockRejectedValueOnce(result)
  else vi.mocked(apiPost).mockResolvedValueOnce(result)
  render(HostSection)
  await fireEvent.click(await screen.findByText('Enter Travel Mode'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/check.*Latitude.*before/i)
  expect(document.body.textContent).not.toContain('untrusted detail')
  expect(screen.queryByText('Enter Travel Mode')).toBeNull()
  expect(screen.queryByText(/is shutting down/)).toBeNull()
  expect(apiPost).toHaveBeenCalledTimes(1)
})

it.each(['read', 'write'])('keeps only the late Travel write toast after navigation (%s)', async kind => {
  vi.clearAllMocks()
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  const pending = Promise.withResolvers()
  const failure = requestFailure(kind === 'write' ? 'POST' : 'GET', '/api/host/travel', 503)
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  if (kind === 'write') {
    vi.mocked(apiGet).mockResolvedValueOnce({ mode: 'HOME', can_control: true })
    vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  } else vi.mocked(apiGet).mockReturnValueOnce(pending.promise)
  const { unmount } = render(HostSection)
  if (kind === 'write') await fireEvent.click(await screen.findByText('Enter Travel Mode'))
  unmount()
  pending.reject(failure)
  await pending.promise.catch(() => {})
  expect(dismiss).toHaveBeenCalledTimes(kind === 'write' ? 0 : 1)
  expect(apiPost).toHaveBeenCalledTimes(kind === 'write' ? 1 : 0)
})

it('separates arming from an unconfirmed Away handoff', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  vi.mocked(apiGet).mockResolvedValueOnce({ mode: 'HOME', can_control: true })
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'arming', mode: 'TRAVEL',
    message: 'untrusted detail', departure: { attempted: true, ok: false, detail: 'untrusted detail' } })
  render(HostSection)
  await fireEvent.click(await screen.findByText('Enter Travel Mode'))
  await screen.findByText(/HomeHub is shutting down/)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Away.*unconfirmed/)
  expect(document.body.textContent).not.toContain('untrusted detail')
})
