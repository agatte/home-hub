import { test, expect } from 'vitest'
import { parseRecentActivityPage } from '../../src/lib/quietAtlas/recentActivityLog.js'
import { parseJournalFeed } from '../../src/lib/quietAtlas/journalMoments.js'

const page = (timestamp, total = 1) => ({ total, events: [{ id: 1, mode: 'gaming', timestamp }] })

test('both history views reject impossible calendar dates', () => {
  for (const timestamp of ['2026-02-30T12:00:00Z', '2025-02-29T12:00:00-05:00', '2026-04-31T12:00:00', '2026-02-01T24:00:00Z', '0000-01-01T00:00:00Z']) {
    expect(parseRecentActivityPage(page(timestamp))).toBeNull()
    expect(parseJournalFeed('activity', page(timestamp))).toBeNull()
  }
})

test('both views preserve valid leap days and UTC/offset interpretation', () => {
  for (const timestamp of ['2024-02-29T12:00:00', '2024-02-29T07:00:00-05:00']) {
    const expected = Date.parse('2024-02-29T12:00:00Z')
    expect(parseRecentActivityPage(page(timestamp))?.items[0].timestamp).toBe(expected)
    expect(parseJournalFeed('activity', page(timestamp))?.items[0].at).toBe(expected)
  }
})

test('recent activity rejects a page with more events than its total', () => {
  expect(parseRecentActivityPage(page('2026-02-01T12:00:00Z', 0))).toBeNull()
})

test('both history views reject repeated event identities before filtering', () => {
  const row = page('2026-02-01T12:00:00Z').events[0]
  for (const mode of ['gaming', 'idle']) {
    const body = { total: 2, events: [row, { ...row, mode }] }
    expect(parseRecentActivityPage(body)).toBeNull()
    expect(parseJournalFeed('activity', body)).toBeNull()
  }
})
