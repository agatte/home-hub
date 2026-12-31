// Thin fetch wrapper. The dashboard is LAN-only and talks to the same host
// FastAPI is serving from, so we use relative URLs everywhere — vite.config.js
// proxies /api, /ws, /health, /static to localhost:8000 during dev, and in
// production the SvelteKit build is mounted at / by the same FastAPI server.

import { addError } from '$lib/stores/errors.js'
import { requestFailure } from '$lib/requestErrors.js'

// Default per-request timeout. Long enough for the slowest legitimate
// endpoints (TTS synth+play ~3-4s, Last.fm-backed recommendations ~5-6s
// on cache miss); short enough that a true backend stall surfaces as an
// error toast instead of an indefinite UI freeze.
const DEFAULT_TIMEOUT_MS = 8000

/**
 * Wrap a fetch call with timeout enforcement and error reporting.
 * Network errors, timeouts, and non-OK responses each push a distinct
 * message to the error store.
 * @param {string} method
 * @param {string} path
 * @param {(signal: AbortSignal) => Promise<Response>} fetcher
 * @param {{ timeout?: number }} [options]
 */
async function safeFetch(method, path, fetcher, { timeout = DEFAULT_TIMEOUT_MS } = {}) {
  const ac = new AbortController()
  const timeoutId = timeout ? setTimeout(() => ac.abort(), timeout) : null
  /** @type {Response} */
  let res
  let text = ''
  try {
    res = await fetcher(ac.signal)
    // Only these camera actions use a known error code contract. Keep the body
    // read inside the same deadline as the request.
    if (res.ok || (method === 'POST' && (path === '/api/camera/calibrate' || path === '/api/camera/enable')
        && [409, 422, 500, 503].includes(res.status))) {
      text = await res.text()
    }
  } catch {
    const error = requestFailure(method, path, ac.signal.aborted ? 'timeout' : 'network')
    error.dismissToast = addError(error.message)
    throw error
  } finally {
    if (timeoutId !== null) clearTimeout(timeoutId)
  }
  if (!res.ok) {
    const error = requestFailure(method, path, res.status, text)
    error.dismissToast = addError(error.message)
    throw error
  }
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    const error = requestFailure(method, path, 'invalid')
    error.dismissToast = addError(error.message)
    throw error
  }
}

/**
 * @param {string} path
 * @param {RequestInit} [init]
 * @param {{ timeout?: number }} [options]
 */
export async function apiGet(path, init, options) {
  return safeFetch(
    'GET', path,
    (signal) => fetch(path, { ...init, signal }),
    options,
  )
}

/**
 * @param {string} path
 * @param {unknown} [body]
 * @param {{ timeout?: number }} [options]
 */
export async function apiPost(path, body, options) {
  return safeFetch(
    'POST', path,
    (signal) => fetch(path, {
      method: 'POST',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
      signal,
    }),
    options,
  )
}

/**
 * @param {'PUT' | 'PATCH'} method
 * @param {string} path
 * @param {unknown} body
 * @param {{ timeout?: number }} [options]
 */
function writeJson(method, path, body, options) {
  return safeFetch(method, path, (signal) => fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  }), options)
}

/**
 * @param {string} path
 * @param {unknown} body
 * @param {{ timeout?: number }} [options]
 */
export async function apiPut(path, body, options) {
  return writeJson('PUT', path, body, options)
}

/**
 * @param {string} path
 * @param {unknown} body
 * @param {{ timeout?: number }} [options]
 */
export async function apiPatch(path, body, options) {
  return writeJson('PATCH', path, body, options)
}

/**
 * @param {string} path
 * @param {{ timeout?: number }} [options]
 */
export async function apiDelete(path, options) {
  return safeFetch(
    'DELETE', path,
    (signal) => fetch(path, { method: 'DELETE', signal }),
    options,
  )
}
