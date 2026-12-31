<script>
  import { pipeline } from '$lib/stores/pipeline.js'
  import { modeColor } from '$lib/theme.js'
  import { decisionModeLabel } from '../sector-board/decisionPresentation.js'
  import { historicalMode, historicalDescription, historyRows, historyTime } from './historyPresentation.js'

  let open = false
  $: history = historyRows($pipeline.history)
  $: lastEntry = history.rows[0]
  $: prevEntry = history.rows[1]
  $: mode = historicalMode(lastEntry)
  $: prevMode = historicalMode(prevEntry)
  $: summary = $pipeline.loading ? 'Checking history…' : $pipeline.historyIssue || history.status === 'invalid' ? 'History unavailable' : !history.rows.length ? 'No history reported' :
    prevEntry && prevMode !== 'unknown' && mode !== 'unknown' && prevMode !== mode ? `${decisionModeLabel(prevMode)} \u2192 ${decisionModeLabel(mode)}` : decisionModeLabel(mode)
  $: summaryColor = modeColor(mode)
  $: ago = historyTime(lastEntry?.timestamp).ago
</script>

<button
  class="strip"
  class:open
  type="button"
  on:click={() => (open = !open)}
  aria-expanded={open}
>
  <span class="chevron" class:open>▾</span>
  <span class="title">History</span>
  <span class="dot" style="background: {summaryColor}"></span>
  <span class="summary">{summary}</span>
  {#if ago}
    <span class="ago">{ago}</span>
  {/if}
</button>

{#if open}
  <div class="drawer">
    {#if $pipeline.loading}
      <div class="empty" role="status">Checking history…</div>
    {:else if $pipeline.historyIssue}
      <div class="empty" role="status">{$pipeline.historyIssue}</div>
    {:else if history.status === 'invalid'}
      <div class="empty">History unavailable</div>
    {:else if history.rows.length === 0}
      <div class="empty">No history reported</div>
    {:else}
      {#if history.status === 'partial'}<div class="empty">Some history entries are unavailable</div>{/if}
      <ul class="history-list">
        {#each history.rows as entry, i (i)}
          {@const mode = historicalMode(entry)}
          <li class="history-row">
            <span class="hdot" style="background: {modeColor(mode)}"></span>
            <span class="htime">{historyTime(entry?.timestamp).time}</span>
            <span class="hdesc">{historicalDescription(entry)}</span>
          </li>
        {/each}
      </ul>
    {/if}
  </div>
{/if}

<style>
  .strip {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    background: rgba(255, 255, 255, 0.025);
    border: 1px solid rgba(255, 255, 255, 0.05);
    border-radius: 10px;
    padding: 10px 14px;
    font-family: 'Source Sans 3', sans-serif;
    font-size: 13px;
    color: rgba(255, 255, 255, 0.55);
    cursor: pointer;
    transition: background 0.2s, border-color 0.2s;
  }
  .strip:hover {
    background: rgba(255, 255, 255, 0.045);
    border-color: rgba(255, 255, 255, 0.1);
  }
  .strip.open {
    border-radius: 10px 10px 0 0;
    border-bottom-color: transparent;
  }

  .chevron {
    font-size: 12px;
    color: rgba(255, 255, 255, 0.3);
    transition: transform 0.2s ease;
  }
  .chevron.open {
    transform: rotate(180deg);
  }
  .title {
    font-family: 'Bebas Neue', sans-serif;
    letter-spacing: 2.5px;
    font-size: 12px;
    color: rgba(255, 255, 255, 0.5);
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }
  .summary {
    flex: 1;
    text-align: left;
    color: rgba(255, 255, 255, 0.7);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .ago {
    /* 0.35 alpha fails WCAG AA contrast on the analytics panel
       background; ~0.65 reaches roughly 4.5:1 against #08080c. */
    color: rgba(255, 255, 255, 0.65);
    font-size: 11px;
    font-variant-numeric: tabular-nums;
  }

  .drawer {
    border: 1px solid rgba(255, 255, 255, 0.05);
    border-top: none;
    border-radius: 0 0 10px 10px;
    background: rgba(255, 255, 255, 0.025);
    padding: 6px 14px 12px;
    animation: slideDown 250ms ease;
    overflow: hidden;
    max-height: 360px;
    overflow-y: auto;
  }
  @keyframes slideDown {
    from { max-height: 0;   opacity: 0; }
    to   { max-height: 360px; opacity: 1; }
  }

  .empty {
    color: rgba(255, 255, 255, 0.75);
    font-size: 12px;
    padding: 16px 0;
    text-align: center;
  }

  .history-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
  }
  .history-row {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 7px 0;
    border-bottom: 1px solid rgba(255, 255, 255, 0.04);
    font-size: 13px;
  }
  .history-row:last-child { border-bottom: none; }

  .hdot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
  }
  .htime {
    font-family: 'Source Sans 3', sans-serif;
    font-size: 11px;
    color: rgba(255, 255, 255, 0.35);
    font-variant-numeric: tabular-nums;
    min-width: 44px;
    flex-shrink: 0;
  }
  .hdesc {
    color: rgba(255, 255, 255, 0.6);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
