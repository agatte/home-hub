import { makeAudio } from './audio.js'
import { makeScene } from './scene.js'
import { makeRadio } from './radio.js'
import { interfaceFor, watermark } from './panel.js'
import { mapDrawing, skyCard, skyDrawing } from './chartMap.js'
import {
  MILL,
  LANDINGS,
  BRIDGE,
  makeRun,
  restore,
  checkpoint,
  tick,
  mooring,
  investigate,
  tie,
  names,
  aerial,
  bearing,
  calls,
  hang,
  onPier,
  clamp,
  direction,
  distance,
  wrap,
  letter,
  lines,
  strength,
  tap,
  trainX,
} from './route.js'

const FORWARD = -0.113
const idlePose = () => ({
  px: 0,
  pz: 2.45,
  yaw: 0,
  pitch: FORWARD,
  bob: 0,
  mode: 'idle',
  reading: false,
  incoming: false,
  moving: false,
  radio: false,
  withCat: false,
})
const degrees = (a) => Math.round((wrap(a) * 180) / Math.PI)
const lateral = (angle) =>
  Math.abs(degrees(angle)) < 10
    ? 'ahead'
    : Math.abs(degrees(angle)) + '° ' + (wrap(angle) > 0 ? 'right' : 'left')
function insideCabin(x, z) {
  if (Math.abs(x + 1.34) < 0.61 && z < -3.4) return false
  if (Math.abs(x) > 2.44 || z < -4.11 || z > 4.99) return false
  if (Math.abs(x) < 2.15 && z > -0.99 && z < (Math.abs(x) < 0.67 ? 1.3 : 0.99)) return false
  if (Math.abs(Math.abs(x) - 1.99) < 0.23 && z > -1.01 && z < 3.57) return false
  if (Math.abs(x) > 0.4 && Math.abs(x) < 2.14 && Math.abs(z - 3.9) < 0.52) return false
  return true
}
export function mount(host, T, trip) {
  const ui = interfaceFor(host),
    { $, show, write, canvas, shadow } = ui
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
  const touch = matchMedia('(pointer:coarse)').matches
  const name = trip.cat || 'Fig',
    key = 'night-mail:mill-1:' + trip.slot
  const keys = new Set(),
    scope = new AbortController()
  const listen = (node, event, fn, opts = {}) =>
    node.addEventListener(event, fn, { ...opts, signal: scope.signal })
  let storage = true,
    stale = false,
    expected = null
  function readSlot() {
    try {
      expected = localStorage.getItem(key)
      stale = false
      storage = true
      return restore(expected)
    } catch {
      storage = false
      return null
    }
  }
  let state = readSlot()
  let s = state || makeRun(),
    pose = idlePose(),
    mask = 'start',
    started = false,
    disposed = false,
    frame = 0
  let yawTime = 0,
    elapsed = 0,
    stamp = 0,
    age = 0,
    pulling = 0,
    stepTime = 0
  let petUntil = 0,
    pointUntil = 0,
    toastUntil = 0,
    dispatchUntil = 0,
    newMarkUntil = 0,
    checkUntil = 0
  let look = 'auto',
    locking = false,
    drag = null,
    wasLocked = false,
    quiet = false,
    confirmReset = 0
  let status = 'suspended',
    volume = 0.74,
    sensitivity = 0.0041,
    muted = !!trip.muted
  let saveTime = 0,
    heldStill = 0,
    alertText = '',
    lastPose = '',
    peak = 0,
    checkActive = false
  let reading = null,
    dwell = 0,
    lastTap = '',
    heardAt = 0
  const hasCall = () => !!(s.heard & (1 << s.mark))
  const progress = () => checkpoint({ ...s, clock: 0 })
  const landing = () => ['stamp', 'pier'].includes(s.phase)
  const report = (msg, seconds = 3.7) => {
    write('notice', msg)
    toastUntil = elapsed + seconds
  }
  const save = () => {
    if (!started || disposed) return
    const firstProblem = storage && !stale
    const data = checkpoint(s)
    try {
      // A second tab might have sailed farther while this one was paused.
      if (localStorage.getItem(key) !== expected) stale = true
      if (!stale) {
        if (data !== expected) localStorage.setItem(key, data)
        expected = data
        storage = true
      }
    } catch {
      storage = false
    }
    saveTime = elapsed
    alertText = progress()
    const message = stale
      ? 'Newer progress in another tab. Reopen the crossing to use it. This tab will not overwrite it.'
      : storage
        ? 'Checkpoint saved in this browser. Your regular trip book stays where you left it.'
        : 'Local saving is unavailable. Keep this window open to continue.'
    write('save', message)
    if (firstProblem && (!storage || stale)) report(message, 9)
  }
  const sound = makeAudio((mode) => {
    status = mode
    const fault = ['blocked', 'closed', 'suspended'].includes(status) && !muted
    $('soundState').classList.toggle('bad', fault)
    write(
      'soundState',
      muted ? 'Sound off' : status === 'running' ? 'Sound on' : fault ? 'Retry sound' : 'Audio'
    )
    write(
      'audioInfo',
      muted
        ? 'Muted. Every clue also has a visual cue.'
        : fault
          ? 'Sound didn’t start. Select Test sound to retry.'
          : status === 'running'
            ? 'Audio running. The test plays two bells and a short radio burst.'
            : 'Paused'
    )
  })
  const radio = makeRadio(ui, trip, {
    run: () => s,
    save,
    dispatch,
    beat: (beat) => sound.cue(beat),
    kept(item, img) {
      if (s.phase !== 'home') s.listened = true
      scene.pin(item, img)
      save()
    },
    volume: () => volume,
    muted: () => muted,
    releaseMix: () => audioState(),
  })
  function audioState() {
    sound.update({
      speed: Math.abs(s.speed) / 8.3,
      radio: radio.signal(),
      tune: strength(s),
      mill: 1 - distance(s, MILL) / 36,
      train: (1 - Math.abs(s.z - BRIDGE) / 47) * clamp(1 - Math.abs(trainX(s) - 15 - s.x) / 54, 0, 1),
      shore: 1 - Math.min(...LANDINGS.map((d) => distance(s, d))) / 41,
      duck: radio.playing(),
      volume,
    })
  }
  async function enableAudio(check = false) {
    muted = false
    if (volume <= 0) {
      volume = 0.74
      $('volume').value = 74
    }
    sound.mute(false)
    sound.pause(false)
    audioState()
    const ready = await sound.start()
    if (disposed || muted) return
    if (!ready) {
      report('Audio paused. Press M to retry.')
      return
    }
    write('mute', 'Mute')
    if (check) {
      peak = 0
      checkActive = true
      checkUntil = elapsed + 1.68
      if (sound.check()) {
        report('Sound check  ·  Two bells and a radio burst', 2.2)
        write('audioInfo', 'Playing two bells and a radio burst. Check the tab and output volume if quiet.')
      }
    }
  }
  function toggleMute() {
    if (radio.playing()) {
      radio.close()
      report('Recording stopped.')
      return
    }
    if (!muted && ['blocked', 'suspended', 'closed'].includes(status)) {
      enableAudio(true)
      return
    }
    if (!muted) {
      muted = true
      sound.mute(true)
      write('mute', 'Unmute')
      report('Sound off. All clues are visible.')
      write('audioInfo', 'Muted. Every clue also has a visual cue.')
    } else {
      enableAudio(true)
      write('mute', 'Mute')
    }
  }
  function dispatch() {
    const index = s.phase === 'home' ? 2 : ['sheet', 'cross', 'stamp', 'pier'].includes(s.phase) ? 1 : 0
    dispatchUntil = elapsed + 9
    write('cue', 'West Mill  ·  ' + lines[index])
    sound.cue('radio')
  }
  const distToLamp = () =>
    Math.hypot(
      wrap(pose.yaw - Math.atan2(-1.26 - pose.px, pose.pz + 0.14)),
      pose.pitch - Math.atan2(0.62, Math.hypot(pose.px + 1.26, pose.pz + 0.14))
    )
  function paper(yes) {
    pose.reading = yes
    show('hold', yes)
    if (yes) {
      $('mark').innerHTML = watermark(s.mark)
      write('edge', 'WEST MILL · RAG PAPER')
      pose.px = 0
      pose.pz = 2.27
      pose.yaw = 0
      pose.pitch = -0.08
      dispatchUntil = 0
      s.helm = false
      pulling = 0
      sound.cue('paper')
    }
  }
  function reveal(dt) {
    if (elapsed < newMarkUntil) {
      $('mark').style.opacity = '1'
      return
    }
    if (s.phase !== 'sheet') {
      paper(false)
      return
    }
    const gap = distToLamp()
    $('mark').style.opacity = String(clamp((0.32 - gap) * 4, 0, 1))
    $('paper').style.backgroundColor = 'rgba(255,220,154,' + clamp(0.95 - gap, 0.44, 0.91) + ')'
    pulling = gap < 0.215 ? pulling + dt : 0
    if (pulling < 0.43) return
    s.phase = 'cross'
    newMarkUntil = elapsed + 2.8
    write('edge', 'CALL  /  ' + calls[s.mark].toUpperCase())
    pointUntil = elapsed + 3
    sound.cue('bell')
    save()
  }
  function steering(yes) {
    paper(false)
    const fromDeck = pose.pz < -0.95
    Object.assign(pose, idlePose(), { pz: yes ? 2.11 : 2.45 })
    if (fromDeck) scene.cut()
    s.helm = yes
    s.turn = 0
    keys.clear()
    sound.cue('click')
    if (yes && s.phase === 'cross' && s.z > BRIDGE)
      report('Turn toward a shore call beyond the bridge. Use L to light the sign.')
  }
  function aim(yaw, pitch = FORWARD) {
    pose.yaw = wrap(yaw)
    pose.pitch = pitch
    pose.moving = true
  }
  function destination() {
    if (s.phase === 'mill') return MILL
    if (s.phase === 'cross') {
      if (s.z > BRIDGE + 2) return { x: s.x < 0 ? -23 : 23, z: BRIDGE - 11 }
      if (s.seen & (1 << s.mark)) return LANDINGS[s.mark]
      if (s.seen) return LANDINGS[1 - (s.seen === 1 ? 0 : 1)]
      return { x: 0, z: -202 }
    }
    return null
  }
  function faceDestination() {
    const dest = destination()
    if (!dest) {
      aim(0)
      return
    }
    if (!s.helm) steering(true)
    const a = bearing(s, dest)
    if (Math.abs(s.speed) < 0.6) {
      s.head = a
      s.turn = 0
      aim(0)
      report('Helm turned ' + direction(a) + '. W powers ahead.')
    } else {
      aim(a - s.head)
      report('Looking ' + direction(a) + '. Brake first to turn the boat with the chart.')
    }
  }
  function hint() {
    pointUntil = elapsed + 4.5
    if (s.phase !== 'home') s.helped = true
    if (pose.reading) {
      aim(-0.48, 0.18)
      return
    }
    if (s.phase === 'stamp') {
      showStamp()
      return
    }
    if (s.phase === 'pier') {
      if (pose.pz > -4.2) pose.px = 0
      aim(0, pose.pz > -10.22 ? -0.27 : 0)
      report(
        pose.pz > -10.22
          ? 'Walk forward along the planks.'
          : 'Side-step to choose a pane. E hangs your lantern.'
      )
      return
    }
    if (pose.pz < -0.95 && trip.focus && !s.chart && s.phase !== 'home') {
      aim((trip.focus.az * Math.PI) / 180 - s.head, (trip.focus.alt * Math.PI) / 180)
      return
    }
    if (s.phase === 'call') {
      aim(-0.46, -0.19)
      report(name + ' puts a paw beside the radio. Press R to tune in.')
      return
    }
    if (s.phase === 'sheet') {
      paper(true)
      return
    }
    if (s.phase === 'home') {
      readNote()
      return
    }
    const dest = destination()
    if (!dest) return
    const angle = bearing(s, dest)
    if (s.phase === 'cross' && s.z <= BRIDGE - 3 && !(s.seen & (1 << s.mark))) {
      if (!s.helm) steering(true)
      s.light = true
      const next = s.heard & (1 << s.mark) ? s.mark : s.heard === 1 ? 1 : s.heard === 2 ? 0 : s.x < 0 ? 0 : 1
      const a = bearing(s, { x: LANDINGS[next].x, z: -217 }) - s.head
      aim(a)
      report(name + ' turns toward the shore call. Listen for the name.', 4.1)
    } else {
      aim(angle - s.head)
      report(name + ' looks ' + lateral(angle - s.head) + ' of the bow. F looks forward again.', 5.5)
    }
  }
  const locked = () => document.pointerLockElement === host || shadow.pointerLockElement === canvas
  function release() {
    if (locked()) document.exitPointerLock()
  }
  function grab() {
    if (mask || look !== 'auto' || touch || locked() || locking || disposed) return
    if (!canvas.requestPointerLock) {
      look = 'window'
      return
    }
    locking = true
    try {
      canvas.requestPointerLock()?.catch(fallback)
    } catch {
      fallback()
    }
  }
  function fallback() {
    locking = false
    if (disposed || mask || locked()) return
    look = 'window'
    report('Move your mouse to look. Arrow keys work too. Esc opens the menu.')
  }
  listen(document, 'pointerlockchange', () => {
    locking = false
    const current = locked()
    if (current && (mask || look !== 'auto')) {
      release()
      return
    }
    if (wasLocked && !current && !mask && look === 'auto' && !disposed) open('settings')
    wasLocked = current
  })
  listen(document, 'pointerlockerror', fallback)
  function lookBy(x, y) {
    pose.yaw = wrap(pose.yaw + x * sensitivity)
    pose.pitch = clamp(pose.pitch - y * sensitivity, -1.32, 1.44)
    yawTime = elapsed + 0.15
  }
  listen(document, 'mousemove', (e) => {
    if (mask || touch || look === 'free') return
    if (locked() || e.composedPath().includes(canvas)) {
      if (Math.abs(e.movementX) < 230 && Math.abs(e.movementY) < 230) lookBy(e.movementX, e.movementY)
    }
  })
  listen(canvas, 'pointerdown', (e) => {
    if (mask) return
    if (e.pointerType === 'touch') {
      canvas.setPointerCapture(e.pointerId)
      drag = e
    } else if (!locked() && look !== 'free') {
      look = 'auto'
      grab()
    }
  })
  listen(canvas, 'pointermove', (e) => {
    if (!mask && drag && drag.pointerId === e.pointerId) {
      lookBy(e.clientX - drag.clientX, e.clientY - drag.clientY)
      drag = e
    }
  })
  listen(canvas, 'lostpointercapture', () => (drag = null))
  function open(next) {
    if (disposed) return
    const prior = mask
    if ((prior === 'radio' || next === 'radio') && pose.pz < -0.95) scene.cut()
    if (prior === 'radio' && next !== 'radio') radio.close(!next)
    else if (next && radio.playing()) radio.close()
    mask = next
    keys.clear()
    drag = null
    confirmReset = 0
    show('start', mask === 'start')
    show('hud', !mask)
    show('overlay', !!mask && mask !== 'start')
    $('overlay').dataset.open = next
    for (const id of ['radio', 'settings', 'note', 'chart']) show(id, mask === id)
    if (mask) {
      release()
      if (started) save()
      if (mask === 'settings') {
        write('pausedTag', trip.city + ' · The Last Sheet')
        write('current', $('goal').textContent + ' ' + $('tip').textContent)
        write('reset', 'Restart crossing')
        write('mute', muted ? 'Unmute' : 'Mute')
        write('exit', trip.leave ? 'Back to book' : 'Title screen')
        write('free', look === 'free' ? 'Mouse look' : 'Free cursor')
        if (!muted && elapsed >= checkUntil) sound.pause(true)
        $('resume').focus({ preventScroll: true })
      } else if (mask === 'radio') {
        radio.open()
        $('leaveRadio').focus({ preventScroll: true })
      } else if (mask === 'chart') {
        presentChart()
        $('mapBack').focus({ preventScroll: true })
      } else if (mask === 'note') $('stay').focus({ preventScroll: true })
    } else {
      canvas.focus({ preventScroll: true })
      if (!muted) sound.pause(false)
      grab()
    }
    stamp = performance.now()
  }
  function board(loud) {
    if (!started) {
      const latest = readSlot()
      if (latest) s = latest
    }
    started = true
    muted = !loud
    if (loud) enableAudio(true)
    else sound.mute(true)
    if (s.phase === 'home') {
      pose = idlePose()
      readNote()
      return
    }
    pose = idlePose()
    paper(false)
    if (['mill', 'cross'].includes(s.phase)) steering(true)
    if (s.phase === 'stamp') showStamp()
    if (s.phase === 'pier') showRamp()
    open('')
    save()
  }
  function newRun(another) {
    s = makeRun(another ? !s.mark : !!s.mark)
    reading = null
    dwell = heardAt = 0
    lastTap = ''
    scene.pin(null)
    pose = idlePose()
    dispatchUntil = toastUntil = petUntil = pointUntil = newMarkUntil = 0
    paper(false)
    board(!muted)
  }
  function exit() {
    save()
    if (trip.leave) {
      dispose()
      trip.leave()
      return
    }
    started = false
    state = readSlot() || s
    s = state
    stopPlay()
    open('start')
    intro()
  }
  function stopPlay() {
    keys.clear()
    radio.close()
    sound.pause(true)
    release()
  }
  function takeRadio() {
    if (radio.playing()) {
      radio.close()
      if (mask === 'radio') closeRadio()
      report('Recording stopped.')
      return
    }
    if (mask === 'radio') {
      closeRadio()
      return
    }
    if (mask || pose.reading) return
    sound.cue('click')
    open('radio')
  }
  function closeRadio() {
    dispatchUntil = 0
    if (!s.helm && s.phase === 'mill') steering(true)
    open('')
  }
  function readNote() {
    const page = letter(s, name, trip.focus?.name, trip.city)
    write('postmark', trip.city + ' · ' + trip.shortDate)
    write('noteTitle', 'For my captain')
    write('letter', page.body)
    write('print', page.sign)
    write('sign', page.cat)
    write('stamp', 'Delivered to ' + names[s.mark] + ' Landing  ·  ' + souvenirs().join('  ·  '))
    write('done', trip.leave ? 'Back to book' : 'Finish')
    sound.cue('paper')
    open('note')
  }
  function souvenirs() {
    return [
      s.phase === 'home' ? 'Paw print' : '',
      s.ticket ? 'Punched ticket' : '',
      s.shelter ? 'Red thread' : '',
      s.chart ? 'Sky sketch' : '',
      s.listened ? 'Receiver slip' : '',
    ].filter(Boolean)
  }
  function presentChart() {
    write('chartTag', trip.city + ' · ' + trip.shortDate)
    $('map').innerHTML = mapDrawing(s)
    write('mapGoal', $('goal').textContent)
    write('mapClue', $('tip').textContent)
    write(
      'things',
      souvenirs().length ? 'On board · ' + souvenirs().join(' · ') : 'Take your time. There is no deadline.'
    )
    write('skyInfo', skyCard(trip))
    show('sketch', s.chart && !!trip.focus)
    if (s.chart && trip.focus) $('sketch').innerHTML = skyDrawing(trip)
    show('face', !!destination() && !pose.reading)
    show('stars', !!trip.focus && !pose.reading && !landing() && s.phase !== 'home')
  }
  function showStamp() {
    steering(false)
    pose.px = 0.87
    pose.pz = 1.67
    aim(0.075, -0.36)
    pointUntil = dispatchUntil = toastUntil = 0
  }
  function showRamp() {
    steering(false)
    s.phase = 'pier'
    pose.pz = -2.38
    aim(0, -0.225)
    scene.cut()
    sound.cue('paper')
    save()
  }
  function interact() {
    if (mask === 'radio') {
      closeRadio()
      return
    }
    if (mask === 'chart' || mask === 'settings' || mask === 'note') {
      open('')
      return
    }
    if (mask) return
    if (pose.reading) {
      paper(false)
      return
    }
    if (s.phase === 'stamp') {
      showRamp()
      return
    }
    if (s.phase === 'pier') {
      if (!hang(s, pose.px, pose.pz)) {
        hint()
        return
      }
      dispatch()
      sound.cue('delivery')
      pose.px = 0
      pose.pz = -1.94
      pose.withCat = true
      aim(0, 0.025)
      scene.cut()
      keys.clear()
      save()
      return
    }
    if (s.phase === 'home' && pose.pz < -0.95) {
      readNote()
      return
    }
    if (s.helm) {
      const near = mooring(s)
      if (near) {
        if (Math.abs(s.speed) > 1.6) {
          report('Release W or hold Space to slow down.')
          return
        }
        const action = tie(s)
        if (action === 'dark' || action === 'silent') {
          const i = distance(s, LANDINGS[0]) < 12 ? 0 : 1
          s.light = true
          aim(bearing(s, { x: LANDINGS[i].x, z: -217 }) - s.head)
          return
        }
        if (action === 'other') {
          report('Try the other landing. You can turn in place.')
          return
        }
        if (!action) return
        steering(false)
        sound.cue('rope')
        if (action === 'delivery') showStamp()
        else if (action === 'mill') {
          dispatch()
          pointUntil = elapsed + 4
        } else {
          sound.cue('paper')
          report(name + ' frees a length of red thread from the mooring post.', 5)
        }
        save()
        return
      }
      steering(false)
      save()
      return
    }
    if (pose.pz < -0.95) {
      toDeck()
      return
    }
    if (atCat()) {
      pet()
      return
    }
    if (atRadio() || s.phase === 'call') {
      takeRadio()
      return
    }
    if (s.phase === 'sheet') {
      paper(true)
      return
    }
    if (s.phase === 'home') {
      readNote()
      return
    }
    steering(true)
  }
  function atCat() {
    return !s.helm && pose.px > 0.62 && pose.pz > 0 && pose.pz < 2.32 && pose.px < 1.86
  }
  function atRadio() {
    return !s.helm && pose.px < -0.62 && pose.pz > 0 && pose.pz < 2.32 && pose.px > -1.86
  }
  function pet() {
    if (s.helm || pose.reading || mask) return
    if (s.phase !== 'home') s.pet = true
    petUntil = elapsed + 3.9
    pose.px = 1.07
    pose.pz = 1.61
    aim(0.038, -0.28)
    sound.cue('purr')
    report(name + ' leans into your hand.', 2.6)
    save()
  }

  function intro() {
    const resumed = !!state
    write('introDate', trip.shortDate + '  /  NIGHT MAIL Nº 01')
    write('city', trip.city)
    write(
      'intro',
      resumed
        ? s.phase === 'home'
          ? 'A letter from ' + name + ' is waiting under the lamp.'
          : 'Moth is right where you left her. ' + name + ' kept watch.'
        : 'The last sheet of lantern paper is waiting at the mill. You and ' +
            name +
            ' have a station to light. Start with the cabin radio.'
    )
    write(
      'board',
      s.phase === 'home' ? 'Read with sound' : resumed ? 'Continue with sound' : 'Board with sound'
    )
    write(
      'resumeInfo',
      storage
        ? resumed
          ? 'Saved here · The book is unchanged.'
          : 'Progress saves on this device.'
        : 'Keep the game open. Local saves are unavailable.'
    )
    write(
      'mouseHint',
      touch
        ? 'Swipe to look  ·  Use the arrows to move'
        : 'Move mouse to look  ·  Esc releases it  ·  WASD to move  ·  E to interact'
    )
    write(
      'controls',
      touch
        ? 'Swipe to look around. Use the arrows to move or steer. Tap Help to ask ' + name + '.'
        : 'Move the mouse to look. F faces forward. Arrow keys look too. WASD walks or steers. E interacts. H switches the helm. Space brakes. R opens the radio. L sweeps the searchlight. C opens the chart. G asks ' +
            name +
            '. B steps onto the bow or back inside. P pauses. M checks audio.'
    )
    show('back', !!trip.leave)
  }
  function toDeck(stars = false) {
    if (pose.reading || landing()) return
    const deck = pose.pz > -0.95 || stars
    steering(false)
    if (!deck) return
    pose.pz = -2.12
    pose.withCat = true
    aim(-0.17, -0.18)
    pose.px = 0
    pose.bob = 0
    scene.cut()
    if (stars && trip.focus)
      aim(
        (trip.focus.az * Math.PI) / 180 - s.head - 0.3,
        Math.min(1.25, (trip.focus.alt * Math.PI) / 180 - 0.13)
      )
    report(
      'B returns to the cabin. ' +
        (trip.focus && !s.chart ? 'Look for ' + trip.focus.name + ' or ask ' + name + ' with G.' : ''),
      4
    )
  }
  function toggleLight() {
    s.light = !s.light
    sound.cue('click')
    report(s.light ? 'Searchlight on. Move the mouse to sweep.' : 'Searchlight off.', 1.8)
  }
  function helm() {
    if (mask || !['mill', 'cross'].includes(s.phase)) return
    steering(!s.helm)
  }
  function updatePanel() {
    const place = mooring(s)
    const speed = Math.abs(s.speed)
    let goal, tip, prompt
    if (s.phase === 'call') {
      goal = 'Answer the cabin radio'
      tip = 'The wooden set is on the left. Find the mill’s signal.'
      prompt = 'Tune in'
    } else if (s.phase === 'mill') {
      goal = 'Pick up the last sheet at West Mill'
      const angle = bearing(s, MILL)
      tip =
        'Find the waterwheel on the west bank  ·  ' +
        Math.round(distance(s, MILL)) +
        ' m  ·  ' +
        lateral(angle - s.head)
    } else if (s.phase === 'sheet') {
      goal = pose.reading ? 'Find the watermark' : 'Read the blank sheet'
      tip = pose.reading
        ? touch
          ? 'Swipe to look up and left toward the lantern.'
          : 'Look up and left. Hold the paper in front of the hanging lamp. G can help.'
        : 'The mill sent a blank sheet. Hold it up to the hanging cabin lamp.'
      prompt = pose.reading ? 'Lower the sheet' : 'Lift the paper'
    } else if (s.phase === 'cross') {
      if (s.z > BRIDGE - 3) {
        goal = 'Carry the paper past the railway'
        tip =
          'Take the left arch or visit the shed on the right. ' +
          names[s.mark] +
          ' calls ' +
          calls[s.mark] +
          '. R replays the rhythm.'
        if (Math.abs(s.z - BRIDGE) < 23 && !s.ticket)
          tip = 'Take either arch. If you like, idle here while a train goes by.'
      } else {
        goal = hasCall() ? 'Light the ' + names[s.mark] + ' sign' : 'Find the ' + names[s.mark] + ' call'
        tip = hasCall()
          ? s.light
            ? 'Look along the bank to sweep the beam.'
            : 'L switches on the searchlight. Aim it where the call came from.'
          : 'Turn to listen for ' + calls[s.mark] + '. Hold the strongest signal. R replays the call.'
        if (hasCall() && !s.helm && !s.light)
          tip = 'Return to the wheel. Turn on the light with L to read the station sign.'
        if (s.seen & (1 << s.mark)) {
          const a = bearing(s, LANDINGS[s.mark])
          goal = 'Deliver the lantern paper'
          tip =
            'Approach the ' +
            names[s.mark].toLowerCase() +
            ' sign  ·  ' +
            Math.round(distance(s, LANDINGS[s.mark])) +
            ' m  ·  ' +
            lateral(a - s.head)
        }
      }
      if (pose.reading) {
        goal = names[s.mark] + ' Landing'
        tip = 'The address comes through in the light.'
        prompt = 'Lower the sheet'
      }
    } else if (s.phase === 'stamp') {
      goal = 'One last paw print'
      tip = name + ' signed the lantern paper. Carry it ashore and choose a window to light.'
      prompt = 'Take the lantern to the bow'
    } else if (s.phase === 'pier') {
      const far = pose.pz >= -10.22
      goal = far ? 'Walk down the gangplank' : 'Choose a waiting room window'
      tip = far
        ? touch
          ? 'Walk ahead across the wooden ramp.'
          : 'W walks forward. Cross the wooden ramp to the waiting room. F faces the pier.'
        : touch
          ? 'Step along the dock. The warm pane is yours.'
          : 'A and D move along the dock. The warm pane is yours.'
      prompt = far ? '' : 'Hang the lantern here'
    } else {
      goal = 'The waiting room is alight'
      tip = 'A new paw print is drying on the mail. Stay as long as you like.'
      prompt = 'Read ' + name + '’s note'
    }
    if (s.helm) {
      prompt = touch ? 'Leave helm' : ''
      if (s.contact) tip = 'Shallow water. Reverse with S or turn with A / D. For help, stop and use Chart.'
      if (place === 'other') {
        goal = 'The mark is different here'
        tip = 'Turn across the river toward the other station.'
      } else if (place === 'dark' || place === 'silent') {
        tip = 'Close to a dark station. Slow down to listen and light its sign.'
        if (speed <= 1.6) prompt = 'Check this station'
      } else if (place) {
        const title =
          place === 'mill' ? 'West Mill' : place === 'shed' ? 'Boat shed' : names[s.mark] + ' Landing'
        if (speed > 1.6) {
          tip = 'Coast into ' + title + '. Let go of the throttle or brake.'
        } else {
          tip = 'Within reach of ' + title + '.'
          prompt =
            place === 'mill'
              ? 'Moor to collect the sheet'
              : place === 'shed'
                ? 'Explore the shed'
                : 'Moor at ' + names[s.mark] + ' Landing'
        }
      }
    } else if (!pose.reading && !landing()) {
      if (atCat()) prompt = 'Pet ' + name
      else if (atRadio()) prompt = 'Cabin radio'
      else if (['cross', 'mill'].includes(s.phase)) prompt = 'Take the helm'
    }
    if (!s.helm && pose.pz < -0.95 && !pose.reading && !landing() && s.phase !== 'home') {
      goal = pose.withCat ? 'On the bow with ' + name : 'On the bow'
      const star = trip.focus
      tip =
        star && !s.chart
          ? (pose.withCat ? name + ' is looking toward ' : 'Look for ') +
            star.name +
            '  ·  ' +
            lateral((star.az * Math.PI) / 180 - s.head - pose.yaw) +
            '  ·  ' +
            Math.round(star.alt) +
            '° up.'
          : 'Take it in. B brings you back inside.'
      prompt = 'Return to the cabin'
    }
    write('goal', goal)
    write('tip', tip)
    write('prompt', (touch ? '' : 'E  ·  ') + prompt)
    show('prompt', !!prompt)
    write(
      'sceneName',
      trip.city +
        '   /   ' +
        (s.helm
          ? 'At the helm'
          : pose.reading
            ? 'Mill paper'
            : s.phase === 'pier'
              ? 'Ashore'
              : pose.pz < -0.95
                ? 'On deck'
                : 'Aboard Moth')
    )
    write(
      'status',
      s.helm
        ? (s.speed * 1.944).toFixed(1) +
            ' kn  ·  ' +
            direction(s.head) +
            '  /  ' +
            ((degrees(s.head) + 360) % 360) +
            '°' +
            (s.light ? '  ·  LIT' : '')
        : s.phase === 'home'
          ? 'Mail delivered'
          : s.phase === 'cross'
            ? names[s.mark] + '  ·  ' + direction(s.head + pose.yaw)
            : trip.shortDate
    )
    const controls = s.phase === 'pier' ? 'pier' : pose.reading ? 'paper' : s.helm ? 'helm' : 'foot'
    if (lastPose !== controls) {
      lastPose = controls
      $('keys').innerHTML =
        controls === 'pier'
          ? '<kbd>WASD</kbd> Walk   <kbd>F</kbd> Face windows   <kbd>G</kbd> Help'
          : controls === 'helm'
            ? '<kbd>W</kbd> Power   <kbd>A D</kbd> Turn   <kbd>S</kbd> Reverse   <kbd>Space</kbd> Brake   <kbd>H</kbd> Leave helm   <kbd>F</kbd> Forward   <kbd>G</kbd> Help'
            : controls === 'paper'
              ? '<kbd>Mouse / arrows</kbd> Look    <kbd>G</kbd> Ask for help'
              : '<kbd>WASD</kbd> Walk   <kbd>R</kbd> Radio   <kbd>H</kbd> Helm   <kbd>F</kbd> Forward   <kbd>G</kbd> Help   <kbd>Esc</kbd> Menu'
    }
    const original = radio.nowPlaying()
    show('original', !!original)
    if (original)
      write('original', 'Saved forecast · ' + original.band + ' · ' + original.time + ' · R stops playback')
    write('air', original ? 'Stop clip' : 'Radio')
    if (original) write('soundState', 'Clip only')
    else if ($('soundState').textContent === 'Clip only')
      write('soundState', muted ? 'Sound off' : status === 'running' ? 'Sound on' : 'Retry sound')
    show('bow', !pose.reading && !landing())
    write('bow', pose.pz < -0.95 ? 'B · Cabin' : 'B · Deck')
    show('lamp', s.helm)
    write('lamp', s.light ? 'L · Beam on' : 'L · Light')
    show('notice', elapsed < toastUntil && !original)
    show('cue', elapsed < dispatchUntil && !pose.reading && !original)
    show('reticle', look !== 'free' && !pose.reading)
  }
  function move(dt, fwd, right) {
    const px = pose.px,
      pz = pose.pz
    const pace = (dt * 2.04) / Math.max(1, Math.hypot(fwd, right))
    const dx = (right * Math.cos(pose.yaw) + fwd * Math.sin(pose.yaw)) * pace
    const dz = (right * Math.sin(pose.yaw) - fwd * Math.cos(pose.yaw)) * pace
    const allowed = s.phase === 'pier' ? onPier : insideCabin
    if (allowed(px + dx, pz)) pose.px += dx
    if (allowed(pose.px, pz + dz)) pose.pz += dz
    if (pose.pz >= -0.95) pose.withCat = false
    const walk = Math.hypot(pose.px - px, pose.pz - pz)
    stepTime += walk
    pose.bob = walk ? Math.sin(stepTime * 9) * 0.021 : 0
    if (stepTime > 0.78) {
      stepTime = 0
      sound.cue('step')
    }
  }
  function lookAtSky(dt) {
    const star = trip.focus
    if (
      !star ||
      s.chart ||
      s.phase === 'home' ||
      landing() ||
      s.helm ||
      pose.reading ||
      pose.pz > -0.95 ||
      star.alt < 0
    )
      return
    const yaw = wrap(pose.yaw + s.head - (star.az * Math.PI) / 180),
      pitch = pose.pitch - (star.alt * Math.PI) / 180
    if (Math.hypot(yaw, pitch) < 0.17) {
      heldStill += dt
      if (heldStill > 0.27) {
        s.chart = true
        report(star.name + '  ·  ' + trip.stamp + '  ·  Sky sketch kept.', 6)
        sound.cue('paper')
        save()
      }
    } else heldStill = 0
  }
  const down = (k) => +keys.has(k)
  function listenToShore(dt) {
    const last = reading
    reading = aerial(s, pose.yaw)
    const active = !!reading && !(s.seen & (1 << s.mark)) && s.helm
    show('finder', active)
    pose.ping = false
    if (!active) {
      dwell = 0
      lastTap = ''
      return
    }
    const { i, framed, heard, gap, power } = reading
    const beat = tap(s, i)
    const incoming = beat && power > 0.055
    pose.ping = !!incoming
    if (incoming && !lastTap) sound.cue(beat, 0.84 * power, clamp(gap * 2.8, -0.94, 0.94))
    lastTap = incoming
    dwell = framed && last?.i === i ? dwell + dt : 0
    if (!heard && dwell > 0.67) {
      s.heard |= 1 << i
      heardAt = elapsed
      report(
        names[i] +
          ' calling Moth. ' +
          (s.mark === i
            ? 'Your first mate can see our dock from there. Bring the light home.'
            : 'We’re all right. It’s the station across the water.'),
        5
      )
      sound.cue('radio')
      pointUntil = elapsed + 3
      save()
    }
    let title = power > 0.03 ? (gap > 0 ? 'Turn right →' : '← Turn left') : 'Look along the shore'
    if (framed) title = heard ? names[i] + ' · ' + calls[i] : 'Hold here…'
    write('finderText', 'Radio  /  ' + title)
    $('pilot').classList.toggle('ping', !!incoming)
    $('finder').classList.toggle('above', !!mooring(s) || touch)
    $('needle').style.width = Math.round(power * 100) + '%'
  }
  function simulate(dt) {
    const power = down('w') - down('s'),
      turn = down('d') - down('a')
    if (mask === 'radio') radio.update(dt, turn + down('arrowright') - down('arrowleft'))
    if (!mask) {
      const h = down('arrowright') - down('arrowleft'),
        v = down('arrowup') - down('arrowdown')
      if (h || v) lookBy((dt * 1.12 * h) / sensitivity, (-dt * 0.9 * v) / sensitivity)
      if (pose.reading) reveal(dt)
      else if (!s.helm && s.phase !== 'stamp') move(dt, power, turn)
      lookAtSky(dt)
      const events = tick(s, dt, power, turn, keys.has(' '))
      for (const ev of events) {
        if (ev === 'ticket') {
          sound.cue('whistle')
          report(name + ' caught a punched train ticket on the breeze.', 5)
          save()
        }
        if (ev === 'hull') sound.cue('hull')
      }
      listenToShore(dt)
      if (s.helm && investigate(s, pose.yaw)) {
        if (elapsed - heardAt > 2.5)
          report(
            'In the beam  ·  ' +
              (s.seen === 3 ? 'Both signs are on the chart' : names[s.seen === 1 ? 0 : 1] + ' Landing'),
            3.1
          )
        sound.cue('bell')
        save()
      }
      if (elapsed - saveTime > 3) {
        if (progress() !== alertText) save()
        else saveTime = elapsed
      }
      updatePanel()
    }
    if (mask === 'radio' || !mask || elapsed < checkUntil) audioState()
  }
  function draw(now) {
    if (disposed) return
    frame = requestAnimationFrame(draw)
    if (document.hidden) return
    const dt = clamp((now - stamp) / 1000, 0, 0.1)
    stamp = now
    elapsed += dt
    if (checkActive) {
      peak = Math.max(peak, sound.level())
      if (elapsed > checkUntil) {
        checkActive = false
        write(
          'measured',
          peak > 0.001
            ? 'Last check · Game output detected (' + Math.round(20 * Math.log10(peak)) + ' dBFS peak).'
            : 'No output detected. Try Test sound with the volume turned up.'
        )
      }
    }
    if (mask === 'settings' || mask === 'chart' || mask === 'note') {
      if (elapsed > checkUntil && status === 'running' && mask === 'settings') sound.pause(true)
      return
    }
    if (mask !== 'start') simulate(dt)
    else age += dt
    const base = mask === 'start' ? { ...s, clock: age } : s
    const body =
      mask === 'start'
        ? { ...idlePose(), px: -0.17, pz: 2.62, yaw: -0.05 }
        : mask === 'radio'
          ? { ...pose, px: -0.79, pz: 1.55, yaw: 0.045, pitch: -0.28, radio: true }
          : pose
    body.incoming = elapsed < dispatchUntil
    body.moving = yawTime > elapsed || Math.abs(s.turn) > 0.01 || mask === 'radio'
    body.mode =
      s.phase === 'stamp'
        ? 'deliver'
        : petUntil > elapsed
          ? 'pet'
          : mask === 'radio' || body.incoming || radio.playing()
            ? 'listen'
            : pointUntil > elapsed
              ? 'point'
              : Math.abs(s.z - BRIDGE) < 26
                ? 'watch'
                : s.phase === 'home'
                  ? 'nap'
                  : s.phase === 'call' && mask !== 'start'
                    ? 'point'
                    : 'idle'
    scene.render(base, body, dt)
  }
  function keydown(e) {
    if (disposed || e.ctrlKey || e.metaKey || e.altKey) return
    const k = e.key.toLowerCase()
    if (k === 'tab') return
    if (e.code === 'Space' && mask && e.composedPath()[0]?.tagName === 'BUTTON') return
    if (k === 'enter' && mask && e.composedPath()[0]?.tagName === 'BUTTON') return
    if (
      ![
        'w',
        'a',
        's',
        'd',
        ' ',
        'e',
        'r',
        'm',
        'p',
        'f',
        'h',
        'c',
        'g',
        'l',
        'b',
        'escape',
        'enter',
        'arrowleft',
        'arrowright',
        'arrowup',
        'arrowdown',
      ].includes(k)
    )
      return
    if (mask === 'settings' && k.startsWith('arrow')) return
    e.stopImmediatePropagation()
    e.preventDefault()
    keys.add(k)
    if (e.repeat) return
    if (mask === 'start') {
      if (k === 'enter' || k === 'e') board(!muted)
      else if (k === 'escape' && trip.leave) exit()
      return
    }
    if (k === 'escape' || k === 'p') {
      if (mask === 'radio') closeRadio()
      else if (mask) open('')
      else open('settings')
      return
    }
    if (k === 'm') {
      if (radio.playing()) {
        radio.close()
        if (mask === 'radio') radio.open()
      }
      enableAudio(true)
      return
    }
    if (k === 'e' || k === 'enter') {
      interact()
      return
    }
    if (k === 'r') {
      if (!mask || mask === 'radio') takeRadio()
      return
    }
    if (k === 'c') {
      if (!mask) open('chart')
      else if (mask === 'chart') open('')
      return
    }
    if (mask) return
    if (k === 'f') aim(0)
    if (k === 'g') hint()
    if (k === 'l' && s.helm) toggleLight()
    if (k === 'h') helm()
    if (k === 'b') toDeck()
  }
  listen(window, 'keydown', keydown, { capture: true })
  listen(window, 'keyup', (e) => keys.delete(e.key.toLowerCase()), { capture: true })
  for (const b of shadow.querySelectorAll('[data-move]')) {
    b.onpointerdown = (e) => {
      b.setPointerCapture(e.pointerId)
      keys.add(b.dataset.move)
    }
    b.onlostpointercapture = b.onpointercancel = b.onpointerup = () => keys.delete(b.dataset.move)
  }
  function blur() {
    keys.clear()
    drag = null
    if (started && !disposed && (!mask || mask === 'radio')) open('settings')
  }
  listen(window, 'blur', blur)
  listen(document, 'visibilitychange', () => {
    if (document.hidden) {
      blur()
      if (mask === 'radio') open('settings')
      save()
    }
  })
  listen(window, 'pagehide', save)
  $('volume').oninput = () => {
    volume = +$('volume').value / 100
    audioState()
    if (volume <= 0) {
      muted = true
      sound.mute(true)
      write('mute', 'Unmute')
    } else if (muted) enableAudio(true)
  }
  $('sensitivity').oninput = () => {
    sensitivity = +$('sensitivity').value * 0.000045
  }
  $('mute').onclick = toggleMute
  $('test').onclick = () => enableAudio(true)
  $('soundState').onclick = toggleMute
  $('back').onclick = exit
  $('board').onclick = () => board(true)
  $('silent').onclick = () => board(false)
  $('pause').onclick = () => open('settings')
  $('lamp').onclick = toggleLight
  $('bow').onclick = () => toDeck()
  $('stars').onclick = () => {
    open('')
    toDeck(true)
  }
  $('resume').onclick = () => open('')
  $('free').onclick = () => {
    look = look === 'free' ? 'auto' : 'free'
    open('')
  }
  $('reset').onclick = () => {
    if (confirmReset > elapsed) {
      newRun(false)
      return
    }
    confirmReset = elapsed + 5
    write('reset', 'Restart this crossing?')
  }
  $('exit').onclick = exit
  $('mapBack').onclick = () => open('')
  $('face').onclick = () => {
    open('')
    faceDestination()
  }
  $('chartBtn').onclick = () => open('chart')
  $('air').onclick = takeRadio
  $('leaveRadio').onclick = closeRadio
  $('prompt').onclick = interact
  $('hintBtn').onclick = hint
  $('stay').onclick = () => {
    dispatchUntil = 0
    open('')
  }
  $('again').onclick = () => newRun(true)
  $('done').onclick = exit
  function dispose() {
    if (disposed) return
    if (started && progress() !== alertText) save()
    disposed = true
    scope.abort()
    cancelAnimationFrame(frame)
    release()
    radio.close()
    sound.dispose()
    scene?.dispose()
  }
  let scene
  try {
    scene = makeScene(T, canvas, trip, reduce)
    intro()
    draw(performance.now())
  } catch (e) {
    dispose()
    throw e
  }
  return { dispose, pause: blur }
}
