<script>
  import { onMount } from 'svelte'
  import { Sprout, Droplets } from 'lucide-svelte'
  import { plantSummary } from '$lib/plantSummary.js'

  /** @type {ReturnType<typeof plantSummary>} */
  let summary = null
  let loaded = false
  let reason = ''
  let stale = false

  onMount(async () => {
    try {
      const res = await fetch('/api/guest/plants')
      if (!res.ok) {
        reason = res.status === 401 || res.status === 403
          ? 'Ask your host for a new invitation.'
          : res.status === 502 || res.status === 503
            ? 'The plant app hasn’t provided a report. Try again later.'
            : 'Reopen Plants to check the report again.'
        return
      }
      const body = await res.json()
      if (body?.status === undefined || body.status === 'ok') summary = plantSummary(body?.plant_summary)
      stale = body?.plant_summary?.stale === true
      if (!summary) reason = 'The plant report was incomplete. Try again later.'
    } catch {
      reason = 'Check your connection and reopen Plants.'
    } finally {
      loaded = true
    }
  })

  $: nextWatering = stale ? null : summary?.next_watering

</script>

<svelte:head>
  <title>Plants — Home Hub</title>
</svelte:head>

<main class="guest-page">
  <header class="guest-header">
    <h1>Meet the plants.</h1>
    <p class="guest-subtitle">A little greenery around the apartment.</p>
  </header>

  {#if !loaded}
    <section class="guest-card">
      <p class="muted">Loading…</p>
    </section>
  {:else if !summary}
    <section class="guest-card">
      <div class="card-head"><Sprout size={20} strokeWidth={1.5} /><h2>Plants</h2></div>
      <p class="muted">Plant information is unavailable right now.</p>
      <p class="muted" role="status">{reason}</p>
    </section>
  {:else if stale}
    <section class="guest-card">
      <h2>Last plant report</h2>
      <p><strong>{summary.total}</strong> plants</p>
      <p class="muted" role="status">The plant app couldn’t refresh. Current care details are unavailable.</p>
    </section>
  {:else}
    <section class="guest-card">
      <div class="card-head">
        <Sprout size={20} strokeWidth={1.5} />
        <h2>What's growing</h2>
        {#if summary.overdue && summary.overdue > 0}
          <span class="chip chip-thirsty">{summary.overdue} overdue</span>
        {:else if summary.needs_water && summary.needs_water > 0}
          <span class="chip chip-warn">{summary.needs_water} thirsty</span>
        {/if}
      </div>
      <div class="stats">
        <div class="stat">
          <div class="stat-value">{summary.total ?? '—'}</div>
          <div class="stat-label">Total</div>
        </div>
        <div class="stat">
          <div class="stat-value">{summary.healthy ?? '—'}</div>
          <div class="stat-label">Healthy</div>
        </div>
      </div>
    </section>

    {#if nextWatering}
      <section class="guest-card">
        <div class="card-head">
          <Droplets size={20} strokeWidth={1.5} />
          <h2>Next watering</h2>
        </div>
        <p class="next-water">{nextWatering.plant} — {nextWatering.label}</p>
      </section>
    {/if}
  {/if}
</main>

<style>
  .guest-page { max-width: 680px; }
  .guest-header h1 {
    font-family: var(--font-display);
    font-size: clamp(38px, 7vw, 60px);
    line-height: 1;
    margin: 0 0 8px;
    letter-spacing: -0.035em;
    color: var(--guest-ink);
  }

  .guest-card { background: linear-gradient(145deg,#304638,#23322b); }

  .chip {
    font-size: 11px;
    font-weight: 500;
    padding: 4px 10px;
    border-radius: 999px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }
  .chip-thirsty {
    background: rgba(248, 113, 113, 0.18);
    color: #fca5a5;
    border: 1px solid rgba(248, 113, 113, 0.4);
  }
  .chip-warn {
    background: rgba(251, 191, 36, 0.18);
    color: #fcd34d;
    border: 1px solid rgba(251, 191, 36, 0.4);
  }

  .stats {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
  }
  .stat { text-align: center; }
  .stat-value {
    font-family: var(--font-display);
    font-size: 40px;
    line-height: 1;
    color: var(--guest-ink);
  }
  .stat-label {
    font-size: 12px;
    color: rgba(245, 243, 238, 0.6);
    margin-top: 6px;
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }

  .next-water {
    font-size: 16px;
    color: var(--guest-ink);
    margin: 0;
    line-height: 1.4;
  }

  @media (max-width: 480px) {
    .guest-header h1 { font-size: clamp(36px, 9vw, 44px); }
    .stat-value { font-size: 34px; }
  }
</style>
