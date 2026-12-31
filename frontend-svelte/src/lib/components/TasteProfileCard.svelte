<script>
  import { onMount } from 'svelte'
  import { requestDetail, requestFailure } from '$lib/requestErrors.js'
  import GenreDonut from './GenreDonut.svelte'

  /** @type {any | null} */
  let profile = null
  let loading = true
  let importing = false
  let profileError = ''
  let importError = ''
  let importNotice = ''

  /** @param {unknown} value */
  function count(value) {
    return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
  }

  /** @param {any} value */
  function validProfile(value) {
    const genres = value?.genre_distribution
    const artists = value?.top_artists
    return count(value?.import_track_count) && count(value?.import_artist_count)
      && genres && typeof genres === 'object' && !Array.isArray(genres)
      && Object.values(genres).every(weight => Number.isFinite(weight) && weight >= 0 && weight <= 1)
      && Array.isArray(artists) && artists.every(a => typeof a?.name === 'string' && a.name && count(a.play_count))
      && new Set(artists.map(a => a.name)).size === artists.length
  }

  // The import returns at most ten ranked rows. The refreshed profile may
  // contain many more, and equally weighted genre keys can change order.
  /** @param {any} stats @param {any} current */
  function matchesSummary(stats, current) {
    if (stats.top_artists !== undefined) {
      const artists = current.top_artists.slice(0, 10)
      if (!Array.isArray(stats.top_artists) || stats.top_artists.length !== artists.length) return false
      for (const [i, artist] of stats.top_artists.entries()) {
        const row = artists[i]
        if (artist?.name !== row.name || artist.play_count !== row.play_count
            || artist.score !== row.score || JSON.stringify(artist.genres) !== JSON.stringify(row.genres)) return false
      }
    }
    if (stats.top_genres !== undefined) {
      const genres = current.genre_distribution
      const weights = Object.values(/** @type {Record<string, number>} */ (genres)).sort((a, b) => b - a).slice(0, 10)
      const seen = new Set()
      if (!Array.isArray(stats.top_genres) || stats.top_genres.length !== weights.length) return false
      for (const [i, pair] of stats.top_genres.entries()) {
        if (!Array.isArray(pair) || pair.length !== 2 || typeof pair[0] !== 'string' || seen.has(pair[0])
            || pair[1] !== weights[i] || pair[1] !== genres[pair[0]]) return false
        seen.add(pair[0])
      }
    }
    return true
  }

  async function fetchProfile() {
    profile = null
    profileError = ''
    try {
      const res = await fetch('/api/music/profile')
      if (!res.ok) throw requestFailure('GET', '/api/music/profile', res.status)
      const data = await res.json()
      if (data?.status === 'error' || (data?.profile !== null && !validProfile(data?.profile))) throw new Error()
      profile = data.profile
    } catch (e) {
      profileError = 'Taste profile unavailable. ' + requestDetail(e, 'Refresh to check your library.')
    } finally {
      loading = false
    }
  }

  onMount(() => { void fetchProfile() })

  /** @param {Event} e */
  async function handleImport(e) {
    const input = /** @type {HTMLInputElement} */ (e.target)
    const file = input.files?.[0]
    if (!file || importing) return
    const previousImport = profile?.last_import_at
    importing = true
    importError = ''
    importNotice = ''
    const formData = new FormData()
    formData.append('file', file)
    try {
      const res = await fetch('/api/music/import', { method: 'POST', body: formData })
      if (!res.ok) {
        if (res.status === 400 || res.status === 422) importError = 'Choose an Apple Music or iTunes library XML export.'
        else if (res.status === 413) importError = 'The upload is too large. Choose a library XML file under 50 MB.'
        else if ([401, 403, 429].includes(res.status)) throw requestFailure('POST', '/api/music/import', res.status)
        else throw new Error()
        return
      }

      const stats = await res.json()
      await fetchProfile()
      // An empty library returns zero counts without saving a profile.
      if (profileError) {
        importError = 'Import unconfirmed.'
      } else if (stats?.track_count === 0 && stats.artist_count === 0 && stats.genre_count === 0) {
        importError = 'No tracks were imported. Check the library XML for tracks.'
      } else if (stats?.status === 'error' || !profile || !count(stats?.track_count)
          || (previousImport && !(Date.parse(profile.last_import_at) > Date.parse(previousImport)))
          || stats.track_count !== profile.import_track_count || stats.artist_count !== profile.import_artist_count
          || stats.genre_count !== Object.keys(profile.genre_distribution).length) {
        importError = 'Import unconfirmed. Refresh to check the current profile before importing again.'
      } else if (!matchesSummary(stats, profile)) {
        importError = 'Import unconfirmed. The current profile differs from the uploaded library. Refresh before importing again.'
      } else {
        const tracks = stats.track_count === 1 ? ' track' : ' tracks'
        const artists = stats.artist_count === 1 ? ' artist' : ' artists'
        importNotice = 'Imported ' + stats.track_count + tracks + ' from ' + stats.artist_count + artists + '.'
      }
    } catch (err) {
      importError = 'Import unconfirmed. ' + requestDetail(err, 'Refresh to check your profile before importing again.')
    } finally {
      importing = false
      input.value = ''
    }
  }
