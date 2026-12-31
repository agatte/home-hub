<script context="module">
  import { writable } from 'svelte/store'
  // The panel can remount while Sonos is still confirming a lift.
  const liftPending = writable(false)
</script>

<script>
  import { onDestroy } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { dismissRequestToast, requestDetail } from '$lib/requestErrors.js'
  import { sonosLiveReport } from '$lib/stores/sonos.js'
  import { sustainedRise } from '$lib/roomLevel.js'

  /** @type {number} */
  export let session
  /** @type {number} */
  export let cap
  /** @type {HTMLDetailsElement | undefined} */
  let drawer
  let active = false
  let preview = false
  let reading = ''
  let input = ''
  let inputHint = ''
  let listing = false
  let listVersion = 0
  /** @type {MediaDeviceInfo[]} */
  let inputs = []
  let message = ''
  let generation = 0
  let startVolume = -1
  let startSession = 0
  let blocked = false
  /** @type {MediaStream | undefined} */
  let stream
  /** @type {AudioContext | undefined} */
  let context
  /** @type {ReturnType<typeof setInterval>} */
  let timer
  /** @type {ReturnType<typeof setTimeout>} */
  let deadline
  // A lift can still be awaiting confirmation after the microphone stops.
  $: if (session !== startSession) {
    startSession = session
    input = ''
    inputs = []
    inputHint = ''
    stop(active ? 'Party changed. Mic off.' : '')
  } else if (active && startVolume >= 0 && $sonosLiveReport &&
      ($sonosLiveReport.volume !== startVolume || $sonosLiveReport.mute || $sonosLiveReport.state !== 'PLAYING')) {
    stop('Playback changed. Check stopped.')
  }

  async function listInputs() {
    const version = ++listVersion
    listing = true
    inputHint = ''
    try {
      const devices = await navigator.mediaDevices.enumerateDevices()
      if (version !== listVersion) return
      inputs = devices.filter(d => d.kind === 'audioinput' && d.deviceId && d.deviceId !== 'default')
      inputHint = inputs.length ? '' : 'Only the browser default is available. Preview to grant mic access, then check again.'
    } catch {
      if (version === listVersion) inputHint = 'Cannot list microphones. Check browser permissions.'
    } finally {
      if (version === listVersion) listing = false
    }
  }

  function stop(text = '') {
    generation++
    listVersion++
    listing = false
    reading = ''
    clearInterval(timer)
    clearTimeout(deadline)
    stream?.getTracks().forEach(t => t.stop())
    stream = undefined
    void context?.close().catch(() => {})
    context = undefined
    active = false
    startVolume = -1
    message = text
  }

  /** @param {boolean} meterOnly */
  async function check(meterOnly) {
    if (active || $liftPending || document.hidden) return
    const attempt = ++generation
    const selected = input
    preview = meterOnly
    let stage = 'audio'
    listVersion++
    listing = false
    active = true
    message = 'Checking playback…'
    deadline = setTimeout(() => {
      if (attempt === generation) stop(meterOnly
        ? 'Preview finished. No sustained rise confirmed. No change. Mic off.'
        : 'Check finished. No adjustment requested.')
    }, 90000)
    try {
      const policy = /** @type {any} */ (document).permissionsPolicy ?? /** @type {any} */ (document).featurePolicy
      if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || policy?.allowsFeature('microphone') === false) {
        blocked = true
        stop('Open Household directly over HTTPS and sign in to use the mic.')
        return
      }
      const audio = new AudioContext()
      context = audio
      await audio.resume()
      if (attempt !== generation) return
      stage = 'speaker'
      const current = await apiGet('/api/sonos/status')
      if (attempt !== generation) return
      if (current?.state === 'disconnected') return stop('Sonos is disconnected. Check the speaker connection.')
      if (current?.state === 'error') return stop('Sonos could not report playback. Check the speaker connection.')
      if (!current || typeof current.state !== 'string' || typeof current.mute !== 'boolean' ||
          !Number.isInteger(current.volume) || current.volume < 0 || current.volume > 100) {
        return stop('Sonos sent an incomplete playback report. Check the speaker.')
      }
      if (['TRANSITIONING', 'ZPSTR_BUFFERING'].includes(current.state)) {
        return stop('Playback is changing. Wait for the track to start.')
      }
      if (['PAUSED_PLAYBACK', 'STOPPED', 'NO_MEDIA_PRESENT'].includes(current.state)) {
        return stop('Start playback on Sonos before checking room volume.')
      }
      if (current.state !== 'PLAYING') return stop('Unrecognized playback state. Check playback in Sonos.')
      if (current.mute) return stop('Sonos is muted. Unmute it before checking room volume.')
      if (current.volume <= 0) return stop('Sonos volume is at zero. Choose an audible level first.')
      if (current.volume >= cap) return stop('Sonos is at or above the volume cap of ' + cap + '%. No adjustment needed.')
      stage = 'microphone'
      startVolume = current.volume
      const mic = await navigator.mediaDevices.getUserMedia({
        audio: { autoGainControl:false, noiseSuppression:false, echoCancellation:false,
          ...(selected ? {deviceId:{exact:selected}} : {}) }, video:false
      })
      if (attempt !== generation) { mic.getTracks().forEach(t => t.stop()); return }
      stage = 'meter'
      stream = mic
      if (typeof navigator.mediaDevices.enumerateDevices === 'function') void listInputs()
      const analyser = audio.createAnalyser()
      analyser.fftSize = 2048
      audio.createMediaStreamSource(mic).connect(analyser)
      const buffer = new Float32Array(analyser.fftSize)
      /** @type {number[]} */
      const levels = []
      message = 'Measuring the starting level for 10 seconds…'
      timer = setInterval(async () => {
        if (attempt !== generation) return
        const tracks = mic.getAudioTracks()
        if (selected && tracks[0]?.getSettings?.().deviceId !== selected) {
          return stop('Mic off. Cannot verify the selected microphone. Choose another input.')
        }
        if (document.hidden || audio.state !== 'running' || tracks.length !== 1 ||
            tracks.some(t => t.muted || t.readyState !== 'live')) {
          stop(document.hidden ? 'Mic off. Page hidden.' : audio.state !== 'running'
            ? 'Mic off. Browser audio was interrupted.' : 'Mic off. The microphone went silent or disconnected.')
          return
        }
        analyser.getFloatTimeDomainData(buffer)
        const power = buffer.reduce((sum, x) => sum + x*x, 0) / buffer.length
        levels.push(10 * Math.log10(Math.max(1e-12, power)))
        if (meterOnly) {
          reading = levels[levels.length - 1].toFixed(1) + ' dBFS'
          if (levels.length >= 20) {
            const reference = levels.slice(0,20).sort((a,b) => a-b)[10]
            const rise = levels[levels.length - 1] - reference
            reading += ' · ' + (rise > 0 ? '+' : '') + rise.toFixed(1) + ' dB from start'
          }
        }
        if (levels.length === 20) message = 'Listening for a sustained rise in room sound…'
        if (!sustainedRise(levels)) return
        const volume = startVolume
        if (meterOnly) {
          const target = Math.min(cap, volume + 2)
          return stop('Preview · ' + reading + (target > volume
            ? ' · Would raise Sonos from ' + volume + '% to ' + target + '%. Nothing changed.'
            : ' · No change.') + ' Mic off.')
        }
        stop()
        $liftPending = true
        try {
          const result = await apiPost('/api/music/hosting/lift', { session_id: session, volume })
          if (generation !== attempt + 1) return
          if (result?.status === 'adjusted' && Number.isInteger(result.volume) &&
              result.volume > volume && result.volume <= Math.min(100, volume + 2, cap)) {
            message = 'One adjustment requested · ' + result.volume + '%. Mic off.'
          } else if (result?.status === 'suppressed' && result.reason === 'party_changed') {
            message = 'Mic off. The party or audio controls changed. No adjustment made.'
          } else if (result?.status === 'suppressed' && result.reason === 'changed') {
            message = 'Mic off. Playback or audio controls could not be confirmed. Check Sonos before retrying.'
          } else if (result?.status === 'suppressed' && result.reason === 'room_unavailable') {
            message = 'Mic off. The room is unavailable for an adjustment. Check Social mode.'
          } else {
            message = 'Mic off. No confirmed adjustment. Check Sonos before retrying.'
          }
        } catch (error) {
          if (generation === attempt + 1) {
            const fallback = 'No confirmed adjustment. Check Sonos before retrying.'
            message = 'Mic off. ' + (drawer?.open ? requestDetail(error, fallback) : fallback)
          }
        } finally {
          liftPending.set(false)
        }
      }, 500)
    } catch (error) {
      if (attempt !== generation) return dismissRequestToast(error)
      if (stage === 'speaker') return stop('Sonos status unavailable. ' + requestDetail(error, 'Check the speaker.'))
      if (stage === 'microphone' && error && typeof error === 'object' && 'name' in error) {
        if (selected && (error.name === 'OverconstrainedError' || error.name === 'NotFoundError')) {
          return stop('Selected microphone unavailable. Check the list and choose another input.')
        }
        if (error.name === 'NotAllowedError') return stop('Microphone permission was blocked. Check this site’s permission.')
        if (error.name === 'NotFoundError') return stop('No microphone was found on this device.')
        if (error.name === 'NotReadableError') return stop('Cannot open the microphone. It may be in use by another app.')
      }
      stop(stage === 'microphone' ? 'The browser could not open the microphone. Check its input settings.'
        : 'The browser could not start the audio meter. Check browser audio settings.')
    }
  }
  onDestroy(() => stop())
