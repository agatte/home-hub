import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { apiGet } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'
import { tick } from 'svelte'
import QRCode from 'qrcode'
import PlantWidget from '../../src/lib/components/PlantWidget.svelte'
import BarWidget from '../../src/lib/components/BarWidget.svelte'
import GuestWifiWidget from '../../src/lib/components/GuestWifiWidget.svelte'

vi.mock('$lib/api.js', () => ({ apiGet: vi.fn() }))
vi.mock('qrcode', () => ({ default: { toDataURL: vi.fn() } }))

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(apiGet).mockRejectedValue(new Error('unavailable'))
  vi.mocked(QRCode.toDataURL).mockResolvedValue('data:image/png;base64,fixture')
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

it('opens Plants despite unavailable summary and offers external recovery', async () => {
  render(PlantWidget)
  await screen.findByText('Plant summary unavailable. Refresh to check again.')
  await fireEvent.click(screen.getByRole('button', { name: /Open Plants/ }))
  expect(await screen.findByTitle('Plant Care App')).toBeInTheDocument()
  const link = screen.getByRole('link', { name: /Open in browser/ })
  expect(link).toHaveAttribute('href', 'https://plant-care-app-gamma.vercel.app')
  expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  await fireEvent.click(screen.getByRole('button', { name: 'Close plant app' }))
  expect(screen.queryByTitle('Plant Care App')).toBeNull()
})

it('opens configured Home Bar without summary and offers external recovery', async () => {
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: null, bar_app_url: 'https://bar.example.test/' })
  render(BarWidget)
  await waitFor(() => expect(apiGet).toHaveBeenCalledWith('/api/bar/status'))
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  expect(await screen.findByTitle('Home Bar')).toHaveAttribute('src', 'https://bar.example.test/')
  expect(screen.getByRole('link', { name: /Open in browser/ })).toHaveAttribute('href', 'https://bar.example.test/')
  await fireEvent.click(screen.getByRole('button', { name: 'Close bar app' }))
  expect(screen.queryByTitle('Home Bar')).toBeNull()
})

it.each([
  { pageUrl: 'https://homehub.example.test/household', barUrl: 'http://bar.example.test:8001/', embedded: false },
  { pageUrl: 'http://homehub.example.test/household', barUrl: 'http://bar.example.test:8001/', embedded: true },
  { pageUrl: 'https://homehub.example.test/household', barUrl: 'https://bar.example.test/', embedded: true },
])('offers the appropriate Bar view for $pageUrl and $barUrl', async ({ pageUrl, barUrl, embedded }) => {
  vi.spyOn(document, 'URL', 'get').mockReturnValue(pageUrl)
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: null, bar_app_url: barUrl })
  render(BarWidget)
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  const link = await screen.findByRole('link', { name: /Open in browser/ })
  expect(link).toHaveAttribute('href', barUrl)
  expect(link).toHaveAttribute('target', '_blank')
  expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  if (embedded) {
    expect(screen.getByTitle('Home Bar')).toHaveAttribute('src', barUrl)
    expect(screen.queryByText(/opens in its own tab/)).toBeNull()
  } else {
    expect(screen.queryByTitle('Home Bar')).toBeNull()
    expect(screen.getByText(/opens in its own tab/)).toBeInTheDocument()
  }
  await fireEvent.click(screen.getByRole('button', { name: 'Close bar app' }))
  expect(screen.queryByRole('link', { name: /Open in browser/ })).toBeNull()
})

it.each([null, 'javascript:alert(1)'])('reports unavailable Home Bar address and permits retry (%s)', async (url) => {
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: null, bar_app_url: url })
  render(BarWidget)
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  expect(await screen.findByRole('status')).toHaveTextContent('Home Bar address unavailable')
  expect(screen.queryByTitle('Home Bar')).toBeNull()
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: null, bar_app_url: 'https://bar.example.test/' })
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  expect(await screen.findByTitle('Home Bar')).toBeInTheDocument()
})

