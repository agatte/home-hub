<script>
  import { onMount, onDestroy } from 'svelte'
  import { apiGet } from '$lib/api.js'
  import { dismissRequestToast, requestDetail } from '$lib/requestErrors.js'

  import { remediationMode, remediationCount, remediationHistory, remediationTimeAgo } from './remediationPresentation.js'

  /** @type {any} */
  let status = null
  let loading = true

  let failure = ''
  let mounted = true
  onDestroy(() => { mounted = false })

  onMount(async () => {
    try {
      const data = await apiGet('/api/remediation/status')
      if (!mounted) return
      if (typeof data?.mode !== 'string' || !data.mode.trim() ||
          (data.status !== undefined && data.status !== 'ok')) {
        failure = 'HomeHub returned an incomplete status. Reload Learning to check again.'
        return
      }
      status = data
    } catch (error) {
      if (!mounted) return dismissRequestToast(error)
      failure = requestDetail(error, 'Check the connection to HomeHub and reload Learning.')
    } finally {
      if (mounted) loading = false
    }
  })

  $: mode = remediationMode(status?.mode)
  $: recent = remediationHistory(status?.recent)
  $: autoToday = remediationCount(status?.auto_attempted_last_24h ?? status?.auto_executed_last_24h)
  $: maxAuto = remediationCount(status?.max_auto_per_day)

  const MODE_LABEL = {
    autonomous: 'Autonomous',
    propose_only: 'Propose-only',
    disabled: 'Disabled',
    unknown: 'Unknown',
  }
</script>

<section class="widget">
  <div class="rem-head">
    <h2 class="widget-title">Remediation</h2>
    <span class="rem-mode rem-mode-{mode}">{MODE_LABEL[mode]}</span>
  </div>

  {#if loading}
    <p class="rem-empty">Loading…</p>
  {:else if failure}
    <p class="rem-empty" role="status">Remediation status unavailable. {failure}</p>
  {:else}
    <p class="rem-sub">
      {#if mode === 'propose_only'}
        Recommends fixes when a source goes bad — never acts on its own. {autoToday}/{maxAuto} auto-fixes used in the last 24h.
      {:else if mode === 'autonomous'}
        May auto-execute whitelisted fixes. {autoToday}/{maxAuto} used in the last 24h.
      {:else if mode === 'disabled'}
        Subsystem off — no monitoring-driven fixes or proposals.
      {:else}
        HomeHub reported an unknown remediation mode. Reload Learning to check again.
      {/if}
    </p>

    {#if recent === null}
      <p class="rem-empty" role="status">Recent remediation history unavailable. Reload Learning to check for entries.</p>
    {:else if recent.length}
      <div class="rem-list">
        {#each recent as row (row.id)}
          <div class="rem-row">
            <span class="rem-time">{remediationTimeAgo(row.timestamp)}</span>
            <span class="rem-action">{row.action.replace(/_/g, ' ')}</span>
            <span class="rem-result rem-result-{row.result}">{row.result}</span>
          </div>
        {/each}
      </div>
    {:else}
      <p class="rem-empty">
        No recent remediation entries reported.
      </p>
    {/if}
  {/if}
</section>

<style>
  .rem-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .rem-mode, .rem-result {
    padding: 2px 8px;
    border-radius: 10px;
    font-size: 10px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border: 1px solid transparent;
  }
  .rem-mode-propose_only, .rem-result-proposed {
    color: var(--accent, #4a6cf7);
    border-color: color-mix(in srgb, var(--accent, #4a6cf7) 50%, transparent);
    background: color-mix(in srgb, var(--accent, #4a6cf7) 12%, transparent);
  }
  .rem-mode-autonomous, .rem-result-executed {
    color: #4ade80;
    border-color: rgba(74, 222, 128, 0.4);
    background: rgba(74, 222, 128, 0.08);
  }
  .rem-mode-disabled, .rem-result-skipped {
    color: var(--text-muted);
    border-color: var(--border, rgba(255, 255, 255, 0.1));
  }
  .rem-sub {
    color: var(--text-secondary);
    font-size: 12.5px;
    margin: 6px 0 10px;
  }
  .rem-list {
    display: flex;
    flex-direction: column;
    gap: 6px;
    max-height: 400px;
    overflow-y: auto;
  }
  .rem-row {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    padding: 6px 0;
    border-bottom: 1px solid var(--border, rgba(255, 255, 255, 0.06));
  }
  .rem-row:last-child { border-bottom: none; }
  .rem-time {
    color: var(--text-secondary);
    width: 70px;
    flex-shrink: 0;
    font-size: 12px;
  }
  .rem-action {
    flex: 1;
    font-weight: 600;
    text-transform: capitalize;
  }
  .rem-result-error {
    color: #e25c5c;
    border-color: rgba(226, 92, 92, 0.45);
    background: rgba(226, 92, 92, 0.08);
  }
  .rem-empty {
    color: var(--text-muted);
    font-size: 13px;
    margin: 8px 0 0;
  }
</style>
