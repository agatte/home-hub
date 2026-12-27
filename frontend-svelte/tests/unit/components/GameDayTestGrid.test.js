import { expect, it, vi } from 'vitest'
import { render, fireEvent, screen } from '@testing-library/svelte'
import GameDayTestGrid from '$lib/components/settings/GameDayTestGrid.svelte'
import { apiPost } from '$lib/api.js'

vi.mock('$lib/api.js', () => ({ apiPost: vi.fn() }))

it('warns about real pregame effects before a deliberate, valid test request', async () => {
  vi.mocked(apiPost).mockResolvedValue({ status: 'ok' })
  render(GameDayTestGrid)
  expect(screen.getByText(/30 seconds, change the lights and play announcements or music/)).toBeVisible()
  expect(apiPost).not.toHaveBeenCalled()
  function fire(label) {
    const button = screen.getByText(label).closest('.fire-card')?.querySelector('button')
    if (!button) throw new Error('Missing button for ' + label)
    return fireEvent.click(button)
  }
  await fire('Pregame T-60')
  expect(apiPost).toHaveBeenCalledWith('/api/gameday/test/pregame', { opponent: 'Test opponent' })
  await fire('Kickoff')
  expect(apiPost).toHaveBeenLastCalledWith('/api/gameday/test/kickoff', {})
  expect(apiPost).toHaveBeenCalledTimes(2)
})
