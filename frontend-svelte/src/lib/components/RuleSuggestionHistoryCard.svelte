<script>
  import { onMount } from 'svelte'
  import { page } from '$app/stores'
  import { requestMessage } from '$lib/requestErrors.js'
  import { apiGet } from '$lib/api.js'
  import { modeColor, modeLabel } from '$lib/theme.js'
  import BrightnessSuggestionReview from './BrightnessSuggestionReview.svelte'
  import { brightnessReviewId, brightnessReviewParam } from '$lib/quietAtlas/brightnessSuggestionReview.js'

  /**
   * @typedef {Object} SuggestionRow
   * @property {number} id
   * @property {number} rule_id
   * @property {string} fired_at
   * @property {string} predicted_mode
   * @property {number} confidence
   * @property {number} sample_count
   * @property {string|null} current_mode_at_fire
   * @property {string} status
   * @property {string|null} resolved_at
   * @property {string|null} resolved_source
   * @property {string} [kind]
   * @property {any} [payload]
   */

  /** @type {SuggestionRow[] | null} */
  let history = null
  let loading = true
  let issue = ''
  let revision = 0
  $: reviewParam = $page.url.searchParams.get(brightnessReviewParam)
  $: reviewId = brightnessReviewId(reviewParam)

  onMount(loadHistory)

  async function loadHistory() {
    const current = ++revision
    loading = true
    issue = ''
    try {
      const result = await apiGet('/api/rules/suggestions?limit=50', { cache: 'no-store' })
      if (current !== revision) return
      const rows = result?.suggestions
      if (!Array.isArray(rows) || rows.some(row =>
        !Number.isSafeInteger(row?.id) || row.id < 1 ||
        typeof row.fired_at !== 'string' || !Number.isFinite(Date.parse(row.fired_at)) ||
        typeof row.predicted_mode !== 'string' || typeof row.status !== 'string' ||
        !Number.isFinite(row.confidence)
      ) || new Set(rows.map(row => row.id)).size !== rows.length) throw new Error()
      history = rows
    } catch (e) {
      if (current !== revision) return
      history = null
      issue = requestMessage(e, 'Suggestion history is incomplete. Check again to see recent suggestions.')
    } finally {
      if (current === revision) loading = false
    }
  }

  /** @param {SuggestionRow} row */
  function isPendingBrightness(row) {
    return row.status === 'pending' && row.kind === 'brightness' && row.payload
  }

  function weatherLabel(cls) {
    return ({
      thunderstorm: 'thunderstorm',
      rain: 'rainy',
      clouds: 'overcast',
      snow: 'snowy',
      golden_hour: 'golden-hour',
      clear: 'clear',
    })[cls] || cls
  }

  function roomLabel(room) {
    return ({
      bedroom: 'Bedroom',
      kitchen: 'Kitchen',
      living_room: 'Living room',
    })[room] || room
  }

  function suggestionLabel(row) {
    const payload = row.payload || {}
    if (row.kind === 'brightness' && payload.scope === 'room') {
      const pct = payload.target_pct ?? Math.round((Number(payload.suggested_bri || 0) / 254) * 100)
      return `${roomLabel(payload.room)} ${modeLabel(payload.mode || row.predicted_mode)} · ${weatherLabel(payload.weather_class)} · ~${pct}%`
    }
    if (row.kind === 'brightness' && payload.light_id) {
      const pct = Math.round((Number(payload.suggested_bri || 0) / 254) * 100)
      return `L${payload.light_id} ${modeLabel(payload.mode || row.predicted_mode)} · ${weatherLabel(payload.weather_class)} · ~${pct}%`
    }
    return modeLabel(row.predicted_mode)
  }

  /** @param {string} iso */
  function timeAgo(iso) {
    const then = new Date(iso).getTime()
    const now = Date.now()
    const diffSec = Math.max(0, Math.floor((now - then) / 1000))
    if (diffSec < 60) return `${diffSec}s ago`
    const min = Math.floor(diffSec / 60)
    if (min < 60) return `${min}m ago`
    const hr = Math.floor(min / 60)
    if (hr < 24) return `${hr}h ago`
    const day = Math.floor(hr / 24)
    return `${day}d ago`
  }
</script>

