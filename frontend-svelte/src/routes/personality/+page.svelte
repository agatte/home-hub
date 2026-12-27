<script>
  import { onMount } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'

  // Live mood vector + preview HSV. Polled every 5s while the page is
  // mounted — short enough to feel live, long enough that the underlying
  // 2s camera cadence has time to refresh between polls.
  /** @type {{ vector: any, enabled: boolean, reason?: string, preview_hsv?: {hue: number, sat: number, bri: number} } | null} */
  let current = null

  const preferences = /** @type {const} */ ([
    {
      key: 'personality_enabled',
      label: 'Personality layer',
      hint: 'Turning this on can resume Latitude emotion detection, desktop emotion detection and desktop presence according to your saved preferences. Manage desktop presence in Automation.',
    },
    {
      key: 'emotion_enabled',
      label: 'Emotion detection (Latitude)',
      hint: 'Experimental facial-feature estimates from the Latitude webcam; requires its camera service.',
    },
    {
      key: 'desktop_emotion_enabled',
      label: 'Emotion detection (desktop)',
      hint: 'Experimental facial-feature estimates from the desktop webcam; requires the Home Hub Agent Supervisor. Fresh desktop evidence can take precedence.',
    },
    {
      key: 'mood_ring_enabled',
      label: 'Mood-ring light',
      hint: 'Stored experimental preference; this does not confirm that a mood-driven light is active.',
    },
  ])
  /** @typedef {typeof preferences[number]['key']} Preference */
  /** @typedef {Record<Preference, boolean> & {calibration_bias: {valence: number, arousal: number, focus: number}}} Settings */
  /** @type {Settings | null} */
  let settings = null
  let savingSettings = false
  let settingsError = ''
  let settingsRevision = 0
  let disposed = false

  /** @type {{count: number, samples: any[]} | null} */
  let history = null
  /** @type {{count: number, samples: any[]} | null} */
  let calHistory = null

  // Calibration form state — sliders start at the detector's last
  // reading (if any) so the user only nudges where they disagree.
  let selfV = 0
  let selfA = 0
  let selfF = 0.5
  let submitting = false
  let submitMsg = ''

  async function loadCurrent() {
    try {
      const report = await apiGet('/api/personality/mood/current')
      current = typeof report?.enabled !== 'boolean' ? null
        : report.enabled ? report : { enabled: false, reason: report.reason, vector: null }
    } catch {
      current = null
    }
  }

  /** @param {any} report @returns {Settings} */
  function checkedSettings(report) {
    const bias = report?.calibration_bias
    if (!preferences.every(({ key }) => typeof report?.[key] === 'boolean') ||
        ![bias?.valence, bias?.arousal, bias?.focus].every(Number.isFinite)) {
      throw new Error('Incomplete preferences')
    }
    return report
  }

  async function loadSettings() {
    const revision = ++settingsRevision
    try {
      const report = checkedSettings(await apiGet('/api/personality/settings'))
      if (revision === settingsRevision) settings = report
    } catch {
      if (revision === settingsRevision) settings = null
    }
  }

  async function loadHistory() {
    try {
      history = /** @type {any} */ (await apiGet('/api/personality/mood/history?hours=24'))
      calHistory = /** @type {any} */ (
        await apiGet('/api/personality/calibration/history?limit=20')
      )
    } catch {}
  }

  onMount(() => {
    /** @type {ReturnType<typeof setInterval> | undefined} */
    let pollTimer

    void Promise.all([loadCurrent(), loadSettings(), loadHistory()]).then(() => {
      if (!disposed) pollTimer = setInterval(loadCurrent, 5000)
    })

    return () => {
      disposed = true
      clearInterval(pollTimer)
    }
  })

  /** @param {Preference} key @param {HTMLInputElement} input */
  async function toggleSetting(key, input) {
    if (!settings) return
    const body = { [key]: input.checked }
    // The browser flips a checkbox before change fires. Keep the confirmed
    // preference on screen until the server reports what it stored.
    input.checked = settings[key]
    if (savingSettings) return
    savingSettings = true
    settingsError = ''
    settingsRevision++
    try {
      const report = checkedSettings(await apiPost('/api/personality/settings', body))
      if (report[key] !== body[key]) throw new Error('Preference not confirmed')
      settings = report
    } catch {
      if (!disposed) {
        await loadSettings()
        settingsError = settings
          ? 'Could not confirm the change. Showing the latest stored preferences.'
          : 'Could not verify the stored preferences. Reload this page to check them.'
        if (!body[key] && key !== 'mood_ring_enabled' && settings?.[key] !== false) {
          settingsError += ' Sensing may continue or resume after a restart.'
        }
      }
    } finally {
      savingSettings = false
    }
  }

  async function submitCalibration() {
    submitting = true
    submitMsg = ''
    try {
      const det = current?.vector
      const payload = {
        self_valence: selfV,
        self_arousal: selfA,
        self_focus: selfF,
        detected_valence: det?.valence ?? null,
        detected_arousal: det?.arousal ?? null,
        detected_focus: det?.focus ?? null,
        detected_confidence: det?.confidence ?? null,
      }
      const res = /** @type {any} */ (
        await apiPost('/api/personality/calibration', payload)
      )
      const bias = res?.bias
      if (bias?.fit) {
        submitMsg = `Bias refit on ${bias.samples_used} samples (V=${bias.valence.toFixed(2)} A=${bias.arousal.toFixed(2)} F=${bias.focus.toFixed(2)})`
      } else {
        submitMsg = `Saved (${bias?.samples_used ?? 0}/${10} until bias fit)`
      }
      await loadHistory()
      if (!disposed && !savingSettings) await loadSettings()
    } catch (e) {
      submitMsg = e instanceof Error ? e.message : 'Submit failed'
    } finally {
      submitting = false
    }
  }

  function snapToDetected() {
    const v = current?.vector
    if (!v) return
    selfV = v.valence
    selfA = v.arousal
    selfF = v.focus
  }

  // Hue API → CSS color for the preview swatch. Approximate; the real
  // lamp does CIE-space gamut clipping the bridge handles for us.
  /** @param {{hue: number, sat: number, bri: number} | null | undefined} hsv */
  function hsvToCss(hsv) {
    if (!hsv) return 'rgba(180,180,180,0.5)'
    const h = (hsv.hue / 65535) * 360
    const s = (hsv.sat / 254) * 100
    const v = 30 + (hsv.bri / 254) * 60  // visible-band lightness, never black
    return `hsl(${h.toFixed(0)} ${s.toFixed(0)}% ${v.toFixed(0)}%)`
  }

  /** @param {number | null | undefined} n */
  function fmt(n) {
    if (n === null || n === undefined) return '—'
    return n.toFixed(2)
  }
