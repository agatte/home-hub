<script>
  import { onDestroy } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { sonosLiveReport } from '$lib/stores/sonos.js'
  import { sustainedRise } from '$lib/roomLevel.js'

  /** @type {number} */
  export let session
  /** @type {number} */
  export let cap
  let active = false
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
  $: if (active && (session !== startSession || (startVolume >= 0 && $sonosLiveReport &&
    ($sonosLiveReport.volume !== startVolume || $sonosLiveReport.mute || $sonosLiveReport.state !== 'PLAYING')))) {
    stop('Playback changed. Check stopped.')
  }

  function stop(text = '') {
    generation++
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

  async function check() {
    if (active) return
    const attempt = ++generation
    startSession = session
    active = true
    message = 'Checking playback…'
    deadline = setTimeout(() => stop('Check finished. No adjustment requested.'), 90000)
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
      const current = await apiGet('/api/sonos/status')
      if (attempt !== generation) return
      if (current.state !== 'PLAYING' || current.mute !== false || !Number.isInteger(current.volume) ||
          current.volume <= 0 || current.volume >= cap) {
        stop('Use audible playback below the volume cap first.')
        return
      }
      startVolume = current.volume
      const mic = await navigator.mediaDevices.getUserMedia({
        audio: { autoGainControl:false, noiseSuppression:false, echoCancellation:false }, video:false
      })
      if (attempt !== generation) { mic.getTracks().forEach(t => t.stop()); return }
      stream = mic
      const analyser = audio.createAnalyser()
      analyser.fftSize = 2048
      audio.createMediaStreamSource(mic).connect(analyser)
      const buffer = new Float32Array(analyser.fftSize)
      /** @type {number[]} */
      const levels = []
      message = 'Measuring the starting level for 10 seconds…'
      timer = setInterval(async () => {
        if (attempt !== generation || document.hidden || audio.state !== 'running' ||
            mic.getAudioTracks().some(t => t.muted || t.readyState !== 'live')) {
          stop('Check stopped.')
          return
        }
        analyser.getFloatTimeDomainData(buffer)
        const power = buffer.reduce((sum, x) => sum + x*x, 0) / buffer.length
        levels.push(10 * Math.log10(Math.max(1e-12, power)))
        if (levels.length === 20) message = 'Listening for a sustained rise in room sound…'
        if (!sustainedRise(levels)) return
        const volume = startVolume
        stop('Checking the speaker before adjusting…')
        try {
          const result = await apiPost('/api/music/hosting/lift', { session_id: session, volume })
          if (generation === attempt + 1) message = result?.status === 'adjusted'
            ? 'One adjustment requested · ' + result.volume + '%. Mic off.' : 'Room changed. No confirmed adjustment. Mic off.'
        } catch { if (generation === attempt + 1) message = 'Check Sonos before retrying. Mic off.' }
      }, 500)
    } catch {
      if (attempt === generation) stop('Mic check unavailable. Check browser permission and speaker status.')
    }
  }
  onDestroy(() => stop())
</script>
<svelte:document on:visibilitychange={() => { if (active && document.hidden) stop('Mic off. Page hidden.') }} />
<svelte:window on:pagehide={() => stop()} />
<details on:toggle={event => { if (!event.currentTarget.open && active) stop('Mic off.') }}>
  <summary>Room volume · Optional mic check</summary>
  <p>This device measures sound locally for up to 90 seconds. A sustained rise can lift Sonos once by up to 2 points, capped at {cap}%. Music can affect the reading. No audio is saved or sent.</p>
  {#if blocked}
    <a data-sveltekit-reload href="/quiet-atlas/household#bar-heading">Reload Household</a>
  {:else}
    <button type="button" on:click={() => active ? stop('Mic off.') : check()}>{active ? 'Stop mic check' : 'Start mic check'}</button>
  {/if}
  <p role="status">{message}</p>
</details>
<style>
  summary,button,a {cursor:pointer;color:var(--hh-accent);padding:12px 0;min-height:44px}
  button {border:1px solid var(--hh-line);padding:10px 14px;border-radius:14px;background:var(--hh-control)}
  p {color:var(--hh-muted);line-height:1.5;font-size:14px}
</style>
