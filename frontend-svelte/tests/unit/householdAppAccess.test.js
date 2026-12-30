import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import { apiGet } from '$lib/api.js'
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
  await screen.findByText('Plant app unavailable')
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
  expect(screen.getByText('Plant app unavailable')).toBeInTheDocument()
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
  vi.mocked(apiGet).mockResolvedValueOnce({ bar_summary: { total_bottles: 3, makeable_count: 0 }, bar_app_url: 'https://bar.example.test/' }).mockRejectedValue(new Error('unavailable'))
  vi.useFakeTimers()
  render(BarWidget)
  await Promise.resolve()
  await tick()
  expect(screen.getByText('3')).toBeInTheDocument()
  await vi.advanceTimersByTimeAsync(600000)
  await tick()
  expect(screen.getByText('Bar app unavailable')).toBeInTheDocument()
  expect(screen.queryByText('3')).toBeNull()
  await fireEvent.click(screen.getByRole('button', { name: /Open Home Bar/ }))
  expect(screen.getByTitle('Home Bar')).toBeInTheDocument()
})

it.each([null, undefined])('shows unavailable for a missing bar summary', async (summary) => {
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: summary })
  render(BarWidget)
  expect(await screen.findByText('Bar app unavailable')).toBeInTheDocument()
})

it('shows only valid bar counts and a boolean party flag', async () => {
  vi.mocked(apiGet).mockResolvedValue({ bar_summary: { total_bottles: '3', makeable_count: 0, low_stock_count: -2, pending_orders: 2, party_mode: 'false' } })
  render(BarWidget)
  expect(await screen.findByText('0 cocktails ready')).toBeInTheDocument()
  expect(screen.getByText('—')).toBeInTheDocument()
  expect(screen.queryByText(/Party mode/)).toBeNull()
  expect(screen.queryByText(/low stock/)).toBeNull()
  expect(screen.queryByText(/pending order/)).toBeNull()
})

it('keeps the latest bar summary when overlapping reads resolve out of order', async () => {
  /** @type {(value: any) => void} */
  let resolveFirst = () => {}
  vi.mocked(apiGet).mockImplementationOnce(() => new Promise(resolve => { resolveFirst = resolve })).mockResolvedValueOnce({ bar_summary: { total_bottles: 9, makeable_count: 0 } })
  vi.useFakeTimers()
  render(BarWidget)
  await vi.advanceTimersByTimeAsync(600000)
  await tick()
  expect(screen.getByText('9')).toBeInTheDocument()
  resolveFirst({ bar_summary: { total_bottles: 2, makeable_count: 0 } })
  await Promise.resolve()
  await tick()
  expect(screen.getByText('9')).toBeInTheDocument()
  expect(screen.queryByText('2')).toBeNull()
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