it.each([true, false])('preserves QR generation and selects owner portal theme only when requested (%s)', async (quietAtlas) => {
  vi.mocked(apiGet).mockResolvedValue({ configured: true, ssid: 'Fixture', qr_payload: 'WIFI:fixture', guest_app_configured: false })
  const fetcher = vi.fn()
  vi.stubGlobal('fetch', fetcher)
  render(GuestWifiWidget, { quietAtlas })
  await fireEvent.click(await screen.findByRole('button', { name: /Show QR/ }))
  const dialog = await screen.findByRole('dialog', { name: 'Guest WiFi' })
  const portal = dialog.parentElement
  if (!portal) throw new Error('Expected the QR dialog to have a portal container')
  expect(portal.parentElement).toBe(document.body)
  expect(portal.classList.contains('hh-portal-surface')).toBe(quietAtlas)
  expect(QRCode.toDataURL).toHaveBeenCalledWith('WIFI:fixture', expect.objectContaining({ color: { dark: '#000000', light: '#ffffff' } }))
  expect(fetcher).not.toHaveBeenCalled()
  await fireEvent.click(screen.getByRole('button', { name: 'Close guest WiFi' }))
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('clears a previous plant summary when a refresh fails and still opens the app', async () => {
  vi.mocked(apiGet).mockResolvedValueOnce({ plant_summary: { total: 1, healthy: 1, needs_attention: 0, needs_water: 0, overdue: 0 } }).mockRejectedValue(new Error('unavailable'))
  vi.useFakeTimers()
  render(PlantWidget)
  await Promise.resolve()
  await tick()
  expect(screen.getByText('All plants happy')).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(600000)
  await tick()
  expect(screen.getByText(/Plant summary unavailable/)).toBeInTheDocument()
  expect(screen.queryByText('All plants happy')).toBeNull()
  await fireEvent.click(screen.getByRole('button', { name: /Open Plants/ }))
  expect(screen.getByTitle('Plant Care App')).toBeInTheDocument()
})

it.each([
  { total: 0, healthy: 0, needs_attention: 0, needs_water: 0, overdue: 0 },
  { total: 1, healthy: 0, needs_attention: 1, needs_water: 0, overdue: 0 },
  { total: 1, healthy: 0, needs_attention: 0, needs_water: 0, overdue: 0 },
])('does not claim all plants are happy for zero, attention, or unknown health', async (summary) => {
  vi.mocked(apiGet).mockResolvedValue({ plant_summary: summary })
  render(PlantWidget)
  await screen.findByText(String(summary.total))
  expect(screen.queryByText('All plants happy')).toBeNull()
  if (summary.needs_attention > 0) expect(screen.getByText('1 need attention')).toBeInTheDocument()
  if (summary.total > 0 && summary.healthy + summary.needs_attention < summary.total) expect(screen.getByText('Health not fully reported')).toBeInTheDocument()
})

it('clears an earlier bar summary on a failed refresh', async () => {
  const failed = requestFailure('GET', '/api/bar/status', 503, 'private reply')
  const dismiss = vi.fn()
  failed.dismissToast = dismiss
  vi.mocked(apiGet).mockResolvedValueOnce({ bar_summary: { total_bottles: 3, makeable_count: 0 }, bar_app_url: 'https://bar.example.test/' })
    .mockRejectedValueOnce(failed).mockResolvedValueOnce({ bar_summary: { total_bottles: 4 } })
  vi.useFakeTimers()
  render(BarWidget)
  await Promise.resolve()
  await tick()
  expect(screen.getByText('3')).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(600000)
  await tick()
  expect(screen.getByText(/Home Bar summary unavailable.*temporarily unavailable.*503/)).toBeInTheDocument()
  expect(document.body).not.toHaveTextContent('private reply')
  expect(dismiss).toHaveBeenCalledOnce()
  expect(screen.queryByText('3')).toBeNull()
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  expect(screen.getByTitle('Home Bar')).toHaveAttribute('src', 'https://bar.example.test/')
  await vi.advanceTimersByTimeAsync(600000)
  expect(screen.getByText('4')).toBeInTheDocument()
  expect(screen.queryByText(/Home Bar summary unavailable/)).toBeNull()
})

it.each([null, undefined])('shows unavailable for a missing bar summary', async (summary) => {
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: summary })
  render(BarWidget)
  expect(await screen.findByText(/Home Bar summary unavailable.*missing or incomplete/)).toBeInTheDocument()
})

it('keeps the Bar links but withholds current orders and suggestions until a fresh report', async () => {
  vi.useFakeTimers()
  const bar = {
    total_bottles: 8, makeable_count: 5, party_planning: true, party_mode: true, pending_orders: 2,
    session_name: 'Fixture session', cocktail_suggestion: { name: 'Fixture cocktail' },
  }
  vi.mocked(apiGet).mockResolvedValueOnce({ bar_app_url: 'https://bar.example.test/', bar_summary: { ...bar, stale: true } })
    .mockResolvedValueOnce({ bar_summary: { ...bar, stale: false } })
  render(BarWidget)
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByRole('status')).toHaveTextContent('Last report only')
  expect(screen.getByText('8')).toBeInTheDocument()
  expect(screen.getByText('5 cocktails were available')).toBeInTheDocument()
  expect(document.body).not.toHaveTextContent(/pending orders|Party mode|Fixture session|Fixture cocktail/)
  expect(screen.getByRole('link', { name: /Plan a party/ })).toHaveAttribute('href', 'https://bar.example.test/plan')
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  expect(screen.getByTitle('Home Bar')).toHaveAttribute('src', 'https://bar.example.test/')
  await fireEvent.click(screen.getByRole('button', { name: 'Close bar app' }))
  await vi.advanceTimersByTimeAsync(600000)
  expect(screen.queryByText(/Last report only/)).toBeNull()
  expect(screen.getByText('2 pending orders')).toBeInTheDocument()
  expect(screen.getByText('5 cocktails ready')).toBeInTheDocument()
})

