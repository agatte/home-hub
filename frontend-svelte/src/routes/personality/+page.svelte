<script>
  import { onMount } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { dismissRequestToast, requestDetail } from '$lib/requestErrors.js'

  const preferences = /** @type {const} */ ([
    {
      key: 'personality_enabled',
      label: 'Desktop presence and facial estimates',
      hint: 'Turning this on can resume desktop presence and facial estimates on either camera, depending on your saved choices.',
    },
    {
      key: 'emotion_enabled',
      label: 'Latitude facial estimates',
      hint: 'Requires the Latitude camera. You can keep the camera on for presence with estimates off.',
    },
    {
      key: 'desktop_emotion_enabled',
      label: 'Desktop facial estimates',
      hint: 'Uses the desktop webcam through the HomeHub agent. Desktop presence can use this webcam independently.',
    },
    {
      key: 'mood_ring_enabled',
      label: 'Mood-ring light',
      hint: 'This old preference cannot control a light. Uncheck it to clear the saved choice.',
    },
  ])
  /** @typedef {typeof preferences[number]['key']} Preference */
  /** @typedef {{valence: number, arousal: number, focus: number}} Scores */
  /** @typedef {Record<Preference, boolean> & {desktop_presence_enabled: boolean, calibration_bias: Scores}} Settings */
  /** @type {Settings | null} */
  let settings = null
  let loadingSettings = true
  let savingSettings = false
  let refreshAfterSave = false
  let settingsError = ''
  let settingsReadError = ''
  let settingsRevision = 0
  let disposed = false
  $: canEstimate = settings?.personality_enabled && (settings.emotion_enabled || settings.desktop_emotion_enabled)

  // A check-in always starts with the owner's own answers.
  let selfV = 0
  let selfA = 0
  let selfF = 0.5
  let submitting = false
  let submitMsg = ''

  /** @type {(Scores & {confidence: number, source: string, expires: number}) | null} */
  let estimate = null
  let pairEstimate = false
  let checking = false
  let estimateMsg = ''
  let estimateRevision = 0
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let expiry

  /** @typedef {'feedback' | 'estimates'} RecordKind */
  /** @type {RecordKind | null} */
  let recordKind = null
  /** @type {{count: number, rows: {time: string, scores: Scores}[]} | null} */
  let records = null
  let loadingRecords = false
  let recordsRevision = 0
  let recordsError = ''

  function clearEstimate(message = '') {
    estimateRevision++
    clearTimeout(expiry)
    checking = false
    pairEstimate = false
    estimate = null
    estimateMsg = message
  }

  function closeRecords() {
    recordsRevision++
    loadingRecords = false
    recordKind = null
    recordsError = ''
    records = null
  }

  function clearReports() {
    clearEstimate()
    closeRecords()
  }

  /** @param {any} report @returns {Settings} */
  function checkedSettings(report) {
    if (!preferences.every(({ key }) => typeof report?.[key] === 'boolean') ||
        typeof report.desktop_presence_enabled !== 'boolean') {
      throw new Error('Incomplete preferences')
    }
    return report
  }

  async function loadSettings() {
    const revision = ++settingsRevision
    settingsReadError = ''
    try {
      const report = checkedSettings(await apiGet('/api/personality/settings', { cache: 'no-store' }))
      if (revision === settingsRevision) settings = report
    } catch (error) {
      if (revision !== settingsRevision) return dismissRequestToast(error)
      settings = null
      settingsReadError = requestDetail(error, 'The saved preference report was incomplete. Refresh to check it.')
    } finally {
      if (revision === settingsRevision) loadingSettings = false
    }
  }

  onMount(() => {
    void loadSettings()
    function visibilityChanged() {
      clearReports()
      if (document.hidden) return
      // A choice may have changed in another tab. Never offer a check against
      // the previous tab's saved permissions while the new read is pending.
      settings = null
      loadingSettings = true
      settingsError = ''
      if (savingSettings) {
        settingsRevision++
        refreshAfterSave = true
      } else void loadSettings()
    }
    document.addEventListener('visibilitychange', visibilityChanged)
    return () => {
      disposed = true
      settingsRevision++
      clearReports()
      document.removeEventListener('visibilitychange', visibilityChanged)
    }
  })

  /** @param {Preference} key @param {HTMLInputElement} input */
  async function toggleSetting(key, input) {
    if (!settings) return
    const body = { [key]: input.checked }
    // Keep the confirmed preference on screen until the server reports what it stored.
    input.checked = settings[key]
    if (savingSettings) return
    savingSettings = true
    settingsError = ''
    settingsRevision++
    clearReports()
    try {
      const report = checkedSettings(await apiPost('/api/personality/settings', body))
      if (report[key] !== body[key]) throw new Error('Preference not confirmed')
      if (!refreshAfterSave) settings = report
    } catch (error) {
      if (!disposed) {
        // Leave a failed write's notification visible until the latest
        // read can replace it with a durable inline explanation.
        do {
          refreshAfterSave = false
          await loadSettings()
        } while (!disposed && refreshAfterSave)
        if (disposed) return
        const detail = requestDetail(error, '')
        settingsError = settings
          ? 'Could not confirm the change. Showing the latest stored preferences.'
          : 'Could not verify the stored preferences. ' + settingsReadError
        if (detail && !settingsError.includes(detail)) settingsError += ' ' + detail
        if (!body[key] && key !== 'mood_ring_enabled' && settings?.[key] !== false) {
          settingsError += ' Sensing may continue or resume after a restart.'
        }
      }
    } finally {
      savingSettings = false
      if (!disposed && refreshAfterSave) {
        refreshAfterSave = false
        void loadSettings()
      }
    }
  }

  // A stored adjustment can reduce focus. An actual focus score cannot.
  /** @param {any} values */
  function validAdjustment(values) {
    return [values?.valence, values?.arousal, values?.focus].every(Number.isFinite)
      && Math.abs(values.valence) <= 0.5 && Math.abs(values.arousal) <= 0.5
      && Math.abs(values.focus) <= 0.3
  }

  /** @param {any} values */
  function validScores(values) {
    return [values?.valence, values?.arousal, values?.focus].every(Number.isFinite)
      && Math.abs(values.valence) <= 1 && Math.abs(values.arousal) <= 1
      && values.focus >= 0 && values.focus <= 1
  }

  const expired = 'This estimate expired. Check again to include a new reading.'
  async function checkEstimate() {
    if (!canEstimate || savingSettings || checking || submitting) return
    clearEstimate()
    checking = true
    const revision = estimateRevision
    const started = Date.now()
    try {
      const report = await apiGet('/api/personality/mood/current', { cache: 'no-store' })
      if (revision !== estimateRevision) return
      const v = report?.vector
      if (report?.reason === 'service_unavailable') estimateMsg = 'The estimate service is unavailable.'
      else if (report?.enabled === false) estimateMsg = 'The service reports that estimates are off.'
      else if (report?.reason === 'no_fresh_face') estimateMsg = 'No recent estimate is available.'
      else {
        const source = v?.factors?.source
        const allowed = source === 'desktop' ? settings?.desktop_emotion_enabled
          : source === 'latitude' && settings?.emotion_enabled
        if (report?.enabled !== true || !settings?.personality_enabled || !allowed ||
            !validScores(v) || !Number.isFinite(v.confidence) || v.confidence < 0 || v.confidence > 1 ||
            !Number.isFinite(v.age_seconds) || v.age_seconds < 0) throw new Error('Invalid estimate')
        // Match EmotionService's 30-second freshness window and count time in transit.
        const expires = started + 30000 - Math.max(0, v.age_seconds * 1000)
        const remaining = expires - Date.now()
        if (remaining <= 0) return clearEstimate(expired)
        estimate = {
          valence: v.valence, arousal: v.arousal, focus: v.focus, confidence: v.confidence,
          source: source === 'desktop' ? 'Desktop' : 'Latitude', expires,
        }
        expiry = setTimeout(() => clearEstimate(expired), remaining)
      }
    } catch (error) {
      if (revision !== estimateRevision) return dismissRequestToast(error)
      const detail = requestDetail(error, 'The reading was incomplete or didn’t match your preferences.')
      estimateMsg = 'Estimate unavailable. ' + detail + ' You can still save your feedback.'
    } finally {
      if (revision === estimateRevision) checking = false
    }
  }

  /** @param {RecordKind} kind */
  async function showRecords(kind) {
    const closing = recordKind === kind
    closeRecords()
    if (closing) return
    recordKind = kind
    loadingRecords = true
    const revision = recordsRevision
    const feedback = kind === 'feedback'
    const path = feedback ? '/api/personality/calibration/history?limit=20' : '/api/personality/mood/history?hours=24'
    try {
      const result = await apiGet(path, { cache: 'no-store' })
      if (revision !== recordsRevision) return
      if (!Array.isArray(result?.samples) || result.count !== result.samples.length) throw new Error('Incomplete history')
      // The feedback API is newest first. The estimate API is oldest first and
      // can return thousands of samples. Only render its most recent reading.
      const samples = feedback ? result.samples : result.samples.slice(-1)
      const rows = samples.map(sample => {
        const scores = feedback ? sample?.self : sample
        const timestamp = sample?.timestamp
        if (!validScores(scores) || typeof timestamp !== 'string') throw new Error('Invalid record')
        // SQLite may omit the offset on a stored UTC timestamp.
        const date = new Date(/(Z|[+-]\d\d:\d\d)$/i.test(timestamp) ? timestamp : timestamp + 'Z')
        if (!Number.isFinite(date.valueOf())) throw new Error('Invalid time')
        return { time: date.toLocaleString(), scores }
      })
      records = { count: result.count, rows }
    } catch (error) {
      if (revision !== recordsRevision) return dismissRequestToast(error)
      records = null
      const label = feedback ? 'recent feedback' : 'past estimates'
      recordsError = 'Could not load ' + label + '. ' + requestDetail(error, 'The history reply was incomplete. Reopen to check it.')
    } finally {
      if (revision === recordsRevision) loadingRecords = false
    }
  }

  async function submitCalibration() {
    if (submitting) return
    const det = pairEstimate ? estimate : null
    if (det && det.expires <= Date.now()) return clearEstimate(expired)
    submitting = true
    submitMsg = ''
    closeRecords()
    try {
      const payload = {
        self_valence: selfV,
        self_arousal: selfA,
        self_focus: selfF,
        detected_valence: det?.valence ?? null,
        detected_arousal: det?.arousal ?? null,
        detected_focus: det?.focus ?? null,
        detected_confidence: det?.confidence ?? null,
      }
      const res = await apiPost('/api/personality/calibration', payload)
      if (res?.status !== 'ok') throw new Error('Unconfirmed save')
      submitMsg = det ? 'Feedback saved with the estimate.' : 'Feedback saved.'
      clearReports()
      if (!disposed && !savingSettings) await loadSettings()
    } catch (error) {
      if (disposed) return
      const detail = requestDetail(error, 'The save confirmation was missing.')
      submitMsg = 'Could not confirm that your feedback was saved. ' + detail + ' Check recent feedback before trying again.'
    } finally {
      submitting = false
    }
  }

  /** @param {Scores} scores */
  function describe(scores) {
    return `Mood tone ${scores.valence.toFixed(2)} · Energy ${scores.arousal.toFixed(2)} · Focus ${scores.focus.toFixed(2)}`
  }
