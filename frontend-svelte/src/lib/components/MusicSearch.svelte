<script>
  import { onDestroy, onMount, tick } from 'svelte'
  import { ArrowLeft, ChevronRight, Disc3, ListMusic, Mic2, Music2, Play, Search, X } from 'lucide-svelte'
  import { apiPost } from '$lib/api.js'
  import { addError } from '$lib/stores/errors.js'
  import { dismissRequestToast, requestDetail } from '$lib/requestErrors.js'
  import { observeOwnerLock, ownerLockEvent } from '$lib/quietAtlas/ownerLockEvents.js'
  import { checkSavedLink, clearHints, hintLifetime, playbackProblem, queueUnconfirmed, savedLinkHelp, verifiedPlay } from '$lib/quietAtlas/musicPlaybackReport.js'

  const tabs = [
    { id: 'song', label: 'Songs', hint: 'Song title or artist' },
    { id: 'artist', label: 'Artists', hint: 'Artist or band' },
    { id: 'album', label: 'Albums', hint: 'Album title or artist' },
    { id: 'playlist', label: 'Playlists', hint: 'Filter by name (optional)' },
  ]
  const unlock = 'Open More → Unlock owner controls, then return to Music on your home network.'
  const expired = 'These results expired. Search again for fresh choices.'
  const uncertain = 'Playback was not confirmed. Check Sonos before trying again.'
  let kind = 'song'
  let query = ''
  let action = ''
  let note = ''
  let problem = ''
  let generation = 0
  /** @type {ReturnType<typeof setTimeout>} */
  let hintTimer
  let alive = true
  let limit = 5
  /** @type {HTMLInputElement} */
  let input
  /** @type {HTMLElement} */
  let heading
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let expiry
  /** @typedef {{ kind: string, title: string, artist?: string, album?: string, needs_check?: boolean, possible_match?: boolean, alternative?: string }} Item */
  /** @typedef {{ token: string, expires: number, items: Item[], group: number, parent: Item | null, used: (string|number)[] }} Page */
  /** @type {Page | null} */
  let page = null
  /** @type {Page | null} */
  let previous = null

  $: saved = kind === 'playlist'
  $: busy = Boolean(action)
  $: canSubmit = !busy && (saved || Boolean(query.trim()))
  $: hint = tabs.find(tab => tab.id === kind)?.hint

  function forget() {
    generation++
    clearTimeout(hintTimer)
    clearTimeout(expiry)
    page = previous = null
    limit = 5
    if (action !== 'play' && action !== 'queue') action = ''
  }
  onMount(() => observeOwnerLock(clearPrivate))
  function hide() {
    if (document.visibilityState === 'hidden') clearPrivate()
  }
  function clearPrivate() {
    forget()
    query = note = problem = ''
  }
  onDestroy(() => { alive = false; forget() })

  function expire() {
    if (previous && Date.now() >= previous.expires) previous = null
    if (!page) return
    if (Date.now() >= page.expires) {
      page = previous = null
      if (!action && !problem) note = expired
    } else {
      clearTimeout(expiry)
      expiry = setTimeout(expire, Math.max(1, Math.min(page.expires, previous?.expires ?? Infinity) - Date.now()))
    }
  }

  /** @param {string} next */
  function choose(next) {
    if (busy || kind === next) return
    forget()
    problem = note = ''
    if (next === 'playlist' || saved) query = ''
    kind = next
  }
  function reset() {
    if (busy) return
    forget()
    problem = note = query = ''
    input?.focus()
  }

  /** @param {any} item @param {string} type */
  function matches(item, type) {
    if (typeof item?.title !== 'string' || !item.title.trim()) return false
    if (type === 'playlist') return ['favorite','playlist'].includes(item.kind)
    return item.kind === type && typeof item.artist === 'string' && Boolean(item.artist.trim())
      && (type !== 'song' || (typeof item.album === 'string' && Boolean(item.album.trim())))
  }

  /** @param {any} data @param {Item|null} parent */
  function valid(data, parent) {
    const total = data?.items?.length
    const n = data?.group_size
    return data?.status === 'ready' && typeof data.token === 'string' && /^[\w-]{43}$/.test(data.token)
      && Number.isInteger(data.expires_in) && data.expires_in > 0 && data.expires_in <= 120
      && Array.isArray(data.items) && total > 0 && total <= 100
      && data.items.every(/** @param {any} item */ item => matches(item, parent ? 'song' : kind))
      && Number.isInteger(n) && (n === 0 || (parent?.kind === 'album' && n === total && n <= 16)
        || (parent?.kind === 'artist' && n >= 2 && n === Math.min(total, 5)))
  }

  /** @param {any} result */
  function hold(result) {
    if (result?.reason === 'owner_required') {
      window.dispatchEvent(new Event(ownerLockEvent))
      return unlock
    }
    if (result?.reason === 'catalog_limited') {
      const delay = result.retry_after
      return 'Apple Music search is busy. ' + (Number.isInteger(delay) && delay > 0 && delay <= 60
        ? 'Try again in ' + delay + (delay === 1 ? ' second.' : ' seconds.') : 'Give it a minute before trying again.')
    }
    return playbackProblem(result) || 'HomeHub could not verify the selection. Search again.'
  }

  /** @param {unknown} error @param {boolean} playing */
  function failure(error, playing, queueOnly = false) {
    const status = error instanceof Error && 'status' in error ? Number(error.status) : 0
    const detail = requestDetail(error, '')
    if (status === 401 || status === 403) {
      window.dispatchEvent(new Event(ownerLockEvent))
      return unlock
    }
    if (queueOnly) return status === 429 ? 'The hourly request limit was reached. Nothing was added. (429)' : queueUnconfirmed
    if (status === 429) return playing
      ? 'The hourly Play limit was reached. No new play request was sent to Sonos. (429)'
      : 'Too many searches. Give it a minute before searching again. (429)'
    return playing ? uncertain : (detail || 'Music search could not reach HomeHub. Check your connection.')
  }

  /** @param {number | null} [index] */
  async function browse(index = null) {
    if (busy || !alive || (index === null && !canSubmit)) return
    expire()
    const parent = index === null ? null : page?.items[index] ?? null
    if (index !== null && (!page || !parent || !['album', 'artist'].includes(parent.kind))) return
    if (!parent) forget()
    const stamp = ++generation
    const started = Date.now()
    note = problem = ''
    action = parent ? 'tracks' : 'search'
    try {
      const data = parent
        ? await apiPost('/api/music/search/tracks', { token: page?.token, index }, { timeout: 20000 })
        : await apiPost('/api/music/search', { kind, term: query.trim() }, { timeout: 20000 })
      if (!alive || generation !== stamp) return
      if (data?.status === 'suppressed') {
        if (data.reason === 'selection_expired') forget()
        problem = hold(data)
      } else if (data?.status === 'empty' && Array.isArray(data.items) && data.items.length === 0) {
        note = parent ? 'Apple returned no playable songs for that result. Try another release.'
          : saved ? 'No saved Sonos choices match. Clear the name to browse playlists and favorites.'
          : 'No matches in the US Apple Music catalog. Try another title or artist.'
      } else if (!valid(data, parent)) {
        problem = 'The search response was incomplete. Search again to refresh it.'
      } else {
        previous = parent ? page : null
        page = { token: data.token, items: data.items, expires: started + data.expires_in * 1000,
          parent, group: data.group_size, used: [] }
        if (saved && page.items.some(item => item.needs_check)) {
          hintTimer = setTimeout(() => {
            if (page && page.token === data.token) page.items = clearHints(page.items)
          }, hintLifetime(data.items))
        }
        limit = 5
        expire()
        if (!page) note = expired
        if (parent) {
          await tick()
          if (alive && stamp === generation) heading?.focus()
        }
      }
    } catch (error) {
      if (alive && generation === stamp) problem = failure(error, false)
      else dismissRequestToast(error)
    } finally {
      if (alive && generation === stamp) action = ''
    }
  }

  async function back() {
    if (busy) return
    expire()
    if (!previous) return
    page = previous
    previous = null
    limit = 5
    note = problem = ''
    expire()
    await tick()
    heading?.focus()
  }

  /** @param {number | 'group'} index */
  async function submitSelection(index, queueOnly = false) {
    if (busy || !alive) return
    expire()
    if (!page || page.used.includes(index)) return
    const selected = typeof index === "number" ? page.items[index] : null
    const token = page.token
    page.used = [...page.used, index]
    const stamp = generation
    action = queueOnly ? 'queue' : 'play'
    problem = note = ''
    try {
      const data = await apiPost(queueOnly ? '/api/music/search/queue' : '/api/music/search/play', { token, index }, { timeout: 65000 })
      const started = queueOnly ? '' : verifiedPlay(data, 'Sonos confirmed playback.')
      const queued = queueOnly && data?.status === 'queued' && data.reason === 'manual_queue_added'
      if (!alive || stamp !== generation) {
        if (!started && !queued) {
          if (queueOnly) addError(data?.status === 'suppressed' ? 'HomeHub did not add that selection.' : queueUnconfirmed)
          else addError(data?.status === 'suppressed' ? 'Sonos did not start that selection.' : uncertain)
        }
        return
      }
      if (started && data.reason === 'advancing_playback_verified' && page && saved) page.items = clearHints(page.items)
      if (selected?.kind === 'favorite' && checkSavedLink(data)) {
        forget()
        problem = playbackProblem(data) + ' Browse again to see any possible replacement. ' + savedLinkHelp(selected.alternative)
      } else if (queued) note = 'Added to the Sonos queue. Search or browse again to play this selection now.'
      else if (started) note = started
      else if (data?.status === 'suppressed') {
        if (['selection_expired', 'selection_used'].includes(data.reason)) forget()
        problem = hold(data)
      } else {
        forget()
        problem = playbackProblem(data, queueOnly)
      }
    } catch (error) {
      // Keep the normal request toast if a write failed after leaving Music.
      if (!alive || stamp !== generation) return
      forget()
      problem = failure(error, true, queueOnly)
    } finally {
      if (alive) action = ''
    }
  }

  /** @param {Item} item */
  function byline(item) {
    if (item.kind === 'artist') return 'Artist'
    if (item.kind === 'playlist') return 'Sonos playlist'
    if (item.kind === 'favorite') return 'Sonos favorite'
    return item.kind === 'song' && item.album !== page?.parent?.title ? item.artist + ' · ' + item.album : item.artist
  }
