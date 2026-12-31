import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/svelte'
import QRCode from 'qrcode'
import { tick } from 'svelte'
import { apiGet } from '$lib/api.js'
import { requestFailure } from '$lib/requestErrors.js'

import GuestWifiWidget from '$lib/components/GuestWifiWidget.svelte'

vi.mock('qrcode', () => ({
  default: { toDataURL: vi.fn() },
}))

vi.mock('$lib/api.js', () => ({
  apiGet: vi.fn(),
}))

const invitation = { status: 'ok', join_url: 'https://guest.example/join/test', expires_in: 600 }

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
    const invite = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => invitation })
      .mockResolvedValueOnce({ ok: false })
    vi.stubGlobal('fetch', invite)
    await fireEvent.click(open)
    expect(await screen.findByAltText(/open the guest app/)).toBeVisible()
    await fireEvent.click(screen.getByRole('button', { name: /next guest/ }))
    expect(await screen.findByText(/invitation unavailable/)).toBeVisible()
    expect(screen.queryByAltText(/open the guest app/)).toBeNull()
    expect(invite).toHaveBeenCalledTimes(2)
  })

  it.each([
    { ...invitation, status: 'error' }, { ...invitation, expires_in: 0 },
    { ...invitation, expires_in: undefined }, { ...invitation, join_url: 'old' },
  ])('does not show an invitation from an incomplete receipt (%j)', async data => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
    const invite = vi.fn().mockResolvedValue({ ok: true, json: async () => data })
    vi.stubGlobal('fetch', invite)
    await fireEvent.click(open)
    expect(await screen.findByRole('dialog')).toBeVisible()
    expect(await screen.findByText(/Couldn’t confirm the guest invitation/)).toBeVisible()
    expect(screen.queryByAltText(/open the guest app/)).toBeNull()
    expect(invite).toHaveBeenCalledTimes(1)
    expect(QRCode.toDataURL).toHaveBeenCalledTimes(1)
  })

  it('expires only the invitation and waits for the owner before asking again', async () => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
    const invite = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ...invitation, expires_in: 5 }) })
    vi.stubGlobal('fetch', invite)
    vi.useFakeTimers()
    try {
      await fireEvent.click(open)
      await vi.advanceTimersByTimeAsync(4900)
      expect(screen.getByAltText(/open the guest app/)).toBeVisible()
      await vi.advanceTimersByTimeAsync(100)
      await tick()
      expect(screen.queryByAltText(/open the guest app/)).toBeNull()
      expect(screen.getByAltText(/to join guest WiFi/)).toBeVisible()
      expect(screen.getByText(/invitation expired/i)).toBeVisible()
      expect(invite).toHaveBeenCalledTimes(1)
      await fireEvent.click(screen.getByRole('button', { name: /Retry invitation/ }))
      await vi.advanceTimersByTimeAsync(100)
      expect(screen.getByAltText(/open the guest app/)).toBeVisible()
      expect(invite).toHaveBeenCalledTimes(2)
    } finally {
      vi.useRealTimers()
    }
  })

  it('does not show a code which expired while the QR was being drawn', async () => {
    const open = await mountWithOldData()
    const drawing = Promise.withResolvers()
    vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
    vi.mocked(QRCode.toDataURL).mockResolvedValueOnce('data:image/png;base64,wifi')
      .mockReturnValueOnce(drawing.promise)
    const invite = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ...invitation, expires_in: 2 }) })
    vi.stubGlobal('fetch', invite)
    vi.useFakeTimers()
    try {
      await fireEvent.click(open)
      await vi.advanceTimersByTimeAsync(3000)
      drawing.resolve('data:image/png;base64,late')
      await vi.advanceTimersByTimeAsync(1)
      expect(screen.queryByAltText(/open the guest app/)).toBeNull()
      expect(screen.getByText(/invitation expired/i)).toBeVisible()
      expect(invite).toHaveBeenCalledTimes(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('ends the invitation wait without making another request when the gateway never replies', async () => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
    const invite = vi.fn((_url, options) => new Promise((_, reject) => {
      options.signal?.addEventListener('abort', () => reject(new Error('private timeout')))
    }))
    vi.stubGlobal('fetch', invite)
    vi.useFakeTimers()
    try {
      await fireEvent.click(open)
      await vi.advanceTimersByTimeAsync(10050)
      await tick()
      expect(screen.getByText(/request timed out/i)).toBeVisible()
      expect(screen.getByText('Scan to join guest Wi-Fi')).toBeVisible()
      expect(invite).toHaveBeenCalledTimes(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('keeps a closed replacement dialog closed if the invitation finishes late', async () => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
    const pending = Promise.withResolvers()
    const invite = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => invitation })
      .mockReturnValueOnce(pending.promise)
    vi.stubGlobal('fetch', invite)
    await fireEvent.click(open)
    await fireEvent.click(await screen.findByRole('button', { name: /next guest/ }))
    await waitFor(() => expect(invite).toHaveBeenCalledTimes(2))
    await fireEvent.click(screen.getByRole('button', { name: /Close guest WiFi/ }))
    pending.resolve({ ok: false, status: 503 })
    await pending.promise
    await tick()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(invite).toHaveBeenCalledTimes(2)
  })

  it('does not offer an invitation on the guest page', async () => {
    const previous = window.location.href
    window.history.replaceState({}, '', '/guest/wifi')
    try {
      const invite = vi.fn()
      vi.stubGlobal('fetch', invite)
      vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
      render(GuestWifiWidget)
      await fireEvent.click(await screen.findByRole('button', { name: /Show QR/ }))
      await screen.findByRole('dialog', { name: 'Guest WiFi' })
      expect(screen.queryByText(/invitation|next guest/)).toBeNull()
      expect(invite).not.toHaveBeenCalled()
    } finally {
      window.history.replaceState({}, '', previous)
    }
  })

  it('explains a Wi-Fi read failure once without exposing server text', async () => {
    const error = requestFailure('GET', '/api/guest/wifi', 503, 'private')
    const dismiss = vi.fn()
    error.dismissToast = dismiss
    vi.mocked(apiGet).mockRejectedValueOnce(error)
    render(GuestWifiWidget)
    expect(await screen.findByText(/Couldn’t load guest Wi-Fi.*503/)).toBeVisible()
    expect(screen.queryByText(/private|Not configured/)).toBeNull()
    expect(dismiss).toHaveBeenCalledOnce()
  })

  it.each([null, {}, { status: 'error', configured: false }, { configured: 'true' },
    { configured: true, ssid: 'Incomplete' }])('treats incomplete Wi-Fi reports as unknown (%j)', async info => {
    vi.mocked(apiGet).mockResolvedValueOnce(info)
    render(GuestWifiWidget)
    expect(await screen.findByText(/Guest Wi-Fi details are incomplete/)).toBeVisible()
    expect(screen.queryByText(/Not configured|Show QR|Incomplete|[.]env/)).toBeNull()
    expect(QRCode.toDataURL).not.toHaveBeenCalled()
  })

  it('keeps owner setup instructions off an unconfigured screen', async () => {
    vi.mocked(apiGet).mockResolvedValueOnce({ status: 'ok', configured: false })
    render(GuestWifiWidget)
    expect(await screen.findByText(/not configured/i)).toBeVisible()
    expect(screen.queryByText(/GUEST_WIFI|[.]env/)).toBeNull()
  })

  it('identifies which guest step failed and avoids claiming that Wi-Fi worked', async () => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
    vi.mocked(QRCode.toDataURL).mockRejectedValueOnce(new Error('private Wi-Fi'))
    const invite = vi.fn().mockResolvedValue({ ok: false, status: 503 })
    vi.stubGlobal('fetch', invite)
    await fireEvent.click(open)
    expect(await screen.findByText(/Guest invitation unavailable.*503/)).toBeVisible()
    expect(screen.getByText(/couldn’t create the Wi-Fi code/i)).toBeVisible()
    expect(screen.queryByText(/Wi-Fi still works|private|Scan to join/)).toBeNull()
    expect(invite).toHaveBeenCalledOnce()
  })

  it('reports a lost invitation reply without posting again or suggesting the Wi-Fi code failed', async () => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
    const invite = vi.fn().mockRejectedValue(new Error('private invitation'))
    vi.stubGlobal('fetch', invite)
    await fireEvent.click(open)
    expect(await screen.findByText(/Couldn’t confirm the guest invitation/)).toBeVisible()
    expect(screen.getByText('Scan to join guest Wi-Fi')).toBeVisible()
    expect(screen.queryByText(/private|Wi-Fi still works/)).toBeNull()
    expect(invite).toHaveBeenCalledOnce()
  })

  it('distinguishes a QR rendering failure from an invitation refusal', async () => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockResolvedValue({ ...freshInfo, guest_app_configured: true })
    vi.mocked(QRCode.toDataURL).mockResolvedValueOnce('data:image/png;base64,qr').mockRejectedValueOnce(new Error('private render'))
    const invite = vi.fn().mockResolvedValue({ ok:true, json:async () => invitation })
    vi.stubGlobal('fetch', invite)
    await fireEvent.click(open)
    expect(await screen.findByText(/invitation was created.*display its code/i)).toBeVisible()
    expect(screen.queryByText(/private|Wi-Fi still works/)).toBeNull()
    expect(invite).toHaveBeenCalledOnce()
  })

  it('fails closed instead of generating a stale QR when refresh fails', async () => {
    const open = await mountWithOldData()
    vi.mocked(apiGet).mockRejectedValueOnce(new TypeError('offline'))
    await fireEvent.click(open)
    expect(await screen.findByText(/Couldn’t load guest Wi-Fi/)).toBeVisible()
    expect(screen.queryByText('Old network')).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(apiGet).toHaveBeenCalledTimes(1)
    expect(QRCode.toDataURL).not.toHaveBeenCalled()
  })
})


it('keeps a dismissed dialog closed during a pending replacement', async () => {
  const open = await mountWithOldData()
  const wifi = {...freshInfo, guest_app_configured:true}
  vi.mocked(apiGet).mockResolvedValue(wifi)
  const invite = vi.fn().mockResolvedValue({ok:true,json:async () => invitation})
  vi.stubGlobal('fetch', invite)
  await fireEvent.click(open)
  await screen.findByAltText(/open the guest app/)
  let finish = () => {}
  vi.mocked(apiGet).mockReturnValueOnce(new Promise(resolve => { finish = () => resolve(wifi) }))
  await fireEvent.click(screen.getByRole('button', {name:/next guest/}))
  await fireEvent.keyDown(window, {key:'Escape'})
  expect(open).toHaveFocus()
  finish()
  await tick()
  await tick()
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(invite).toHaveBeenCalledTimes(1)
})
