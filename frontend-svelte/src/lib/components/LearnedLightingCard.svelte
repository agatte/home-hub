<script>
  import { onMount } from 'svelte'
  import { apiGet } from '$lib/api.js'
  import { dismissRequestToast, requestDetail, requestFailure } from '$lib/requestErrors.js'
  import {
    changeConfirmedLighting,
    confirmedBrightnessPercent,
    describeLearnedLighting,
    rawConfirmedBrightness,
  } from '$lib/quietAtlas/learnedLighting.js'

  let loading = true
  let active = false
  let busy = false
  let report = describeLearnedLighting(null)
  let locked = false
  let problem = ''
  let receipt = ''
  /** @type {{control: import('$lib/quietAtlas/learnedLighting.js').ConfirmedControl, action: 'edit'|'forget'}|null} */
  let draft = null
  /** @type {number|undefined} */
  let percent
  $: replacement = rawConfirmedBrightness(percent)

  onMount(() => {
    active = true
    loadPreferences()
    return () => { active = false }
  })

  /** @param {ReturnType<typeof describeLearnedLighting>} result */
  function hasConfirmed(result) {
    return result.contexts.some(context => context.lights.some(light => light.brightnessConfirmed))
  }

  function reportProblem(payload) {
    if (payload?.persistence_blocked === true) return 'Preference storage is blocked. Refresh after storage recovers.'
    if (payload?.status === 'disabled') return 'HomeHub reports that lighting learning is off.'
    return 'HomeHub sent an incomplete preference report. Refresh to check again.'
  }

  async function loadPreferences() {
    loading = true
    locked = false
    problem = ''
    let next = describeLearnedLighting(null)
    try {
      const payload = await apiGet('/api/learning/lighting', { cache: 'no-store' })
      if (!active) return
      next = describeLearnedLighting(payload)
      if (next.state === 'unavailable') {
        problem = reportProblem(payload)
      } else if (hasConfirmed(next)) {
        // Same-origin POST supplies Origin, which a GET may omit.
        const response = await fetch('/api/learning/lighting/confirmed/read', {
          method: 'POST', credentials: 'same-origin', redirect: 'error',
          cache: 'no-store', signal: AbortSignal.timeout(8000),
        })
        if (!active) return
        if (response.status === 403) locked = true
        else if (!response.ok) {
          problem = requestFailure('POST', '/api/learning/lighting/confirmed/read', response.status).detail
        } else {
          const snapshot = await response.json()
          if (!active) return
          next = describeLearnedLighting(snapshot, true)
          if (next.state === 'unavailable') problem = reportProblem(snapshot)
          else if (hasConfirmed(next) && !next.contexts.some(context => context.controls?.length)) {
            problem = 'HomeHub sent incomplete editing details. Refresh before making a change.'
          }
        }
      }
    } catch (error) {
      if (!active) return dismissRequestToast(error)
      const kind = error && typeof error === 'object' && 'name' in error ? error.name : ''
      const fallback = kind === 'TimeoutError' || kind === 'AbortError'
        ? 'The request timed out. Refresh preferences.'
        : error instanceof SyntaxError ? 'The reply was unreadable. Refresh preferences.'
        : 'Check the connection to HomeHub and refresh preferences.'
      problem = requestDetail(error, fallback)
    } finally {
      if (active) {
        report = next
        loading = false
      }
    }
  }

  /** @param {import('$lib/quietAtlas/learnedLighting.js').ConfirmedControl} control @param {'edit'|'forget'} action */
  function startChange(control, action) {
    if (busy || loading) return
    draft = { control, action }
    percent = confirmedBrightnessPercent(control.brightness)
    receipt = ''
  }

  async function submitChange() {
    if (!draft || busy || loading) return
    const { control, action } = draft
    const brightness = action === 'forget' ? null : rawConfirmedBrightness(percent)
    if (action === 'edit' && (brightness === null || brightness === control.brightness)) return
    busy = true
    receipt = 'Saving preference…'
    const result = await changeConfirmedLighting(control.selection, brightness)
    if (!active) return
    receipt = result
    draft = null
    await loadPreferences()
    busy = false
  }
</script>

