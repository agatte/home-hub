import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/svelte'
import QRCode from 'qrcode'
import { apiGet } from '$lib/api.js'

import GuestWifiWidget from '$lib/components/GuestWifiWidget.svelte'

vi.mock('qrcode', () => ({
  default: { toDataURL: vi.fn() },
}))

vi.mock('$lib/api.js', () => ({
  apiGet: vi.fn(),
}))

const freshInfo = {
  configured: true,
  ssid: 'Mercury_Guest',
  qr_payload: 'WIFI:T:WPA;S:Mercury_Guest;P:new;H:false;;',
  guest_app_configured: false,
}

async function mountWithOldData() {
  vi.mocked(apiGet).mockResolvedValueOnce({ ...freshInfo, ssid: 'Old network', qr_payload: 'old' })
  render(GuestWifiWidget)
  expect(await screen.findByText('Old network')).toBeVisible()
  expect(QRCode.toDataURL).not.toHaveBeenCalled()
  expect(apiGet).toHaveBeenCalledExactlyOnceWith('/api/guest/wifi')
  vi.mocked(apiGet).mockClear()
  return screen.getByRole('button', { name: /Show QR/ })
}
beforeEach(() => {
  vi.mocked(apiGet).mockResolvedValue(freshInfo)
  vi.mocked(QRCode.toDataURL).mockResolvedValue('data:image/png;base64,qr')
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

describe('GuestWifiWidget open action', () => {
  it('fetches current Wi-Fi data before generating the QR', async () => {
    const open = await mountWithOldData()
    await fireEvent.click(open)
    await screen.findByRole('dialog', { name: 'Guest WiFi' })
    expect(apiGet).toHaveBeenCalledTimes(1)
    expect(apiGet).toHaveBeenCalledWith('/api/guest/wifi')
    expect(QRCode.toDataURL).toHaveBeenCalledWith(freshInfo.qr_payload, expect.any(Object))
  })

  it('makes a separate invitation per guest and hides a failed replacement', async () => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
    const invite = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ join_url: 'https://guest.example/join' }) })
      .mockResolvedValueOnce({ ok: false })
    vi.stubGlobal('fetch', invite)
    await fireEvent.click(open)
    expect(await screen.findByAltText(/open the guest app/)).toBeVisible()
    await fireEvent.click(screen.getByRole('button', { name: /next guest/ }))
    expect(await screen.findByText(/invitation unavailable/)).toBeVisible()
    expect(screen.queryByAltText(/open the guest app/)).toBeNull()
    expect(invite).toHaveBeenCalledTimes(2)
  })

  it('fails closed instead of generating a stale QR when refresh fails', async () => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockRejectedValueOnce(new TypeError('offline'))
    await fireEvent.click(open)
    expect(await screen.findByText('Service unavailable')).toBeVisible()
    expect(screen.queryByText('Old network')).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(apiGet).toHaveBeenCalledTimes(1)
    expect(QRCode.toDataURL).not.toHaveBeenCalled()
  })
})
