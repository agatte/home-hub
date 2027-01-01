<script>
  import { createEventDispatcher, onMount } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { dismissRequestToast, requestDetail } from '$lib/requestErrors.js'
  import { addError } from '$lib/stores/errors.js'
  import { observeOwnerLock, ownerLockEvent } from '$lib/quietAtlas/ownerLockEvents.js'
  import { checkSavedLink, clearHints, hintLifetime, playbackProblem, savedLinkHelp, verifiedPlay } from '$lib/quietAtlas/musicPlaybackReport.js'
  import { automation } from '$lib/stores/automation.js'
  import { connected } from '$lib/stores/connection.js'
  import { setManualMode } from '$lib/stores/init.js'

  import { socialMusicNotice } from '$lib/stores/sonos.js'
  import QuietAtlasNowPlaying from './QuietAtlasNowPlaying.svelte'
  import RoomLevel from './RoomLevel.svelte'

  const dispatch = createEventDispatcher()
  let pending = false
  let feedback = ''
  /** @type {ReturnType<typeof setTimeout>} */
  let hintTimer
  let mounted = false
  let locked = false
  let barStatus = 'Checking Home Bar…'
  let music = 'Checking Sonos…'
  let chosen = ''
  /** @type {{title:string,identity:string,source:string,needs_check?:boolean,possible_match?:boolean,alternative?:string}[]} */
  let favorites = []
  /** @type {{party?:string,session_id?:number,drinks?:number,last_call?:boolean,sessions?:number,closed?:boolean,volume_cap?:number}} */
  let live = {}
  $: disabledReason = locked ? 'Open More → Unlock owner controls, then return to Household.'
    : !$connected || !$automation.house_state || $automation.dnd.enabled == null
    ? 'Waiting for HomeHub status.'
    : $automation.house_state !== 'home' ? 'Hosting requires Home and awake.'
    : $automation.dnd.enabled ? 'Do Not Disturb is on.' : ''

  function lockOwner() {
    if (!mounted || locked) return
    locked = true
    live = {}
    clearTimeout(hintTimer)
    favorites = []
    chosen = music = ''
    if (feedback === 'Requesting music…') feedback = ''
    dispatch('hosting', false)
  }

  /** @param {unknown} error */
  function needsUnlock(error, write = false) {
    // A late read is redundant after lock. An unconfirmed Play still matters.
    if (!write && (!mounted || locked)) {
      dismissRequestToast(error)
      return true
    }
    if (!(error instanceof Error && 'status' in error && (error.status === 401 || error.status === 403))) return false
    dismissRequestToast(error)
    window.dispatchEvent(new Event(ownerLockEvent))
    return true
  }

  onMount(() => {
    mounted = true
    const stopObserving = observeOwnerLock(lockOwner)
    let reading = false
    async function read() {
      if (document.hidden || reading || locked) return
      reading = true
      try {
        const next = await apiGet('/api/music/hosting/live')
        if (!mounted || locked) return
        const valid = next && next.stale !== true && (next.status === undefined || next.status === 'ok')
        const open = valid && next.closed !== true && Number.isSafeInteger(next.session_id) && next.session_id > 0
        const closed = valid && next.closed === true && next.session_id == null
        live = open || closed ? next : {}
        barStatus = open || closed ? '' : 'Home Bar didn’t report whether a menu is open. Check the bar before starting Social.'
      } catch (error) {
        if (needsUnlock(error)) return
        live = {}
        barStatus = 'Home Bar status unavailable. ' + requestDetail(error, 'Check the connection to HomeHub.')
      } finally {
        reading = false
        if (mounted && !locked) dispatch('hosting', !!live.session_id)
      }
    }
    apiGet('/api/music/hosting').then(data => {
      if (!mounted || locked) return
      if (data?.stale === true || (data?.status !== undefined && data.status !== 'ok') ||
          typeof data?.automatic !== 'boolean' || !Array.isArray(data.favorites) ||
          !data.favorites.every(item => typeof item?.title === 'string' && item.title.trim() &&
            typeof item.identity === 'string' && item.identity.trim())) {
        music = 'The Sonos favorites report was incomplete. Reload Household to check again.'
        return
      }
      favorites = data.favorites
      if (favorites.some(item => item.needs_check)) {
        hintTimer = setTimeout(() => { favorites = clearHints(favorites) }, hintLifetime(data.favorites))
      }
      if (favorites.some(item => item.identity === data.suggested)) chosen = data.suggested
      music = data.automatic ? 'Social can start mapped music when Sonos is stopped with an empty queue in Normal mode.' : 'No automatic Social playlist.'
      if (!favorites.length) music += ' HomeHub couldn’t verify any playable favorites. Check Sonos or search for music.'
    }).catch(error => {
      if (needsUnlock(error)) return
      music = 'Sonos favorites unavailable. ' + requestDetail(error, 'Reload Household to check the connection.')
    })
    void read()
    const timer = setInterval(read, 15000)
    document.addEventListener('visibilitychange', read)
    return () => { mounted = false; stopObserving(); clearTimeout(hintTimer); clearInterval(timer); document.removeEventListener('visibilitychange', read) }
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
      if (!item) {
        feedback = 'This favorite is no longer listed. Reload Household and choose again.'
        return
      }
      const result = await apiPost('/api/music/hosting/favorite',
        { identity: item.identity, title: item.title }, { timeout: 50000 })
      const started = verifiedPlay(result)
      if (!mounted) {
        if (!started) addError(result?.status === 'suppressed' ? 'Sonos did not start that favorite.' : 'Playback was not confirmed. Check Sonos before retrying.')
        return
      }
      if ((started && result.reason === 'advancing_playback_verified') || checkSavedLink(result)) favorites = clearHints(favorites)
      if (!locked && item.source === 'favorite' && checkSavedLink(result)) {
        feedback = playbackProblem(result) + ' Reopen Household to see any possible replacement. ' + savedLinkHelp(item.alternative)
        chosen = ''
      } else if (started) {
        socialMusicNotice.set('')
        feedback = started
      } else if (result?.reason === 'sonos_muted') {
        feedback = 'Sonos is muted. Unmute it in Sonos when you’re ready.'
      } else if (result?.reason === 'favorite_changed') {
        feedback = 'This favorite changed. Reload the list and select it again.'
      } else if (result?.status === 'suppressed') {
        feedback = playbackProblem(result) || 'Playback held. No specific reason was available.'
      } else {
        feedback = playbackProblem(result)
      }
    } catch (error) {
      if (mounted) feedback = needsUnlock(error, true)
        ? '' : requestDetail(error, 'Playback was not confirmed. Check Sonos before retrying.')
    } finally { pending = false }
  }
