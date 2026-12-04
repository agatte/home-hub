<script>
  import { onMount } from 'svelte'
  import { apiGet } from '$lib/api.js'
  import { describeLearnedLighting } from '$lib/quietAtlas/learnedLighting.js'

  let loading = true
  let report = describeLearnedLighting(null)
  onMount(() => {
    let active = true
    apiGet('/api/learning/lighting')
      .then(payload => { if (active) report = describeLearnedLighting(payload) })
      .catch(() => { if (active) report = describeLearnedLighting(null) })
      .finally(() => { if (active) loading = false })
    return () => { active = false }
  })
</script>

<section class="widget" aria-label="Learned lighting preferences">
  <h2 class="widget-title">Learned lighting preferences</h2>
  <p class="explanation">What HomeHub has stored from manual adjustments and accepted brightness suggestions. These values may influence future lighting, but are not a report of what is currently applied.</p>
  {#if loading}
    <p class="explanation" role="status">Loading learned preferences…</p>
  {:else if report.state === 'unavailable'}
    <p class="explanation" role="status">Learned preferences unavailable. Try reopening Learning.</p>
  {:else}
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
      <p class="explanation">These totals count stored entries, not separate observations or confidence. One adjustment can contribute to several overlapping contexts.</p>
    {/if}
    {#if report.state === 'empty'}
      <p class="explanation">No lighting preferences are stored yet.</p>
    {:else}
    {#if report.state === 'partial'}
      <p class="explanation" role="status">Some stored preferences could not be displayed.</p>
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
                  <div><dt>Brightness</dt><dd>{light.brightness}%</dd></div>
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
        </article>
      {/each}
    </div>
    <p class="explanation">The learner does not provide per-preference evidence counts, intent or confidence here. White temperature and color are separate stored properties, not a combined light command. Contexts can overlap.</p>
    {/if}
    <p class="explanation">Manual adjustments are evidence of possible preferences, not proof of lasting intent. Stored values can come from repeated adjustments or accepted suggestions. The learner does not distinguish every temporary change from a deliberate correction.</p>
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
</style>
