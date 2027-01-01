'use strict'

// This one-voyage playtest sits above the ordinary book. The game gets a
// snapshot and a scoped playback function, never the book or receiver API.
const wheelhouse = (() => {
  const dialog = $('voyage3d')
  let enabled = false,
    session = null
  function first() {
    if (!enabled || !loaded || $('owner').open) return
    const t = stays.find((t) => !t.skip)
    if (t && !t.sample && !amendments.has(t.id) && eligible(t, 0)) return t
  }

  function leave() {
    const ending = session
    session = null
    ending?.game?.dispose()
    if (dialog.open) dialog.close()
    dialog.replaceChildren()
  }

  function current(run) {
    const t = first()
    return !!(run && session === run && t && t.id === run.id && stamp(t) === run.stamp)
  }

  function stamp(t) {
    return JSON.stringify([key(t), t.tz, companion, signalsFor(t, 0).map((r) => r.id)])
  }

  function sync() {
    const t = first()
    $('play3d').hidden = !t
    $('first3d').hidden = !t
    if (t) {
      const title = 'The Last Sheet · ' + locations.get(t.site).name
      $('play3d').title = title
      put('first3d', 'Sail in 3D · ' + title)
    }
    if (session && !current(session)) leave()
  }

  function enable(on) {
    enabled = !!on
    sync()
  }

  async function slot(t) {
    // The saved identifier normally embeds a location and two dates. Never
    // write that identifier or the receiver metadata into browser storage.
    const bytes = new TextEncoder().encode(JSON.stringify(['wheelhouse-v1', key(t), t.tz]))
    const digest = await crypto.subtle.digest('SHA-256', bytes)
    return Array.from(new Uint8Array(digest), (x) => x.toString(16).padStart(2, '0')).join('')
  }

  function tripFor(run, t, id) {
    const n = makeNight({ ...t, night: 0 })
    const focus =
      n.stars.find((star) => star.name === n.lore?.star && star.alt > 0) ||
      n.stars.find((star) => star.name === n.focus?.name && star.alt > 0) ||
      n.stars.find((star) => star.bright && star.alt > 0)
    const recordings = signalsFor(t, 0).map((r) => ({
      id: r.id,
      mode: r.mode,
      band: frequencyLabel(r.frequency),
      time: receiverTime(r, t),
      title: signalTitle(r),
      evidence: signalEvidence(r),
      bins: [...(r.bins || [])],
    }))
    return {
      city: n.p.label,
      shortDate: dateLabel(t),
      cat: companion,
      slot: id,
      muted: mix.muted,
      stars: n.stars,
      focus,
      stamp: stampTime(n.instant, t),
      phase: n.a.phase,
      fact: n.lore ? named(n.lore.title) : '',
      recordings,
      async media(recordId) {
        if (
          !current(run) ||
          !recordings.some((r) => r.id === recordId && ['picture', 'weather'].includes(r.mode))
        )
          throw Error('Unavailable')
        const media = await api('media', { id: recordId }, { binary: true })
        if (!current(run)) throw Error('Unavailable')
        return media
      },
      leave: () => {
        if (run === session) leave()
      },
    }
  }

  function panel(message) {
    const messageText = document.createElement('p')
    messageText.textContent = message
    const back = document.createElement('button')
    back.textContent = 'Return to Night Mail'
    back.onclick = leave
    dialog.replaceChildren(messageText, back)
    back.focus()
  }

  // Load the local renderer only at the desk, only when the owner asks to sail.
  async function launch() {
    const t = first()
    if (!t || session) return
    const run = { id: t.id, stamp: stamp(t), game: null }
    session = run
    quiet()
    pauseMusic()
    stopRiverSound(true)
    dialog.showModal()
    panel('Opening the wheelhouse…')
    try {
      const [{ mount }, three, id] = await Promise.all([
        import('./wheelhouse/main.js'),
        import('./wheelhouse/three.module.min.js'),
        slot(t),
      ])
      if (!current(run)) {
        if (run === session) leave()
        return
      }
      const host = document.createElement('div')
      dialog.replaceChildren(host)
      run.game = mount(host, three, tripFor(run, t, id))
    } catch {
      if (session === run)
        panel(
          'The 3D crossing needs a current desktop browser with WebGL 2 and the built game files. Your illustrated book is unchanged.'
        )
    }
  }
  dialog.oncancel = (e) => {
    e.preventDefault()
    if (!session?.game) leave()
  }
  $('play3d').onclick = $('first3d').onclick = launch
  return { enable, sync, leave }
})()
