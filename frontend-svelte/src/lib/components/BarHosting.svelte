<script>
  import { createEventDispatcher, onMount } from 'svelte'
  import { apiGet } from '$lib/api.js'
  import { automation } from '$lib/stores/automation.js'
  import { connected } from '$lib/stores/connection.js'
  import { playFavorite, setManualMode } from '$lib/stores/init.js'

  const dispatch = createEventDispatcher()
  let pending = false
  let feedback = ''
  let music = 'Checking Sonos…'
  let chosen = ''
  /** @type {string[]} */
  let titles = []
  $: disabledReason = !$connected || !$automation.house_state || $automation.dnd.enabled == null
    ? 'Waiting for HomeHub status.'
    : $automation.house_state !== 'home' ? 'Hosting requires Home and awake.'
    : $automation.dnd.enabled ? 'Do Not Disturb is on.' : ''

  onMount(() => {
    apiGet('/api/music/mode-playlists').then(data => {
      /** @type {{title: string, uri: string, source: string, playback_supported?: boolean}[]} */
      const favorites = data.favorites || []
      titles = [...new Set(favorites
        .filter(f => f.title && !f.title.includes('/') && (f.playback_supported ?? Boolean(f.uri || f.source === 'playlist')))
        .map(f => f.title))]
      const automatic = (data.mappings?.social || []).some(
        /** @param {{auto_play: boolean}} entry */ entry => entry.auto_play)
      music = automatic ? 'Social can start mapped music when Sonos is idle.'
        : 'No automatic Social playlist.'
      if (!titles.length) music += ' No playable Sonos favorites available.'
    }).catch(() => { music = 'Sonos favorites unavailable.' })
  })

  async function start() {
    if (pending || disabledReason) return
    pending = true
    feedback = 'Requesting Social lighting and opening the bar…'
    try {
      let opened = false
      const result = await setManualMode('social', value => { opened = value })
      if (result === 'acknowledged') {
        feedback = opened ? 'Social accepted. Home Bar confirmed opening.'
          : 'Social accepted. Check Home Bar before inviting guests. Opening was not confirmed.'
        dispatch('refresh')
      } else {
        feedback = result === 'denied' ? 'Sign in as the owner to start Social.'
          : result === 'busy' ? 'Another mode request is in progress.'
          : 'Check the current mode and bar before retrying. The request was not confirmed.'
      }
    } finally { pending = false }
  }

  async function play() {
    if (!chosen || pending || disabledReason) return
    pending = true
    feedback = 'Requesting music…'
    try {
      await playFavorite(chosen)
      feedback = 'Sonos accepted the playback request.'
    } catch {
      feedback = 'Playback was not confirmed. Check Sonos before retrying.'
    } finally { pending = false }
  }
</script>

<div class="hosting">
  <strong>{$automation.mode === 'social' && $connected ? 'Social selected' : 'Host a gathering'}</strong>
  <p>Social requests the room lighting and opens ordering. For a short menu, start a party in Home Bar first. Otherwise guests see the full menu.</p>
  <div class="actions">
    <button type="button" disabled={pending || !!disabledReason} on:click={start}>Start Social &amp; open bar</button>
    <a href="#household-guests">Invite guests via Wi-Fi ↓</a>
  </div>
  <p>{music}</p>
  {#if titles.length}
    <div class="actions">
      <select aria-label="Sonos favorite" bind:value={chosen} disabled={pending}>
        <option value="">Choose a Sonos favorite</option>
        {#each titles as title}<option value={title}>{title}</option>{/each}
      </select>
      <button type="button" disabled={!chosen || pending || !!disabledReason} on:click={play}>Play now</button>
    </div>
  {/if}
  <p role="status">{disabledReason || feedback}</p>
</div>

<style>
  .hosting { display:grid; gap:10px; min-width:0; grid-template-columns:minmax(0,1fr); border-top:1px solid var(--hh-line); padding-top:16px; }
  p { margin:0; color:var(--hh-muted); font-size:14px; line-height:1.5; }
  p[role=status] { color:var(--hh-ink); }
  p:empty { display:none; }
  .actions { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
  a,button,select { display:flex; align-items:center; min-height:44px; font:inherit; font-size:14px; color:var(--hh-ink); padding:8px 12px; }
  a { color:var(--hh-accent); }
  button,select { background:var(--hh-control); border:1px solid var(--hh-line); border-radius:var(--hh-radius-control); cursor:pointer; }
  select { flex:1 1 185px; min-width:0; max-width:100%; font-size:16px; }
  option { color:CanvasText; background:Canvas; }
  button:disabled { opacity:.6; cursor:default; }
  :is(button,a,select):focus-visible { outline:3px solid var(--hh-focus); outline-offset:2px; }
</style>
