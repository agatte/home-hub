import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { createLightCommandReceiptTracker } from '../../src/lib/quietAtlas/lightCommandReceiptTracker.js'

const init = readFileSync(new URL('../../src/lib/stores/init.js', import.meta.url), 'utf8')
const card = readFileSync(new URL('../../src/lib/components/LightCard.svelte', import.meta.url), 'utf8')
const grid = readFileSync(new URL('../../src/lib/components/LightGrid.svelte', import.meta.url), 'utf8')
const room = readFileSync(new URL('../../src/lib/components/QuietAtlasRoomControls.svelte', import.meta.url), 'utf8')
const scenes = readFileSync(new URL('../../src/lib/components/CustomSceneEditor.svelte', import.meta.url), 'utf8')
const fn = (text, start, end) => text.slice(text.indexOf(start), text.indexOf(end, text.indexOf(start)))

test('actual setLight sends correlated commands without patching reported state', () => {
  const sent = []
  let number = 0
  const tracker = createLightCommandReceiptTracker({ onUpdate() {}, generateId: () => `command_${++number}` })
  const setLight = runInNewContext(`(${fn(init, 'export function setLight(', '\n/**').replace('export ', '')})`, {
    lightCommandTracker: tracker, socket: { send: (_, data) => { sent.push(data); return true } },
    optimisticLightPatch: () => { throw Error('optimistic patch') },
  })
  setLight('3', { bri: 100 })
  assert.equal(sent.length, 0)
  tracker.setCapability(true)
  setLight('3', { bri: 100 })
  setLight('3', { bri: 200 })
  setLight('4', { bri: 100 })
  assert.deepEqual(sent.map(x => x.light_id), ['3', '4'])
  tracker.receive({ command_id: sent[0].command_id, light_id: '3', status: 'denied' })
  tracker.receive({ command_id: sent[1].command_id, light_id: '4', status: 'acknowledged' })
  setLight('3', { bri: 150 })
  assert.equal(tracker.receive({ command_id: sent[0].command_id, light_id: '3', status: 'denied' }), false)
  assert.equal(tracker.snapshot()['3'].status, 'pending')
  tracker.disconnect()
  assert.equal(tracker.snapshot()['3'].status, 'uncertain')
  setLight('3', { bri: 210 })
  assert.equal(sent.length, 3)
})

test('actual drag handlers preview locally and only commit on release', () => {
  const handlers = fn(card, '  function onPointerDown(e)', '  /** @param {KeyboardEvent} e */')
  const result = runInNewContext(`
    let light = { light_id: '3', reachable: true, on: true, bri: 50 };
    let commandPending = false, controlUnavailable = false, dragging = false, activePointerId = null;
    let dragStartX = 0, didDrag = false, dragOrigin = null, pendingBri = null, optimisticBri = null;
    const writes = [];
    const DRAG_THRESHOLD_PX = 4;
    const individualFixture = true, linkedIds = [];
    const cardEl = { setPointerCapture(){}, releasePointerCapture(){}, getBoundingClientRect(){ return {left:0,width:100} } };
    function clampedBriFromX(x) { return Math.round(x * 2) }
    ${fn(card, '  function setBri(bri)', '  // ---- Derived display values')}
    function fanout(id, state) { writes.push(state.bri) }
    function setTimeout() {}
    ${handlers}
    onPointerDown({pointerId:1, pointerType:'mouse', clientX:10});
    onPointerMove({pointerId:1, clientX:80});
    onPointerCancel({pointerId:1});
    const cancelled = { dragging, optimisticBri };
    onPointerDown({pointerId:2, pointerType:'mouse', clientX:10});
    onPointerMove({pointerId:2, clientX:70});
    const preview = optimisticBri, beforeRelease = writes.length;
    onPointerEnd({pointerId:2});
    ({writes, cancelled, preview, beforeRelease})
  `)
  assert.equal(result.cancelled.dragging, false)
  assert.equal(result.cancelled.optimisticBri, null)
  assert.equal(result.preview, 140)
  assert.equal(result.beforeRelease, 0)
  assert.deepEqual([...result.writes], [140])
})

