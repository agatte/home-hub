<script>
  import { onMount, onDestroy, tick } from 'svelte'
  import { apiGet } from '$lib/api.js'
  import { dismissRequestToast, requestDetail } from '$lib/requestErrors.js'
  import { portal } from '$lib/utils/portal.js'
  import { reportedCount } from '$lib/barSummary.js'
  import { Wine, PartyPopper, AlertTriangle } from 'lucide-svelte'

  // Bar app URL for iframe modal — read from the status response
  /** @type {boolean | undefined} Household supplies current party state separately. */
  export let hosting = undefined
  export let cardClickable = false
  let barAppUrl = ''
  /** @type {number | undefined} */
  let guests
  $: validCount = guests == null || (Number.isInteger(guests) && guests >= 1 && guests <= 500)
  let securePage = false
  // A secure owner page cannot frame the local HTTP Bar app. This is
  // presentation only; the browser and server still enforce their policies.
  $: externalOnly = securePage && barAppUrl.startsWith('http:')

  /** @type {{ party_planning?: boolean, total_bottles: number, low_stock_count: number, total_recipes: number, makeable_count: number, party_mode: boolean, pending_orders: number, session_name: string | null, cocktail_suggestion: { name: string, slug: string, image_url: string | null } | null } | null} */
  let summary = null
  let stale = false
  let error = ''
  let latestRead = 0
  let refreshInterval
  let modalOpen = false
  let opening = false
  let openError = false
  /** @type {HTMLButtonElement | undefined} */
  let closeBtn

  /** @param {KeyboardEvent} e */
  function handleKeydown(e) {
    if (e.key === 'Escape' && modalOpen) modalOpen = false
  }

  export async function openModal() {
    if (opening || modalOpen) return
    opening = true
    openError = false
    try {
      if (!barAppUrl) await fetchStatus()
      if (!barAppUrl) { openError = true; return }
      modalOpen = true
      await tick()
      closeBtn?.focus()
    } finally {
      opening = false
    }
  }

  async function fetchStatus() {
    const read = ++latestRead
    try {
      const resp = await apiGet('/api/bar/status')
      if (read !== latestRead) return
      if (resp?.status !== undefined && resp.status !== 'ok') {
        summary = null
        error = 'Home Bar did not confirm the report. Refresh to check again.'
        return
      }
      const value = resp?.bar_summary
      summary = value && typeof value === 'object' && !Array.isArray(value) ? value : null
      stale = value?.stale === true
      error = summary ? '' : 'The report was missing or incomplete.'
      // Only the configured HTTP(S) app destination can be opened.
      if (typeof resp?.bar_app_url === 'string') {
        try {
          const url = new URL(resp.bar_app_url)
          if (['https:', 'http:'].includes(url.protocol)) {
            barAppUrl = url.href
            openError = false
          }
        } catch { /* no usable app destination */ }
      }
    } catch (e) {
      if (read !== latestRead) return dismissRequestToast(e)
      summary = null
      error = requestDetail(e, 'Refresh to check again.')
    }
  }

  onMount(() => {
    securePage = new URL(document.URL).protocol === 'https:'
    fetchStatus()
    refreshInterval = setInterval(fetchStatus, 600000) // 10 min
  })

  onDestroy(() => {
    latestRead++
    clearInterval(refreshInterval)
  })
</script>