</script>

<div class="hosting">
  <strong>{$automation.mode === 'social' && $connected ? 'Social selected' : 'Host a gathering'}</strong>
  {#if locked}
    <p>Unlock HomeHub to see the live party and Sonos favorites.</p>
  {:else if barStatus}
    <p role="status">{barStatus}</p>
  {:else if live.session_id}
    <div class="live"><strong>{live.party || 'Bar open'} · {live.last_call ? 'Last call' : 'Open'}</strong>
      <p>{Number.isSafeInteger(live.drinks) ? live.drinks + ' on the menu' : 'Menu count unavailable'}{live.sessions != null ? ' · ' + live.sessions + ' guest connections' : ''}</p>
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
  <QuietAtlasNowPlaying banner let:paused let:resume>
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
          <p>Playing a favorite keeps shuffle and repeat. HomeHub may reuse a queued copy, even if the cloud favorite has changed. Sonos may play earlier queue entries next.</p>
          <div class="actions">
            <select aria-label="Sonos favorite" bind:value={chosen} disabled={pending}>
              <option value="">Choose a Sonos favorite</option>
              {#each favorites as item}<option value={item.identity}>{item.title}{item.source === 'playlist' ? ' · Playlist' : ''}{item.needs_check ? ' · Check link' : item.possible_match ? ' · Possible replacement' : ''}</option>{/each}
            </select>
            <button type="button" disabled={!chosen || pending || !!disabledReason} on:click={play}>{paused ? 'Start party playlist' : 'Play now'}</button>
          </div>
        {/if}
      </div>
    {/if}
  </QuietAtlasNowPlaying>
  {#if !locked}
    <a class="find" href="/quiet-atlas/music">Find music without a favorite <span aria-hidden="true">→</span></a>
  {/if}
  {#if disabledReason}<p role="status">{disabledReason}</p>{/if}
  {#if feedback}<p role="status">{feedback}</p>{/if}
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
  .find { justify-self:start; padding-left:0; gap:6px; }
  button,select { background:var(--hh-control); border:1px solid var(--hh-line); border-radius:var(--hh-radius-control); cursor:pointer; }
  select { flex:1 1 185px; min-width:0; max-width:100%; font-size:16px; }
  option { color:CanvasText; background:Canvas; }
  button:disabled { opacity:.6; cursor:default; }
  :is(button,a,select):focus-visible { outline:3px solid var(--hh-focus); outline-offset:2px; }
</style>
