<script>
  import { createEventDispatcher, onMount } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { automation } from '$lib/stores/automation.js'
  import { connected } from '$lib/stores/connection.js'
  import { setManualMode } from '$lib/stores/init.js'

  import { socialMusicNotice } from '$lib/stores/sonos.js'
  import QuietAtlasNowPlaying from './QuietAtlasNowPlaying.svelte'
  import RoomLevel from './RoomLevel.svelte'

  const dispatch = createEventDispatcher()
  let pending = false
  let feedback = ''
  let music = 'Checking Sonos…'
  let chosen = ''
  let locked = false
  /** @type {{title:string,identity:string,source:string}[]} */
  let favorites = []
  /** @type {{party?:string,session_id?:number,drinks?:number,last_call?:boolean,sessions?:number,closed?:boolean,volume_cap?:number}} */
  let live = {}
  $: disabledReason = locked ? 'Open More → Unlock owner controls, then return to Household.'
    : !$connected || !$automation.house_state || $automation.dnd.enabled == null
    ? 'Waiting for HomeHub status.'
    : $automation.house_state !== 'home' ? 'Hosting requires Home and awake.'
    : $automation.dnd.enabled ? 'Do Not Disturb is on.' : ''

  onMount(() => {
    let mounted = true
    let reading = false
    async function read() {
      if (document.hidden || reading || locked) return
      reading = true
      try {
        const next = await apiGet('/api/music/hosting/live')
        if (mounted) live = next ?? {}
      } catch (error) {
        live = {}
        if (error instanceof Error && 'status' in error && error.status === 401) locked = true
      }
      finally {
        reading = false
        if (mounted) dispatch('hosting', !!live.session_id)
      }
    }
    apiGet('/api/music/hosting').then(data => {
      favorites = data.favorites ?? []
      if (favorites.some(item => item.identity === data.suggested)) chosen = data.suggested
      music = data.automatic ? 'Social can start mapped music when Sonos is idle.' : 'No automatic Social playlist.'
      if (!favorites.length) music += ' No playable favorites available.'
    }).catch(error => {
      if (error instanceof Error && 'status' in error && error.status === 401) locked = true
      music = locked ? '' : 'Could not load favorites. Reload Household to retry.'
    })
    void read()
    const timer = setInterval(read, 15000)
    document.addEventListener('visibilitychange', read)
    return () => { mounted = false; clearInterval(timer); document.removeEventListener('visibilitychange', read) }
  })

  async function start() {
    if (pending || disabledReason) return
    pending = true
    socialMusicNotice.set('')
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
      const item = favorites.find(f => f.identity === chosen)
      if (!item) return
      const result = await apiPost('/api/music/hosting/favorite',
        { identity: item.identity, title: item.title }, { timeout: 50000 })
      if (result?.status === 'started') {
        socialMusicNotice.set('')
        feedback = 'Playback verified · ' + item.title
      } else if (result?.reason === 'sonos_muted') {
        feedback = 'Sonos is muted. Unmute it in Sonos when you’re ready.'
      } else if (result?.reason === 'favorite_changed') {
        feedback = 'This favorite changed. Reload the list and select it again.'
      } else if (['manual_append_unverified','manual_playlist_unverified'].includes(result?.reason)) {
        feedback = 'Sonos could not confirm adding this favorite. Check the queue or try it in Sonos.'
      } else if (result?.status === 'suppressed') {
        feedback = 'Playback held. Check room mode, speaker source and queue capacity.'
      } else feedback = 'Check Sonos before retrying. Playback could not be verified.'
    } catch {
      feedback = 'Playback was not confirmed. Check Sonos before retrying.'
    } finally { pending = false }
  }
</script>

<div class="hosting">
  <strong>{$automation.mode === 'social' && $connected ? 'Social selected' : 'Host a gathering'}</strong>
  {#if locked}
    <p>Unlock HomeHub to see the live party and Sonos favorites.</p>
  {:else if live.session_id}
    <div class="live"><strong>{live.party || 'Bar open'} · {live.last_call ? 'Last call' : 'Open'}</strong>
      <p>{live.drinks} on the menu{live.sessions != null ? ' · ' + live.sessions + ' guest connections' : ''}</p>
      <p>Social keeps your current menu and requests the room lighting.</p>
    </div>
  {:else}
    <p>{live.closed ? 'Bar closed. ' : ''}Open a saved menu in Home Bar first. Social alone uses drinks ready from inventory.</p>
  {/if}
  <div class="actions">
    <button type="button" disabled={pending || !!disabledReason} on:click={start}>{live.session_id ? 'Start Social' : 'Start Social & open bar'}</button>
    <a href="#household-guests">Invite guests via Wi-Fi ↓</a>
  </div>
  <p>{music}</p>
  {#if $socialMusicNotice && $automation.mode === 'social'}<p role="status">{$socialMusicNotice}</p>{/if}
  <QuietAtlasNowPlaying let:paused let:resume>
    {#if !locked && (paused || favorites.length)}
      <div class="choices">
        {#if paused}
          <strong>Music is paused</strong>
          <p>Social keeps your queue paused until you choose what to play.</p>
          <button type="button" disabled={pending || !!disabledReason} on:click={() => {
            feedback = ''
            socialMusicNotice.set('')
            resume()
          }}>Resume current music</button>
        {/if}
        {#if favorites.length}
          <div class="actions">
            <select aria-label="Sonos favorite" bind:value={chosen} disabled={pending}>
              <option value="">Choose a Sonos favorite</option>
              {#each favorites as item}<option value={item.identity}>{item.title}{item.source === 'playlist' ? ' · Playlist' : ''}</option>{/each}
            </select>
            <button type="button" disabled={!chosen || pending || !!disabledReason} on:click={play}>{paused ? 'Start party playlist' : 'Play now'}</button>
          </div>
        {/if}
      </div>
    {/if}
  </QuietAtlasNowPlaying>
  <p role="status">{disabledReason || feedback}</p>
  {#if live.session_id && !live.last_call && !disabledReason && $automation.mode === 'social' && live.volume_cap}
    <RoomLevel session={live.session_id} cap={live.volume_cap} />
  {/if}
</div>

<style>
  .hosting { display:grid; gap:10px; min-width:0; grid-template-columns:minmax(0,1fr); border-top:1px solid var(--hh-line); padding-top:16px; }
  .live {padding:14px;border-radius:14px;background:var(--hh-control);overflow-wrap:anywhere}
  p { margin:0; color:var(--hh-muted); font-size:14px; line-height:1.5; }
  p[role=status] { color:var(--hh-ink); }
  p:empty { display:none; }
  .choices {display:grid;grid-template-columns:minmax(0,1fr);gap:10px;padding:16px;border-top:1px solid var(--hh-line)}
  .choices button {justify-content:center;flex:1 1 auto;overflow-wrap:anywhere}
  .choices > button {color:var(--hh-accent);border-color:currentColor}
  .actions { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
  a,button,select { display:flex; align-items:center; min-height:44px; font:inherit; font-size:14px; color:var(--hh-ink); padding:8px 12px; }
  a { color:var(--hh-accent); }
  button,select { background:var(--hh-control); border:1px solid var(--hh-line); border-radius:var(--hh-radius-control); cursor:pointer; }
  select { flex:1 1 185px; min-width:0; max-width:100%; font-size:16px; }
  option { color:CanvasText; background:Canvas; }
  button:disabled { opacity:.6; cursor:default; }
  :is(button,a,select):focus-visible { outline:3px solid var(--hh-focus); outline-offset:2px; }
</style>
