import { expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/svelte'
import Music from '../../src/routes/music/+page.svelte'
import MusicBookmark from '../../src/routes/quiet-atlas/music/+page.svelte'

const banditStatus = '/api/music/bandit-status'

it.each([
  { path: '/music', route: Music },
  { path: '/quiet-atlas/music', route: MusicBookmark },
])('$path loads diagnostics once per visit and refreshes on request', async ({ route }) => {
  let selections = 0
  const fetch = vi.fn(async (url) => new Response(JSON.stringify(url === banditStatus
    ? { arm_count: 0, total_selections: ++selections, top_arms: {} }
    : {})))
  vi.stubGlobal('fetch', fetch)
  const reads = () => fetch.mock.calls.filter(([url]) => url === banditStatus).length

  try {
    const { unmount } = render(route)
    const drawer = screen.getByText('Your music, behind the scenes')
    const insights = screen.getByText('Listening insights')
    const heading = () => screen.queryByRole('heading', { name: 'Music Bandit diagnostics' })
    const storedArms = /stored arms/

    expect(reads()).toBe(0)
    expect(heading()).toBeNull()
    await fireEvent.click(drawer)
    expect(reads()).toBe(0)
    await fireEvent.click(insights)
    expect(await screen.findByText(storedArms)).toHaveTextContent('1 recorded selections')
    expect(reads()).toBe(1)
    const diagnostic = heading()

    await fireEvent.click(drawer)
    expect(drawer.closest('details')).not.toHaveAttribute('open')
    expect(heading()).toBe(diagnostic)
    await fireEvent.click(drawer)
    await fireEvent.click(insights)
    expect(insights.closest('details')).not.toHaveAttribute('open')
    expect(heading()).toBe(diagnostic)
    await fireEvent.click(insights)
    expect(screen.getByText(storedArms)).toHaveTextContent('1 recorded selections')
    expect(reads()).toBe(1)

    await fireEvent.click(screen.getByRole('button', { name: 'Refresh diagnostics' }))
    expect(await screen.findByText(storedArms)).toHaveTextContent('2 recorded selections')
    expect(reads()).toBe(2)

    unmount()
    render(route)
    expect(heading()).toBeNull()
    expect(reads()).toBe(2)
    await fireEvent.click(screen.getByText('Your music, behind the scenes'))
    await fireEvent.click(screen.getByText('Listening insights'))
    expect(await screen.findByText(storedArms)).toHaveTextContent('3 recorded selections')
    expect(reads()).toBe(3)
  } finally {
    vi.unstubAllGlobals()
  }
})
