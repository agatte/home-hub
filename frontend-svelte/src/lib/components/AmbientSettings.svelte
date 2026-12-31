<script>
  import { onDestroy } from 'svelte'
  import { ambient } from '$lib/stores/ambient.js'
  import { apiPost } from '$lib/api.js'
  import { requestMessage } from '$lib/requestErrors.js'
  import Slider from '$lib/components/Slider.svelte'

  /** @type {Record<string, string>} */
  const MODE_LABELS = {
    working: 'Working',
    gaming: 'Gaming',
    relax: 'Relax',
    cooking: 'Cooking',
    idle: 'General',
    social: 'Social',
  }

  let alive = true
  onDestroy(() => { alive = false })
  let saving = 0
  // The service can publish the new state before the POST finishes.
  let needsPlaybackReport = false
  $: if ($ambient) needsPlaybackReport = false
  /** @type {Record<string, { error?: string }>} */
  let feedback = {}

  /**
   * The POST acknowledges the request. Only the ambient store reports
   * the current choices and whether Sonos actually started playback.
   * @param {string} key
   * @param {string} path
   * @param {Record<string, unknown>} body
   * @param {string} fallback
   */
  async function send(key, path, body, fallback) {
    const attempt = {}
    feedback[key] = attempt
    saving++
    if (key === 'playback' || (key === 'sonos' && canStop)) needsPlaybackReport = true
    let error = ''
    try {
      const reply = await apiPost(path, body)
      if (reply?.status !== 'ok') error = fallback
    } catch (e) {
      if (!alive) return
      error = requestMessage(e, fallback)
    } finally {
      saving--
    }
    // Sliders can submit a new level before an earlier reply arrives.
    if (error && feedback[key] === attempt) feedback[key] = { error }
  }

  /** @param {string} key @param {string} label @param {Record<string, unknown>} body */
  function patch(key, label, body) {
    return send(key, '/api/ambient/config', body,
      label + ' change unconfirmed. Refresh to check the saved setting before trying again.')
  }

  function toggleSonos() {
    return patch('sonos', 'Play on Sonos', { sonos_enabled: !$ambient.sonos_enabled })
  }

  function togglePlay() {
    return $ambient.playing
      ? send('playback', '/api/ambient/pause', {}, 'Pause unconfirmed. Check Sonos before trying again.')
      : send('playback', '/api/ambient/resume', {}, 'Resume unconfirmed. Check the selected sound and make sure Sonos is available.')
  }

  function stopSound() {
    return send('playback', '/api/ambient/stop', {}, 'Stop unconfirmed. Check Sonos before trying again.')
  }

  /** @param {number} v */
  function setPresentVolume(v) {
    return patch('present', 'Default volume', { sonos_present_volume: v })
  }

  /** @param {number} v */
  function setAwayVolume(v) {
    return patch('away', 'Away volume', { sonos_away_volume: v })
  }

  /** @param {string} mode @param {number|null} v */
  function setModeVolume(mode, v) {
    return patch(mode + '.volume', MODE_LABELS[mode] + ' volume', { sonos_mode_volume_overrides: { [mode]: v } })
  }

  /** @param {string} mode @param {HTMLSelectElement} select */
  function setModeSound(mode, select) {
    const filename = select.value || null
    select.value = $ambient.mode_sounds?.[mode] || ''
    return patch(mode + '.sound', MODE_LABELS[mode] + ' sound', { mode_sounds: { [mode]: filename } })
  }

  /** @param {string} mode @param {HTMLInputElement} input */
  function setModeAutoPlay(mode, input) {
    const on = input.checked
    input.checked = $ambient.mode_auto_play?.[mode] || false
    return patch(mode + '.auto', MODE_LABELS[mode] + ' auto-play', { mode_auto_play: { [mode]: on } })
  }

  // Resolve effective Sonos volume for a mode (override or default).
  /** @param {string} mode */
  function effectiveVolume(mode) {
    const overrides = $ambient.sonos_mode_volume_overrides || {}
    if (mode in overrides) return overrides[mode]
    return $ambient.sonos_present_volume
  }

  /** @param {string} mode */
  function hasOverride(mode) {
    const overrides = $ambient.sonos_mode_volume_overrides || {}
    return mode in overrides
  }

  /** @param {unknown} value */
  function isVolume(value) {
    return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 60
  }

  /** @param {unknown} map @param {(value: unknown) => boolean} valid */
  function isModeMap(map, valid) {
    return map !== null && typeof map === 'object' && !Array.isArray(map) && Object.values(map).every(valid)
  }

  $: suppressed = Array.isArray($ambient?.suppressed_modes)
    ? $ambient.suppressed_modes : ['watching', 'gameday', 'sleeping']
  $: sounds = $ambient?.available_sounds
  $: hasSounds = Array.isArray(sounds) && sounds.length > 0
    && sounds.every(s => typeof s?.filename === 'string' && s.filename && typeof s.label === 'string')
    && new Set(sounds.map(s => s.filename)).size === sounds.length
  // Full reports include sound_url even without a selection. The initial
  // store, also retained when the first read fails, has only an empty list.
  $: emptyReport = Array.isArray(sounds) && sounds.length === 0 && Object.hasOwn($ambient, 'sound_url')
  // A list alone cannot tell us whether to turn Sonos on or off, or which
  // volumes and mode choices to show. Stop only needs evidence of a sound.
  $: selected = typeof $ambient?.sound === 'string' && !!$ambient.sound
  $: canStop = selected || $ambient?.playing === true || $ambient?.sonos_ambient_active === true
    || $ambient?.sonos_ambient_pending === true
  $: hasControls = hasSounds && (selected || $ambient.sound === null)
    && typeof $ambient.playing === 'boolean' && typeof $ambient.sonos_enabled === 'boolean'
    && typeof $ambient.sonos_ambient_active === 'boolean' && typeof $ambient.sonos_ambient_pending === 'boolean'
    && isVolume($ambient.sonos_present_volume) && isVolume($ambient.sonos_away_volume)
    && isModeMap($ambient.sonos_mode_volume_overrides, isVolume)
    && isModeMap($ambient.mode_auto_play, value => typeof value === 'boolean')
    && isModeMap($ambient.mode_sounds, value => typeof value === 'string')

  // Pause and stop can clear playing before the speaker releases the sound.
  $: playingOnSonos = hasControls && !needsPlaybackReport && selected && $ambient.sonos_enabled
    && $ambient.playing && $ambient.sonos_ambient_active && !$ambient.sonos_ambient_pending
  $: playbackUnconfirmed = !playingOnSonos && (needsPlaybackReport
    || $ambient?.playing || $ambient?.sonos_ambient_active || $ambient?.sonos_ambient_pending)
