import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'

const source = readFileSync(new URL('../../src/lib/components/LightCard.svelte', import.meta.url), 'utf8')
const start = source.indexOf('  function onPointerCancel(e) {')
const end = source.indexOf('  /** @param {KeyboardEvent} e */', start)
assert.ok(start >= 0 && end > start, 'the cancelled-gesture handler exists')
const fn = source.slice(start, end).trim()

function simulateCancel() {
  return runInNewContext(`
    let dragging = true
    let activePointerId = 7
    let didDrag = true
    let dragOrigin = { lightId: '3', on: false }
    let pendingBri = 210
    let optimisticBri = 210
    const cardEl = { releasePointerCapture: () => {} }
    let writes = 0
    function setBri() { writes++ }
    ${fn}
    onPointerCancel({ pointerId: 7 });
    ({ dragging, activePointerId, didDrag, dragOrigin,
       pendingBri, optimisticBri, writes })
  `)
}

test('cancelled dragged inline slider discards preview without a light write', () => {
  assert.match(source, /on:pointercancel=\{onPointerCancel\}/)
  assert.match(source, /on:pointerup=\{onPointerEnd\}/)
  const x = simulateCancel()
  assert.equal(x.writes, 0)
  assert.equal(x.dragging, false)
  assert.equal(x.dragOrigin, null)
  assert.equal(x.activePointerId, null)
  assert.equal(x.pendingBri, null)
  assert.equal(x.optimisticBri, null)
})