</script>

<div class="taste-profile-card">
  {#if loading}
    <p role="status">Loading taste profile…</p>
  {:else if !profile}
    <div class="taste-profile-empty">
      {#if !profileError && !importError && !importing}
        <div class="taste-profile-empty-icon">
          <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
            <polyline points="17 8 12 3 7 8" />
            <line x1="12" y1="3" x2="12" y2="15" />
          </svg>
        </div>
        <p class="taste-profile-empty-text">Import your Apple Music library to build a taste profile</p>
        <p class="taste-profile-empty-hint">In iTunes, choose File → Library → Export Library.</p>
      {/if}
      <label class="action-btn taste-profile-import-btn" class:importing>
        {importing ? 'Importing…' : 'Import Library XML'}
        <input type="file" accept=".xml" on:change={handleImport} disabled={importing} hidden />
      </label>
    </div>
  {:else}
    <div class="taste-profile-header">
      <div class="taste-profile-stats">
        <div class="taste-profile-stat">
          <span class="taste-profile-stat-value">{profile.import_track_count.toLocaleString()}</span>
          <span class="taste-profile-stat-label">tracks</span>
        </div>
        <div class="taste-profile-stat">
          <span class="taste-profile-stat-value">{profile.import_artist_count.toLocaleString()}</span>
          <span class="taste-profile-stat-label">artists</span>
        </div>
        <div class="taste-profile-stat">
          <span class="taste-profile-stat-value">{Object.keys(profile.genre_distribution).length}</span>
          <span class="taste-profile-stat-label">genres</span>
        </div>
      </div>
      <label class="action-btn taste-profile-reimport" class:importing>
        {importing ? 'Importing…' : 'Re-import'}
        <input type="file" accept=".xml" on:change={handleImport} disabled={importing} hidden />
      </label>
    </div>

    <GenreDonut distribution={profile.genre_distribution} />

    {#if profile.top_artists && profile.top_artists.length > 0}
      <div class="taste-profile-top-artists">
        <h4 class="subsection-title">Top Artists</h4>
        <div class="top-artists-list">
          {#each profile.top_artists.slice(0, 8) as artist, i (artist.name)}
            <div class="top-artist-row">
              <span class="top-artist-rank">{i + 1}</span>
              <span class="top-artist-name">{artist.name}</span>
              <span class="top-artist-plays">{artist.play_count} plays</span>
            </div>
          {/each}
        </div>
      </div>
    {/if}
  {/if}
  {#if importNotice}<p class="taste-profile-success" role="status">{importNotice}</p>{/if}
  {#if importError || profileError}
    <p class="taste-profile-error" role="alert">{importError} {profileError}</p>
  {/if}
</div>