</script>
<svelte:document on:visibilitychange={() => { if (active && document.hidden) stop('Mic off. Page hidden.') }} />
<svelte:window on:pagehide={() => stop()} />
<details bind:this={drawer} on:toggle={event => { if (!event.currentTarget.open && active) stop('Mic off.') }}>
  <summary>Room volume · Optional mic check</summary>
  <p>This device measures sound locally for up to 90 seconds. A sustained rise can lift Sonos once by up to 2 points, capped at {cap}%. Music can affect the reading. No audio is saved or sent.</p>
  {#if blocked}
    <a data-sveltekit-reload href="/quiet-atlas/household#bar-heading">Reload Household</a>
  {:else}
    <label>Microphone
      <select disabled={active} bind:value={input}>
        <option value="">Browser default</option>
        {#if input && !inputs.some(d => d.deviceId === input)}
          <option value={input}>Selected microphone unavailable</option>
        {/if}
        {#each inputs as device, index}
          <option value={device.deviceId}>{device.label || 'Microphone ' + (index + 1)}</option>
        {/each}
      </select>
    </label>
    <button type="button" disabled={active || listing} on:click={listInputs}>{listing ? 'Looking for microphones…' : 'List microphones'}</button>
    {#if inputHint}<p>{inputHint}</p>{/if}
    <p>Preview measures the same sound without adjusting Sonos. Music and conversation both count.</p>
    {#if active}
      <button type="button" on:click={() => stop('Mic off.')}>{preview ? 'Stop preview' : 'Stop mic check'}</button>
      {#if preview && reading}<p>{reading} · No change so far</p>{/if}
    {:else}
      <button type="button" disabled={$liftPending} on:click={() => check(true)}>Preview only</button>
      <button type="button" disabled={$liftPending} on:click={() => check(false)}>Start mic check</button>
    {/if}
  {/if}
  <p role="status">{$liftPending ? 'Mic off. Waiting for the previous adjustment…' : message}</p>
</details>
<style>
  summary,button,a {cursor:pointer;color:var(--hh-accent);padding:12px 0;min-height:44px}
  button {border:1px solid var(--hh-line);padding:10px 14px;border-radius:14px;background:var(--hh-control)}
  select {display:block;max-width:100%;min-height:44px;background:var(--hh-control);color:inherit}
  p {color:var(--hh-muted);line-height:1.5;font-size:14px}
</style>