</script>

<svelte:document on:visibilitychange={hide} />

<section class="catalog" aria-labelledby="catalog-title">
  <div class="intro">
    <span class="eyebrow"><ListMusic size={16} aria-hidden="true" /> SEARCH</span>
    <h2 id="catalog-title">Find music</h2>
  </div>
  <div class="tabs" role="group" aria-label="Search by">
    {#each tabs as tab}
      <button type="button" aria-pressed={tab.id === kind} disabled={busy} on:click={() => choose(tab.id)}>
        {tab.label}
      </button>
    {/each}
  </div>
  <form role="search" aria-label="Find music" on:submit|preventDefault={() => browse()}>
    <div class="field">
      <Search size={18} aria-hidden="true" />
      <input bind:this={input} bind:value={query} type="text" inputmode="search" enterkeyhint="search"
        disabled={busy} maxlength="120" placeholder={hint} aria-label={hint} aria-describedby="search-source"
        spellcheck="false" autocomplete="off" autocorrect="off" autocapitalize="none"
        on:input={() => { forget(); problem = note = '' }} />
      {#if query}
        <button type="button" class="reset" aria-label="Clear search" disabled={busy} on:click={reset}><X size={17} /></button>
      {/if}
    </div>
    <button type="submit" class="primary" disabled={!canSubmit}>
      {action === 'search' ? 'Searching…' : saved && !query.trim() ? 'Browse' : 'Search'}
    </button>
  </form>
  <p id="search-source">{saved
    ? 'Search your Sonos playlists and favorites by name. Leave the field empty to browse. Play keeps shuffle and repeat. Sonos may play earlier queue entries next.'
    : 'Search the US Apple Music catalog. No import or favorite needed.'}</p>

  {#if problem}
    <p class="feedback warning" role="alert">{problem}</p>
  {:else if note || busy}
    <p class="feedback" role="status">{note || (action === 'play' ? 'Checking the queue and starting on Sonos…'
      : action === 'queue' ? 'Adding to the Sonos queue…'
      : action === 'tracks' ? 'Checking the track list…' : saved ? 'Checking Sonos…' : 'Searching Apple Music…')}</p>
  {/if}
  {#if page}
    <div class="results">
      {#if previous}
        <button class="back" disabled={busy} on:click={back}><ArrowLeft size={16} aria-hidden="true" /> Back to results</button>
      {/if}
      <h3 tabindex="-1" bind:this={heading}>{page.parent?.title ?? (saved ? 'Saved on Sonos' : 'Apple Music')}</h3>
      {#if saved && page.items.length === 100}
        <p>Showing the first 100 matches. Enter part of a name to narrow the list.</p>
      {/if}
      {#if page.parent?.kind === 'album'}
        <p>{page.parent.artist}</p>
      {/if}
      {#if page.parent && !page.group && page.parent.kind === 'album'}
        <p>Choose a song below. Album Play needs a complete track list of up to 16 songs.</p>
      {/if}
      {#if page.group}
        <button class="primary group" disabled={busy || page.used.includes('group')} on:click={() => submitSelection('group')}>
          <Play fill="currentColor" size={15} aria-hidden="true" />
          {page.parent?.kind === 'artist' ? 'Play first ' + page.group + ' songs' : 'Play album · ' + page.group}
        </button>
      {/if}
      {#if page.parent || saved || kind === 'song'}
        <p class="policy">Play now keeps your queue and may lower the volume. If HomeHub can’t verify a match in the queue, it may add your pick.
          {#if saved}A cloud favorite may play the previously queued version.{/if}
          Add to queue adds a copy without sending Play.</p>
      {/if}
      <ol>
        {#each page.items.slice(0, limit) as item, i}
          {@const openable = item.kind === 'album' || item.kind === 'artist'}
          <li>
            <div class="badge" aria-hidden="true">
              {#if page.parent}{i + 1}
              {:else if item.kind === 'artist'}<Mic2 size={19} />
              {:else if item.kind === 'album'}<Disc3 size={20}/>
              {:else if saved}<ListMusic size={19} />
              {:else}<Music2 size={18} />{/if}
            </div>
            <div class="copy">
              <strong>{item.title}</strong><small>{byline(item)}</small>
              {#if item.kind === 'playlist' && item.needs_check}
                <small>Recent failure · Check the queue before retrying</small>
              {:else if saved && item.possible_match}
                <small>Possible replacement · Check the contents before playing</small>
              {:else if item.kind === 'favorite'}
                <details>
                  <summary>{item.needs_check ? 'Recent failure · Check saved link' : 'Check saved versions'}</summary>
                  <p>{savedLinkHelp(item.alternative)}</p>
                </details>
              {/if}
            </div>
            {#if openable}
              <button class="result" aria-label={'Songs by ' + (item.kind === 'album' ? item.artist + ' on ' : '') + item.title}
                disabled={busy} on:click={() => browse(i)}>Songs <ChevronRight size={15} aria-hidden="true"/></button>
            {:else}
              {@const label = item.title + (item.artist ? ' by ' + item.artist : ' · ' + byline(item))}
              <div class="actions">
                <button class="result" aria-label={'Play now ' + label + ' on Sonos'}
                  disabled={busy || page.used.includes(i)} on:click={() => submitSelection(i)}>
                  <Play size={13} fill="currentColor" aria-hidden="true" /> Play now
                </button>
                <button class="result" aria-label={'Add to queue ' + label}
                  disabled={busy || page.used.includes(i)} on:click={() => submitSelection(i, true)}>Add to queue</button>
              </div>
            {/if}
          </li>
        {/each}
      </ol>
      {#if limit < page.items.length}
        <button class="more" disabled={busy} on:click={() => limit += 10}>Show more · {limit} of {page.items.length}</button>
      {/if}
    </div>
  {/if}
</section>

<style>
  .catalog,.results,.intro,.copy { display:grid; min-width:0; }
  .catalog { gap:12px; padding:clamp(4px,1vw,12px) 0; }
  .intro { gap:8px; }
  .eyebrow { display:flex; align-items:center; gap:7px; color:var(--hh-accent); font-size:10px; font-weight:750; letter-spacing:.14em; }
  h2,h3,strong { color:var(--hh-ink); margin:0; }
  h2 { font:500 clamp(30px,4vw,44px)/1.12 var(--hh-display); letter-spacing:-.035em; }
  h3 { font:500 24px/1.2 var(--hh-display); letter-spacing:-.02em; overflow-wrap:anywhere; }
  p,small { color:var(--hh-muted); margin:0; font-size:13px; line-height:1.5; overflow-wrap:anywhere; }
  .tabs,form { background:var(--hh-panel-deep); border:1px solid var(--hh-line); border-radius:16px; }
  .tabs { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); padding:4px; gap:2px; }
  button { font:inherit; font-size:13px; font-weight:650; cursor:pointer; min-height:44px; border:1px solid transparent;
    display:inline-flex; align-items:center; justify-content:center; gap:6px; border-radius:12px; color:var(--hh-accent); background:none; }
  .tabs button { color:var(--hh-muted); padding:5px 1px; }
  button:hover:not(:disabled) { background:var(--hh-control-hover); color:var(--hh-ink); }
  .tabs button[aria-pressed="true"] { background:var(--hh-control-hover); color:var(--hh-ink); border-color:var(--hh-line); }
  button:focus-visible, input:focus-visible { outline:2px solid var(--hh-accent); outline-offset:1px; }
  button:disabled { opacity:.55; cursor:default; }
  form { display:flex; gap:4px; align-items:center; padding:6px; min-width:0; }
  .field { flex:1; min-width:0; display:flex; align-items:center; gap:6px; padding-left:7px; color:var(--hh-muted); }
  input { font:inherit; font-size:16px; color:var(--hh-ink); background:transparent; border:none; padding:6px 2px; border-radius:6px;
    min-width:0; width:100%; min-height:44px; flex:1; }
  input::placeholder { color:var(--hh-muted); opacity:1; }
  .reset { width:40px; flex-shrink:0; color:var(--hh-muted); }
  .primary { background:var(--hh-accent); color:var(--hh-panel-deep); padding:8px 15px; }
  .feedback { padding:12px; border:1px solid var(--hh-line); border-radius:12px; color:var(--hh-ink); background:var(--hh-control-hover); }
  .feedback.warning { border-color:var(--hh-accent); }
  .results { gap:9px; }
  .group,.back { justify-self:start; }
  .policy { font-size:12px; }
  ol { margin:0; padding:0; list-style:none; }
  li { display:grid; align-items:center; grid-template-columns:38px minmax(0,1fr) auto; gap:12px; padding:12px 0; border-top:1px solid var(--hh-line); }
  .copy details { font-size:13px; line-height:1.45; overflow-wrap:anywhere }
  .copy summary { cursor:pointer; color:var(--hh-accent); padding:8px 0 }
  .copy details p { margin:0 0 6px }
  .badge { width:38px; height:38px; display:grid; place-items:center; border-radius:11px; color:var(--hh-accent); background:var(--hh-control-hover); font-size:13px; }
  .copy { gap:3px; overflow-wrap:anywhere; line-height:1.35; }
  strong { font-size:15px; }
  small { font-size:12px; }
  .result,.more { border-color:var(--hh-line); padding:6px 11px; }
  .actions { display:flex; flex-wrap:wrap; gap:8px; }
  @media (max-width:600px) {
    .actions { grid-column:1/-1; }
    .actions button { flex:1 1 105px; }
  }
  @media (max-width:450px) {
    .tabs button { font-size:12px; }
    li { grid-template-columns:minmax(0,1fr) auto; gap:8px; }
    .badge,.field > :global(svg) { display:none; }
    .field { gap:2px; padding-left:2px; }
    .primary,.result { padding:7px 10px; }
  }
</style>