{#if summary}
  <div class="bar-content">
    {#if stale}
      <div class="bar-stat" role="status">Last report only. Check Home Bar for current orders.</div>
    {/if}
    <div class="bar-main">
      <div class="bar-icon">
        <Wine size={28} strokeWidth={1.5} />
      </div>
      <div class="bar-count">{reportedCount(summary.total_bottles) ?? '\u2014'}</div>
      <span class="bar-count-label">bottles</span>
    </div>

    <div class="bar-stats">
      <div class="bar-stat stat-makeable">
        <span>{reportedCount(summary.makeable_count) ?? '\u2014'} cocktails {stale ? 'were available' : 'ready'}</span>
      </div>
      {#if (reportedCount(summary.low_stock_count) ?? 0) > 0}
        <div class="bar-stat stat-low">
          <AlertTriangle size={14} strokeWidth={1.5} />
          <span>{summary.low_stock_count} low stock</span>
        </div>
      {/if}
      {#if hosting === undefined && !stale && summary.party_mode === true}
        <div class="bar-stat stat-party">
          <PartyPopper size={14} strokeWidth={1.5} />
          <span>Party mode{summary.session_name ? `: ${summary.session_name}` : ''}</span>
        </div>
        {#if (reportedCount(summary.pending_orders) ?? 0) > 0}
          <div class="bar-stat stat-orders">
            <span>{summary.pending_orders} pending order{summary.pending_orders !== 1 ? 's' : ''}</span>
          </div>
        {/if}
      {/if}
    </div>

    {#if !stale && summary.cocktail_suggestion}
      <div class="bar-suggestion">
        Try a <strong>{summary.cocktail_suggestion.name}</strong>
      </div>
    {/if}

    {#if cardClickable}
      <span class="bar-link">View Bar &rarr;</span>
    {/if}
  </div>
{:else if error}
  <div class="bar-empty">Home Bar summary unavailable. {error}</div>
{:else}
  <div class="bar-empty">Loading...</div>
{/if}

{#if !cardClickable}
  <button type="button" class="bar-link app-entry" disabled={opening} on:click={openModal}>{opening ? 'Opening…' : 'Open Home Bar →'}</button>
{/if}
{#if hosting && barAppUrl}
  <a class="bar-link app-entry" href={new URL('/plan', barAppUrl).href} target="_blank" rel="noopener noreferrer">Hosting dashboard ↗</a>
{:else if !cardClickable && barAppUrl && summary?.party_planning}
  <div class="bar-plan">
    <label>Guest count <input type="number" inputmode="numeric" placeholder="Optional" min="1" max="500" bind:value={guests} /></label>
    {#if validCount}
      <a href={new URL('/plan' + (guests ? '#guests=' + guests : ''), barAppUrl).href}
        target="_blank" rel="noopener noreferrer">Plan a party ↗</a>
    {:else}
      <span role="alert">Enter 1–500 guests.</span>
    {/if}
    <p>Review the menu and shopping list in Home Bar. Start the menu there before selecting Social here.</p>
  </div>
{/if}
{#if openError}
  <p class="bar-empty" role="status">Home Bar address unavailable. Try opening again when the service responds.</p>
{/if}

<svelte:window on:keydown={handleKeydown} />

{#if modalOpen}
  <div
    class="bar-modal-backdrop"
    use:portal
    on:click|self={() => (modalOpen = false)}
    role="presentation"
  >
    <button
      type="button"
      class="bar-modal-close"
      bind:this={closeBtn}
      on:click={() => (modalOpen = false)}
      aria-label="Close bar app"
    >
      ✕
    </button>
    {#if externalOnly}
      <div class="bar-external-panel">
        <Wine size={32} strokeWidth={1.5} />
        <h2>Home Bar</h2>
        <p>Home Bar opens in its own tab from the secure dashboard.</p>
        <a href={barAppUrl} target="_blank" rel="noopener noreferrer">Open in browser ↗</a>
      </div>
    {:else}
      <a class="app-external" href={barAppUrl} target="_blank" rel="noopener noreferrer">Open in browser ↗</a>
      <iframe
        class="bar-modal-iframe"
        src={barAppUrl}
        title="Home Bar"
        allow="fullscreen"
      ></iframe>
    {/if}
  </div>
{/if}

<style>
  .bar-plan {display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;margin-top:12px}
  .bar-plan label,.bar-plan a {display:flex;gap:8px;align-items:center;min-height:44px}
  .bar-plan input {font:inherit;font-size:16px;min-height:44px;width:108px;border-radius:10px;padding:8px;color:inherit;background:transparent;border:1px solid currentColor}
  .bar-plan a {color:var(--hh-accent);font-weight:600;text-decoration:underline}
  .bar-plan p {font-size:14px;line-height:1.5;margin:0}

  .app-entry {display:inline-flex;align-items:center;min-height:44px;font-weight:650;text-decoration:underline;}
  .app-entry:disabled {opacity:.6;cursor:wait;}
  .app-external {position:fixed;top:16px;left:16px;z-index:1001;padding:10px 14px;border-radius:10px;background:#202a26;color:#f1eee7;font-size:13px;}
  .app-entry:focus-visible,.app-external:focus-visible {outline:2px solid var(--accent,#e4c99e);outline-offset:3px;}
  .bar-content {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .bar-main {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .bar-icon {
    color: var(--accent);
    flex-shrink: 0;
  }

  .bar-count {
    font-family: var(--font-display);
    font-size: 36px;
    font-weight: 400;
    line-height: 1;
    color: var(--text-primary);
  }

  .bar-count-label {
    font-family: var(--font-body);
    font-size: 14px;
    color: var(--text-secondary);
    align-self: flex-end;
    margin-bottom: 4px;
  }

  .bar-stats {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .bar-stat {
    display: flex;
    align-items: center;
    gap: 6px;
    font-family: var(--font-body);
    font-size: 13px;
  }

  .stat-makeable {
    color: var(--success);
  }

  .stat-low {
    color: var(--warning);
  }

  .stat-party {
    color: var(--accent);
  }

  .stat-orders {
    color: var(--accent);
    font-weight: 500;
  }

  .bar-suggestion {
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-secondary);
  }

  .bar-suggestion strong {
    color: var(--text-primary);
    font-weight: 500;
  }

  .bar-link {
    appearance: none;
    background: none;
    border: none;
    padding: 0;
    align-self: flex-start;
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--accent);
    text-decoration: none;
    margin-top: 4px;
    cursor: pointer;
    transition: color 0.15s;
  }

  .bar-link:hover {
    color: var(--text-primary);
  }

  .bar-empty {
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-muted);
    padding: 8px 0;
  }

  .bar-modal-backdrop {
    position: fixed;
    inset: 0;
    z-index: 1000;
    background: rgba(0, 0, 0, 0.85);
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 24px;
  }

  .bar-external-panel {
    width: min(440px, 100%);
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
    padding: 28px;
    text-align: center;
    color: #f1eee7;
    background: #202a26;
    border: 1px solid #49564f;
    border-radius: 20px;
  }
  .bar-external-panel p { color: #c8cec6; line-height: 1.5; }
  .bar-external-panel a {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-height: 44px;
    padding: 8px 16px;
    color: #202a26;
    background: #e4c99e;
    border-radius: 12px;
    font-weight: 650;
    text-decoration: none;
  }
  .bar-external-panel a:focus-visible { outline: 3px solid #f1eee7; outline-offset: 3px; }

  .bar-modal-iframe {
    width: 100%;
    height: 100%;
    max-width: 1100px;
    max-height: 88vh;
    border: 0;
    border-radius: 12px;
    background: #0a0a0a;
    box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
  }

  .bar-modal-close {
    position: fixed;
    top: 16px;
    right: 16px;
    z-index: 1001;
    width: 48px;
    height: 48px;
    border-radius: 50%;
    background: rgba(0, 0, 0, 0.7);
    color: #fff;
    border: 2px solid rgba(255, 255, 255, 0.4);
    font-size: 22px;
    line-height: 1;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: background 0.15s, transform 0.15s;
  }

  .bar-modal-close:hover {
    background: rgba(0, 0, 0, 0.9);
    transform: scale(1.05);
  }

  @media (max-width: 480px) {
    .bar-modal-backdrop {
      padding: 12px;
    }
  }
</style>
