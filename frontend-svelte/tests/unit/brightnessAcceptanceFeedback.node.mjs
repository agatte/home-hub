import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync } from 'node:fs'
import { brightnessAcceptanceFeedback } from '../../src/lib/quietAtlas/brightnessAcceptanceFeedback.js'
import {
  brightnessReviewId, readBrightnessReview, respondToBrightnessReview,
} from '../../src/lib/quietAtlas/brightnessSuggestionReview.js'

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
  assert.match(brightnessAcceptanceFeedback({ ...success, preference_confirmed: [] }).message, /2 saved,/)
  assert.match(brightnessAcceptanceFeedback({ ...success, preference_confirmed: ['3', '4'] }).message, /2 saved and confirmed,/)
  assert.match(brightnessAcceptanceFeedback({ ...success, preference_confirmed: ['1'] }).message, /unconfirmed/)
  assert.match(brightnessAcceptanceFeedback({ ...success, superseded: true }).message, /newer request superseded/)
})

const exactOffer = {
  id: 92, kind: 'brightness', confidence: 80, sample_count: 8,
  payload: {
    mode: 'working', period: 'evening', weather_class: 'rain', zone_at_time: 'kitchen',
    light_targets: { '3': 130, '4': 130 }, target_pct: 99,
  },
}

test('opening and reopening the exact ID only reads and shows the offered slots', async () => {
  const id = brightnessReviewId(new URL('https://hub.test/?brightness_suggestion=92').searchParams.get('brightness_suggestion'))
  const requests = []
  for (const state of ['locked', 'pending', 'expired', 'context_changed', 'resolved', 'wrong_kind']) {
    const read = await readBrightnessReview(id, async (url, options) => {
      requests.push([url, options.method])
      assert.equal(options.credentials, 'same-origin')
      assert.equal(options.redirect, 'error')
      return state === 'locked' ? new Response(null, { status: 403 }) : Response.json({ state, offer: exactOffer })
    })
    assert.equal(read.state, state)
    if (state === 'pending') assert.deepEqual(read.details, {
      context: 'working · evening · rain · kitchen',
      targets: [{ fixture: 'Kitchen pendant (L3)', percent: 51.2 }, { fixture: 'Kitchen pendant (L4)', percent: 51.2 }],
    })
  }
  assert.deepEqual(requests, Array(6).fill(['/api/rules/brightness-suggestion/review/92', 'POST']))
  assert.equal((await readBrightnessReview(id, async () => Response.json({
    state: 'pending', offer: { ...exactOffer, id: 93 },
  }))).state, 'unavailable')
  for (const invalid of ['0', '-1', '01', '1e3', '9007199254740992', '92/accept', '92\n']) {
    assert.equal(brightnessReviewId(invalid), null)
  }
})

test('auth denial, expiry, and uncertain action each return one exact-ID response', async () => {
  const receiptFor = async reply => {
    let count = 0
    const result = await respondToBrightnessReview(92, 'accept', async (url, options) => {
      count++
      assert.equal(url, '/api/rules/brightness-suggestion/accept/92')
      assert.equal(options.method, 'POST')
      return await reply()
    })
    assert.equal(count, 1)
    return result
  }
  for (const status of [401, 403]) {
    const locked = await receiptFor(() => new Response(null, { status }))
    assert.equal(locked.locked, true)
    assert.match(locked.message, /More.*Unlock owner controls/)
  }
  assert.match((await receiptFor(() => Response.json({ detail: 'expired' }, { status: 410 }))).message, /expired/)
  const lost = await receiptFor(() => { throw new Error('response lost') })
  assert.equal(lost.locked, false)
  assert.match(lost.message, /unconfirmed/)
})

test('the mounted Home and Settings history routes key review by URL and keep their existing entry points', () => {
  const read = path => readFileSync(new URL('../../src/' + path, import.meta.url), 'utf8')
  const home = read('routes/quiet-atlas/home/+page.svelte')
  const history = read('lib/components/RuleSuggestionHistoryCard.svelte')
  const review = read('lib/components/BrightnessSuggestionReview.svelte')
  for (const source of [home, history]) {
    assert.match(source, /\$page\.url\.searchParams\.get\(brightnessReviewParam\)/)
    assert.match(source, /{#key reviewParam}\s*<BrightnessSuggestionReview id={reviewId}/)
  }
  assert.match(home, /canAccept={canReviewOnHome && \$deviceStatus\.hue === true && \$deviceStatus\.light_command_results === true}/)
  assert.match(history, /form method="GET" action="\/quiet-atlas\/settings"/)
  assert.match(review, /if \(active\) refresh\(\$connected, activity, resolution\)/)
  assert.match(review, /await readBrightnessReview\(id\)/)
  assert.match(review, /on:click={\(\) => respond\('accept'\)}/)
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
