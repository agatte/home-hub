import { expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import NetworkSection from '../../src/routes/settings/sections/NetworkSection.svelte'
import { apiDelete, apiGet, apiPost } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn(), apiPost: vi.fn(), apiDelete: vi.fn() }))

it.each([
  [[], 'No individually-allowed domains yet.'],
  [[{ domain: 'example.test' }], 'example.test'],
])('shows the allowlist when the other requests failed (%j)', async (allow, expected) => {
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === '/api/pihole/allow') return { status: 'ok', allow }
    throw new Error('Unavailable')
  })
  render(NetworkSection)
  expect(await screen.findByText(expected)).toBeVisible()
  expect(screen.queryByText(/Pi-hole not detected/)).toBeNull()
  expect(screen.queryByText('Seed curated lists')).toBeNull()
  expect(screen.queryByText('Hostname')).toBeNull()
})

it('keeps the local name and reason without repeating the section label', async () => {
  vi.mocked(apiGet).mockImplementation(async path => { throw requestFailure('GET', path, 503, 'private') })
  render(NetworkSection)
  expect(await screen.findByText(/Could not load guest access.*503/)).toBeVisible()
  expect(screen.getByText(/Could not load local DNS.*503/)).toBeVisible()
  expect(screen.queryByText(/Guest access ·|Network settings ·|private/)).toBeNull()
})

const guestPath = '/api/guest/status'
const dnsPath = '/api/pihole/dns'
const listsPath = '/api/pihole/lists'
const allowPath = '/api/pihole/allow'
const fresh = { cache: 'no-store' }
const ok = { status: 'ok' }
const guestStatus = {
  ...ok, wifi_configured: true, ssid: 'Test', guest_app_ready: true, gateway_reachable: true,
  public_reachable: true, gateway_configured: true, public_url: 'https://guest.test', active_sessions: 1,
}

async function showNetwork(dns_hosts = [{ ip: '192.0.2.1', hostname: 'local.test' }]) {
  vi.resetAllMocks()
  const state = {
    [guestPath]: { ...guestStatus },
    [dnsPath]: { ...ok, dns_hosts },
    [listsPath]: { ...ok, lists: [{ address: 'https://example.test/filter' }] },
    [allowPath]: { ...ok, allow: [{ domain: 'ok.test' }] },
  }
  vi.mocked(apiGet).mockImplementation(async path => state[path])
  vi.mocked(apiPost).mockResolvedValue(ok)
  vi.mocked(apiDelete).mockImplementation(async path => {
    if (path.startsWith(dnsPath + '/')) {
      state[dnsPath].dns_hosts = state[dnsPath].dns_hosts.filter(row => path !== dnsPath + '/' + row.ip + '/' + row.hostname)
    } else if (path.startsWith(listsPath + '/')) state[listsPath].lists = []
    else if (path.startsWith(allowPath + '/')) state[allowPath].allow = []
    return ok
  })
  const view = render(NetworkSection)
  await screen.findByText('ok.test')
  return view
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
  await waitFor(() => expect(apiGet).toHaveBeenLastCalledWith(listsPath, fresh))
  expect(vi.mocked(apiPost).mock.calls).toEqual([['/api/pihole/gravity', {}, { timeout: 310000 }]])
  expect(button('Remove filter')).toBeDisabled()
  expect(button('Seed curated lists')).toBeDisabled()
  expect(button('Remove local.test')).toBeEnabled()
  expect(button('Revoke guest sessions')).toBeEnabled()
  await fireEvent.click(button('Remove ok.test from allowlist'))
  expect(apiDelete).toHaveBeenCalledWith('/api/pihole/allow/ok.test')
  expect(refresh).toBeDisabled()
  refreshed.resolve({ ...ok, lists: [] })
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
  expect(apiGet).toHaveBeenLastCalledWith(guestPath, fresh)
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
  expect(apiGet).toHaveBeenLastCalledWith(dnsPath, fresh)
  expect(host).toBeDisabled()
  const remove = button('Remove local.test')
  expect(remove).toBeDisabled()
  remove.click()
  expect(apiDelete).not.toHaveBeenCalled()
  read.resolve({ ...ok, dns_hosts: [
    { ip: '192.0.2.1', hostname: 'local.test' },
    { ip: '192.0.2.2', hostname: 'new.test' },
  ] })
  expect(await screen.findByText('new.test')).toBeVisible()
  expect(host).toBeEnabled()
  expect(remove).toBeEnabled()
})

