import { strength, tune, lines, calls, names, tap } from './route.js'

// Only the host supplies verified rows from this stay. The fictional tuning
// wheel cannot select the hardware, request a channel or create a new capture.
export function makeRadio(ui, trip, game) {
  const { $, write, show } = ui
  const recordings = trip.recordings || []
  let active = false,
    seeking = false,
    archive = false,
    ticket = 0,
    player,
    source,
    nowPlaying = null
  // The watermark indexes the same rhythm that can be heard downriver.
  let playCall = -1,
    previousBeat = ''
  const status = () => game.run().phase
  const hasAddress = () => ['cross', 'stamp', 'pier'].includes(status())
  const playing = () => !!player
  const signal = () => status() === 'call' && active && !archive
  const label = () => (status() === 'home' ? 2 : ['sheet', 'cross', 'stamp', 'pier'].includes(status()) ? 1 : 0)
  function stop() {
    ticket++
    playCall = -1
    previousBeat = ''
    $('transmission').classList.remove('flash')
    nowPlaying = null
    if (player) {
      player.pause()
      player.removeAttribute('src')
      player.load()
      player = null
    }
    if (source) URL.revokeObjectURL(source)
    source = null
    $('received').replaceChildren()
    show('received', false)
    for (const b of $('list').children) b.setAttribute('aria-pressed', 'false')
  }
  function render() {
    const isStory = !archive
    show('story', isStory)
    show('archive', archive)
    $('storyTab').classList.toggle('on', isStory)
    $('shelfTab').classList.toggle('on', archive)
    write('radioTitle', archive ? 'From your receiver' : signal() ? 'Find the mill' : 'West Mill')
    write('leaveRadio', status() === 'mill' ? 'E · Take the helm' : 'E · Back aboard')
    if (!isStory) return
    const r = game.run(),
      tuning = signal()
    $('dial').disabled = !tuning
    $('dial').value = Math.round(r.frequency)
    const pct = Math.round(strength(r) * 100)
    write(
      'strength',
      'DIAL ' +
        Math.round(r.frequency) +
        '   /   ' +
        (tuning
          ? pct + '%  ·  ' + (pct < 4 ? 'Static' : pct < 50 ? 'Faint signal' : 'Almost clear')
          : 'WEST MILL  ·  LOCKED')
    )
    show('transmission', !tuning)
    show('repeat', !tuning)
    show('seek', tuning)
    write('seek', seeking ? 'Stop seek' : 'Seek slowly')
    write(
      'tuneHelp',
      tuning
        ? 'Turn the dial with A / D, the scroll wheel or the slider. Find the strongest pulse.'
        : 'The mill’s signal is printed on the paper strip.'
    )
    write(
      'line',
      hasAddress()
        ? names[r.mark] +
            ' Landing answers with ' +
            calls[r.mark] +
            '. Beyond the bridge, turn to find that rhythm. Sweep the beam across the signal to read the sign.'
        : lines[label()]
    )
    write('repeat', hasAddress() ? 'Play the ' + names[r.mark] + ' call' : 'Replay signal')
    const log = names.map((name, i) => (r.heard & (1 << i) ? name + '  ·  ' + calls[i] : '')).filter(Boolean)
    write(
      'mast',
      r.phase === 'cross'
        ? 'Shore calls  /  ' + (log.join('  •  ') || 'Beyond the bridge, turn to listen from the wheel.')
        : ''
    )
    show('mast', r.phase === 'cross')
  }
  function adjust(amount) {
    if (!signal()) return
    const r = game.run(),
      steps = Math.max(1, Math.ceil(Math.abs(amount) / 2))
    for (let i = 0; i < steps; i++) {
      if (tune(r, amount / steps)) {
        seeking = false
        game.dispatch()
        game.save()
        break
      }
    }
    render()
  }
  function tab(value) {
    stop()
    seeking = false
    archive = value
    render()
  }
  function describe(tag, text, cls) {
    const node = document.createElement(tag)
    node.textContent = text
    if (cls) node.className = cls
    $('received').append(node)
    return node
  }
  function trace(r) {
    if (!r.bins?.length) return
    const bars = Array(Math.min(48, r.bins.length)).fill(0)
    const peak = Math.max(1, ...r.bins)
    r.bins.forEach((x, i) => {
      const bucket = Math.floor((i * bars.length) / r.bins.length)
      bars[bucket] = Math.max(bars[bucket], x)
    })
    const g = describe('div', '')
    g.id = 'trace'
    for (const n of bars) {
      const h = document.createElement('i')
      h.style.height = (100 * n) / peak + '%'
      g.append(h)
    }
    describe(
      'p',
      r.mode === 'picture' || r.mode === 'weather'
        ? 'Peak audio levels during reception.'
        : 'Message activity over the recorded interval.'
    )
  }
  async function choose(i) {
    stop()
    const item = recordings[i]
    if (!item) return
    const epoch = ticket
    $('list').children[i].setAttribute('aria-pressed', 'true')
    show('received', true)
    describe('span', item.band + ' · ' + item.time, 'kicker')
    describe('strong', item.title)
    describe('p', item.evidence)
    trace(item)
    if (item.mode !== 'weather' && item.mode !== 'picture') {
      game.kept(item)
      return
    }
    const note = describe('p', 'Opening your saved media…')
    try {
      const bytes = await trip.media(item.id)
      if (ticket !== epoch) return
      const picture = item.mode === 'picture'
      source = URL.createObjectURL(new Blob([bytes], { type: picture ? 'image/png' : 'audio/wav' }))
      if (picture) {
        const img = describe('img', '')
        img.alt = 'Picture decoded from the kept radio signal'
        img.src = source
        await img.decode()
        if (ticket !== epoch) return
        note.textContent = 'The kept picture, shown as received.'
        game.kept(item, img)
      } else {
        if (game.volume() <= 0) {
          note.textContent = 'Master volume is at zero. Raise it in Menu before playing a recording.'
          return
        }
        const label = game.muted() ? 'Play recording only' : 'Play recording'
        note.textContent = game.muted()
          ? 'This plays only the saved audio. Game sounds stay muted. R stops playback.'
          : 'Play the original while you walk or steer. R stops playback. The game’s sounds will be quiet.'
        const button = describe('button', label)
        button.onclick = async () => {
          if (ticket !== epoch) return
          if (player) {
            player.pause()
            player = null
            nowPlaying = null
            button.textContent = label
            return
          }
          const clip = new Audio(source)
          player = clip
          nowPlaying = item
          game.releaseMix()
          clip.volume = game.volume()
          const ended = () => {
            if (ticket !== epoch || player !== clip) return
            player = null
            nowPlaying = null
            if (!active) stop()
            button.textContent = label
          }
          clip.onended = ended
          clip.onerror = () => {
            if (player === clip) note.textContent = 'Playback failed. The original is still in your book.'
            ended()
          }
          try {
            await clip.play()
            if (ticket !== epoch || player !== clip) {
              clip.pause()
              return
            }
            button.textContent = 'Stop recording'
            game.kept(item)
          } catch {
            if (ticket === epoch && player === clip) note.textContent = 'Couldn’t start audio. Try Play again.'
            ended()
          }
        }
      }
    } catch {
      if (ticket === epoch)
        note.textContent = 'Media unavailable. The saved item is unchanged. Reopen Night Watch to check it.'
    }
  }
  function open() {
    active = true
    write('shelfTab', 'Night Watch · ' + recordings.length)
    write(
      'provenance',
      recordings.length
        ? 'Kept on this journey’s first night. Only items linked to that night appear here.'
        : 'No recordings are linked to this night. You can sail the whole route on the story channel.'
    )
    $('list').replaceChildren()
    recordings.forEach((r, i) => {
      const b = document.createElement('button')
      b.textContent = r.title + ' · ' + r.time
      b.onclick = () => choose(i)
      $('list').append(b)
    })
    tab(false)
  }
  function close(continueAudio = false) {
    active = seeking = archive = false
    if (!continueAudio || !player) stop()
  }
  function update(dt, dir) {
    if (playCall >= 0) {
      playCall += dt
      const beat = tap({ clock: playCall }, game.run().mark)
      if (beat && beat !== previousBeat) game.beat(beat)
      previousBeat = beat
      $('transmission').classList.toggle('flash', !!beat)
      if (playCall >= 1.35) playCall = -1
    }
    if (!signal()) return
    if (dir) seeking = false
    if (seeking) dir = game.run().frequency < 73 ? 1 : -1
    if (dir) adjust(dt * dir * (seeking ? 24 : 39))
  }
  $('storyTab').onclick = () => tab(false)
  $('shelfTab').onclick = () => tab(true)
  $('seek').onclick = () => {
    seeking = !seeking
    render()
  }
  $('repeat').onclick = () => {
    if (hasAddress()) {
      playCall = 0
      previousBeat = ''
    } else game.dispatch()
  }
  $('dial').oninput = () => {
    seeking = false
    adjust(+$('dial').value - game.run().frequency)
  }
  $('radio').onwheel = (e) => {
    if (signal()) {
      e.preventDefault()
      seeking = false
      adjust(-Math.sign(e.deltaY) * 3)
    }
  }
  return { open, close, playing, nowPlaying: () => nowPlaying, signal, update, adjust }
}
