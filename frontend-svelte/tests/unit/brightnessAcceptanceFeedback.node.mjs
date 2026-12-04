import assert from 'node:assert/strict'
import { test } from 'node:test'
import { brightnessAcceptanceFeedback } from '../../src/lib/quietAtlas/brightnessAcceptanceFeedback.js'

const partial = {
  status: 'partial_failure',
  preference_saved: [],
  preference_uncertain: [],
  preference_not_attempted: [],
  applied_now: [],
  blocked: [],
  unavailable: [],
  uncertain: [],
  not_attempted: ['3', '4'],
}

test('reports definite save failure and skipped light requests', () => {
  const result = brightnessAcceptanceFeedback({...partial, preference_not_saved: ['3', '4']})
  assert.equal(result.incomplete, true)
  assert.match(result.message, /0 saved, 0 uncertain, 0 not attempted, 2 not saved/)
  assert.match(result.message, /0 acknowledged, 0 blocked, 0 unavailable, 0 uncertain, 2 not attempted/)
})

test('still reads older uncertain and successful receipts', () => {
  const uncertain = brightnessAcceptanceFeedback({...partial, preference_uncertain: ['3', '4']})
  assert.equal(uncertain.incomplete, true)
  assert.match(uncertain.message, /0 saved, 2 uncertain/)
  const success = {
    ...partial,
    status: 'ok',
    preference_saved: ['3', '4'],
    applied_now: [{light_id: '3', bri: 125}, {light_id: '4', bri: 125}],
    not_attempted: [],
  }
  assert.equal(brightnessAcceptanceFeedback(success).incomplete, false)
  assert.deepEqual(brightnessAcceptanceFeedback({...success, preference_not_saved: []}),
    brightnessAcceptanceFeedback(success))
})

test('keeps malformed and contradictory save outcomes unconfirmed', () => {
  for (const receipt of [
    {...partial, preference_not_saved: null},
    {...partial, preference_not_saved: ['3', '3']},
    {...partial, preference_not_saved: ['3', '4'], preference_uncertain: ['3']},
    {...partial, preference_not_saved: ['3', '4'], blocked: ['4'], not_attempted: ['3']},
    {...partial, preference_not_saved: ['3', '4'], status: 'ok'},
  ]) {
    assert.match(brightnessAcceptanceFeedback(receipt).message, /unconfirmed/)
  }
})
