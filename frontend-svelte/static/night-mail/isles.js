import { clamp } from './ink.js'
import { driftView, renderer } from './scene.js'
import { floatLights, pickups, sendLight } from './channel.js'
import { bonus, stamp, postcard } from './post.js'
import { soundtrack } from './sound.js'
import { advance, bearing, checkpoint, choose, count, dock, duration, letters, lights, next, progress, tally, voyage } from './voyage.js'

// The desk and the original voyage have separate menus and key bindings.
// The portable edition can set this page aside without losing its boat.
export function lanternIsles(storage) {
  const page = document.body
  const active = () => document.body === page
  const items = new Map(Array.from(page.querySelectorAll('[id]'), node => [node.id, node]))
  /** @template {HTMLElement} T
   * @param {string} id
   * @param {new () => T} [type]
   */
  function el(id, type) {
    const node = items.get(id)
    if (!(node instanceof HTMLElement) || (type && !(node instanceof type))) {
      throw new Error('Missing game control ' + id)
    }
    return /** @type {T} */ (node)
  }
  function part(parent, selector) {
    const item = parent.querySelector(selector)
    if (!item) throw new Error('Missing ' + selector)
    return item
  }
  const view = el('view', HTMLCanvasElement)
  const guide = el('guide', HTMLDialogElement)
  const log = el('log', HTMLDialogElement)
  let scene
  const sound = soundtrack(el('score', HTMLAudioElement), () => {
    soundLabel()
    notify('The soundtrack couldn’t start. You can still sail in silence.')
  })

  function load() {
    try { return storage.read() }
    catch { return null }
  }
  const saved = load()
  let run = voyage(saved)
  let collection = checkpoint(run.log, [], saved).collection
  let selected = 0
  let print
  const tuck = el('tuck')
  function hasBonus() {
    return collection.length === letters.length && collection.every(mask => count(mask) === lights.length)
  }
  const subject = id => letters[id] ?? bonus
  let reminder
  let messageTimer
  let time = 0
  let drift = 0
  let lastFrame
  let animation
  let quality = 1
  let slowFrames = 0
  let heldPointer
  let bursts = []
  const lanterns = []
  const keys = new Set()
  const still = el('still', HTMLInputElement)
  const assist = el('assist', HTMLInputElement)
  still.checked = window.matchMedia('(prefers-reduced-motion: reduce)').matches

  function notify(message) {
    const box = el('message')
    box.hidden = false
    box.textContent = message
    clearTimeout(messageTimer)
    messageTimer = setTimeout(() => { box.hidden = true }, 4000)
  }

  function save(restart = false) {
    const book = checkpoint(run.log, collection, load(), restart)
    collection = book.collection
    try {
      storage.keep(book)
    } catch {
      part(page, '.save-note').textContent = 'Browser storage unavailable. This trip lasts until you leave the page.'
      if (!reminder) notify('Postbook available for this visit only.')
      reminder = true
    }
  }

  function soundLabel() {
    const on = sound.enabled
    el('sound').setAttribute('aria-pressed', String(on))
    part(el('sound'), 'use').setAttribute('href', on ? '#audible' : '#muted')
    part(el('sound'), 'span').textContent = on ? 'Sound on' : 'Sound off'
  }

  function stars() {
    const target = el('star-count')
    const n = count(run.mask)
    target.setAttribute('aria-label', n + ' of ' + lights.length + ' stars')
    Array.from(target.children).forEach((icon, i) => icon.classList.toggle('lit', i < n))
    el('status').textContent = n + ' of ' + lights.length + ' stars on this crossing'
  }
  for (const _ of lights) el('star-count').append(part(el('moored'), 'svg').cloneNode(true))

  function address(letter) {
    el('envelope').textContent = 'Letter 0' + (run.leg + 1) + ' / 05'
    el('destination').textContent = letter.port
    el('ink').textContent = letter.text
    el('signature').textContent = '— ' + letter.sign
    if (scene) stamp(el('seal', HTMLCanvasElement), run.leg)
    el('hint').textContent = 'Who should get this letter?'
    const neighbours = letter.people.map((name, i) => {
      const b = document.createElement('button')
      b.textContent = name
      b.onclick = () => {
        choose(run, i)
        if (run.phase === 'reply') {
          sound.cue('stamp')
          save()
          show()
        } else {
          b.disabled = true
          el('hint').textContent = letter.hints[i]
          neighbours.slice(i + 1).concat(neighbours).find(button => !button.disabled)?.focus()
          sound.cue('paper')
        }
      }
      return b
    })
    el('people').replaceChildren(...neighbours)
  }

  function fold(open) {
    const name = run.phase
    const reading = name === 'letter' || name === 'reply'
    tuck.hidden = !reading || !scene
    if (!reading) return
    el(name).hidden = !open
    part(tuck, 'use').setAttribute('href', open ? '#eye' : '#post')
    part(tuck, 'span').textContent = open ? 'Look around' : name === 'letter' ? 'Read letter' : 'Read reply'
  }
  tuck.onclick = () => {
    const opening = el(run.phase).hidden
    fold(opening)
    if (opening) el(run.phase === 'letter' ? 'destination' : 'addressed').focus({ preventScroll: true })
  }

  function show() {
    const { phase, leg } = run
    const letter = letters[leg]
    const crossing = phase === 'sail'
    const drifting = phase === 'drift'
    page.dataset.phase = phase
    el('stop').hidden = phase === 'cover'
    el('album').hidden = !collection.length || drifting
    el('moored').hidden = phase !== 'cover'
    el('drift-tools').hidden = !drifting
    el('instructions').hidden = drifting
    el('drift-guide').hidden = !drifting
    if (!drifting) lanterns.length = 0
    for (const id of ['cover', 'letter', 'reply', 'finish']) el(id).hidden = phase !== id
    fold(true)
    el('sailing').hidden = !crossing
    el('status').textContent = ''
    heldPointer = undefined
    sound.setCruising(crossing || drifting)
    keys.clear()
    bursts = []
    if (phase === 'cover') {
      if (run.log.dock !== null || run.log.stamps.length) {
        const done = run.log.stamps.length === letters.length
        part(el('start', HTMLButtonElement), 'span').textContent = done ? 'Revisit' : 'Continue'
        el('pitch').textContent = done ? 'Five letters delivered. The kettle’s still warm.' :
          (run.log.dock === null ? 'Next stop, ' : 'A letter waits at ') + letters[run.log.stamps.length].port + '.'
      }
      el('start', HTMLButtonElement).disabled = false
    } else if (crossing) {
      el('lesson').hidden = leg !== 0 || assist.checked
      el('sequence').textContent = 'Crossing 0' + (leg + 1) + ' / 05'
      el('bound').textContent = 'To ' + letter.port
      el('bound').focus()
      stars()
    } else if (phase === 'letter') {
      address(letter)
      el('letter').scrollTop = 0
      el('destination').focus()
      sound.cue('dock')
    } else if (phase === 'reply') {
      el('addressed').textContent = letter.people[letter.to] + ' · ' + letter.port
      el('answer').textContent = letter.reply
      part(el('onward'), 'span').textContent = leg === 4 ? 'Go ashore' : 'Next crossing'
      el('reply').scrollTop = 0
      el('addressed').focus()
    } else if (phase === 'finish') {
      el('tally').textContent = tally(run.log.stamps) + (hasBonus() ? ' There’s one more card, from Fig.' : '')
      el('ending').focus()
      el('linger').hidden = still.checked
    }
    restartClock()
  }

  function depart() {
    next(run)
    if (run.phase === 'sail' && still.checked) {
      dock(run)
      save()
    }
    show()
  }

  function currentPrint() {
    if (!print) {
      print = postcard(selected, collection[selected] ?? 31)
      print.setAttribute('role', 'img')
      print.setAttribute('aria-label', subject(selected).port + ' postcard')
    }
    return print
  }

  function turn(picture) {
    el('letter-side').hidden = picture
    el('picture-side').hidden = !picture
    el('turn').textContent = picture ? 'Read letter' : 'See postcard'
    if (picture) {
      try { el('picture-side').replaceChildren(currentPrint()) }
      catch {
        turn(false)
        el('saved').textContent = 'Your browser couldn’t prepare the postcard.'
      }
    }
  }

  el('turn').onclick = () => turn(el('picture-side').hidden)

  function entry(i, picture = false) {
    const previous = selected
    selected = i
    if (previous !== i) {
      print = undefined
      el('picture-side').replaceChildren()
    }
    for (const [j, node] of Array.from(el('stamps').children).entries()) {
      node.setAttribute('aria-pressed', String(i === j))
    }
    const letter = subject(i)
    el('place').textContent = letter.port
    el('addressee').textContent = letter === bonus ? 'First mate · All 25 stars' :
      letter.people[letter.to] + ' · ' + count(collection[i]) + ' of 5 stars'
    el('reread').textContent = letter.text + '\n— ' + letter.sign
    el('back').textContent = letter.reply
    el('saved').textContent = ''
    turn(picture)
  }

  function openBook() {
    const complete = hasBonus()
    const mail = complete ? [...letters, bonus] : letters
    el('stamps').classList.toggle('complete', complete)
    const stamps = mail.map((letter, i) => {
      const b = document.createElement('button')
      if (i >= collection.length && letter !== bonus) {
        b.disabled = true
        b.textContent = '0' + (i + 1)
        b.setAttribute('aria-label', 'Letter ' + (i + 1) + ' undelivered')
      } else {
        if (scene) {
          const picture = document.createElement('canvas')
          picture.className = 'stamp'
          picture.width = 200
          picture.height = 236
          stamp(picture, i)
          b.append(picture)
        } else b.textContent = '0' + (i + 1)
        b.setAttribute('aria-label', letter.port)
        b.onclick = () => entry(i, !el('picture-side').hidden)
      }
      return b
    })
    el('stamps').replaceChildren(...stamps)
    const showBonus = complete && run.phase === 'finish'
    entry(showBonus ? letters.length : Math.max(0, run.log.stamps.length - 1))
    openSheet(log)
    log.scrollTop = 0
  }

  el('card').onclick = () => {
    const id = selected
    try {
      const card = currentPrint()
      const link = document.createElement('a')
      link.download = 'Night Mail - ' + subject(id).port + '.png'
      link.href = card.toDataURL('image/png')
      link.click()
      el('saved').textContent = 'Postcard ready · ' + link.download
    } catch {
      el('saved').textContent = 'Your browser couldn’t prepare the postcard.'
    }
  }

  function openSheet(panel) {
    keys.clear()
    heldPointer = undefined
    panel.showModal()
    restartClock()
  }

  function pause() {
    const help = run.phase === 'cover'
    el('guide-title').textContent = help ? 'How to play' : 'At anchor'
    el('return').textContent = help ? 'Got it' : 'Resume'
    el('skip').hidden = run.phase !== 'sail'
    openSheet(guide)
    guide.scrollTop = 0
  }

  for (const b of page.querySelectorAll('.dismiss')) {
    b.addEventListener('click', () => b.closest('dialog')?.close())
  }
  log.onclose = () => {
    el('picture-side').replaceChildren()
    print = undefined
    restartClock()
  }
  guide.onclose = () => {
    el('linger').hidden = still.checked
    if (still.checked && run.phase === 'sail') {
      dock(run)
      save()
      show()
    } else if (still.checked && run.phase === 'drift') {
      next(run)
      show()
    } else restartClock()
  }
  el('skip').onclick = () => {
    dock(run)
    save()
    guide.close()
    show()
  }
  el('return').onclick = () => guide.close()
  el('album').onclick = el('openbook').onclick = openBook
  el('help').onclick = el('stop').onclick = pause
  el('start', HTMLButtonElement).onclick = el('onward').onclick = depart
  el('again').onclick = () => {
    run = voyage()
    save(true)
    depart()
  }
  el('linger').onclick = () => {
    drift = 5
    run.phase = 'drift'
    show()
    el('float').focus({ preventScroll: true })
  }
  function lightLantern(x) {
    if (run.phase === 'drift' && !paused() && sendLight(lanterns, time, x)) {
      sound.cue('paper')
      el('status').textContent = 'Lantern aloft'
    }
  }
  el('float').onclick = () => lightLantern(.56 + Math.sin(time * 1.2) * .28)
  el('leave-drift').onclick = depart
  el('sound').onclick = () => {
    sound.setEnabled(!sound.enabled)
    soundLabel()
  }

  // Input is local to this page. The boat can also be steered by tapping a
  // star anywhere ahead rather than keeping a finger on the narrow waterline.
  function steer(e) {
    const box = view.getBoundingClientRect()
    const y = (e.clientY - box.top) * 800 / box.height
    run.aim = clamp((y + 10 - 548) / 149)
    assist.checked = false
  }
  view.addEventListener('pointerdown', e => {
    if (paused() || !e.isPrimary || e.button !== 0) return
    if (run.phase === 'drift') {
      const box = view.getBoundingClientRect()
      lightLantern((e.clientX - box.left) / box.width)
      return
    }
    if (run.phase !== 'sail') return
    heldPointer = e.pointerId
    view.setPointerCapture(e.pointerId)
    steer(e)
  })
  view.addEventListener('pointermove', e => {
    if (e.pointerId === heldPointer && run.phase === 'sail') steer(e)
  })
  view.addEventListener('lostpointercapture', () => { heldPointer = undefined })

  const directions = { arrowup: -1, arrowdown: 1, w: -1, s: 1 }
  window.addEventListener('keydown', e => {
    if (!active() || e.metaKey || e.altKey || e.ctrlKey || guide.open || log.open) return
    const key = e.key.toLowerCase()
    if (key === 'escape' && !e.repeat) {
      e.preventDefault()
      pause()
    } else if (run.phase === 'sail' && Object.hasOwn(directions, key)) {
      e.preventDefault()
      keys.add(key)
      assist.checked = false
    }
  })
  window.addEventListener('keyup', e => keys.delete(e.key.toLowerCase()))
  window.addEventListener('blur', () => keys.clear())

  function tick(delta) {
    time += delta
    if (run.phase === 'drift') {
      drift += delta / 39
      run.depth = .54 + .3 * Math.sin((drift - 5) * 16)
      return
    }
    const sailing = run.phase === 'sail'
    const direction = Array.from(keys).reduce((d, k) => d + directions[k], 0)
    const found = advance(run, delta, Math.sign(direction), assist.checked)
    if (found !== undefined) {
      bursts.push({ start: time, depth: letters[run.leg].stars[found] })
      stars()
      sound.cue('star')
    }
    if (sailing && run.phase === 'letter') {
      save()
      show()
      return true
    }
  }

  function render() {
    const { phase, depth, lean, seconds, age } = run
    const camera = phase === 'drift' ? driftView(drift) : {
      position: bearing(run),
      speed: phase === 'sail' ? clamp(Math.min(seconds, duration - seconds) / 2.4) : 0
    }
    if (phase === 'sail') {
      el('distance').style.transform = 'scaleX(' + progress(seconds) + ')'
      el('lesson').style.opacity = run.leg === 0 && seconds < 8 && !assist.checked ? '1' : '0'
    }
    scene?.draw({
      ...camera, time, depth, lean, received: phase === 'cover' ? 0 : run.log.stamps.length,
      title: phase === 'cover' || phase === 'finish',
      delivered: phase === 'reply' || phase === 'finish' ? (still.checked ? 4.2 : age) : 0
    }, (c, layout) => {
      if (phase === 'drift') floatLights(c, layout, time, lanterns)
      else pickups(c, layout, run, time, bursts)
    })
  }

  function paused() {
    return !active() || document.hidden || guide.open || log.open
  }

  function measure() {
    scene?.resize(Math.max(1, view.clientWidth), Math.max(1, view.clientHeight), window.devicePixelRatio || 1, quality)
  }

  function animate(now) {
    if (paused() || still.checked) return
    const playing = run.phase === 'sail' || run.phase === 'drift'
    const elapsed = now - lastFrame
    if (elapsed >= (playing ? 31 : 48)) {
      slowFrames = elapsed > (playing ? 58 : 75) ? slowFrames + 1 : 0
      if (slowFrames >= 10 && quality > .38) {
        quality *= .7
        measure()
        slowFrames = 0
      }
      lastFrame = now
      // Docking schedules its own next frame, even on a coarse clock.
      if (tick(Math.min(elapsed / 1000, .1))) return
      render()
    }
    animation = requestAnimationFrame(animate)
  }

  function restartClock() {
    cancelAnimationFrame(animation)
    sound.setAwake(!paused())
    if (!active() || document.hidden) return
    // Resizing a canvas clears its bitmap, including behind a dialog.
    render()
    if (paused()) return
    lastFrame = performance.now()
    if (!still.checked) animation = requestAnimationFrame(animate)
  }

  function resize() {
    if (!active()) return
    measure()
    restartClock()
  }
  window.addEventListener('resize', resize)
  document.addEventListener('visibilitychange', () => {
    if (!active()) return
    keys.clear()
    heldPointer = undefined
    if (document.hidden && run.phase === 'sail' && !guide.open && !log.open) pause()
    restartClock()
  })
  window.addEventListener('pagehide', () => {
    cancelAnimationFrame(animation)
    sound.setAwake(false)
  })
  window.addEventListener('pageshow', e => { if (e.persisted) restartClock() })
  try {
    scene = renderer(view)
    measure()
  } catch {
    scene = null
    still.checked = true
    still.disabled = assist.disabled = true
    const frame = el('seal', HTMLCanvasElement).parentElement
    if (frame) frame.hidden = true
    el('turn').hidden = el('card').hidden = true
    notify('Illustrations unavailable. You can still deliver all five letters.')
  }
  show()

  return {
    suspend() {
      heldPointer = undefined
      keys.clear()
      cancelAnimationFrame(animation)
      sound.setEnabled(false)
      soundLabel()
    },
    resume() {
      resize()
      if (run.phase === 'sail' && !guide.open && !log.open) pause()
      else if (run.phase === 'cover') el('start', HTMLButtonElement).focus()
      else el('home').focus()
    }
  }
}