test('only individual fixture cards opt in through the real fanout and WS helper', () => {
  const body = fn(card, '  function fanout(id, state)', '\n  const COLOR_PRESETS')
  const calls = []
  let number = 0
  const tracker = createLightCommandReceiptTracker({ onUpdate() {}, generateId: () => `command_${++number}` })
  tracker.setCapability(true)
  const setLight = runInNewContext(`(${fn(init, 'export function setLight(', '\n/**').replace('export ', '')})`, {
    lightCommandTracker: tracker,
    socket: { send: (type, data) => {
      calls.push(JSON.parse(JSON.stringify({ type, data })))
      return true
    } },
  })
  assert.match(grid, /<LightCard \{light\} individualFixture \/>/)
  assert.match(room, /<LightCard light=\{\$lights\[lightId\]\}[^>]* individualFixture \/>/)
  assert.doesNotMatch(grid, /linkedIds=[^>]+individualFixture/)
  assert.doesNotMatch(room, /linkedIds=[^>]+individualFixture/)
  let allowWrite = true
  const context = { linkedIds: [], individualFixture: true, commandPending: false,
    controlUnavailable: false, writeAllowed: () => allowWrite, setLight }
  const invoke = runInNewContext(`(${body.trim()})`, context)
  invoke('2', { on: true })
  assert.deepEqual(calls[0], { type: 'light_command', data: {
    light_id: '2', command_id: 'command_1', on: true, intent: 'individual_fixture',
  } })
  context.linkedIds = ['4']
  allowWrite = false
  invoke('3', { on: true })
  assert.equal(calls.length, 1)
  allowWrite = true
  invoke('3', { on: true })
  assert.deepEqual(calls.slice(1).map(x => x.data.light_id), ['3', '4'])
  assert.ok(calls.slice(1).every(x => !('intent' in x.data)))
  context.commandPending = true
  invoke('3', { on: false })
  assert.equal(calls.length, 3)
  for (const { data } of calls) tracker.receive({ ...data, status: 'acknowledged' })
  const kitchenPower = runInNewContext(`(${fn(room, '  function setKitchenPower(on)', '</script>').trim()})`, {
    pairCanWrite: () => true, KITCHEN_IDS: ['3', '4'], setLight,
  })
  kitchenPower(false)
  assert.deepEqual(calls.slice(3).map(x => [x.data.light_id, x.data.on, x.data.intent]),
    [['3', false, undefined], ['4', false, undefined]])
  setLight('5', { on: true, intent: 'individual_fixture' })
  assert.equal(calls[5].data.intent, undefined)
  tracker.disconnect()
})

test('actual Classic preview sends ordinary REST writes without fixture intent in the URL', async () => {
  const calls = []
  const preview = runInNewContext(`(${fn(scenes, '  async function preview()', '\n  async function save()').trim()})`, {
    libraryOnly: false, available: true, saving: false, previewing: false,
    mounted: true, editingId: 7, loadedId: 7, generation: 1,
    lightStates: { '2': { on: true }, '5': { on: true } }, apiPut: (url) => calls.push(url),
  })
  await preview()
  assert.deepEqual(calls, ['/api/lights/2', '/api/lights/5'])
})

test('replacement socket rejects old status and requires a new capability handshake', async () => {
  const { HubSocket } = await import('../../src/lib/ws.js')
  const instances = []
  class FakeSocket {
    static OPEN = 1
    static CONNECTING = 0
    constructor() { this.readyState = 1; instances.push(this) }
    close() { this.readyState = 3 }
    send() {}
  }
  globalThis.WebSocket = FakeSocket
  globalThis.window = { location: { protocol: 'http:', host: 'fake' } }
  let capable = false
  const tracker = createLightCommandReceiptTracker({ onUpdate() {}, generateId: () => 'command_1' })
  const socket = new HubSocket(msg => { if (msg.type === 'connection_status') { capable = msg.data.light_command_results === true; tracker.setCapability(capable) } }, connected => { if (!connected) { capable = false; tracker.disconnect() } })
  socket.connect()
  const first = instances[0]
  first.onmessage({ data: JSON.stringify({type:'connection_status',data:{light_command_results:true}}) })
  tracker.submit('3', {}, () => true)
  socket.connect()
  assert.equal(capable, false)
  assert.equal(tracker.snapshot()['3'].status, 'uncertain')
  first.onmessage({ data: JSON.stringify({type:'connection_status',data:{light_command_results:true}}) })
  first.onclose()
  assert.equal(capable, false)
  assert.equal(tracker.submit('3', {}, () => { throw Error('sent before handshake') }), 'unavailable')
  instances[1].onmessage({ data: JSON.stringify({type:'connection_status',data:{light_command_results:true}}) })
  assert.equal(capable, true)
  socket.close()
  delete globalThis.WebSocket
  delete globalThis.window
})