it('keeps malformed groups unavailable, names the failed reads and never suggests editing credentials', async () => {
  vi.resetAllMocks()
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === dnsPath) return { status: 'error', dns_hosts: [], detail: 'hidden-value' }
    if (path === listsPath) return { ...ok, lists: [null] }
    if (path === allowPath) return { ...ok }
    throw requestFailure('GET', guestPath, 403, 'hidden-value')
  })
  render(NetworkSection)
  await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(4))
  expect(screen.getByText(/Access denied/)).toBeVisible()
  expect(screen.getByText(/Could not load local DNS/)).toBeVisible()
  expect(screen.getByText(/Could not load blocklists/)).toBeVisible()
  expect(screen.getByText(/Could not load the allowlist/)).toBeVisible()
  expect(screen.queryByText(/PIHOLE_API|No custom DNS|No blocklists|No individually|hidden-value/)).toBeNull()
  expect(apiPost).not.toHaveBeenCalled()
})

it('does not hide a record when a reported deletion is absent from the readback', async () => {
  await showNetwork()
  vi.mocked(apiDelete).mockResolvedValueOnce(ok)
  await fireEvent.click(button('Remove local.test'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/DNS record is still listed/)
  expect(button('Remove local.test')).toBeEnabled()
  expect(apiGet).toHaveBeenLastCalledWith(dnsPath, fresh)
  expect(apiDelete).toHaveBeenCalledTimes(1)
})

it('retains the draft if the server confirms a different DNS record', async () => {
  await showNetwork()
  const host = screen.getByLabelText('Hostname')
  const ip = screen.getByLabelText('IP address')
  await fireEvent.input(host, { target: { value: 'other.test' } })
  await fireEvent.input(ip, { target: { value: '192.0.2.1' } })
  await fireEvent.click(screen.getByText('Add', { selector: 'button:enabled' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(/DNS record is missing/)
  expect(host).toHaveValue('other.test')
  expect(ip).toHaveValue('192.0.2.1')
  expect(apiPost).toHaveBeenCalledTimes(1)
})


it('restores a draft after a failed read and allows only a read to check the outcome', async () => {
  await showNetwork()
  const url = 'https://example.test/other'
  await fireEvent.input(screen.getByLabelText('Blocklist URL'), { target: { value: url } })
  vi.mocked(apiGet).mockRejectedValueOnce(requestFailure('GET', listsPath, 503))
  await fireEvent.click(screen.getByText('Add', { selector: 'button:enabled' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(/acknowledged.*Could not load blocklists.*503/)
  expect(screen.queryByText('filter')).toBeNull()
  expect(screen.queryByText('Refresh gravity')).toBeNull()
  expect(button('Remove local.test')).toBeEnabled()
  const pending = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(pending.promise)
  const check = button('Check blocklists again')
  check.click()
  check.click()
  pending.resolve({ ...ok, lists: [] })
  expect(await screen.findByLabelText('Blocklist URL')).toHaveValue(url)
  expect(screen.getByRole('alert')).toHaveTextContent(/Blocklist is missing/)
  expect(vi.mocked(apiGet).mock.calls.filter(([path]) => path === listsPath)).toHaveLength(3)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(listsPath, { address: url })
})

it('distinguishes a lost response from the now-observed allowlist entry without replaying it', async () => {
  await showNetwork()
  const input = screen.getByLabelText('Domain')
  await fireEvent.input(input, { target: { value: ' Example.TEST ' } })
  vi.mocked(apiPost).mockRejectedValueOnce(requestFailure('POST', allowPath, 'timeout'))
  vi.mocked(apiGet).mockResolvedValueOnce({ ...ok, allow: [{ domain: 'example.test' }] })
  await fireEvent.click(button('Allow'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Domain is listed.*timed out/)
  expect(input).toHaveValue('')
  expect(button('Remove example.test from allowlist')).toBeEnabled()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(allowPath, { domain: 'example.test', comment: 'added from dashboard' })
})

it('keeps a lost delete reply and a rejected read separate, with no raw path or retry', async () => {
  await showNetwork()
  vi.mocked(apiDelete).mockRejectedValueOnce(new Error('secret-write'))
  vi.mocked(apiGet).mockRejectedValueOnce(requestFailure('GET', allowPath + '?secret-read', 403, 'private'))
  await fireEvent.click(button('Remove ok.test from allowlist'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/did not confirm.*Could not load the allowlist.*Access denied/)
  expect(screen.queryByText(/private|secret-|ok.test/)).toBeNull()
  vi.mocked(apiGet).mockResolvedValueOnce({ ...ok, allow: [] })
  await fireEvent.click(button('Check allowlist again'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Domain is no longer listed.*did not confirm/)
  expect(apiDelete).toHaveBeenCalledExactlyOnceWith(allowPath + '/ok.test')
  expect(apiPost).not.toHaveBeenCalled()
})

it('keeps public guest readiness distinct from local revocation and requires its own receipt', async () => {
  vi.resetAllMocks()
  vi.mocked(apiGet).mockImplementation(async path => {
    if (path === guestPath) return { ...guestStatus, public_reachable: false, guest_app_ready: false, active_sessions: 0 }
    if (path === dnsPath) return { ...ok, dns_hosts: [] }
    if (path === listsPath) return { ...ok, lists: [] }
    return { ...ok, allow: [] }
  })
  render(NetworkSection)
  await screen.findByText('Public route offline')
  vi.mocked(apiPost).mockResolvedValueOnce({ status: 'error', detail: 'private' })
  await fireEvent.click(button('Revoke guest sessions'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Revoking guest sessions and invitations was not confirmed/)
  expect(screen.queryByText(/private|invitations revoked/)).toBeNull()
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/guest/revoke')
})

it.each([
  [0, /Guest sessions and invitations revoked/, 'status'],
  [2, /Guest sessions are still active/, 'alert'],
  [null, /Refresh to check active sessions/, 'alert'],
])('checks the actual guest session count after revocation (%s)', async (active_sessions, message, role) => {
  await showNetwork()
  vi.mocked(apiGet).mockResolvedValueOnce({ ...guestStatus, active_sessions })
  await fireEvent.click(button('Revoke guest sessions'))
  expect(await screen.findByRole(role)).toHaveTextContent(message)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/guest/revoke')
})

it('does not infer gravity completion from a successful list read', async () => {
  await showNetwork()
  vi.mocked(apiPost).mockResolvedValueOnce(null)
  await fireEvent.click(button('Refresh gravity'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/Gravity refresh was not confirmed/)
  expect(apiPost).toHaveBeenCalledExactlyOnceWith('/api/pihole/gravity', {}, { timeout: 310000 })
  expect(apiGet).toHaveBeenLastCalledWith(listsPath, fresh)
})

it('counts verified curated lists separately from requests and keeps the excluded list untouched', async () => {
  await showNetwork()
  const addresses = []
  vi.mocked(apiPost).mockImplementation(async (_path, body) => {
    addresses.push(/** @type {{address: string}} */ (body).address)
    if (addresses.length === 1) throw new Error('raw-list-error')
    if (addresses.length === 2) return { status: 'error', detail: 'private' }
    return ok
  })
  // The second failed request is present. A different acknowledged one is missing.
  vi.mocked(apiGet).mockImplementationOnce(async () => ({
    ...ok, lists: addresses.slice(1, 7).map(address => ({ address })),
  }))
  await fireEvent.click(button('Seed curated lists'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/6 of 8 curated lists are present.*2 of 8 list requests went unconfirmed/)
  expect(screen.queryByText(/raw-list-error|private/)).toBeNull()
  expect(new Set(addresses).size).toBe(8)
  expect(vi.mocked(apiPost).mock.calls.every(([path]) => path === listsPath)).toBe(true)
  expect(addresses.some(url => url.includes('/tif.txt'))).toBe(false)
  expect(apiPost).toHaveBeenCalledTimes(8)
  expect(apiGet).toHaveBeenCalledTimes(5)
})

it.each(['read', 'write'])('retains only a late network write failure after navigation (%s)', async kind => {
  const { unmount } = await showNetwork()
  const pending = Promise.withResolvers()
  const failure = requestFailure(kind === 'write' ? 'DELETE' : 'GET', dnsPath, 503)
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  if (kind === 'write') vi.mocked(apiDelete).mockReturnValueOnce(pending.promise)
  else vi.mocked(apiGet).mockReturnValueOnce(pending.promise)
  await fireEvent.click(button('Remove local.test'))
  await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(kind === 'write' ? 4 : 5))
  unmount()
  pending.reject(failure)
  await pending.promise.catch(() => {})
  expect(dismiss).toHaveBeenCalledTimes(kind === 'write' ? 0 : 1)
  expect(apiDelete).toHaveBeenCalledTimes(1)
})

it.each([true, false])('keeps the failed write toast through a network recheck (closed=%s)', async closed => {
  const { unmount } = await showNetwork()
  const pending = Promise.withResolvers()
  const failure = requestFailure('DELETE', dnsPath, 500)
  const dismiss = vi.fn()
  failure.dismissToast = dismiss
  vi.mocked(apiDelete).mockRejectedValueOnce(failure)
  vi.mocked(apiGet).mockReturnValueOnce(pending.promise)
  await fireEvent.click(button('Remove local.test'))
  await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(5))
  expect(dismiss).not.toHaveBeenCalled()
  if (closed) unmount()
  pending.resolve({ ...ok, dns_hosts: [] })
  await pending.promise
  if (!closed) expect(await screen.findByRole('alert')).toHaveTextContent(/500/)
  expect(dismiss).toHaveBeenCalledTimes(closed ? 0 : 1)
  expect(apiDelete).toHaveBeenCalledTimes(1)
})

it('finishes the requested batch once after navigation without starting another read', async () => {
  const { unmount } = await showNetwork()
  const pending = Promise.withResolvers()
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise)
  await fireEvent.click(button('Seed curated lists'))
  unmount()
  pending.resolve(ok)
  await pending.promise
  await waitFor(() => expect(apiPost).toHaveBeenCalledTimes(8))
  expect(new Set(vi.mocked(apiPost).mock.calls.map(([, body]) => JSON.stringify(body))).size).toBe(8)
  expect(apiGet).toHaveBeenCalledTimes(4)
})

it('keeps a single failure toast for a batch after navigation', async () => {
  const { unmount } = await showNetwork()
  const pending = Promise.withResolvers()
  const dismiss = vi.fn()
  function failedWrite() {
    const failure = requestFailure('POST', listsPath, 503)
    failure.dismissToast = dismiss
    return failure
  }
  vi.mocked(apiPost).mockReturnValueOnce(pending.promise).mockImplementation(async () => { throw failedWrite() })
  await fireEvent.click(button('Seed curated lists'))
  unmount()
  pending.reject(failedWrite())
  await waitFor(() => expect(dismiss).toHaveBeenCalledTimes(7))
  expect(apiPost).toHaveBeenCalledTimes(8)
  expect(apiGet).toHaveBeenCalledTimes(4)
})

it.each([false, true])('counts only block subscriptions for the same address (blocked %s)', async blocked => {
  await showNetwork()
  const address = 'https://example.test/subscription'
  const lists = [{ address, type: 'allow', enabled: true }]
  if (blocked) lists.push({ address, type: 'block', enabled: true })
  vi.mocked(apiGet).mockResolvedValueOnce({ ...ok, lists })
  await fireEvent.input(screen.getByLabelText('Blocklist URL'), { target: { value: address } })
  await fireEvent.click(screen.getByText('Add', { selector: 'button:enabled' }))
  if (blocked) {
    expect(await screen.findByText(/Blocklist is listed/)).toBeVisible()
    expect(screen.getByLabelText('Blocklist URL')).toHaveValue('')
  } else {
    expect(await screen.findByRole('alert')).toHaveTextContent(/Blocklist is missing/)
    expect(screen.getByLabelText('Blocklist URL')).toHaveValue(address)
    expect(screen.getByText('No blocklists configured.')).toBeVisible()
  }
  expect(apiPost).toHaveBeenCalledExactlyOnceWith(listsPath, { address })
  expect(apiDelete).not.toHaveBeenCalled()
})
