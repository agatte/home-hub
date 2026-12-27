import assert from 'node:assert/strict'
import { test } from 'node:test'
import { rootRuntimeTargets } from '../../src/lib/quietAtlas/runtimeRoutePolicy431.js'

const PREVIEW = '/quiet-atlas/music/artist-review'

test('direct artist-review entry never starts HomeHub general or Game Day runtime', () => {
  assert.deepEqual(rootRuntimeTargets(PREVIEW), { general: false, gameday: false })
  assert.deepEqual(rootRuntimeTargets('/guest'), { general: false, gameday: false })
  assert.deepEqual(rootRuntimeTargets('/guest/wifi'), { general: false, gameday: false })
  assert.deepEqual(rootRuntimeTargets('/gameday/prototype'), { general: false, gameday: true })
})

test('normal Music and other functional pages keep existing runtime', () => {
  for (const path of ['/', '/quiet-atlas/music', '/quiet-atlas/control',
    '/music', '/gameday', '/quiet-atlas/home']) {
    assert.equal(rootRuntimeTargets(path).general, true, path)
  }
  assert.deepEqual(rootRuntimeTargets('/gameday'), { general: true, gameday: true })
  assert.deepEqual(rootRuntimeTargets('/quiet-atlas/music'), { general: true, gameday: false })
})
