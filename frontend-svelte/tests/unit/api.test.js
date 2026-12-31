import { beforeEach, describe, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'

import { apiGet, apiPost, apiPut, apiDelete } from '$lib/api.js'
import { requestMessage } from '$lib/requestErrors.js'
import { errors } from '$lib/stores/errors.js'

function mockResponse({ ok = true, status = 200, body = '{}' } = {}) {
  return {
    ok,
    status,
    text: vi.fn().mockResolvedValue(body),
  }
}

function fetchOnce(value) {
  globalThis.fetch = vi.fn().mockResolvedValueOnce(value)
}

function fetchOnceRejecting(error) {
  globalThis.fetch = vi.fn().mockRejectedValueOnce(error)
}

beforeEach(() => {
  errors.set([])
})

describe('apiGet', () => {
  it('returns parsed JSON on 2xx', async () => {
    fetchOnce(mockResponse({ body: '{"ok":1}' }))
    const result = await apiGet('/api/foo')
    expect(result).toEqual({ ok: 1 })
    expect(get(errors)).toHaveLength(0)
  })

  it('surfaces non-OK status as an error toast and throws', async () => {
    fetchOnce(mockResponse({ ok: false, status: 500, body: '' }))
    await expect(apiGet('/api/bar')).rejects.toThrow(/500/)
    const list = get(errors)
    expect(list).toHaveLength(1)
    expect(list[0].message).toMatch(/Home Bar.*500/)
  })

  it('surfaces network error as a toast and throws', async () => {
    fetchOnceRejecting(new TypeError('failed to fetch'))
    await expect(apiGet('/api/x')).rejects.toThrow()
    const list = get(errors)
    expect(list).toHaveLength(1)
    expect(list[0].message).toMatch(/connection to HomeHub/i)
  })
})

describe('JSON body parsing', () => {
  it('returns null when body is empty (HTTP 204 style)', async () => {
    fetchOnce(mockResponse({ body: '' }))
    const result = await apiPost('/api/empty')
    expect(result).toBeNull()
    expect(get(errors)).toHaveLength(0)
  })

  it('surfaces malformed JSON as an error and throws', async () => {
    fetchOnce(mockResponse({ body: '{not-json' }))
    await expect(apiPost('/api/garbled')).rejects.toThrow()
    expect(get(errors)[0].message).toMatch(/reply was unreadable/)
  })

  it('parses valid JSON body on POST', async () => {
    fetchOnce(mockResponse({ body: '{"id":42}' }))
    const result = await apiPost('/api/create', { name: 'x' })
    expect(result).toEqual({ id: 42 })
  })
})

describe('apiPost / apiPut / apiDelete', () => {
  it('apiPost sets JSON content-type when a body is provided', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(mockResponse({ body: '{}' }))
    globalThis.fetch = fetch
    await apiPost('/api/x', { foo: 'bar' })
    const init = fetch.mock.calls[0][1]
    expect(init.method).toBe('POST')
    expect(init.headers['Content-Type']).toBe('application/json')
    expect(init.body).toBe(JSON.stringify({ foo: 'bar' }))
  })

  it('apiPost without body omits content-type and body', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(mockResponse({ body: '{}' }))
    globalThis.fetch = fetch
    await apiPost('/api/x')
    const init = fetch.mock.calls[0][1]
    expect(init.headers).toEqual({})
    expect(init.body).toBeUndefined()
  })

  it('apiPut always sends JSON body', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(mockResponse({ body: '{}' }))
    globalThis.fetch = fetch
    await apiPut('/api/x', { a: 1 })
    const init = fetch.mock.calls[0][1]
    expect(init.method).toBe('PUT')
    expect(init.body).toBe(JSON.stringify({ a: 1 }))
  })

  it('apiDelete sends DELETE with no body', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(mockResponse({ body: '' }))
    globalThis.fetch = fetch
    const result = await apiDelete('/api/x')
    expect(fetch.mock.calls[0][1].method).toBe('DELETE')
    expect(result).toBeNull()
  })
})

describe('safeFetch timeout', () => {
  it('aborts via AbortController on timeout and surfaces the timeout', async () => {
    // Real timers + a fetch that resolves only when its signal aborts.
    // Avoids fake-timer interaction with jsdom's AbortSignal dispatch.
    globalThis.fetch = vi.fn().mockImplementation((url, init) => new Promise((_, reject) => {
      if (init.signal.aborted) {
        reject(new DOMException('aborted', 'AbortError'))
        return
      }
      init.signal.addEventListener('abort', () => {
        reject(new DOMException('aborted', 'AbortError'))
      }, { once: true })
    }))

    await expect(apiGet('/api/slow', undefined, { timeout: 50 })).rejects.toThrow()
    const list = get(errors)
    expect(list).toHaveLength(1)
    expect(list[0].message).toMatch(/timed out/)
  })

  it.each([
    ['GET', options => apiGet('/slow', undefined, options)],
    ['POST', options => apiPost('/slow', {}, options)],
    ['PUT', options => apiPut('/slow', {}, options)],
    ['DELETE', options => apiDelete('/slow', options)],
  ])('times out a stalled %s body after headers without retrying', async (method, request) => {
    vi.useFakeTimers()
    try {
      const fetcher = vi.fn(async (_, { signal }) => ({
        ok: true,
        text: () => new Promise((_, reject) => {
          signal.addEventListener('abort', () => reject(signal.reason), { once: true })
        }),
      }))
      vi.stubGlobal('fetch', fetcher)
      const pending = request({ timeout: 25 })
      const failure = expect(pending).rejects.toMatchObject({ name: 'AbortError' })
      await vi.advanceTimersByTimeAsync(25)
      await failure
      expect(fetcher).toHaveBeenCalledOnce()
      expect(get(errors)).toHaveLength(1)
      expect(get(errors)[0].message).toMatch(method === 'GET' ? /timed out.*Refresh/ : /timed out.*Check.*before/)
    } finally {
      vi.useRealTimers()
      vi.unstubAllGlobals()
    }
  })
})

