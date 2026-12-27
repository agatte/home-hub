import { expect, it } from 'vitest'
import { get } from 'svelte/store'
import { pipeline } from '$lib/stores/pipeline.js'
import { sectorBoard } from '$lib/stores/sectorBoard.js'

it('uses the decision output for the time label and impact in the shared board model', () => {
  pipeline.set({ current: { output: { time_period: 'evening' }, fusion: { signals: {} } }, history: [] })
  const { time } = get(sectorBoard).sectors
  expect(time).toMatchObject({ hasData: true, impactScore: 0.6 })
  expect(time.factors).toContainEqual(expect.objectContaining({ key: 'time_period', display: 'Evening' }))
})