it('shows only valid bar counts and a boolean party flag', async () => {
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: { total_bottles: '3', makeable_count: 0, low_stock_count: -2, pending_orders: 2, party_mode: 'false', stale: 'true' } })
  render(BarWidget)
  expect(await screen.findByText('0 cocktails ready')).toBeInTheDocument()
  expect(screen.queryByText(/Last report only/)).toBeNull()
  expect(screen.getByText('—')).toBeInTheDocument()
  expect(screen.queryByText(/Party mode/)).toBeNull()
  expect(screen.queryByText(/low stock/)).toBeNull()
  expect(screen.queryByText(/pending order/)).toBeNull()
})

it('keeps the newer Bar destination for both the party planner and the app', async () => {
  const first = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(first.promise)
    .mockResolvedValueOnce({ bar_summary: { total_bottles: 9, party_planning: true }, bar_app_url: 'https://bar.example.test/' })
    .mockResolvedValueOnce({ bar_summary: null })
  vi.useFakeTimers()
  render(BarWidget)
  await vi.advanceTimersByTimeAsync(600000)
  await tick()
  expect(screen.getByText('9')).toBeInTheDocument()
  first.resolve({ bar_summary: { total_bottles: 2 }, bar_app_url: 'https://old.example.test/' })
  await Promise.resolve()
  await tick()
  expect(screen.getByText('9')).toBeInTheDocument()
  expect(screen.queryByText('2')).toBeNull()
  expect(screen.getByRole('link', { name: /Plan a party/ })).toHaveAttribute('href', 'https://bar.example.test/plan')
  await vi.advanceTimersByTimeAsync(600000)
  expect(screen.getByText(/Home Bar summary unavailable/)).toBeInTheDocument()
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  expect(screen.getByTitle('Home Bar')).toHaveAttribute('src', 'https://bar.example.test/')
})

it('clears the address warning on a valid Bar address even without a summary', async () => {
  vi.useFakeTimers()
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: null })
  render(BarWidget)
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByRole('status')).toHaveTextContent('Home Bar address unavailable')
  vi.mocked(apiGet).mockResolvedValueOnce({ bar_app_url: 'https://bar.example.test/' })
  await vi.advanceTimersByTimeAsync(600000)
  expect(screen.queryByRole('status')).toBeNull()
  expect(screen.getByText(/Home Bar summary unavailable/)).toBeInTheDocument()
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  expect(screen.getByTitle('Home Bar')).toHaveAttribute('src', 'https://bar.example.test/')
})

it('keeps a newer plant count and clears missing data on recovery', async () => {
  vi.useFakeTimers()
  const older = Promise.withResolvers()
  vi.mocked(apiGet).mockResolvedValueOnce({ plant_summary: null })
    .mockReturnValueOnce(older.promise).mockResolvedValueOnce({ plant_summary: { total: 6 } })
  render(PlantWidget)
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText(/Plant summary unavailable.*missing or incomplete/)).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(1200000)
  expect(screen.getByText('6')).toBeInTheDocument()
  older.resolve({ plant_summary: { total: 1 } })
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText('6')).toBeInTheDocument()
  expect(screen.queryByText(/Plant summary unavailable/)).toBeNull()
})

it.each([
  { path: '/api/plants/status', widget: PlantWidget, data: { plant_summary: { total: 6 } } },
  { path: '/api/bar/status', widget: BarWidget, data: { bar_summary: { total_bottles: 6 } } },
])('silences a stale $path failure during polling and after unmount', async ({ path, widget, data }) => {
  vi.useFakeTimers()
  const older = Promise.withResolvers()
  const pending = Promise.withResolvers()
  vi.mocked(apiGet).mockReturnValueOnce(older.promise).mockResolvedValueOnce(data).mockReturnValueOnce(pending.promise)
  const { unmount } = render(widget)
  await vi.advanceTimersByTimeAsync(600000)
  const dismiss = vi.fn()
  older.reject(Object.assign(requestFailure('GET', path, 503), { dismissToast: dismiss }))
  await vi.advanceTimersByTimeAsync(0)
  expect(dismiss).toHaveBeenCalledOnce()
  expect(screen.getByText('6')).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(600000)
  unmount()
  pending.reject(Object.assign(requestFailure('GET', path, 503), { dismissToast: dismiss }))
  await vi.advanceTimersByTimeAsync(0)
  expect(dismiss).toHaveBeenCalledTimes(2)
})