describe('dashboard request explanations', () => {
  it.each([
    [409, 'couch_required', /Latitude.*couch/i],
    [409, 'camera_paused', /paused/i],
    [409, 'calibration_busy', /already/i],
    [409, 'camera_changed', /changed/i],
    [409, 'camera_disabled', /off/i],
    [409, 'exposure_restoring', /restor/i],
    [422, 'exposure_out_of_range', /range/i],
    [503, 'camera_unavailable', /camera/i],
    [503, 'exposure_unavailable', /read.*exposure/i],
    [503, 'exposure_rejected', /exposure/i],
    [503, 'measurement_failed', /measur/i],
    [503, 'restore_failed', /restor/i],
    [500, 'save_failed', /sav/i],
    [500, 'calibration_failed', /calibrat/i],
  ])('explains camera %i %s without echoing the body', async (status, code, expected) => {
    fetchOnce(mockResponse({ ok: false, status, body: JSON.stringify({ code, detail: 'PRIVATE' }) }))
    const err = await apiPost('/api/camera/calibrate', {}).catch(e => e)
    expect(err.status).toBe(status)
    expect(err.message).toMatch(expected)
    expect(err.message).not.toMatch(/PRIVATE|POST|\/api\//)
    expect(get(errors).map(e => e.message)).toEqual([err.message])
    expect(fetch).toHaveBeenCalledOnce()
  })

  it.each([
    ['/api/automation/override', 409, /mode.*confirm/i],
    ['/api/lights/23', 409, /light.*control/i],
    ['/api/host/travel', 403, /Latitude/i],
    ['/api/automation/schedule/weekday', 422, /schedule/i],
    ['/api/rules/brightness-suggestion/accept/17', 410, /suggestion.*expired/i],
    ['/api/sonos/favorites/private-name/play', 503, /Sonos/i],
    ['/api/camera/calibrate', 403, /access/i],
    ['/api/private-name', 500, /check/i],
  ])('explains %s without exposing paths or unrelated detail', async (path, status, reason) => {
    fetchOnce(mockResponse({ ok: false, status, body: '{"code":"couch_required","detail":"private-name"}' }))
    const err = await apiPost(path + '?name=private-name', {}).catch(e => e)
    expect(err.message).toMatch(reason)
    expect(err.message).not.toMatch(/private-name|couch|\/api\//)
    expect(get(errors)[0].message).toBe(err.message)
  })

  it('explains a lost write and does not prompt a blind retry', async () => {
    fetchOnceRejecting(new Error('private-name'))
    await expect(apiPut('/api/lights/private-name', {})).rejects.toThrow(/check.*before/i)
    expect(fetch).toHaveBeenCalledOnce()
    expect(get(errors)[0].message).not.toContain('private-name')
  })

  it('does not display server HTML or arbitrary names on an unexpected error', async () => {
    fetchOnce(mockResponse({ok: false, status: 502, body: '<html>private-name</html>'}))
    await expect(apiGet('/api/camera/calibrate')).rejects.toThrow(/502/)
    expect(get(errors)[0].message).not.toContain('private-name')
  })
})

it.each([
  ['learning/compare?days=14', 'Strategy comparison'],
  ['learning/override-rate', 'Manual overrides'],
  ['learning/lighting/confirmed', 'Learned lighting'],
  ['journal/entries', 'Journal'],
  ['events/activity', 'Activity history'],
  ['plants/status', 'Plant summary'],
  ['pihole/stats', 'Pi-hole statistics'],
  ['remediation/status', 'Automatic fixes'],
  ['vitals', 'System health'],
  ['guest/wifi', 'Guest Wi-Fi'],
])('names the unavailable read for %s', async (path, label) => {
  fetchOnce(mockResponse({ ok: false, status: 503, body: 'private' }))
  await expect(apiGet('/api/' + path)).rejects.toThrow(label)
  expect(get(errors)[0].message).not.toContain('private')
})

it.each([
  [500, /internal error/i],
  [502, /invalid reply/i],
  [503, /temporarily unavailable/i],
  [504, /timed out/i],
])('distinguishes server response %s without displaying the reply', async (status, reason) => {
  fetchOnce(mockResponse({ ok: false, status, body: 'private' }))
  await expect(apiGet('/api/automation/status')).rejects.toThrow(reason)
  const msg = get(errors)[0].message
  expect(msg).toContain('Current mode')
  expect(msg).toContain(String(status))
  expect(msg).not.toContain('private')
})

it('replaces only the matching toast when a control explains its own failure', async () => {
  fetchOnce(mockResponse({ ok: false, status: 503 }))
  const first = await apiGet('/api/automation/mode-volume').catch(e => e)
  fetchOnce(mockResponse({ ok: false, status: 503 }))
  const second = await apiGet('/api/automation/mode-volume').catch(e => e)
  const entries = get(errors)
  expect(entries).toHaveLength(2)
  expect(requestMessage(second, 'fallback')).toBe(second.message)
  expect(requestMessage(second, 'fallback')).toBe(second.message)
  expect(get(errors)).toEqual([entries[0]])
  expect(requestMessage(new Error('private'), 'fallback')).toBe('fallback')
  expect(get(errors)).toEqual([entries[0]])
  expect(requestMessage(first, 'fallback')).toBe(first.message)
  expect(get(errors)).toEqual([])
})
