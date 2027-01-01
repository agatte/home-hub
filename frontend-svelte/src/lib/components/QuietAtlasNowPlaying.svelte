<script>
  import { seekSonosTrack } from '$lib/quietAtlas/seekSonosTrack.js'
  import { onMount } from 'svelte'
  import { Music, Play, Pause, SkipBack, SkipForward, Volume2 } from 'lucide-svelte'
  import { connected, deviceStatus } from '$lib/stores/connection.js'
  import { sonosLiveReport } from '$lib/stores/sonos.js'
  import { sonosCommand } from '$lib/stores/init.js'
  import { musicPlaybackReport, recentPlaybackReport } from '$lib/quietAtlas/musicPlaybackReport.js'

  /** @type {ReturnType<typeof musicPlaybackReport>} */
  let report = null
  /** @type {number | null} */
  let receivedAt = null
  let now = 0
  let message = ''
  export let banner = false
  let identity = ''
  let revision = 0
  let artFailed = false
  let artSource = ''
  /** @type {AbortController | null} */
  let pending = null
  let active = false
  let visible = false
  let nextReadAt = 0
  $: available = $connected && $deviceStatus.sonos && visible
  $: current = recentPlaybackReport(report, receivedAt, now, available)
  // Sonos often reports an HTTP speaker URL. Keep it and track metadata out of image requests.
  $: nextIdentity = current?.art_url ? JSON.stringify([current.track,current.artist,current.album,current.art_url]) : ''
  $: if (nextIdentity !== identity) {
    identity = nextIdentity
    artFailed = false
    artSource = banner && identity ? '/api/guest/art?v=' + (++revision) : current?.art_url ?? ''
  }

  /** @param {number} seconds */
  function clock(seconds) {
    return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0')
  }
  $: elapsed = current?.duration && current.position != null && receivedAt != null
    ? Math.min(current.duration, current.position + (current.state === 'PLAYING' ? Math.floor((now - receivedAt) / 1000) : 0))
    : null

  // Previews belong to these inputs only. Never publish a target as speaker state.
  /** @type {number | null} */
  let volumePreview = null
  /** @type {number | null} */
  let volumeTarget = null
  let volumeDeadline = 0
  let seekDeadline = 0
  let seeking = false
  let generation = 0
  $: volumeShown = volumePreview ?? volumeTarget ?? current?.volume ?? 0
  $: if (!current) {
    volumePreview = null
    volumeTarget = null
  }
  /** @type {number | null} */
  let requested = null
  let unsupported = ''
  /** @type {number | null} */
  let preview = null
  $: song = current?.track && current.duration && ['PLAYING','PAUSED_PLAYBACK'].includes(current.state)
    ? JSON.stringify([current.track,current.artist,current.album,current.duration]) : ''
  $: if (song !== previousSong) {
    generation++
    seeking = false
    previousSong = song
    requested = null
    preview = null
    unsupported = ''
    seekNote = ''
  }
  let previousSong = ''
  let seekNote = ''
  $: shown = preview ?? requested ?? elapsed

  /** @param {Event} event */
  async function commitSeek(event) {
    const slider = /** @type {HTMLInputElement} */ (event.currentTarget)
    const key = song
    const position = slider.valueAsNumber
    preview = null
    if (!key || seeking || !slider.isConnected || !current?.duration ||
        !recentPlaybackReport(report, receivedAt, Date.now(), available)) return
    const attempt = ++generation
    seeking = true
    seekDeadline = 0
    requested = position
    seekNote = ''
    const {track, artist, album, duration} = current
    try {
      const reply = await seekSonosTrack({track, artist, album, duration, position})
      if (!active || attempt !== generation) return
      if (reply?.status === 'sent') seekDeadline = Date.now() + 4500
      else requested = null
      if (reply?.status === 'unsupported') unsupported = key
      seekNote = reply?.status === 'sent' ? '' : reply?.status === 'unsupported'
        ? 'This source doesn’t support seeking.' : 'Couldn’t move within this track. Check Sonos.'
    } catch {
      if (active && attempt === generation) {
        requested = null
        seekNote = 'Seek unconfirmed. Check Sonos before trying again.'
      }
    } finally {
      if (active && attempt === generation) {
        seeking = false
        if (requested !== null) {
          pending?.abort()
          pending = null
          void refresh()
        }
      }
    }
  }

  function invalidate() {
    pending?.abort(); pending = null
    report = null; receivedAt = null; message = ''; nextReadAt = 0
  }

  /** @param {unknown} data */
  function accept(data) {
    report = musicPlaybackReport(data)
    receivedAt = report ? Date.now() : null
    now = Date.now()
    if (report && report.volume === volumeTarget) volumeTarget = null
    if (requested !== null && seekDeadline && report?.position != null &&
        Math.abs(report.position - requested) <= (report.state === 'PLAYING' ? 5 : 0)) requested = null
    if (report && message === 'Waiting for Sonos…') message = ''
  }

  async function refresh() {
    if (!active || !visible || !$connected || !$deviceStatus.sonos || pending) return
    const request = new AbortController()
    pending = request
    nextReadAt = Date.now() + 15000
    const timeout = window.setTimeout(() => request.abort(), 8000)
    try {
      const response = await fetch('/api/sonos/status', {cache:'no-store', signal:request.signal})
      if (!response.ok) throw new Error('Unavailable')
      const data = await response.json()
      if (active && pending === request) accept(data)
    } catch {
      if (active && pending === request) { report = null; receivedAt = null }
    } finally {
      window.clearTimeout(timeout)
      if (pending === request) pending = null
    }
  }

  onMount(() => {
    active = true
    visible = document.visibilityState === 'visible'
    const sync = () => { invalidate(); void refresh() }
    const onVisibility = () => { visible = document.visibilityState === 'visible'; sync() }
    let wasConnected = $connected
    let wasSonos = $deviceStatus.sonos
    const unsubscribeConnection = connected.subscribe(value => { if (value !== wasConnected) { wasConnected = value; sync() } })
    const unsubscribeDevice = deviceStatus.subscribe(value => { if (value.sonos !== wasSonos) { wasSonos = value.sonos; sync() } })
    let initial = true
    const unsubscribeSonos = sonosLiveReport.subscribe(value => {
      if (initial) { initial = false; return }
      // The store's initial value may belong to a previous connection. A new
      // report wins over an outstanding read; no optimistic playback updates.
      if (!value || !active || !visible || !$connected || !$deviceStatus.sonos) return
      pending?.abort(); pending = null
      accept(value)
    })
    document.addEventListener('visibilitychange', onVisibility)
    void refresh()
    const timer = window.setInterval(() => {
      now = Date.now()
      if (volumeTarget !== null && now >= volumeDeadline) {
        volumeTarget = null
        message = 'Volume not confirmed. Showing the last speaker reading.'
      }
      if (requested !== null && seekDeadline && now >= seekDeadline) {
        requested = null
        seekNote = 'Position not confirmed. Showing the last speaker reading.'
      }
      if (now >= nextReadAt) void refresh()
    },1000)
    return () => { active = false; invalidate(); window.clearInterval(timer); unsubscribeConnection(); unsubscribeDevice(); unsubscribeSonos(); document.removeEventListener('visibilitychange',onVisibility) }
  })

  /** @param {string} action @param {Record<string, unknown>} [params] */
  function command(action, params = {}) {
    if (!recentPlaybackReport(report, receivedAt, Date.now(), $connected && $deviceStatus.sonos && visible)) return
    message = sonosCommand(action, params) ? 'Waiting for Sonos…' : 'Couldn’t send the command. Check the connection.'
  }
  /** @param {Event} event */
  function volumeChanged(event) {
    const input = /** @type {HTMLInputElement} */ (event.currentTarget)
    const value = Number(input.value)
    volumePreview = null
    if (!input.isConnected || !Number.isFinite(value) ||
        !recentPlaybackReport(report, receivedAt, Date.now(), available)) return
    volumeTarget = null
    if (!sonosCommand('volume', {volume:value})) {
      if (current) input.value = String(current.volume)
      message = 'Couldn’t send the command. Check the connection.'
      return
    }
    message = ''
    volumeTarget = value
    volumeDeadline = Date.now() + 4500
    nextReadAt = Math.min(nextReadAt, Date.now() + 1000)
  }
  function resume() {
    if (current?.state === 'PAUSED_PLAYBACK') command('play')
  }
