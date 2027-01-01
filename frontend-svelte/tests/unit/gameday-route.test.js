import { beforeEach, describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/svelte'

import { gameday } from '$lib/stores/gameday.js'
import GameDayPage from '../../src/routes/gameday/+page.svelte'
import GameDayPrototypePage from '../../src/routes/gameday/prototype/+page.svelte'
import GameDayNavigation from '$lib/components/gameday/GameDayNavigation.svelte'
import layout from '../../src/routes/+layout.svelte?raw'
import stadium from '../../src/lib/components/gameday/GameDayStadiumView.svelte?raw'

const EMPTY_STATE = {
  state: null,
  lastPlay: null,
  commentary: null,
  viewerState: null,
  viewerSync: null,
  viewerSyncLoaded: false,
  lastCelebration: null,
  schedule: [],
  scheduleLoaded: true,
  scheduleFailed: false,
}

beforeEach(() => {
  gameday.set({ ...EMPTY_STATE })
})

const routes = [
  { path: '/gameday', Page: GameDayPage },
  { path: '/gameday/prototype', Page: GameDayPrototypePage },
]

describe('Game Day route promotion', () => {
  it.each(routes)('renders the stadium and fascia on $path', ({ Page }) => {
    render(Page)
    expect(screen.getByRole('img', { name: 'Futuristic Indianapolis Colts stadium scoreboard' }))
      .toHaveAttribute('src', '/gameday/futuristic-colts-clean-fascia.webp')
    expect(screen.getByRole('main', { name: 'Game Day stadium view' })).toBeInTheDocument()
  })
})

describe('Game Day presentation and navigation polish', () => {
  it('links to the current owner workspaces without changing game state', () => {
    render(GameDayNavigation)
    for (const [name, href] of [
      ['Home', '/'], ['Control', '/quiet-atlas/control'], ['Music', '/quiet-atlas/music'],
      ['Insights', '/quiet-atlas/insights'], ['Settings', '/quiet-atlas/settings'], ['Game Day', '/gameday'],
    ]) expect(screen.getByRole('link', { name })).toHaveAttribute('href', href)
    expect(screen.getByRole('link', { name: 'Game Day' })).toHaveAttribute('aria-current', 'page')
    expect(layout.replaceAll('\r\n', '\n')).toContain('{#if isGamedayRoute}\n    <GameDayNavigation />')
    expect(layout).toContain('<NowPlayingChip />')
    expect(layout).toContain('<VitalStrip />')
  })

  it.each(routes)('does not expose future scores while viewer sync is pending on $path', ({ Page }) => {
    gameday.set({
      ...EMPTY_STATE,
      state: { status: 'in-progress', opponent: 'Ravens', score_colts: 31, score_opp: 17, clock: '1:11', quarter: 4 },
      viewerSyncLoaded: true,
      viewerSync: { enabled: true, presentation_active: true },
      viewerState: null,
    })
    render(Page)
    expect(screen.getByText('SYNCING TO LIVE TV')).toBeInTheDocument()
    expect(screen.getByText('NO SPOILERS')).toBeInTheDocument()
    expect(screen.queryByText('31')).not.toBeInTheDocument()
    expect(screen.queryByText('17')).not.toBeInTheDocument()
    expect(screen.queryByText('1:11')).not.toBeInTheDocument()
  })

  it('reflows existing scoreboard markup rather than adding a second score source', () => {
    expect(stadium).toContain('@media (max-aspect-ratio: 5/4)')
    expect(stadium.match(/\{view\.scoreColts\}/g)).toHaveLength(1)
    expect(stadium.match(/\{view\.scoreOpp\}/g)).toHaveLength(1)
    expect(stadium).toContain('buildPrototypePresentation(live, schedule, scheduleLoaded, $gameday.scheduleFailed)')
  })
})

const reportAnchor = '2026-12-20T18:00:00+00:00'
const viewer = { kickoff_utc: reportAnchor, status: 'in-progress', quarter: 2 }
const sync = { enabled: true, authoritative: true, presentation_active: true }
const report = { kind: 'drive', anchor: reportAnchor, text: 'Five plays for 36 yards.' }

function showReport(changes) {
  gameday.set({
    ...EMPTY_STATE,
    viewerSyncLoaded: true,
    viewerSync: sync,
    viewerState: viewer,
    state: viewer,
    commentary: report,
    ...changes,
  })
  render(GameDayPage)
}

describe('Game Day commentary follows the visible game', () => {
  it.each([
    ['pregame', 'pregame'], ['drive', 'in-progress'], ['celebration', 'in-progress'],
    ['halftime', 'in-progress'], ['postgame', 'final'],
  ])('shows the %s report for its own phase', (kind, status) => {
    const frame = { ...viewer, status, halftime: kind === 'halftime' }
    showReport({ viewerState: frame, state: frame, commentary: { ...report, kind } })
    expect(screen.getByRole('status')).toHaveTextContent(report.text)
  })

  it('allows the canonical pregame preview before playback starts', () => {
    showReport({
      viewerState: null, viewerSync: { enabled: true, reason: 'no_sample' },
      state: { ...viewer, status: 'pregame' }, commentary: { ...report, kind: 'pregame' },
    })
    expect(screen.getByRole('status')).toHaveTextContent(report.text)
  })

  it.each([
    { viewerSyncLoaded: false }, { viewerSync: null }, { viewerState: null }, { state: null },
    { viewerSync: { ...sync, recovering: true } }, { viewerSync: { ...sync, authoritative: false } },
    { viewerSync: { ...sync, presentation_active: false } },
    { viewerState: { ...viewer, status: 'no-game' } }, { viewerState: { ...viewer, halftime: true } },
    { state: { ...viewer, kickoff_utc: 'next' } }, { commentary: { ...report, anchor: 'previous' } },
    { commentary: { ...report, kind: 'halftime' } }, { commentary: { ...report, kind: 'postgame' } },
    { commentary: { ...report, kind: 'other' } },
  ])('withholds stale or premature commentary %#', (changes) => {
    showReport(changes)
    expect(screen.queryByText(report.text)).not.toBeInTheDocument()
  })
})
