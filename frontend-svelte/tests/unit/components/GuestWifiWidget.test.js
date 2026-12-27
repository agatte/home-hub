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
