import { expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import NetworkSection from '../../src/routes/settings/sections/NetworkSection.svelte'
import { apiDelete, apiGet, apiPost } from '$lib/api.js'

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

async function showNetwork(dns_hosts = [{ ip: '192.0.2.1', hostname: 'local.test' }]) {
  vi.resetAllMocks()
  vi.mocked(apiGet).mockImplementation(async path => ({
    '/api/guest/status': { gateway_reachable: true },
    '/api/pihole/dns': { dns_hosts },
    '/api/pihole/lists': { lists: [{ address: 'https://example.test/filter' }] },
    '/api/pihole/allow': { allow: [{ domain: 'ok.test' }] },
  })[path])
  render(NetworkSection)
  await screen.findByText('ok.test')
}

const button = name => screen.getByRole('button', { name })

it('keeps each DNS record distinct when the IP and hostname join to the same text', async () => {
  await showNetwork([
    { ip: '192.0.2.1', hostname: '2a.test' },
    { ip: '192.0.2.12', hostname: 'a.test' },
  ])
  await fireEvent.click(button('Remove 2a.test'))
  expect(apiDelete).toHaveBeenCalledWith('/api/pihole/dns/192.0.2.1/2a.test')
  expect(screen.queryByText('2a.test')).toBeNull()
  expect(button('Remove a.test')).toBeEnabled()
  expect(screen.getByText('192.0.2.12')).toBeVisible()
})

it('keeps a DNS removal pending as a different list changes and releases it after failure', async () => {
  await showNetwork()
  const dns = Promise.withResolvers()
  vi.mocked(apiDelete).mockReturnValueOnce(dns.promise)
  const remove = button('Remove local.test')
  await fireEvent.click(remove)
  await fireEvent.click(button('Remove filter'))
  expect(screen.queryByText('filter')).toBeNull()
  expect(remove).toBeDisabled()
  remove.click()
  expect(vi.mocked(apiDelete).mock.calls).toEqual([
    ['/api/pihole/dns/192.0.2.1/local.test'],
    ['/api/pihole/lists/https%3A%2F%2Fexample.test%2Ffilter'],
  ])
  dns.reject(new Error('Offline'))
  await waitFor(() => expect(remove).toBeEnabled())
  await fireEvent.click(remove)
  expect(screen.queryByText('local.test')).toBeNull()
})

it('serializes list changes through the final read while other groups remain usable', async () => {
  await showNetwork()
  const refreshed = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(refreshed.promise)
  const refresh = button('Refresh gravity')
  refresh.click()
  refresh.click()
  await waitFor(() => expect(apiGet).toHaveBeenLastCalledWith('/api/pihole/lists'))
  expect(vi.mocked(apiPost).mock.calls).toEqual([['/api/pihole/gravity', {}, { timeout: 310000 }]])
  expect(button('Remove filter')).toBeDisabled()
  expect(button('Seed curated lists')).toBeDisabled()
  expect(button('Remove local.test')).toBeEnabled()
  expect(button('Revoke guest sessions')).toBeEnabled()
  await fireEvent.click(button('Remove ok.test from allowlist'))
  expect(apiDelete).toHaveBeenCalledWith('/api/pihole/allow/ok.test')
  expect(refresh).toBeDisabled()
  refreshed.resolve({ lists: [] })
  await waitFor(() => expect(refresh).toBeEnabled())
  expect(screen.queryByText('filter')).toBeNull()
})

it('keeps guest revocation pending when a DNS request finishes first', async () => {
  await showNetwork()
  const revoke = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(revoke.promise)
  const guest = button('Revoke guest sessions')
  await fireEvent.click(guest)
  await fireEvent.click(button('Remove local.test'))
  expect(guest).toBeDisabled()
  expect(screen.queryByText('local.test')).toBeNull()
  revoke.resolve({ status: 'ok' })
  await waitFor(() => expect(guest).toBeEnabled())
  expect(apiGet).toHaveBeenLastCalledWith('/api/guest/status')
})

it('blocks DNS removal until an add has finished replacing the records', async () => {
  await showNetwork()
  const read = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(read.promise)
  const host = screen.getByLabelText('Hostname')
  await fireEvent.input(host, { target: { value: 'new.test' } })
  await fireEvent.input(screen.getByLabelText('IP address'), { target: { value: '192.0.2.2' } })
  const add = screen.getByText('Add', { selector: 'button:enabled' })
  await fireEvent.click(add)
  expect(apiPost).toHaveBeenCalledWith('/api/pihole/dns', { ip: '192.0.2.2', hostname: 'new.test' })
  expect(apiGet).toHaveBeenLastCalledWith('/api/pihole/dns')
  expect(host).toBeDisabled()
  const remove = button('Remove local.test')
  expect(remove).toBeDisabled()
  remove.click()
  expect(apiDelete).not.toHaveBeenCalled()
  read.resolve({ dns_hosts: [
    { ip: '192.0.2.1', hostname: 'local.test' },
    { ip: '192.0.2.2', hostname: 'new.test' },
  ] })
  expect(await screen.findByText('new.test')).toBeVisible()
  expect(host).toBeEnabled()
  expect(remove).toBeEnabled()
})