<section class="widget">
  <h2 class="widget-title">Suggestion History</h2>
  {#if reviewParam !== null}
    {#key reviewParam}
      <BrightnessSuggestionReview id={reviewId} on:response={loadHistory} />
    {/key}
  {/if}
  <form method="GET" action="/quiet-atlas/settings" class="hist-search">
    <input type="hidden" name="section" value="learning" />
    <label for="brightness-suggestion-id">Brightness suggestion ID</label>
    <input id="brightness-suggestion-id" name={brightnessReviewParam} type="text" inputmode="numeric"
      required maxlength="16" pattern={'[1-9][0-9]{0,15}'} value={reviewParam ?? ''} />
    <button class="hist-action" type="submit">Review suggestion</button>
  </form>
  {#if loading}
    <p class="hist-empty">Loading…</p>
  {:else if issue}
    <p class="hist-empty" role="alert">{issue}</p>
    <button class="hist-action" type="button" on:click={loadHistory}>Check again</button>
  {:else if history?.length}
    <div class="hist-list">
      {#each history as row (row.id)}
        <div class="hist-row" class:hist-row-pending={isPendingBrightness(row)}>
          <span class="hist-time">{timeAgo(row.fired_at)}</span>
          <span class="hist-mode" style="color: {modeColor(row.predicted_mode)}">{suggestionLabel(row)}</span>
          <span class="hist-conf">{row.confidence}%</span>
          <span class="hist-status hist-status-{row.status}">{row.status}</span>
          {#if isPendingBrightness(row)}
            <a class="hist-action" href={'?section=learning&' + brightnessReviewParam + '=' + row.id + '#brightness-review'}>
              Review #{row.id}
            </a>
          {/if}
        </div>
      {/each}
    </div>
  {:else}
    <p class="hist-empty">
      No suggestions yet. Mode and brightness suggestions will appear here.
    </p>
  {/if}
</section>

<style>
  .hist-list {
    display: flex;
    flex-direction: column;
    gap: 6px;
    max-height: 400px;
    overflow-y: auto;
  }
  .hist-row {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    padding: 6px 0;
    border-bottom: 1px solid var(--border, rgba(255, 255, 255, 0.06));
  }
  .hist-row:last-child { border-bottom: none; }
  .hist-row-pending {
    padding: 8px 0;
  }
  .hist-time {
    color: var(--text-secondary);
    width: 70px;
    flex-shrink: 0;
    font-size: 12px;
  }
  .hist-mode {
    flex: 1;
    font-weight: 600;
  }
  .hist-conf {
    color: var(--text-muted);
    font-size: 12px;
    width: 36px;
    text-align: right;
  }
  .hist-status {
    padding: 2px 8px;
    border-radius: 10px;
    font-size: 10px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border: 1px solid transparent;
  }
  .hist-status-accepted {
    color: #4ade80;
    border-color: rgba(74, 222, 128, 0.4);
    background: rgba(74, 222, 128, 0.08);
  }
  .hist-status-dismissed {
    color: var(--text-muted);
    border-color: var(--border, rgba(255, 255, 255, 0.1));
  }
  .hist-status-expired, .hist-status-superseded {
    color: var(--text-muted);
    border-color: var(--border, rgba(255, 255, 255, 0.08));
    opacity: 0.75;
  }
  .hist-status-pending {
    color: var(--accent, #4a6cf7);
    border-color: color-mix(in srgb, var(--accent, #4a6cf7) 50%, transparent);
    background: color-mix(in srgb, var(--accent, #4a6cf7) 12%, transparent);
  }
  .hist-search {display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:8px 0 12px;}
  .hist-search input[type="text"] {min-height:44px;max-width:10em;padding:0 8px;border:1px solid var(--hh-line);border-radius:var(--hh-radius-control);background:var(--hh-control);color:var(--hh-ink);font:inherit;}
  .hist-action {
    display:inline-flex;
    align-items:center;
    box-sizing:border-box;
    min-height:44px;
    border: 1px solid var(--border, rgba(255, 255, 255, 0.12));
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.04);
    color: var(--text-primary, #fff);
    cursor: pointer;
    font-size: 13px;
    padding: 4px 10px;
  }
  .hist-action:hover {
    border-color: var(--accent, #4a6cf7);
  }
  .hist-empty {
    color: var(--text-muted);
    font-size: 13px;
    margin: 8px 0 0;
  }
</style>