</script>

<section class="now-playing" class:banner aria-labelledby="now-playing-title">
  <div class="stage" class:illustrated={banner && !!artSource && !artFailed}>
  {#if banner}
    {#if current && artSource && !artFailed}
      {#key artSource}
        <img class="backdrop" src={artSource} alt="" />
        <div class="cover">
          <img class="album" src={artSource} alt="Album artwork" on:error={() => artFailed = true} />
        </div>
      {/key}
    {/if}
  {:else if current && artSource && !artFailed}
    <img class="art-wash" src={artSource} alt="" on:error={() => artFailed = true} />
  {/if}
  <div class="now-content">
    {#if !banner}
    <div class="art-tile">
      {#if current && artSource && !artFailed}
        <img src={artSource} alt="" on:error={() => artFailed = true} />
      {:else}<Music size={42} strokeWidth={1.3} aria-hidden="true" />{/if}
    </div>
    {/if}
    <div class="now-copy">
      <p class="eyebrow" id="now-playing-title">NOW PLAYING &middot; SONOS</p>
      {#if current}
        <p class="state">{current.state === 'PLAYING' ? 'Playing' : current.state === 'PAUSED_PLAYBACK' ? 'Paused' : current.state === 'TRANSITIONING' ? 'Transitioning' : 'Stopped'}</p>
        <h2>{current.track || 'No track information'}</h2>
        {#if current.state === 'PLAYING' && current.volume === 0}<p role="status">Playing silently · Volume is zero</p>{/if}
        {#if current.artist}<p>{current.artist}</p>{/if}
        {#if current.album}<small>{current.album}</small>{/if}
      {:else}
        <h2>Playback unavailable</h2>
        <p>Waiting for Sonos to reconnect.</p>
      {/if}
    </div>
    {#if banner && current?.duration && shown !== null}
      <div class="timeline">
        {#if song && unsupported !== song && current.duration > 1}
          {#key song}
            <input class="seek" type="range" aria-label="Track position" min="0" max={current.duration - 1}
              value={Math.min(shown,current.duration-1)} disabled={seeking} aria-busy={requested !== null}
              aria-valuetext={clock(shown) + ' of ' + clock(current.duration)}
              style:--played={100 * shown / current.duration + '%'}
              on:input={event => preview = event.currentTarget.valueAsNumber}
              on:pointercancel={() => preview = null} on:blur={() => preview = null}
              on:change={commitSeek} />
          {/key}
        {:else}
          <progress aria-label="Track progress" value={shown} max={current.duration}></progress>
        {/if}
        <span>{clock(shown)}</span>
        {#if preview !== null || requested !== null}<span class="pending">{preview !== null ? 'Preview' : 'Seeking…'}</span>{/if}
        <span>&minus;{clock(current.duration - shown)}</span>
      </div>
    {/if}
    <div class="transport" aria-label="Sonos playback controls">
      <button type="button" aria-label="Previous track" disabled={!current} on:click={() => command('previous')}><SkipBack size={21} aria-hidden="true" /></button>
      <button class="play" type="button" aria-label={current?.state === 'PLAYING' ? 'Pause' : 'Play'} disabled={!current || current.state === 'TRANSITIONING'} on:click={() => command(current?.state === 'PLAYING' ? 'pause' : 'play')}>
        {#if current?.state === 'PLAYING'}<Pause size={25} aria-hidden="true" />{:else}<Play size={25} aria-hidden="true" />{/if}
      </button>
      <button type="button" aria-label="Next track" disabled={!current} on:click={() => command('next')}><SkipForward size={21} aria-hidden="true" /></button>
      {#if current}<label class="volume"><Volume2 size={17} aria-hidden="true" /><span class="percent">Volume {volumeShown}%</span>
        <input aria-label="Sonos volume" type="range" min="0" max="100" value={volumeShown}
          aria-valuetext={volumeShown + '%'} aria-busy={volumeTarget !== null}
          on:input={event => volumePreview = event.currentTarget.valueAsNumber}
          on:pointercancel={() => volumePreview = null} on:blur={() => volumePreview = null}
          on:change={volumeChanged} /></label>{/if}
    </div>
    {#if seekNote}<p class="receipt" role="status">{seekNote}</p>{/if}
    {#if message}<p class="receipt" role="status">{message}</p>{/if}
  </div>
  </div>
  <slot paused={current?.state === 'PAUSED_PLAYBACK'} {resume} />
</section>

<style>
  .now-playing {position:relative;overflow:hidden;isolation:isolate;border:1px solid var(--hh-line);border-radius:24px;background:var(--hh-card-background);min-width:0;}
  .art-wash {position:absolute;width:100%;height:100%;inset:0;object-fit:cover;filter:blur(48px) brightness(.48);transform:scale(1.16);z-index:-1;}
  .now-content {display:grid;grid-template-columns:minmax(0,1fr);gap:20px;padding:clamp(18px,2.8vw,30px);background:linear-gradient(150deg,rgba(16,23,20,.28),rgba(16,23,20,.92) 72%);color:var(--hh-ink);}
  .now-copy {min-width:0;display:grid;gap:7px;overflow-wrap:anywhere;}
  .eyebrow {font-size:10px;font-weight:750;letter-spacing:.14em;color:var(--hh-accent);}
  .state {font-size:12px;color:var(--hh-accent);}
  .now-copy small,.receipt {font-size:12px;color:var(--hh-muted);}
  h2 {font:500 clamp(25px,3vw,39px)/1.12 var(--hh-display);letter-spacing:-.035em;margin:0;}
  .art-tile {aspect-ratio:1;display:grid;place-items:center;width:min(100%,276px);justify-self:center;background:linear-gradient(145deg,#43534b,#26322d);border:1px solid var(--hh-line);border-radius:16px;overflow:hidden;min-width:0;color:var(--hh-muted);box-shadow:0 18px 30px rgba(0,0,0,.24);}
  .art-tile img {width:100%;height:100%;object-fit:cover;}
  .transport {display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:12px;}
  button {width:48px;height:48px;display:grid;place-items:center;border:0;border-radius:50%;background:transparent;color:var(--hh-ink);cursor:pointer;}
  button:not(:disabled):hover {background:var(--hh-control-hover);}
  button.play {width:64px;height:64px;background:var(--hh-accent);color:#20241f;}
  button.play:not(:disabled):hover {background:#f0dbb7;}
  button:disabled {opacity:.42;cursor:not-allowed;}
  button:focus-visible,input:focus-visible {outline:3px solid var(--hh-focus);outline-offset:3px;}
  .volume {display:flex;align-items:center;gap:8px;flex:1 1 100%;min-width:0;font-size:12px;color:var(--hh-muted);}
  .percent {min-width:12ch;font-variant-numeric:tabular-nums}
  .volume input[aria-busy=true] {opacity:.8}
  .volume input {flex:1;min-width:55px;accent-color:var(--hh-accent);min-height:44px;}
  .receipt {min-height:18px;line-height:1.45;border-top:1px solid var(--hh-line);padding-top:12px;margin:0;}
  .now-playing {container-type:inline-size;min-width:0}
  @container (max-width:700px) {
    .now-content {grid-template-columns:64px minmax(0,1fr);padding:12px;gap:12px}
    .transport,.receipt {grid-column:1/-1}
    .art-tile {width:100%}
    .now-copy h2 {font-size:21px;overflow-wrap:anywhere}
  }
  @media(max-width:1050px) {
    .now-content{grid-template-columns:minmax(88px,190px) minmax(0,1fr);align-items:center;}
    .transport,.receipt{grid-column:1/-1;}
    .art-tile{width:100%;}
  }
  @media(max-width:600px) {
    .now-content{grid-template-columns:84px minmax(0,1fr);gap:13px;padding:16px;}
    .art-tile{border-radius:11px;}
    h2{font-size:24px;}
    .transport{gap:8px;}
    button.play{width:56px;height:56px;}
  }
  .stage {display:contents}
  .banner .stage {display:grid;grid-template-columns:minmax(0,1fr);position:relative;isolation:isolate;overflow:hidden;align-items:center;
    gap:clamp(22px,5cqi,68px);padding:clamp(20px,6cqi,68px);background:#211f20;color:white}
  .backdrop,.illustrated::before {position:absolute;inset:0;width:100%;height:100%;z-index:-2}
  .backdrop {object-fit:cover;filter:blur(32px);transform:scale(1.22)}
  .illustrated::before {content:'';z-index:-1;background:linear-gradient(#100d102b,#171418da 51%,#191719 100%)}
  .cover {width:min(82%,340px);aspect-ratio:1;justify-self:center}
  .album {display:block;width:100%;height:100%;object-fit:contain;border-radius:12px;box-shadow:0 14px 36px #0005}
  .banner .now-content {grid-template-columns:minmax(0,1fr);padding:0;gap:20px;background:none;color:white;width:100%;max-width:560px;justify-self:center}
  .banner .now-copy {gap:4px;grid-template-columns:1fr auto;align-items:center}
  .banner .now-copy > :is(h2,p:not(.state,.eyebrow),small) {grid-column:1/-1}
  .banner h2 {font:650 clamp(21px,3cqi,32px)/1.18 system-ui,sans-serif;letter-spacing:-.025em;margin:8px 0 0}
  .banner .now-copy p {margin:0;color:#fffd;font-family:system-ui,sans-serif}
  .banner .now-copy p:not(.state,.eyebrow) {font-size:clamp(17px,2cqi,22px)}
  .banner .now-copy small,.banner .volume,.banner .receipt {color:#fffc}
  .banner .transport {column-gap:clamp(12px,6cqi,44px)}
  .banner button {color:white;background:transparent}
  .banner button:hover:not(:disabled) {background:#ffffff1f}
  .banner button :global(svg) {fill:currentColor;width:26px;height:26px}
  .banner button.play :global(svg) {width:36px;height:36px}
  .banner .volume input {accent-color:white}
  .timeline {display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px;color:#fffc;font:13px system-ui;font-variant-numeric:tabular-nums}
  .seek {appearance:none;cursor:pointer;width:100%;height:44px;margin:-15px 0 -12px;touch-action:pan-y;
    background:linear-gradient(to right,white var(--played),#ffffff40 var(--played)) center/100% 6px no-repeat}
  .seek::-webkit-slider-thumb {appearance:none;background:white;border-radius:50%;width:14px;height:14px}
  .seek::-moz-range-thumb {background:white;border:0;border-radius:50%;width:14px;height:14px}
  .seek:active::-webkit-slider-thumb {transform:scale(1.35)}
  .seek:disabled {opacity:.6;cursor:wait}
  progress {width:100%;height:6px;appearance:none;overflow:hidden;border:0;border-radius:9px;background:#ffffff40}
  progress::-webkit-progress-bar {background:transparent}
  progress::-webkit-progress-value {background:white;border-radius:9px}
  progress::-moz-progress-bar {background:white}
  @container (min-width:740px) {
    .banner .illustrated {grid-template-columns:minmax(0,36%) minmax(0,1fr);background:#191719}
    .illustrated::before {background:linear-gradient(105deg,#100d1033,#151215cc 44%,#171517ed)}
    .cover {width:min(100%,360px)}
  }
</style>
