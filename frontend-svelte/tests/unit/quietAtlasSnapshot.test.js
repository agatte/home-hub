// @vitest-environment node
import { describe, it, expect } from 'vitest'
import {
  newReadOnlySnapshot, connectionChanged, invalidateLightRead, beginLightRead,
  acceptLightRead, failLightRead, readStatus, permitsDeviceWrite,
} from '../../src/lib/quietAtlas/lightSnapshot.js'

const fixtures = [
  { light_id: '2', name: 'Shaded', on: true, bri: 111, reachable: true },
  { light_id: '5', name: 'Clear', on: false, bri: 28, reachable: true },
]
const connected = () => connectionChanged(newReadOnlySnapshot(), true)
function fresh(at = 1000) {
  const req = beginLightRead(connected())
  return acceptLightRead(req.state, req.ticket, fixtures, at)
}
describe('Quiet Atlas read-only light snapshot / reconnect (#270)', () => {
  it('starts unverified and declares no write capability', () => {
    expect(readStatus(newReadOnlySnapshot(), 0)).toBe('disconnected')
    expect(readStatus(connected(), 1000)).toBe('unverified')
    expect(permitsDeviceWrite()).toBe(false)
  })
  it('separates a recent REST response from physical bulb age', () => {
    const state = fresh()
    expect(readStatus(state, 1000)).toBe('recent-read')
    expect(state.fixtures['2'].bri).toBe(111)
    expect(state.fixtures['5'].on).toBe(false)
    expect(readStatus(state, 31001)).toBe('stale-read')
    expect(readStatus(state, 999)).toBe('stale-read')
  })
  it('disconnect and reconnect always revoke prior read evidence', () => {
    const old = fresh()
    const disconnected = connectionChanged(old, false)
    const newer = connectionChanged(disconnected, true)
    expect(readStatus(disconnected, 1100)).toBe('disconnected')
    expect(readStatus(newer, 1100)).toBe('unverified')
    expect(newer.fixtures['2'].on).toBe(true)
    expect(newer.generation).toBe(old.generation + 2)
  })
  it('old GET after reconnect cannot restore false freshness', () => {
    const a = beginLightRead(connected())
    const next = connectionChanged(connectionChanged(a.state, false), true)
    expect(acceptLightRead(next, a.ticket, fixtures, 1100)).toBe(next)
    expect(readStatus(next, 1100)).toBe('unverified')
  })
  it('keeps still-fresh receipt evidence while a routine replacement GET is pending', () => {
    const previous = fresh(1000)
    const first = beginLightRead(previous)
    expect(readStatus(first.state, 1100)).toBe('recent-read')
    expect(first.state.fixtures).toBe(previous.fixtures)
    // Request ID replacement, not whole-snapshot invalidation, rejects old responses.
    const next = beginLightRead(first.state)
    expect(acceptLightRead(next.state, first.ticket, [], 1150)).toBe(next.state)
    const received = acceptLightRead(next.state, next.ticket, fixtures, 1200)
    expect(readStatus(received, 1200)).toBe('recent-read')
    expect(received.fixtures['2'].bri).toBe(previous.fixtures['2'].bri)
    expect(readStatus(first.state, 31001)).toBe('stale-read')
  })
  it('finishes a delayed routine GET before the 30s receipt TTL when scheduled at 15s', () => {
    const initial = fresh(100)
    const pending = beginLightRead(initial)
    // The page starts its next poll at 15s; even an 8s timeout finishes by 23s.
    expect(readStatus(pending.state, 15000)).toBe('recent-read')
    expect(readStatus(pending.state, 22999)).toBe('recent-read')
    const unchanged = acceptLightRead(pending.state, pending.ticket, fixtures, 23000)
    expect(readStatus(unchanged, 31000)).toBe('recent-read')
    expect(unchanged.fixtures['2'].bri).toBe(initial.fixtures['2'].bri)
    expect(readStatus(unchanged, 53001)).toBe('stale-read')
  })
  it('manual refresh off the polling phase must not defer a safe replacement', () => {
    // Timer ticks at t=15s/30s. Manual GET settles at t=1.1s after an off-phase
    // start. The following t=15s tick must be eligible, not skipped by a
    // second 15s deadline. A delayed response at t=23s preserves draft evidence.
    const manualReceipt = fresh(1100)
    const pending = beginLightRead(manualReceipt) // at the next 15s timer tick
    expect(readStatus(pending.state, 22000)).toBe('recent-read')
    const unchanged = acceptLightRead(pending.state, pending.ticket, fixtures, 23000)
    expect(readStatus(unchanged, 32000)).toBe('recent-read')
    expect(unchanged.fixtures['2'].bri).toBe(manualReceipt.fixtures['2'].bri)
    expect(readStatus(unchanged, 53001)).toBe('stale-read')
  })
  it('out-of-order reads and old failures never clobber latest result', () => {
    const first = beginLightRead(connected())
    const second = beginLightRead(first.state)
    expect(acceptLightRead(second.state, first.ticket, [], 2000)).toBe(second.state)
    const good = acceptLightRead(second.state, second.ticket, fixtures, 3000)
    expect(readStatus(good, 3000)).toBe('recent-read')
    expect(failLightRead(good, first.ticket)).toBe(good)
    expect(acceptLightRead(good, second.ticket, [], 4000)).toBe(good)
  })
  it('failed read keeps historical values but drops provenance', () => {
    const request = beginLightRead(fresh())
    const out = failLightRead(request.state, request.ticket)
    expect(readStatus(out, 4000)).toBe('unverified')
    expect(out.fixtures['2'].on).toBe(true)
  })
  it('malformed, duplicate and unsafe IDs reject the whole result', () => {
    for (const bad of [
      null, {}, [{ name: 'missing id' }],
      [fixtures[0], fixtures[0]], [{ light_id: '__proto__' }],
      [{ light_id: ' 2 ' }], [{ light_id: 2 }],
    ]) {
      const p = beginLightRead(fresh())
      const state = acceptLightRead(p.state, p.ticket, bad, 2000)
      expect(readStatus(state, 2000)).toBe('unverified')
      expect(state.fixtures['2'].on).toBe(true)
    }
  })
  it('empty list is not an off-state invention', () => {
    const p = beginLightRead(connected())
    const s = acceptLightRead(p.state, p.ticket, [], 2000)
    expect(readStatus(s, 2000)).toBe('recent-read')
    expect(Object.keys(s.fixtures)).toEqual([])
  })
  it('tab suspension invalidates pending ticket and previous freshness', () => {
    const pending = beginLightRead(fresh())
    const invalidated = invalidateLightRead(pending.state)
    expect(readStatus(invalidated, 1500)).toBe('unverified')
    expect(acceptLightRead(invalidated, pending.ticket, fixtures, 1700)).toBe(invalidated)
    expect(invalidated.fixtures['2'].on).toBe(true)
  })
  it('clock anomalies cannot produce a fresh snapshot', () => {
    const state = fresh()
    for (const v of [NaN, -1, Infinity]) {
      const p = beginLightRead(state)
      expect(readStatus(acceptLightRead(p.state, p.ticket, fixtures, v), 1000)).toBe('unverified')
    }
    expect(readStatus(state, NaN)).toBe('stale-read')
    expect(readStatus(state, 1200, 0)).toBe('stale-read')
  })
  it('beginning a read while disconnected is a strict no-op', () => {
    const s = newReadOnlySnapshot()
    const p = beginLightRead(s)
    expect(p.ticket).toBeNull()
    expect(p.state).toBe(s)
  })
})
