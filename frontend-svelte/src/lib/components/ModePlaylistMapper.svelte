<script>
  import { onMount, onDestroy } from 'svelte'
  import { requestMessage } from '$lib/requestErrors.js'
  import { apiGet, apiPost, apiDelete } from '$lib/api.js'

  const MODE_CONFIG = [
    { mode: 'gaming',   label: 'Gaming',   icon: '🎮' },
    { mode: 'working',  label: 'Working',  icon: '💻' },
    { mode: 'watching', label: 'Watching', icon: '🎬' },
    { mode: 'relax',    label: 'Relax',    icon: '🛋️' },
    { mode: 'social',   label: 'Party',    icon: '🎉' },
    { mode: 'cooking',  label: 'Cooking',  icon: '🍳' },
  ]

  const VIBES = [
    { value: '',           label: 'No vibe tag' },
    { value: 'energetic',  label: '⚡ Energetic' },
    { value: 'focus',      label: '🎯 Focus' },
    { value: 'mellow',     label: '🌙 Mellow' },
    { value: 'background', label: '🎧 Background' },
    { value: 'hype',       label: '🔥 Hype' },
  ]

  const path = '/api/music/mode-playlists'
  /** @type {Record<string, any[]> | null} */
  let mappings = null
  /** @type {Map<string, { title: string, supported: boolean }>} */
  let favorites = new Map()
  let mounted = true
  let busy = false
  let issue = ''

  /** @type {HTMLDivElement | undefined} */
  let panel

  // A closed Music drawer cannot show an inline warning in place of the toast.
  /** @param {unknown} error @param {string} fallback */
  function writeMessage(error, fallback) {
    return panel?.isConnected && !panel.closest('details:not([open])')
      ? requestMessage(error, fallback) : fallback
  }

  const emptyDraft = () => ({ title: '', vibe: '', autoPlay: false })
  /** @type {Record<string, ReturnType<typeof emptyDraft>>} */
  let addRowState = Object.fromEntries(MODE_CONFIG.map(({ mode }) => [mode, emptyDraft()]))

  // Sonos matches titles case-insensitively, preferring saved playlists over
  // cloud favorites. A display URI alone doesn't prove a shortcut can play.
  /** @param {any[]} items */
  function favoriteChoices(items) {
    const choices = new Map()
    for (const item of items) {
      if (typeof item?.title !== 'string' || !item.title.trim()) continue
      const key = item.title.toLowerCase()
      const playlist = item.source === 'playlist'
      if (choices.has(key) && (!playlist || choices.get(key).playlist)) continue
      const supported = item.playback_supported ?? playlist
      choices.set(key, { title: item.title, supported: supported === true, playlist })
    }
    return choices
  }

  async function loadData(context = '') {
    if (!mounted) return false
    try {
      const data = await apiGet(path, { cache: 'no-store' })
      if (!mounted) return false
      if (data?.status !== undefined && data.status !== 'ok') throw new Error()
      const ids = new Set()
      for (const { mode } of MODE_CONFIG) {
        const entries = data?.mappings?.[mode]
        if (!Array.isArray(entries)) throw new Error()
        for (const entry of entries) {
          if (entry?.mode !== mode || !Number.isSafeInteger(entry.id) || entry.id < 1
            || ids.has(entry.id) || typeof entry.favorite_title !== 'string' || !entry.favorite_title.trim()
            || typeof entry.auto_play !== 'boolean' || !(entry.vibe === null || typeof entry.vibe === 'string')) {
            throw new Error()
          }
          ids.add(entry.id)
        }
      }
      mappings = data.mappings
      favorites = favoriteChoices(Array.isArray(data.favorites) ? data.favorites : [])
      for (const [mode, draft] of Object.entries(addRowState)) {
        const choice = favorites.get(draft.title.toLowerCase())
        if (draft.title && (!choice?.supported || choice.title !== draft.title)) addRowState[mode] = emptyDraft()
      }
      return true
    } catch (error) {
      const reason = requestMessage(error,
        'The assignment list was incomplete or inconsistent. Check again before editing.')
      if (mounted) {
        mappings = null
        favorites = new Map()
        issue = [issue || context, 'Playlist assignments unavailable.', reason]
          .filter(Boolean).join(' ')
      }
      return false
    }
  }

  // Each read replaces the whole list. Keep edits and refreshes in order.
  async function checkAssignments() {
    if (busy) return
    busy = true
    issue = ''
    await loadData()
    if (mounted) busy = false
  }

  async function refreshFavorites() {
    if (busy) return
    busy = true
    issue = ''
    try {
      const result = await apiPost('/api/sonos/favorites/refresh')
      if (result?.status !== 'ok' || !Array.isArray(result.favorites)) throw new Error()
      await loadData()
    } catch (error) {
      if (mounted) {
        favorites = new Map()
        issue = 'Favorites refresh unconfirmed. ' + writeMessage(error, 'Check Sonos before refreshing again.')
      }
    }
    if (mounted) busy = false
  }

  onMount(() => { void checkAssignments() })
  onDestroy(() => { mounted = false })

  /** @param {string} mode */
  async function handleAdd(mode) {
    const row = addRowState[mode]
    const choice = favorites.get(row.title.toLowerCase())
    if (busy || !choice?.supported || choice.title !== row.title) return
    busy = true
    issue = ''
    const mapping = {
      mode,
      favorite_title: row.title,
      vibe: row.vibe || null,
      auto_play: row.autoPlay,
    }
    const warning = 'Playlist save unconfirmed.'
    /** @type {{status: string, id: number, mode: string, favorite_title: string, vibe: string | null} | undefined} */
    let result
    try {
      result = await apiPost(path, mapping)
    } catch (error) {
      if (mounted) issue = warning + ' ' + writeMessage(error, 'Check the reported assignment before trying again.')
    }

    // The write reply omits auto_play. Read it back once, even if the
    // reply was lost, and only display assignments reported by HomeHub.
    if (await loadData(warning)) {
      const saved = mappings?.[mode].find(entry => entry.id === result?.id)
      if (result?.status === 'ok' && result.mode === mode && result.favorite_title === mapping.favorite_title
        && result.vibe === mapping.vibe && saved?.favorite_title === mapping.favorite_title
        && saved.vibe === mapping.vibe && saved.auto_play === mapping.auto_play) {
        addRowState[mode] = emptyDraft()
      } else if (!issue) {
        issue = warning + ' Check the reported assignment and Auto setting before trying again.'
      }
    }
    if (mounted) busy = false
  }

  /** @param {string} mode @param {number} mappingId */
  async function handleRemove(mode, mappingId) {
    if (busy || !mappings) return
    busy = true
    issue = ''
    try {
      const result = await apiDelete(path + '/' + mappingId)
      if (result?.status !== 'ok' || result.id !== mappingId) throw new Error()
      if (mounted) mappings = { ...mappings, [mode]: mappings[mode].filter(entry => entry.id !== mappingId) }
    } catch (error) {
      if (!mounted) return
      issue = 'Removal unconfirmed. ' + writeMessage(error, 'Check the reported assignments before trying again.')
      await loadData()
    }
    if (mounted) busy = false
  }

  /** @param {string} vibe */
  function vibeLabel(vibe) {
    return VIBES.find((v) => v.value === (vibe || ''))?.label ?? 'Unknown tag'
  }