</script>

<section class="widget">
  <h2 class="widget-title">Ambient Sound</h2>
  <p class="widget-hint">
    Ambient sound plays only on Sonos. Pausing or stopping a sound that started
    automatically turns off the matching mode or weather rule.
  </p>

  <div class="settings-card">
    {#if canStop}
      <div class="setting-row ambient-transport">
        <div class="setting-info">
          {#if hasControls && selected}
            <span class="setting-label">
              {$ambient.playing || playbackUnconfirmed ? 'Selected sound' : 'Paused'}
              {#if $ambient.source && $ambient.source !== 'manual'}
                <span class="ambient-source-tag">via {$ambient.source}</span>
              {/if}
            </span>
            <span class="setting-hint">{$ambient.sound_label || $ambient.sound}</span>
          {:else}
            <span class="setting-label">Ambient playback</span>
          {/if}
        </div>
        <div class="ambient-transport-buttons">
          {#if hasControls && selected}
            <button
              class="ambient-transport-btn ambient-play-btn"
              on:click={togglePlay}
              disabled={saving > 0}
              aria-label={$ambient.playing ? 'Pause ambient sound' : 'Resume ambient sound'}
            >
              {$ambient.playing ? 'Pause' : 'Resume'}
            </button>
          {/if}
          <button
            class="ambient-transport-btn ambient-stop-btn"
            on:click={stopSound}
            disabled={saving > 0}
            aria-label="Stop ambient sound"
            title="Clear the selected sound and turn off the rule that started it automatically."
          >
            Stop
          </button>
        </div>
      </div>
    {/if}

    {#if !hasControls}
      <div class="setting-hint" role="status">
        {#if canStop}Playback unconfirmed. Check Sonos.{/if}
        {#if emptyReport}
          No ambient sounds are listed right now. Refresh to check again.
        {:else if hasSounds}
          Ambient settings are incomplete. Refresh to check the current settings.
        {:else}
          The ambient sound list isn’t available yet. Refresh the page to check again.
        {/if}
      </div>
      {#each Object.values(feedback) as result}
        {#if result.error}
          <p class="ambient-save-error" role="alert">{result.error}</p>
        {/if}
      {/each}
    {:else}
      {#if feedback.playback?.error}
        <p class="ambient-save-error" role="alert">{feedback.playback.error}</p>
      {/if}

      <!-- Master Sonos toggle -->
      <div class="setting-row">
        <div class="setting-info">
          <span class="setting-label">Play on Sonos</span>
          <span class="setting-hint">
            {#if playingOnSonos}
              Now playing on Sonos — {$ambient.sound_label || $ambient.sound}
            {:else if playbackUnconfirmed}
              Playback unconfirmed. Check Sonos and refresh the page.
            {:else}
              {$ambient.sonos_enabled ? 'Sonos enabled' : 'Sonos disabled'}
            {/if}
          </span>
        </div>
        <button
          class="toggle-btn"
          class:toggle-on={$ambient.sonos_enabled}
          aria-label="Play on Sonos"
          aria-pressed={$ambient.sonos_enabled}
          on:click={toggleSonos}
          disabled={saving > 0}
        >
          {$ambient.sonos_enabled ? 'ON' : 'OFF'}
        </button>
      </div>

      {#if feedback.sonos?.error}
        <p class="ambient-save-error" role="alert">{feedback.sonos.error}</p>
      {/if}

      <!-- Present volume -->
      <div class="setting-row">
        <div class="setting-info">
          <span class="setting-label">Default Sonos volume</span>
          <span class="setting-hint">Used when you’re in the room unless a mode has its own volume.</span>
        </div>
        <div class="setting-slider-wrap">
          <Slider
            value={$ambient.sonos_present_volume}
            min={0}
            max={60}
            liveUpdate={false}
            onChange={setPresentVolume}
          />
        </div>
      </div>

      {#if feedback.present?.error}
        <p class="ambient-save-error" role="alert">{feedback.present.error}</p>
      {/if}

      <!-- Away volume (follow-me ramp) -->
      <div class="setting-row">
        <div class="setting-info">
          <span class="setting-label">Away Sonos volume</span>
          <span class="setting-hint">Sonos gradually switches to this level when the camera detects you’ve left the room.</span>
        </div>
        <div class="setting-slider-wrap">
          <Slider
            value={$ambient.sonos_away_volume}
            min={0}
            max={60}
            liveUpdate={false}
            onChange={setAwayVolume}
          />
        </div>
      </div>
      {#if feedback.away?.error}
        <p class="ambient-save-error" role="alert">{feedback.away.error}</p>
      {/if}
    {/if}
  </div>

  {#if hasControls}
    <h3 class="ambient-subheading">Sound by mode</h3>
    <p class="widget-hint">
      Choose a sound, automatic playback and volume for each mode.
      Weather sounds take priority when active. Ambient sound stays off during {suppressed.join(', ')}.
    </p>

    <div class="settings-card">
      {#each Object.entries(MODE_LABELS) as [mode, label] (mode)}
        <div class="ambient-mode-row">
          <div class="ambient-mode-head">
            <span class="ambient-mode-name">{label}</span>
            <label class="ambient-autoplay">
              <input
                type="checkbox"
                aria-label="{label} auto-play"
                checked={$ambient.mode_auto_play?.[mode] || false}
                on:change={(e) => setModeAutoPlay(mode, /** @type {HTMLInputElement} */ (e.currentTarget))}
                disabled={saving > 0}
              />
              <span>Auto</span>
            </label>
          </div>
          <div class="ambient-mode-body">
            <select
              class="ambient-mode-select"
              aria-label="{label} sound"
              value={$ambient.mode_sounds?.[mode] || ''}
              on:change={(e) => setModeSound(mode, /** @type {HTMLSelectElement} */ (e.currentTarget))}
              disabled={saving > 0}
            >
              <option value="">None</option>
              {#each $ambient.available_sounds as s (s.filename)}
                <option value={s.filename}>{s.label}</option>
              {/each}
            </select>

            <div class="ambient-mode-vol">
              <span class="ambient-mode-vol-label">
                Sonos {effectiveVolume(mode)}{hasOverride(mode) ? '' : ' (default)'}
              </span>
              <Slider
                value={effectiveVolume(mode)}
                min={0}
                max={60}
                liveUpdate={false}
                onChange={(v) => setModeVolume(mode, v)}
              />
              {#if hasOverride(mode)}
                <button
                  class="ambient-clear-btn"
                  on:click={() => setModeVolume(mode, null)}
                  disabled={saving > 0}
                  aria-label="Use default Sonos volume for {label}"
                  title="Use default Sonos volume"
                >reset</button>
              {/if}
            </div>
          </div>
          {#each ['sound', 'auto', 'volume'] as field}
            {#if feedback[mode + '.' + field]?.error}
              <p class="ambient-save-error" role="alert">{feedback[mode + '.' + field].error}</p>
            {/if}
          {/each}
        </div>
      {/each}
    </div>
  {/if}
</section>

<style>
  /* widget-hint is defined in /settings's scoped block — child components
     don't inherit Svelte-scoped parent styles, so redefine locally. */
  p.widget-hint {
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-muted);
    margin: -4px 0 8px;
  }

  .ambient-save-error {
    font-family: var(--font-body);
    font-size: 13px;
    line-height: 1.45;
    color: var(--color-danger, #d57);
    margin: 4px 0 8px;
  }

  .ambient-subheading {
    font-family: var(--font-display);
    font-size: 14px;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--text-muted);
    margin: 18px 0 4px;
  }

  .ambient-mode-row {
    padding: 10px 0;
  }

  .ambient-mode-row + .ambient-mode-row {
    border-top: 1px solid var(--border);
  }

  .ambient-mode-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 6px;
  }

  .ambient-mode-name {
    font-family: var(--font-body);
    font-size: 14px;
    font-weight: 500;
    color: var(--text-primary);
  }

  .ambient-autoplay {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-muted);
    cursor: pointer;
    user-select: none;
  }

  .ambient-autoplay input {
    accent-color: var(--accent, #8c64c8);
    cursor: pointer;
  }

  .ambient-mode-body {
    display: grid;
    grid-template-columns: minmax(120px, 1fr) minmax(180px, 2fr);
    gap: 10px;
    align-items: center;
  }

  .ambient-mode-select {
    padding: 6px 8px;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 12px;
    outline: none;
  }

  .ambient-mode-select:focus {
    border-color: var(--accent, #8c64c8);
  }

  .ambient-mode-select option {
    background: #1a1a2e;
    color: #fff;
  }

  .ambient-mode-vol {
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 8px;
    align-items: center;
  }

  .ambient-mode-vol-label {
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--text-muted);
    white-space: nowrap;
  }

  .ambient-clear-btn {
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    color: var(--text-muted);
    font-family: var(--font-body);
    font-size: 11px;
    padding: 3px 8px;
    cursor: pointer;
    transition: background 0.2s, color 0.2s;
  }

  .ambient-clear-btn:hover {
    background: rgba(255, 255, 255, 0.12);
    color: var(--text-primary);
  }

  .ambient-transport {
    border-bottom: 1px solid var(--border);
    padding-bottom: 12px;
    margin-bottom: 4px;
  }

  .ambient-source-tag {
    font-family: var(--font-body);
    font-size: 10px;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-muted);
    margin-left: 6px;
    padding: 1px 6px;
    border: 1px solid var(--border);
    border-radius: 10px;
  }

  .ambient-transport-buttons {
    display: inline-flex;
    gap: 6px;
  }

  .ambient-transport-btn {
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 12px;
    font-weight: 500;
    padding: 5px 12px;
    cursor: pointer;
    transition: background 0.2s, border-color 0.2s, color 0.2s;
  }

  .ambient-transport-btn:hover:not(:disabled) {
    background: rgba(255, 255, 255, 0.12);
    border-color: var(--accent, #8c64c8);
  }

  .ambient-transport-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .ambient-play-btn {
    color: var(--accent, #8c64c8);
  }

  .ambient-stop-btn {
    color: var(--text-muted);
  }

  @media (max-width: 720px) {
    .ambient-mode-body {
      grid-template-columns: 1fr;
    }
  }
</style>
