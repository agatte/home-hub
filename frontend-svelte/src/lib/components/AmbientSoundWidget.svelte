<script>
  import { ambient } from '$lib/stores/ambient.js'
  import { apiPost } from '$lib/api.js'

  async function togglePlay() {
    if ($ambient.playing) {
      await apiPost('/api/ambient/pause')
    } else if ($ambient.sound) {
      await apiPost('/api/ambient/resume')
    }
  }

  async function selectSound(filename) {
    if (!filename) {
      await apiPost('/api/ambient/stop')
    } else {
      await apiPost('/api/ambient/play', { filename })
    }
  }

  async function toggleWeather() {
    await apiPost('/api/ambient/config', {
      weather_reactive: !$ambient.weather_reactive,
    })
  }

  $: hasSounds = $ambient.available_sounds && $ambient.available_sounds.length > 0
  // Active sound is a live internet-radio stream (vs a looping file)?
  $: activeIsStream = !!$ambient.sound && ($ambient.available_sounds || [])
    .some((s) => s.filename === $ambient.sound && s.kind === 'stream')
</script>

{#if hasSounds}
  <div class="ambient-content">
    <div class="ambient-main">
      <button class="ambient-play-btn" on:click={togglePlay} title={$ambient.playing ? 'Pause' : 'Play'}>
        <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          {#if $ambient.playing}
            <rect x="6" y="4" width="4" height="16" /><rect x="14" y="4" width="4" height="16" />
          {:else}
            <polygon points="5 3 19 12 5 21 5 3" />
          {/if}
        </svg>
      </button>

      <div class="ambient-info">
        <div class="ambient-sound-name">
          {$ambient.sound_label || 'Off'}
          {#if activeIsStream && $ambient.playing}
            <span class="ambient-live" title="Live internet-radio stream">live</span>
          {/if}
        </div>
        {#if $ambient.weather_override}
          <div class="ambient-source">
            <svg viewBox="0 0 24 24" width="10" height="10" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10Z" />
              <path d="M8 22v-2m4 2v-2m4 2v-2" />
            </svg>
            weather
          </div>
        {:else if $ambient.source === 'mode' && $ambient.playing}
          <div class="ambient-source">auto</div>
        {/if}
      </div>
    </div>

    <div class="ambient-controls">
      <select class="ambient-select" aria-label="Ambient sound" value={$ambient.sound || ''} on:change={(e) => selectSound(/** @type {HTMLSelectElement} */ (e.currentTarget).value)}>
        <option value="">None</option>
        {#each $ambient.available_sounds as s}
          <option value={s.filename}>{s.label}{s.kind === 'stream' ? ' · live' : ''}</option>
        {/each}
      </select>

      <a class="ambient-settings" href="/quiet-atlas/settings?section=audio">Sonos volume settings</a>
    </div>

    <button class="ambient-weather-toggle" class:active={$ambient.weather_reactive} on:click={toggleWeather}>
      <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10Z" />
      </svg>
      Weather sync {$ambient.weather_reactive ? 'on' : 'off'}
    </button>
  </div>
{:else}
  <div class="ambient-empty">No sounds available</div>
{/if}

<style>
  .ambient-content {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .ambient-main {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .ambient-play-btn {
    background: none;
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 50%;
    width: 40px;
    height: 40px;
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--text-primary);
    cursor: pointer;
    transition: background 0.2s, border-color 0.2s;
    flex-shrink: 0;
  }

  .ambient-play-btn:hover {
    background: rgba(255, 255, 255, 0.08);
    border-color: rgba(255, 255, 255, 0.25);
  }

  .ambient-info {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }

  .ambient-sound-name {
    font-family: var(--font-display);
    font-size: 22px;
    font-weight: 400;
    color: var(--text-primary);
    letter-spacing: 0.02em;
    line-height: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .ambient-source {
    display: flex;
    align-items: center;
    gap: 4px;
    font-family: var(--font-body);
    font-size: 10px;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }

  .ambient-live {
    display: inline-block;
    margin-left: 6px;
    padding: 1px 5px;
    border-radius: 4px;
    background: rgba(220, 60, 60, 0.18);
    color: #ff6b6b;
    font-family: var(--font-body);
    font-size: 9px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    vertical-align: middle;
  }

  .ambient-controls {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .ambient-select {
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 6px;
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 12px;
    padding: 6px 8px;
    cursor: pointer;
    outline: none;
    transition: border-color 0.2s;
  }

  .ambient-select:hover,
  .ambient-select:focus {
    border-color: rgba(255, 255, 255, 0.25);
  }

  .ambient-select option {
    background: #1a1a2e;
    color: #fff;
  }

  .ambient-settings {
    color: var(--text-primary);
    font-size: 13px;
    padding: 8px 0;
  }

  .ambient-weather-toggle {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    background: none;
    border: none;
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--text-muted);
    cursor: pointer;
    padding: 0;
    transition: color 0.2s;
  }

  .ambient-weather-toggle:hover {
    color: var(--text-secondary);
  }

  .ambient-weather-toggle.active {
    color: var(--text-secondary);
  }

  .ambient-empty {
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-muted);
    padding: 8px 0;
  }
</style>