</script>

<div bind:this={panel} class="mode-playlist-mapper" aria-busy={busy}>
  {#if issue}
    <p class="mode-playlist-hint" role="alert">{issue}</p>
  {/if}
  {#if mappings}
    <button class="refresh-btn" on:click={refreshFavorites} disabled={busy} title="Refresh Sonos favorites">
      ↻ Refresh favorites
    </button>
    {#each MODE_CONFIG as { mode, label, icon } (mode)}
      {@const entries = mappings[mode]}
      <div class="mode-playlist-row">
        <div class="mode-playlist-mode">
          <span class="mode-playlist-icon">{icon}</span>
          <span class="mode-playlist-label">{label}</span>
        </div>
        <div class="mode-playlist-entries">
          {#each entries as entry (entry.id)}
            {@const broken = favorites.get(entry.favorite_title.toLowerCase())?.supported === false}
            <div class="mode-playlist-entry" class:entry-broken={broken}>
              <span class="entry-title">{entry.favorite_title}</span>
              {#if broken}
                <span
                  class="entry-warning"
                  title="HomeHub can’t play this favorite. Choose a supported playlist or album instead."
                >⚠ unsupported</span>
              {/if}
              {#if entry.vibe}
                <span class="entry-vibe">{vibeLabel(entry.vibe)}</span>
              {/if}
              <span class="entry-auto" class:auto-on={entry.auto_play} class:auto-off={!entry.auto_play}>
                {entry.auto_play ? 'Auto' : 'Manual'}
              </span>
              <button
                class="icon-btn remove-btn"
                on:click={() => handleRemove(mode, entry.id)}
                disabled={busy}
                title="Remove"
                aria-label="Remove {entry.favorite_title} from {label}"
              >×</button>
            </div>
          {/each}
          {#if favorites.size > 0}
            <div class="mode-playlist-add-row">
              <select
                class="setting-select mode-playlist-select"
                aria-label="Add favorite for {mode} mode"
                bind:value={addRowState[mode].title}
                disabled={busy}
              >
                <option value="">Add favorite…</option>
                {#each Array.from(favorites.values()) as fav (fav.title)}
                  <option value={fav.title} disabled={!fav.supported}>
                    {fav.title}{!fav.supported ? ' — unsupported' : ''}
                  </option>
                {/each}
              </select>
              <select
                class="setting-select vibe-select"
                aria-label="Vibe for {mode} mode"
                bind:value={addRowState[mode].vibe}
                disabled={!addRowState[mode].title || busy}
              >
                {#each VIBES as v (v.value)}
                  <option value={v.value}>{v.label}</option>
                {/each}
              </select>
              <button
                class="toggle-btn"
                class:toggle-on={addRowState[mode].autoPlay}
                aria-pressed={addRowState[mode].autoPlay}
                on:click={() => { addRowState[mode].autoPlay = !addRowState[mode].autoPlay; addRowState = { ...addRowState } }}
                disabled={!addRowState[mode].title || busy}
                title={addRowState[mode].autoPlay ? 'Auto-play on mode change' : 'Manual play only'}
              >
                {addRowState[mode].autoPlay ? 'Auto' : 'Manual'}
              </button>
              <button
                class="icon-btn add-btn"
                on:click={() => handleAdd(mode)}
                disabled={!addRowState[mode].title || busy}
                title="Add mapping"
                aria-label="Save favorite for {label}"
              >
                +
              </button>
            </div>
          {/if}
        </div>
      </div>
    {/each}
    {#if !favorites.size && !issue}
      <p class="mode-playlist-hint">
        No favorites were reported. Check Sonos and refresh favorites.
      </p>
    {/if}
  {:else if busy || !issue}
    <p class="mode-playlist-hint" role="status">Checking playlist assignments…</p>
  {:else}
    <button class="refresh-btn" on:click={checkAssignments}>Check assignments again</button>
  {/if}
</div>