</script>

<svelte:head><title>Personalization | HomeHub</title></svelte:head>

<main class="page" aria-label="HomeHub personalization">
  <header class="workspace-head">
    <p class="eyebrow">HOMEHUB / PERSONAL SPACE</p>
    <h1>Personalization</h1>
    <nav class="section-nav" aria-label="Personalization sections">
      <a href="#calibrate">Your feedback</a>
      <a href="#preferences">Camera choices</a>
      <a href="#history">Saved records</a>
    </nav>
  </header>

  <div class="personal-grid">
    <section class="widget" id="calibrate">
      <p class="eyebrow">01 / YOUR FEEDBACK</p>
      <h2>How do you feel?</h2>
      <p>Save your own ratings with or without a camera. Your feedback won’t change your lights or activity mode.</p>

      <div class="sliders">
        <label>
          <span>Mood tone <strong>{selfV.toFixed(2)}</strong></span>
          <input type="range" min="-1" max="1" step="0.05" disabled={submitting} bind:value={selfV} />
          <span class="ends"><em>Low mood</em><em>Positive mood</em></span>
        </label>
        <label>
          <span>Energy <strong>{selfA.toFixed(2)}</strong></span>
          <input type="range" min="-1" max="1" step="0.05" disabled={submitting} bind:value={selfA} />
          <span class="ends"><em>Calm</em><em>Energized</em></span>
        </label>
        <label>
          <span>Focus <strong>{selfF.toFixed(2)}</strong></span>
          <input type="range" min="0" max="1" step="0.05" disabled={submitting} bind:value={selfF} />
          <span class="ends"><em>Less focused</em><em>Very focused</em></span>
        </label>
      </div>

      <div class="actions" id="mood">
        <button class="primary" type="button" on:click={submitCalibration} disabled={submitting}>
          {submitting ? 'Saving…' : 'Save my feedback'}
        </button>
        {#if canEstimate}
          <button type="button" on:click={checkEstimate} disabled={checking || savingSettings || submitting}>
            {checking ? 'Checking…' : 'Check estimate'}
          </button>
        {/if}
      </div>
      {#if submitMsg}<p role="status">{submitMsg}</p>{/if}
      <div class="comparison">
        {#if estimateMsg}
          <p role="status">{estimateMsg}</p>
        {:else if estimate}
          <p class="reading" role="status">
            <strong>Latest input · {estimate.source}</strong>
            {describe(estimate)}
          </p>
          <p>Face confidence ({estimate.confidence.toFixed(2)}) measures the detector signal. It cannot tell how you feel.</p>
          <label class="toggle">
            <input type="checkbox" bind:checked={pairEstimate} disabled={submitting} />
            <span>Include this estimate with my feedback</span>
          </label>
        {/if}
      </div>
    </section>

    <section class="widget" id="preferences">
      <p class="eyebrow">02 / CAMERA CHOICES</p>
      <h2>Sensing preferences</h2>
      <p>HomeHub can record experimental facial estimates in the background. Turn off the two estimate options to keep presence sensing separate.</p>
      {#if settingsError}<p role="alert">{settingsError}</p>{/if}
      {#if savingSettings}<p role="status">Checking the saved preferences…</p>{/if}
      {#if settings}
        <div class="preferences">
          {#each preferences as preference (preference.key)}
            {#if preference.key !== 'mood_ring_enabled' || settings.mood_ring_enabled}
              <label class="toggle">
                <input
                  type="checkbox"
                  checked={settings[preference.key]}
                  disabled={savingSettings}
                  on:change={(event) => toggleSetting(preference.key, event.currentTarget)}
                />
                <span><strong>{preference.label}</strong><small>{preference.hint}</small></span>
              </label>
            {/if}
          {/each}
        </div>
        {#if !settings.personality_enabled}
          <p>The main switch is off. You can still change your saved choices.</p>
        {/if}
        <p>Your desktop presence preference is <strong>{settings.desktop_presence_enabled ? 'on' : 'off'}</strong>.
          Manage it and the Latitude camera in <a href="/quiet-atlas/settings?section=automation">Automation</a>.
          The desktop agent checks for changes about every 30 seconds.</p>
        <p>Saved choices don’t show whether a camera is running. When both cameras contribute, recent desktop readings take priority.</p>
        {#if validAdjustment(settings.calibration_bias)}
          <details>
            <summary>Stored calibration adjustment</summary>
            <p>HomeHub uses at least ten paired ratings to calculate these adjustments. The service loads them at startup.</p>
            <p>{describe(settings.calibration_bias)}</p>
          </details>
        {/if}
      {:else if loadingSettings}
        <p>Loading saved preferences…</p>
      {:else if !settingsError}
        <p role="alert">Could not load saved preferences. {settingsReadError}</p>
      {/if}
    </section>
  </div>

  <section class="widget" id="history">
    <p class="eyebrow">03 / SAVED RECORDS</p>
    <h2>History</h2>
    <p>Review your last 20 ratings or a summary of camera estimates from the past 24 hours. Opening a record won’t turn on sensing.</p>
    <div class="actions">
      <button type="button" aria-expanded={recordKind === 'feedback'} on:click={() => showRecords('feedback')}>
        Recent feedback
      </button>
      <button type="button" aria-expanded={recordKind === 'estimates'} on:click={() => showRecords('estimates')}>
        Past estimates
      </button>
    </div>
    {#if recordKind}
      {#if loadingRecords}
        <p role="status">Loading records…</p>
      {:else if !records}
        <p role="status">{recordsError}</p>
      {:else if records.count === 0}
        <p role="status">{recordKind === 'feedback' ? 'No feedback recorded.' : 'No estimates recorded in the last 24 hours.'}</p>
      {:else}
        {#if recordKind === 'estimates'}
          <p>Latest recorded estimate · {records.count} {records.count === 1 ? 'sample' : 'samples'} in 24 hours.
            Gaps cannot tell you who was home.</p>
        {/if}
        <ol aria-label={recordKind === 'feedback' ? 'Your saved ratings' : 'Last camera estimate'}>
          {#each records.rows as row}
            <li><strong>{row.time}</strong> <span>{describe(row.scores)}</span></li>
          {/each}
        </ol>
      {/if}
    {/if}
  </section>
</main>

<style>
  .page {
    max-width: 1180px;
    margin: 0 auto;
    padding: clamp(18px, 3vw, 42px) var(--hh-gutter) 44px;
    color: var(--hh-ink);
  }
  .page, .personal-grid {
    display: grid;
    min-width: 0;
    grid-template-columns: minmax(0, 1fr);
    gap: clamp(16px, 2vw, 24px);
  }
  .workspace-head, .preferences, .sliders, .toggle span, .reading {
    display: grid;
    gap: 8px;
    min-width: 0;
  }
  .eyebrow {
    color: var(--hh-accent);
    font-size: 11px;
    font-weight: 750;
    letter-spacing: .14em;
  }
  h1, h2 {
    font: 500 clamp(36px, 5vw, 60px)/1.1 var(--hh-display);
    letter-spacing: -.035em;
    margin: 0;
  }
  h2 {
    margin: 6px 0 12px;
    font-size: clamp(23px, 3vw, 31px);
    letter-spacing: -.025em;
  }
  .widget {
    min-width: 0;
    overflow-wrap: anywhere;
    scroll-margin-top: 80px;
    background: var(--hh-card-background);
    border: 1px solid var(--hh-line);
    border-radius: var(--hh-radius-panel);
    padding: clamp(16px, 2.7vw, 32px);
    backdrop-filter: blur(12px);
  }
  #mood { scroll-margin-top: 110px; }
  p, li, small, .ends {
    margin: 0;
    color: var(--hh-muted);
    font-size: 14px;
    line-height: 1.55;
  }
  .widget > p + p, .sliders, .preferences, .actions, .comparison > *, details, ol, .actions + p {
    margin-top: 14px;
  }
  strong, a, summary, [role='alert'] { color: var(--hh-ink); }
  a { text-underline-offset: 3px; }
  .section-nav, .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .section-nav a, button, .toggle, .sliders label {
    box-sizing: border-box;
    min-width: 0;
    min-height: 44px;
    background: var(--hh-control);
    border: 1px solid var(--hh-line);
    border-radius: var(--hh-radius-control);
    color: var(--hh-ink);
    font-size: 14px;
    cursor: pointer;
  }
  .section-nav a, button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    padding: 8px 14px;
    font-weight: 600;
    text-decoration: none;
    white-space: normal;
  }
  .section-nav a:hover, button:not(.primary):hover, button[aria-expanded='true'] {
    background: var(--hh-control-hover);
  }
  button[aria-expanded='true'] { border-color: var(--hh-accent); }
  button.primary { background: var(--hh-accent); color: var(--hh-canvas); }
  button:disabled, input:disabled { opacity: .6; cursor: not-allowed; }
  :is(a, button, input, summary):focus-visible { outline: 3px solid var(--hh-focus); outline-offset: 2px; }
  .sliders label {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    padding: 12px 14px;
  }
  .sliders span, li {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    flex-wrap: wrap;
  }
  .sliders strong { color: var(--hh-accent); font-variant-numeric: tabular-nums; }
  input { accent-color: var(--hh-accent); cursor: pointer; }
  input[type='range'] { width: 100%; min-width: 0; min-height: 44px; margin: 0; }
  .ends, small { font-size: 13px; line-height: 1.45; }
  em { font-style: normal; }
  .toggle {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px;
  }
  .toggle span { gap: 4px; }
  .toggle input { flex: none; width: 20px; height: 20px; margin: 0; }
  details, li { border-top: 1px solid var(--hh-line); }
  summary { cursor: pointer; min-height: 44px; padding: 12px 0; font-size: 14px; }
  ol { padding: 0; list-style: none; }
  li { padding: 12px 0; font-variant-numeric: tabular-nums; }
  @media (min-width: 821px) {
    .personal-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; }
  }
  @media (max-width: 600px) {
    .page { padding: 18px 16px 32px; }
    .section-nav a, button { flex: 1 1 auto; }
  }
</style>