<section class="widget" aria-label="Learned lighting preferences">
  <h2 class="widget-title">Learned lighting preferences</h2>
  <p class="explanation">Stored preferences can influence future lighting. Check the dashboard for current light settings.</p>
  {#if receipt}<p class="explanation" role="status">{receipt}</p>{/if}
  {#if loading}
    <p class="explanation" role="status">Loading learned preferences…</p>
  {:else if report.state === 'unavailable'}
    <p class="explanation" role="status">Learned preferences unavailable. {problem}</p>
    <button type="button" on:click={loadPreferences}>Refresh preferences</button>
  {:else}
    {#if locked}
      <p class="explanation">To edit or forget confirmed brightness, open HomeHub directly at your configured HTTPS or localhost address. Open More and select Unlock owner controls.</p>
    {:else if problem}
      <p class="explanation" role="status">Editing controls could not be refreshed. {problem}</p>
      <button type="button" on:click={loadPreferences}>Refresh preferences</button>
    {/if}
    {#if report.counts}
      <dl class="summary" aria-label="Stored preference totals">
        {#if report.counts.slots !== null}
          <div><dt>Stored contexts</dt><dd>{report.counts.slots}</dd></div>
        {/if}
        {#if report.counts.entries !== null}
          <div><dt>Fixture-context entries</dt><dd>{report.counts.entries}</dd></div>
        {/if}
        {#if report.counts.fixtures !== null}
          <div><dt>Fixtures with values</dt><dd>{report.counts.fixtures}</dd></div>
        {/if}
      </dl>
      <p class="explanation">Totals count stored entries. One adjustment can contribute to several overlapping contexts.</p>
    {/if}
    {#if report.state === 'empty'}
      <p class="explanation">No lighting preferences are stored yet.</p>
    {:else}
    {#if report.state === 'partial'}
      <p class="explanation" role="status">Some preferences could not be verified. Available brightness values are shown as stored.</p>
    {/if}
    <div class="contexts">
      {#each report.contexts as context (context.key)}
        <article class="context">
          <h3>{context.activity} · {context.period}</h3>
          <p class="context-detail">{context.weather}{context.zone ? ' · ' + context.zone : ''}</p>
          {#each context.lights as light (light.id)}
            <div class="light">
              <h4>{light.fixture}</h4>
              <dl>
                {#if light.brightness !== null}
                  <div><dt>{light.brightnessConfirmed ? 'Confirmed brightness' : 'Stored brightness'}</dt><dd>{light.brightness}%</dd></div>
                {/if}
                {#if light.kelvin !== null}
                  <div><dt>White temperature</dt><dd>{light.kelvin} K</dd></div>
                {/if}
                {#if light.hue !== null}
                  <div><dt>Hue</dt><dd>{light.hue}°</dd></div>
                {/if}
                {#if light.saturation !== null}
                  <div><dt>Saturation</dt><dd>{light.saturation}%</dd></div>
                {/if}
              </dl>
            </div>
          {/each}
          {#each context.controls || [] as control (control.id)}
            <div class="light controls">
              <h4>{control.fixture}</h4>
              {#if draft?.control === control}
                <form on:submit|preventDefault={submitChange}>
                  <p class="explanation">This changes the learned preference for future lighting only. Current lights keep their settings.</p>
                  {#if draft.action === 'edit'}
                    <label>Future brightness (%) <input type="number" min="0.4" max="100" step="0.1" required bind:value={percent} disabled={busy} /></label>
                    {#if replacement !== null && replacement !== control.brightness && confirmedBrightnessPercent(replacement) !== percent}
                      <p class="explanation">Will save at {confirmedBrightnessPercent(replacement)}%.</p>
                    {/if}
                  {:else}
                    <p class="explanation">Forget this confirmed brightness? HomeHub may infer a value again from future learning.</p>
                  {/if}
                  <div class="actions">
                    <button type="button" on:click={() => draft = null} disabled={busy}>Cancel</button>
                    <button type="submit" disabled={busy || (draft.action === 'edit' && (replacement === null || replacement === control.brightness))}>
                      {draft.action === 'edit' ? 'Save brightness' : 'Confirm forget'}
                    </button>
                  </div>
                </form>
              {:else}
                <div class="actions">
                  <button type="button" aria-label={'Edit confirmed brightness for ' + control.fixture} disabled={busy} on:click={() => startChange(control, 'edit')}>Edit</button>
                  <button type="button" aria-label={'Forget confirmed brightness for ' + control.fixture} disabled={busy} on:click={() => startChange(control, 'forget')}>Forget</button>
                </div>
              {/if}
            </div>
          {/each}
        </article>
      {/each}
    </div>
    <p class="explanation">Confirmed brightness comes from an accepted suggestion. Other stored values have no recorded confirmation.</p>
    {/if}
  {/if}
</section>

<style>
  .explanation, .context-detail { color: var(--text-secondary); font-size: 13px; line-height: 1.5; margin: 8px 0; }
  .summary { display: flex; flex-wrap: wrap; gap: 12px 24px; margin: 14px 0; }
  .summary dd { font-size: 20px; font-weight: 600; }
  .contexts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 10px; margin: 14px 0; }
  .context { border: 1px solid var(--border, rgba(255,255,255,.08)); border-radius: 12px; padding: 12px; min-width: 0; }
  h3 { font-size: 14px; margin: 0; }
  h4 { font-size: 13px; font-weight: 600; margin: 0 0 6px; }
  .light { border-top: 1px solid var(--border, rgba(255,255,255,.08)); padding-top: 8px; margin-top: 8px; }
  dl { display: flex; flex-wrap: wrap; gap: 6px 16px; margin: 0; }
  dt { color: var(--text-secondary); font-size: 11px; }
  dd { font-size: 13px; font-variant-numeric: tabular-nums; margin: 2px 0 0; }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; }
  button, input { font: inherit; font-size: 13px; border: 1px solid var(--border, #607065); border-radius: 8px; padding: 7px 10px; min-height: 44px; color: var(--text-primary); background: transparent; }
  button { cursor: pointer; }
  button:disabled { opacity: .55; cursor: default; }
  label { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 13px; margin: 8px 0; }
  input { width: 7ch; box-sizing: content-box; min-height: 28px; }
</style>