</script>

<svelte:head><title>Personalization | HomeHub</title></svelte:head>

<main class="page" aria-label="HomeHub personalization">
  <header class="workspace-head">
    <p class="eyebrow">HOMEHUB / PERSONAL SPACE</p>
    <h1>Personalization</h1>
    <p class="sub">Make HomeHub more personal, on your terms. Review what it reports, tell it how you actually feel, and choose which existing features are enabled.</p>
    <nav class="section-nav" aria-label="Personalization sections">
      <a href="#mood">Observations</a><a href="#calibrate">Your feedback</a><a href="#preferences">Preferences</a><a href="#history">History</a>
    </nav>
  </header>

  <!-- Live reading -->
  <div class="widget mood-widget" id="mood">
    <p class="section-kicker">01 / OBSERVATIONS</p>
    <h2 class="widget-title">Latest reported mood estimate</h2>
    <p class="hint-block">Experimental camera-derived estimates may lag and are not proof of how you feel. Face confidence describes detector evidence, not certainty about your mood. The color swatch is a preview, not a physical lighting reading.</p>
    {#if !current}
      <p class="empty" role="status">No mood report available.</p>
    {:else if current.reason === 'service_unavailable'}
      <p class="empty" role="status">The mood service is unavailable.</p>
    {:else if !current.enabled}
      <p class="empty">The mood service reports that estimates are off. Camera capture and desktop presence have separate controls.</p>
    {:else if !current.vector}
      <p class="empty">
        {current.reason === 'no_fresh_face'
          ? 'The mood service has no fresh face estimate.'
          : 'The mood service is enabled but no reading is available.'}
      </p>
    {:else}
      <div class="reading">
        <div
          class="swatch"
          style="background: {hsvToCss(current.preview_hsv)}; box-shadow: 0 0 30px {hsvToCss(current.preview_hsv)};"
          title="Mood-ring color preview only"
        ></div>
        <div class="gauges">
          <div class="gauge">
            <span class="label">Mood tone</span>
            <span class="value">{fmt(current.vector.valence)}</span>
            <span class="hint">{current.vector.valence > 0.1 ? 'Positive estimate' : current.vector.valence < -0.1 ? 'Negative estimate' : 'Near neutral'}</span>
          </div>
          <div class="gauge">
            <span class="label">Energy</span>
            <span class="value">{fmt(current.vector.arousal)}</span>
            <span class="hint">{current.vector.arousal > 0.1 ? 'Higher estimate' : current.vector.arousal < -0.1 ? 'Lower estimate' : 'Near neutral'}</span>
          </div>
          <div class="gauge">
            <span class="label">Focus</span>
            <span class="value">{fmt(current.vector.focus)}</span>
            <span class="hint">{current.vector.focus > 0.6 ? 'Higher estimate' : current.vector.focus > 0.4 ? 'Mid-range estimate' : 'Lower estimate'}</span>
          </div>
          <div class="gauge">
            <span class="label">Face confidence</span>
            <span class="value">{fmt(current.vector.confidence)}</span>
            <span class="hint">Detector signal</span>
          </div>
        </div>
      </div>
      {#if current.vector.factors?.top_blendshapes?.length}
        <details class="factors"><summary>Detector input details</summary>
          <p>Top inputs:
          {#each current.vector.factors.top_blendshapes as bs, i}
            <code>{bs.name}={bs.value.toFixed(2)}</code>{#if i < current.vector.factors.top_blendshapes.length - 1},
            {/if}
          {/each}
          </p>
        </details>
      {/if}
    {/if}
  </div>

  <div class="personal-grid">
  <!-- Calibration form -->
  <div class="widget" id="calibrate">
    <p class="section-kicker">02 / YOUR FEEDBACK</p>
    <h2 class="widget-title">
      How do you feel?
      <button class="ghost-btn" type="button" on:click={snapToDetected} disabled={!current?.vector}>
        Use reported estimate
      </button>
    </h2>
    <p class="hint-block">
      Your own rating is the reference. Saving feedback records your answers; at least ten paired detector and self-report samples are needed to fit a stored calibration adjustment.
    </p>

    <div class="sliders">
      <label>
        <span>Mood tone <strong>{selfV.toFixed(2)}</strong></span>
        <input type="range" min="-1" max="1" step="0.05" bind:value={selfV} />
        <span class="ends"><em>Low mood</em><em>Positive mood</em></span>
      </label>
      <label>
        <span>Energy <strong>{selfA.toFixed(2)}</strong></span>
        <input type="range" min="-1" max="1" step="0.05" bind:value={selfA} />
        <span class="ends"><em>Calm</em><em>Energized</em></span>
      </label>
      <label>
        <span>Focus <strong>{selfF.toFixed(2)}</strong></span>
        <input type="range" min="0" max="1" step="0.05" bind:value={selfF} />
        <span class="ends"><em>Less focused</em><em>Very focused</em></span>
      </label>
    </div>

    <div class="submit-row">
      <button class="primary-btn" on:click={submitCalibration} disabled={submitting}>
        {submitting ? 'Saving…' : 'Save my feedback'}
      </button>
      {#if submitMsg}<span class="submit-msg" role="status">{submitMsg}</span>{/if}
    </div>
  </div>

  <!-- Settings -->
  <div class="widget" id="preferences">
    <p class="section-kicker">03 / YOUR CHOICES</p>
    <h2 class="widget-title">Personality preferences</h2>
    <p class="hint-block">You can change saved preferences while Personality is off. These settings do not confirm live camera or lamp activity.</p>
    {#if settingsError}<p role="alert">{settingsError}</p>{/if}
    {#if savingSettings}<p role="status">Checking the saved preferences…</p>{/if}
    {#if settings}
      <div class="toggle-row">
        {#each preferences as preference (preference.key)}
          <label class="toggle" class:disabled={savingSettings}>
            <input
              type="checkbox"
              checked={settings[preference.key]}
              disabled={savingSettings}
              on:change={(e) => toggleSetting(preference.key, e.currentTarget)}
            />
            <span><strong>{preference.label}</strong><small>{preference.hint}</small></span>
          </label>
        {/each}
      </div>

      <details class="bias-readout">
        <summary>Stored calibration adjustment</summary>
        <span class="label">Model offsets (not live validation):</span>
        <code>V {settings.calibration_bias.valence.toFixed(3)}</code>
        <code>A {settings.calibration_bias.arousal.toFixed(3)}</code>
        <code>F {settings.calibration_bias.focus.toFixed(3)}</code>
      </details>
    {:else}
      <p class="empty" role="status">No settings report available.</p>
    {/if}
  </div>

  </div>

  <!-- History -->
  <div class="widget" id="history">
    <p class="section-kicker">04 / RECORDED PATTERNS</p>
    <h2 class="widget-title">
      Observations over the last 24 hours
      <span class="count">{history ? history.count + ' samples' : 'Unavailable'}</span>
    </h2>
    <p class="hint-block">Recorded model samples only. Gaps do not establish absence, and the color and height are visual encodings, not your actual feelings or a physical light reading.</p>
    {#if history && history.samples.length}
      {@const latest = history.samples[history.samples.length - 1]}
      <div class="history-latest"><span>Latest recorded sample</span><strong>{new Date(latest.timestamp).toLocaleString()}</strong><span>Mood tone {fmt(latest.valence)} · Energy {fmt(latest.arousal)} · Focus {fmt(latest.focus)}</span></div>
      <details class="history-details"><summary>Explore recorded sample strip (oldest to newest)</summary>
      <div class="history-strip" role="region" aria-label="Recorded sample colors and heights">
        {#each history.samples as s}
          {@const hsv = hsvToCss({
            hue: Math.round(((s.valence + 1) / 2) * 30000 + 5000),
            sat: Math.round(180 + s.confidence * 60),
            bri: Math.round(120 + s.arousal * 80),
          })}
          <div
            class="tick"
            style="background: {hsv}; height: {30 + s.focus * 30}px;"
            title={`${new Date(s.timestamp).toLocaleString()}\nV=${s.valence.toFixed(2)} A=${s.arousal.toFixed(2)} F=${s.focus.toFixed(2)} (conf=${s.confidence.toFixed(2)})`}
          ></div>
        {/each}
      </div>
      </details>
    {:else if history}
      <p class="empty">No samples recorded in the last 24 hours.</p>
    {:else}
      <p class="empty" role="status">No history report available.</p>
    {/if}
    {#if calHistory}
      <p class="cal-count">Recent feedback records (up to 20): <strong>{calHistory.count}</strong></p>
    {:else}
      <p class="cal-count">Feedback history unavailable.</p>
    {/if}
  </div>
</main>

<style>
  .page {
    max-width: 1080px;
    min-width:0;color:var(--hh-ink);--text-primary:var(--hh-ink);--text-muted:var(--hh-muted);--border:var(--hh-line);--accent:var(--hh-accent);--font-body:var(--hh-font);--font-display:var(--hh-display);
    margin: 0 auto;
    padding: clamp(18px,3vw,42px) var(--hh-gutter) 44px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }
  .workspace-head {display:grid;gap:8px;}
  .eyebrow {font-size:11px;letter-spacing:.14em;font-weight:750;color:var(--hh-accent);}
  header h1 {font:500 clamp(36px,5vw,60px)/1.1 var(--hh-display);letter-spacing:-.04em;}
  header .sub {color:var(--hh-muted);font-size:14px;line-height:1.6;}
  .section-nav {display:flex;flex-wrap:wrap;gap:8px;margin-top:6px;}
  .section-nav a {display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:8px 12px;background:var(--hh-control);border:1px solid var(--hh-line);border-radius:var(--hh-radius-control);color:var(--hh-ink);text-decoration:none;font-size:13px;}
  .section-nav a:hover {background:var(--hh-control-hover);}
  .widget {
    min-width:0;overflow-wrap:anywhere;scroll-margin-top:80px;
    background: var(--hh-card-background);
    border: 1px solid var(--hh-line);
    border-radius: var(--hh-radius-panel);
    padding: 20px;
    backdrop-filter: blur(12px);
  }
  .widget-title {
    font-family: var(--hh-display);
    font-size: 24px;
    letter-spacing: 0;
    color: var(--text-primary);
    margin: 0 0 16px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .reading {
    display: grid;
    grid-template-columns: 120px minmax(0,1fr);
    gap: 18px;
    align-items: center;
  }
  .swatch {
    width: 120px;
    height: 120px;
    border-radius: 60px;
    border: 1px solid rgba(255, 255, 255, 0.15);
  }
  .gauges {
    display: grid;
    grid-template-columns: repeat(4, minmax(0,1fr));
    gap: 12px;
  }
  .gauge {
    display: flex;
    flex-direction: column;
  }
  .gauge .label {
    font-size: 10px;
    letter-spacing: 1.5px;
    text-transform: uppercase;
    color: var(--text-muted);
  }
  .gauge .value {
    font-family: var(--font-display, 'Bebas Neue'), sans-serif;
    font-size: 28px;
    color: var(--text-primary);
    line-height: 1;
    margin: 4px 0 2px;
  }
  .gauge .hint {
    font-size: 11px;
    color: var(--text-muted);
  }
  .factors {
    margin-top: 14px;
    font-size: 11px;
    color: var(--text-muted);
  }
  .factors code {
    background: rgba(255, 255, 255, 0.04);
    padding: 1px 6px;
    border-radius: 4px;
    margin-right: 4px;
  }
  .empty {
    color: var(--text-muted);
    font-style: italic;
    margin: 8px 0;
  }
  .hint-block {
    color: var(--text-muted);
    font-size: 12px;
    margin: 0 0 16px;
  }
  .sliders {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .sliders label {
    display: grid;
    grid-template-columns: minmax(0,200px) minmax(0,1fr);
    align-items: center;
    gap: 12px;
  }
  .sliders label > span:first-child {
    font-size: 13px;
    color: var(--text-primary);
  }
  .sliders input[type='range'] {
    width: 100%;
  }
  .ends {
    grid-column: 2;
    display: flex;
    justify-content: space-between;
    color: var(--text-muted);
    font-size: 10px;
    text-transform: uppercase;
    letter-spacing: 1px;
  }
  .submit-row {
    display: flex;
    gap: 12px;
    align-items: center;
    margin-top: 18px;
  }
  .primary-btn {
    padding: 8px 18px;
    border-radius: 8px;
    border: 1px solid var(--accent, #b78a52);
    background: var(--accent, #b78a52);
    color: #1a1a1a;
    font-weight: 600;
    letter-spacing: 1px;
    cursor: pointer;
    text-transform: uppercase;
    font-size: 12px;
  }
  .primary-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  .ghost-btn {
    padding: 4px 12px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: transparent;
    color: var(--text-muted);
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 1px;
    cursor: pointer;
  }
  .ghost-btn:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }
  .submit-msg {
    color: var(--text-muted);
    font-size: 12px;
  }
  .toggle-row {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .toggle {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    cursor: pointer;
  }
  .toggle.disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  .toggle input {
    margin-top: 3px;
  }
  .toggle span {
    color: var(--text-primary);
    font-size: 13px;
    line-height: 1.5;
  }
  .bias-readout {
    margin-top: 16px;
    padding-top: 12px;
    border-top: 1px solid var(--border);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    font-size: 12px;
  }
  .bias-readout .label {
    color: var(--text-muted);
  }
  .bias-readout code {
    background: rgba(255, 255, 255, 0.04);
    padding: 2px 8px;
    border-radius: 4px;
    color: var(--text-primary);
  }
  .history-strip {
    display: flex;
    align-items: flex-end;
    gap: 2px;
    height: 80px;
    overflow-x: auto;
    padding-bottom: 4px;
  }
  .tick {
    width: 6px;
    border-radius: 2px;
    flex-shrink: 0;
    opacity: 0.85;
  }
  .count {
    font-family: var(--font-body, 'Source Sans 3'), sans-serif;
    color: var(--text-muted);
    font-size: 11px;
    letter-spacing: 1px;
    text-transform: uppercase;
  }
  .cal-count {
    margin-top: 12px;
    color: var(--text-muted);
    font-size: 12px;
  }

  /* Mobile: stack the slider rows and the reading card so nothing
     forces horizontal scroll at 390px. The 1280 kiosk surface keeps
     its side-by-side layout above the 640px breakpoint. */
  @media (max-width: 640px) {
    .sliders label {
      grid-template-columns: 1fr;
    }
    .ends {
      grid-column: 1;
    }
    .reading {
      grid-template-columns: 1fr;
      justify-items: center;
      text-align: center;
    }
    .gauges {
      grid-template-columns: repeat(2, minmax(0,1fr));
      gap: 16px;
    }
  }
  .mood-widget {background:radial-gradient(ellipse at 100% 0%,rgba(141,117,175,.09),transparent 65%),var(--hh-card-background);}
  .widget-title,.submit-row {flex-wrap:wrap;gap:10px;}
  .primary-btn,.ghost-btn {min-height:44px;white-space:normal;}
  .sliders input[type='range'] {min-width:0;min-height:44px;accent-color:var(--hh-accent);}
  .toggle {min-height:44px;align-items:center;}
  .toggle input {flex:0 0 auto;width:20px;height:20px;accent-color:var(--hh-accent);}
  .section-nav a:focus-visible,.primary-btn:focus-visible,.ghost-btn:focus-visible,.toggle input:focus-visible,.sliders input:focus-visible {outline:3px solid var(--hh-focus);outline-offset:2px;}
  @media(max-width:600px) {.page{padding:18px 16px 32px;}.widget{padding:16px;}.section-nav a{flex:1 1 auto;}.widget-title{font-size:21px;}.hint-block{line-height:1.55;}}
  .page{max-width:1180px;gap:clamp(16px,2vw,24px);}
  .section-kicker{font-size:10px;font-weight:750;letter-spacing:.15em;color:var(--hh-accent);margin:0 0 8px;}
  .personal-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:clamp(16px,2vw,24px);align-items:start;}
  .widget{padding:clamp(18px,2.7vw,32px);border-radius:var(--hh-radius-panel);}
  .widget-title{font-size:clamp(23px,3vw,31px);letter-spacing:-.025em;margin:0 0 12px;}
  .hint-block{font-size:13px;line-height:1.6;max-width:75ch;}
  .reading{grid-template-columns:minmax(80px,120px) minmax(0,1fr);gap:24px;}
  .gauges{gap:10px;width:100%;}
  .gauge{background:var(--hh-control);border:1px solid var(--hh-line);padding:14px 12px;border-radius:var(--hh-radius-control);min-width:0;}
  .gauge .label{letter-spacing:.06em;font-size:11px;}
  .gauge .value{font-size:clamp(24px,3vw,34px);margin:9px 0 6px;font-variant-numeric:tabular-nums;}
  .gauge .hint{font-size:12px;line-height:1.4;}
  .sliders{gap:12px;}
  .sliders label{grid-template-columns:minmax(0,1fr);gap:4px;background:var(--hh-control);border-radius:var(--hh-radius-control);padding:12px 14px;}
  .sliders label>span:first-child{display:flex;justify-content:space-between;gap:8px;font-weight:600;}
  .sliders label strong{font-variant-numeric:tabular-nums;color:var(--hh-accent);}
  .ends{grid-column:1;font-size:11px;letter-spacing:0;text-transform:none;}
  .ends em{font-style:normal;}
  .toggle-row{gap:8px;}
  .toggle{border:1px solid var(--hh-line);border-radius:var(--hh-radius-control);padding:12px;gap:12px;background:var(--hh-control);}
  .toggle span{display:grid;gap:4px;min-width:0;}
  .toggle small{font-size:12px;color:var(--hh-muted);line-height:1.45;}
  .factors summary,.bias-readout summary,.history-details summary{cursor:pointer;min-height:44px;padding:10px 0;color:var(--hh-ink);font-size:13px;line-height:1.5;}
  .bias-readout{display:block;}
  .bias-readout code{display:inline-block;margin:4px;}
  .history-latest{display:grid;gap:5px;border:1px solid var(--hh-line);border-radius:var(--hh-radius-control);background:var(--hh-control);padding:16px;margin:12px 0;color:var(--hh-muted);font-size:13px;line-height:1.5;}
  .history-latest strong{color:var(--hh-ink);font-size:16px;}
  .history-details{margin-top:12px;}
  .history-strip{max-width:100%;height:auto;min-height:80px;flex-wrap:wrap;overflow-x:visible;row-gap:8px;}
  summary:focus-visible{outline:3px solid var(--hh-focus);outline-offset:2px;}
  .primary-btn,.ghost-btn{letter-spacing:.02em;text-transform:none;font-size:13px;border-radius:var(--hh-radius-control);}
  @media(max-width:820px){.personal-grid{grid-template-columns:1fr;}}
  @media(max-width:640px){.reading{grid-template-columns:1fr;justify-items:center;gap:16px;text-align:left;}.swatch{width:88px;height:88px;}.gauges{grid-template-columns:repeat(2,minmax(0,1fr));}.gauge{padding:12px;}.submit-row .primary-btn{width:100%;}.section-nav a{flex:1 1 42%;}}
</style>