it('hands the optional guest count to the configured party planner without starting Social', async () => {
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: { party_planning: true }, bar_app_url: 'http://bar.example.test:8001/' })
  render(BarWidget)
  const link = await screen.findByRole('link', { name: /Plan a party/ })
  expect(link).toHaveAttribute('href', 'http://bar.example.test:8001/plan')
  await fireEvent.input(screen.getByLabelText('Guest count'), { target: { value: '12' } })
  expect(link).toHaveAttribute('href', 'http://bar.example.test:8001/plan#guests=12')
  await fireEvent.input(screen.getByLabelText('Guest count'), { target: { value: '0' } })
  expect(screen.queryByRole('link', { name: /Plan a party/ })).toBeNull()
})

it.each([true, false])('keeps Household hosting (%s) separate from an older summary', async hosting => {
  vi.mocked(apiGet).mockResolvedValue({
    bar_app_url: 'https://bar.example.test/',
    bar_summary: {
      stale: true, total_bottles: 8, party_mode: true, pending_orders: 4, party_planning: true,
      session_name: 'Previous party', cocktail_suggestion: { name: 'Old recommendation' },
    }
  })
  render(BarWidget, { hosting })
  expect(await screen.findByText(/Last report only/)).toBeVisible()
  expect(document.body).not.toHaveTextContent(/Previous party|pending orders|Old recommendation/)
  const expected = hosting ? /Hosting dashboard/ : /Plan a party/
  expect(screen.getByRole('link', { name: expected })).toHaveAttribute('href', 'https://bar.example.test/plan')
  expect(screen.queryByRole('link', { name: hosting ? /Plan a party/ : /Hosting dashboard/ })).toBeNull()
})

it('keeps the last working Bar link and discards a refused response with plausible counts', async () => {
  vi.useFakeTimers()
  vi.mocked(apiGet).mockResolvedValueOnce({
    bar_app_url: 'https://bar.example.test/', bar_summary: { total_bottles: 8 },
  }).mockResolvedValueOnce({
    status: 'error', bar_app_url: 'https://unconfirmed.example.test/',
    bar_summary: { total_bottles: 9, cocktail_suggestion: { name:'Unconfirmed special' } },
  })
  render(BarWidget)
  await vi.advanceTimersByTimeAsync(0)
  expect(screen.getByText('8')).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(600000)
  expect(screen.getByText(/Home Bar summary unavailable/)).toBeVisible()
  expect(screen.queryByText('9')).toBeNull()
  expect(screen.queryByText('Unconfirmed special')).toBeNull()
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  expect(screen.getByTitle('Home Bar')).toHaveAttribute('src','https://bar.example.test/')
})


it('opens both codes once for a Home Bar handoff, never a plain anchor or unrelated origin', async () => {
  const original = location.href
  const bar = new URL(location.origin)
  bar.port = bar.protocol === 'https:' ? '8444' : '8001'
  const referrer = vi.spyOn(document, 'referrer', 'get').mockReturnValue(bar.href)
  const fetcher = vi.fn(async () => ({ok:true, json:async () => ({
    status:'ok', join_url:'https://guest.test/join/example', expires_in:60
  })}))
  vi.stubGlobal('fetch', fetcher)
  vi.mocked(apiGet).mockResolvedValue({configured:true, ssid:'Fixture', qr_payload:'WIFI:fixture', guest_app_configured:true})
  try {
    history.replaceState(null, '', '/quiet-atlas/household#household-guests')
    const mount = () => render(GuestWifiWidget, {quietAtlas:true})
    mount()
    await screen.findByText(/Show QR/)
    expect(fetcher).not.toHaveBeenCalled()
    cleanup()
    history.replaceState(null, '', '/quiet-atlas/household?invite=wifi#household-guests')
    referrer.mockReturnValue('https://unrelated.test/')
    mount()
    await screen.findByText(/Show QR/)
    expect(fetcher).not.toHaveBeenCalled()
    cleanup()
    referrer.mockReturnValue(bar.href)
    mount()
    expect(await screen.findByAltText('QR code to open the guest app')).toBeVisible()
    expect(screen.getByAltText('QR code to join guest WiFi')).toBeVisible()
    expect(screen.getByLabelText('Close guest WiFi')).toHaveFocus()
    await fireEvent.keyDown(window, {key:'Tab',shiftKey:true})
    expect(screen.getByText('New code for next guest')).toHaveFocus()
    await fireEvent.keyDown(window, {key:'Tab'})
    expect(screen.getByLabelText('Close guest WiFi')).toHaveFocus()
    await fireEvent.keyDown(window, {key:'Escape'})
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByText(/Show QR/)).toHaveFocus()
    cleanup()
    mount()
    await screen.findByText(/Show QR/)
    expect(fetcher).toHaveBeenCalledTimes(1)
  } finally { history.replaceState(null, '', original) }
})
