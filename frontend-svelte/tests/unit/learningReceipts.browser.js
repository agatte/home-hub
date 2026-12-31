import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'
import { errors } from '$lib/stores/errors.js'
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte'
import Rules from '$lib/components/LearnedRulesCard.svelte'
import History from '$lib/components/RuleSuggestionHistoryCard.svelte'
import GameDay from '$lib/components/settings/GameDayTestGrid.svelte'

const request = vi.fn()
const rule = { id: 9, day_of_week: 2, hour: 12, predicted_mode: 'working', confidence: 81, enabled: true }
const reply = (data, status = 200) => request.mockResolvedValueOnce(new Response(JSON.stringify(data), { status }))
const writes = () => request.mock.calls.filter(([, init]) => init?.method && init.method !== 'GET')
beforeEach(() => {
  request.mockReset()
  errors.set([])
  vi.stubGlobal('fetch', request)
})
afterEach(() => vi.unstubAllGlobals())

it.each([
  [Rules, 'rules', /no rules yet/i],
  [History, 'suggestions', /no suggestions yet/i],
])('recovers a failed read without presenting an empty list or sending a write %#', async (component, field, empty) => {
  reply({ detail: 'private text' }, 503)
  reply({ [field]: [] })
  render(component)
  expect(await screen.findByRole('alert')).toHaveTextContent(/503/)
  expect(document.body.textContent).not.toMatch(empty)
  expect(get(errors)).toHaveLength(0)
  expect(document.body.textContent).not.toContain('private text')
  await fireEvent.click(screen.getByRole('button', {name: /check again/i}))
  await screen.findByText(empty)
  expect(writes()).toHaveLength(0)
})

it.each([
  [Rules, {rules: [rule, rule]}],
  [Rules, {rules: [null]}],
  [Rules, {rules: [ {...rule, enabled: 'no'} ]}],
  [History, {suggestions: [null]}],
  [History, {suggestions: [{id: 1, fired_at: 'unknown'}]}],
])('withholds malformed rows from controls %#', async (view, data) => {
  reply(data)
  render(view)
  expect(await screen.findByRole('alert')).toHaveTextContent(/incomplete|unreadable/i)
  expect(writes()).toHaveLength(0)
})

it.each([
  [{id: 9, enabled: false}, false, false],
  [{id: 9, enabled: false}, true, true],
  [{id: 10, enabled: false}, false, true],
  [{status: 'error'}, true, true],
  [{status: 'error', id: 9, enabled: false}, false, true],
])('requires a matching rule receipt and reported state %#', async (receipt, enabled, warn) => {
  reply({rules: [rule]})
  reply(receipt)
  reply({rules: [{...rule, enabled}]})
  render(Rules)
  await fireEvent.click(await screen.findByText('On'))
  await waitFor(() => expect(request).toHaveBeenCalledTimes(3))
  await screen.findByText(enabled ? 'On' : 'Off')
  if (warn) expect(await screen.findByRole('alert')).toHaveTextContent(/unconfirmed/i)
  else expect(screen.queryByRole('alert')).toBeNull()
  expect(writes()).toHaveLength(1)
  expect(writes()[0][0]).toBe('/api/rules/9')
  expect(writes()[0][1].method).toBe('PATCH')
  expect(JSON.parse(writes()[0][1].body)).toEqual({enabled: false})
})

it('reads again after a rejected rule without repeating the write', async () => {
  reply({rules: [rule]})
  reply({detail: 'private text'}, 403)
  reply({rules: [rule]})
  render(Rules)
  await fireEvent.click(await screen.findByText('On'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/403/)
  expect(document.body.textContent).not.toContain('private text')
  expect(writes()).toHaveLength(1)
})

it('keeps a confirmed regeneration separate from a failed follow-up read', async () => {
  reply({rules: [rule]})
  reply({status: 'ok', created: 1, updated: 0, deleted: 0})
  reply({}, 503)
  reply({rules: [rule]})
  render(Rules)
  await screen.findByText('On')
  await fireEvent.click(screen.getByText('Regenerate'))
  expect(await screen.findByRole('alert')).toHaveTextContent(/regenerated.*503/i)
  expect(screen.queryByText(/no rules yet/i)).toBeNull()
  await fireEvent.click(screen.getByRole('button', {name: /check again/i}))
  await screen.findByText('On')
  expect(writes()).toHaveLength(1)
})

it.each([
  ['Pregame T-60', {status: 'blocked', reason: 'private text'}, /didn’t allow/i],
  ['Pregame T-60', {status: 'ok'}, /unconfirmed/i],
  ['Pregame T-60', {status: 'ok', mode: 'pregameday', hold_seconds: 30}, /accepted/i],
  ['Kickoff', {status: 'ok', event: 'touchdown', fired: {play_type: 'touchdown'}}, /unconfirmed/i],
  ['Kickoff', {status: 'ok', event: 'kickoff', fired: {play_type: 'kickoff'}}, /accepted/i],
  ['Final · WIN', {status: 'ok', event: 'end_of_game_win', fired: {outcome: 'loss'}}, /unconfirmed/i],
  ['Final · LOSS', {status: 'ok', event: 'end_of_game_loss', fired: {outcome: 'loss'}}, /accepted/i],
])('shows the actual test acknowledgement next to the event %#', async (label, data, expected) => {
  reply(data)
  render(GameDay)
  const card = screen.getByText(label).closest('.fire-card')
  const button = card?.querySelector('button')
  if (!card || !button) throw new Error('Missing Game Day control')
  await fireEvent.click(button)
  await waitFor(() => expect(card.textContent).toMatch(expected))
  expect(card.textContent).not.toContain('private text')
  expect(writes()).toHaveLength(1)
})

it.each([false, true])('keeps one safe Game Day failure visible after unmount=%s', async closed => {
  const pending = Promise.withResolvers()
  request.mockReturnValueOnce(pending.promise)
  const { unmount } = render(GameDay)
  const button = screen.getByText('Kickoff').closest('.fire-card')?.querySelector('button')
  if (!button) throw new Error('Missing Game Day control')
  await fireEvent.click(button)
  if (closed) unmount()
  pending.resolve(new Response('private', { status: 503 }))
  await pending.promise
  await new Promise(resolve => setTimeout(resolve, 0))
  if (closed) {
    expect(get(errors)).toHaveLength(1)
    expect(get(errors)[0].message).toMatch(/503/)
  } else {
    await screen.findByText(/503/)
    expect(get(errors)).toHaveLength(0)
  }
  expect(JSON.stringify(get(errors)) + document.body.textContent).not.toContain('private')
  expect(writes()).toHaveLength(1)
})

it('keeps an unreported game day mode distinct from General', () => {
  render(GameDay)
  expect(document.body.textContent).not.toMatch(/Current mode is General/)
  expect(screen.getByText(/current mode is unconfirmed/i)).toBeVisible()
  expect(writes()).toHaveLength(0)
})
