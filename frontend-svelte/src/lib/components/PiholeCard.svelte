<script>
  import { onMount, onDestroy } from 'svelte'
  import { apiGet } from '$lib/api.js'
  import { dismissRequestToast, requestDetail } from '$lib/requestErrors.js'
  import { formatCount, formatPercent, isCount, summaryFromResponse } from './piholeStats.js'

  /** @type {Record<string, unknown> | null} */
  let stats = null
  let error = ''
  let refreshInterval

  let requestVersion = 0

  async function fetchStats() {
    const version = ++requestVersion
    try {
      const resp = await apiGet('/api/pihole/stats')
      if (version !== requestVersion) return
      stats = summaryFromResponse(resp)
      error = stats ? '' : 'The report was missing or incomplete.'
    } catch (e) {
      if (version !== requestVersion) return dismissRequestToast(e)
      stats = null
      error = requestDetail(e, 'Refresh to check again.')
    }
  }

  onMount(() => {
    fetchStats()
    refreshInterval = setInterval(fetchStats, 60000)
  })

  onDestroy(() => {
    requestVersion++
    clearInterval(refreshInterval)
  })
</script>

{#if stats}
  <div class="pihole-content">
    {#if stats.stale === true}
      <div class="pihole-empty" role="status">Last report only. Stats may be out of date.</div>
    {/if}
    <div class="pihole-main">
      <div class="pihole-icon">
        <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
        </svg>
      </div>
      <div class="pihole-blocked">
        <span class="pihole-pct">{formatPercent(stats.percent_blocked)}</span>
        <span class="pihole-label">blocked</span>
      </div>
    </div>

    <div class="pihole-stats">
      <div class="pihole-stat">
        <span class="pihole-stat-value">{formatCount(stats.total_queries)}</span>
        <span class="pihole-stat-label">queries</span>
      </div>
      <div class="pihole-stat">
        <span class="pihole-stat-value">{formatCount(stats.blocked)}</span>
        <span class="pihole-stat-label">blocked</span>
      </div>
      <div class="pihole-stat">
        <span class="pihole-stat-value">{formatCount(stats.domains_on_blocklist)}</span>
        <span class="pihole-stat-label">blocklist</span>
      </div>
      <div class="pihole-stat">
        <span class="pihole-stat-value">{isCount(stats.active_clients) ? stats.active_clients : 'Unknown'}</span>
        <span class="pihole-stat-label">clients</span>
      </div>
    </div>
  </div>
{:else if error}
  <div class="pihole-empty">Pi-hole stats unavailable. {error}</div>
{:else}
  <div class="pihole-empty">Loading...</div>
{/if}

<style>
  .pihole-content {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .pihole-main {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .pihole-icon {
    color: var(--text-secondary);
    flex-shrink: 0;
  }

  .pihole-blocked {
    display: flex;
    align-items: baseline;
    gap: 8px;
  }

  .pihole-pct {
    font-family: var(--font-display);
    font-size: 42px;
    font-weight: 400;
    line-height: 1;
    color: var(--text-primary);
    letter-spacing: 0.02em;
  }

  .pihole-label {
    font-family: var(--font-body);
    font-size: 14px;
    font-weight: 500;
    color: var(--text-secondary);
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }

  .pihole-stats {
    display: flex;
    gap: 16px;
    flex-wrap: wrap;
  }

  .pihole-stat {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .pihole-stat-value {
    font-family: var(--font-display);
    font-size: 18px;
    font-weight: 400;
    color: var(--text-primary);
    letter-spacing: 0.02em;
    line-height: 1;
  }

  .pihole-stat-label {
    font-family: var(--font-body);
    font-size: 10px;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }

  .pihole-empty {
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-muted);
    padding: 8px 0;
  }
</style>
