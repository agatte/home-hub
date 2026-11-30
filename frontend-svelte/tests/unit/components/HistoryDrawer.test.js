import { afterEach, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte'
import HistoryDrawer from '../../../src/lib/components/constellation/HistoryDrawer.svelte'
import { tick } from 'svelte'
import { pipeline } from '../../../src/lib/stores/pipeline.js'

afterEach(() => { cleanup(); pipeline.set({ current: null, history: [] }) })
it('shows actual transitions separately from shadow candidates and handles malformed rows', async () => {
  pipeline.set({ current: null, history: [
    { timestamp: '2026-01-01T12:00:00-05:00', resolution: { effective_mode: 'idle' } },
    { timestamp: '2026-01-01T12:01:00-05:00', resolution: { effective_mode: 'working' }, fusion: { evidence_status: 'sufficient', fused_mode: 'gaming', fused_confidence: 0.7 } },
  ] })
  render(HistoryDrawer)
  expect(screen.getByText('Working')).toBeTruthy()
  await fireEvent.click(screen.getByRole('button', { name: /History/ }))
  expect(screen.getByText(/Actual: Working \u00b7 Shadow fusion candidate: Gaming \(70%\)/)).toBeTruthy()
  pipeline.set({ current: null, history: [
    { resolution: { effective_mode: 'watching' } },
    { resolution: { effective_mode: 'working' } },
  ] })
  await tick()
  expect(screen.getByText('Watching \u2192 Working')).toBeTruthy()
  pipeline.set({ current: null, history: [null] })
  await tick()
  expect(screen.getByText('Some history entries are unavailable')).toBeTruthy()
  expect(screen.getByText('History entry unavailable')).toBeTruthy()
})
