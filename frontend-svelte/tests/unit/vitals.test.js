// @vitest-environment node
import { describe, expect, it } from 'vitest'
import { buildVitalChips, latestVitalRefresh, vitalStatus, normalizeVitalReport } from '../../src/lib/vitals.js'

/** @param {any} metrics */
const values = (metrics) => Object.fromEntries(buildVitalChips(metrics).map(chip => [chip.key, chip]))

describe('vitals presentation', () => {
  it('keeps reported severity and distinguishes unavailable data from zeros', () => {
    const chips = values({
      hue: { connected: false, status: 'error' }, sonos: { status: 'warn' },
      fusion: { confidence: 0, evidence_status: 'insufficient', status: 'error' },
      pihole: { status: 'warn' }, memory: { percent: 0, status: 'ok' },
      disk: { percent: 101, status: 'error' }, cpu_temp: { celsius: null, status: 'warn' }, websocket_clients: 0,
    })
    expect(chips.hue.value).toBe('off')
    expect(chips.sonos.value).toBe('\u2014')
    expect(chips.fusion).toMatchObject({ value: '\u2014', status: 'error' })
    expect(chips.pihole).toMatchObject({ value: '\u2014', status: 'warn' })
    expect(chips.memory.value).toBe('0%')
    expect(chips.disk.value).toBe('\u2014')
    expect(chips.cpu.value).toBe('\u2014')
    expect(chips.ws.value).toBe('0')
    expect(vitalStatus(undefined)).toBe('unknown')
  })

  it('validates malformed values and retains valid measurements', () => {
    const chips = values({ hue: { connected: 'false' }, fusion: { confidence: 0, evidence_status: 'sufficient', mode: 'working', status: 'ok' }, pihole: { blocked: 0, status: 'ok' }, memory: { percent: NaN }, disk: { percent: '20' }, websocket_clients: -1 })
    expect(chips.hue.value).toBe('\u2014')
    expect(chips.hue.status).toBe('unknown')
    expect(chips.fusion.value).toBe('0%')
    expect(chips.pihole.value).toBe('0')
    expect(chips.memory.value).toBe('\u2014')
    expect(chips.disk.value).toBe('\u2014')
    expect(chips.ws).toMatchObject({ value: '\u2014', status: 'unknown' })
    expect(values({ fusion: { confidence: 1.1, evidence_status: 'sufficient', mode: 'working' }, pihole: { blocked: 1.5 } }).fusion.value).toBe('\u2014')
    expect(values({ pihole: { blocked: 1.5 } }).pihole.value).toBe('\u2014')
  })

  it.each([undefined, 'legacy', 'available', 'unavailable', 'insufficient', 'future'])('does not treat %s evidence as a measured score', evidence_status => {
    expect(values({ fusion: { confidence: 0, evidence_status, mode: 'working', status: 'warn' } }).fusion).toMatchObject({ value: '\u2014', status: 'warn' })
  })

  it('requires a reported fusion winner and a valid health envelope', () => {
    expect(values({ fusion: { confidence: 0.9, evidence_status: 'sufficient', mode: null } }).fusion.value).toBe('\u2014')
    for (const report of [null, [], {}, { status: 'ok' }, { status: 'ok', metrics: [] }, { status: 'future', metrics: {} }]) {
      expect(normalizeVitalReport(report)).toEqual({ status: 'unknown', metrics: {} })
    }
    expect(normalizeVitalReport({ status: 'warn', metrics: { pihole: { status: 'warn' } } })).toEqual({ status: 'warn', metrics: { pihole: { status: 'warn' } } })
  })
  it('publishes only the latest request, including failures and teardown', async () => {
    const refresh = latestVitalRefresh()
    /** @type {(value: any) => void} */ let resolveOld = () => {}
    /** @type {any[]} */
    const received = []
    const old = refresh.refresh(() => new Promise(resolve => { resolveOld = resolve }), value => received.push(value))
    await refresh.refresh(async () => ({ status: 'warn', metrics: {} }), value => received.push(value))
    resolveOld({ status: 'ok' })
    await old
    expect(received).toEqual([{ status: 'warn', metrics: {} }])
    await refresh.refresh(async () => { throw new Error('offline') }, value => received.push(value))
    expect(received[1].status).toBe('error')
    const pending = refresh.refresh(() => new Promise(resolve => { resolveOld = resolve }), value => received.push(value))
    refresh.invalidate()
    resolveOld({ status: 'ok' })
    await pending
    expect(received).toHaveLength(2)
  })
})
