<script>
  import { onMount } from 'svelte'
  import { requestMessage } from '$lib/requestErrors.js'
  import { apiGet, apiPatch, apiPost } from '$lib/api.js'
  import { modeColor, modeLabel } from '$lib/theme.js'

  const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

  /** @type {{rules?: Array<{id: number, day_of_week: number, hour: number, predicted_mode: string, confidence: number, enabled: boolean}>} | null} */
  let rules = null
  let loading = true

  let saving = false
  let issue = ''

  let disposed = false
  onMount(() => {
    void loadRules()
    return () => { disposed = true }
  })

  async function loadRules() {
    loading = true
    issue = ''
    try {
      const data = await apiGet('/api/rules/', { cache: 'no-store' })
      const ids = new Set()
      if (!Array.isArray(data?.rules) || data.rules.some(row => {
        if (!Number.isSafeInteger(row?.id) || row.id < 1 || ids.has(row.id)) return true
        ids.add(row.id)
        return !Number.isInteger(row.day_of_week) || row.day_of_week < 0 || row.day_of_week > 6 ||
          !Number.isInteger(row.hour) || row.hour < 0 || row.hour > 23 ||
          typeof row.enabled !== 'boolean' || typeof row.predicted_mode !== 'string' ||
          !Number.isFinite(row.confidence)
      })) throw new Error()
      rules = data
      return data.rules
    } catch (e) {
      rules = null
      issue = requestMessage(e, 'The learned rules list is incomplete. Check again before changing a rule.')
      return null
    } finally {
      loading = false
    }
  }

  /** @param {{id: number, enabled: boolean} | null} change */
  async function save(change) {
    if (loading || saving || !rules) return
    saving = true
    issue = ''
    let problem = ''
    let writeError = null
    try {
      if (change) {
        const result = await apiPatch('/api/rules/' + change.id, { enabled: change.enabled })
        if (result?.id !== change.id || result.enabled !== change.enabled
            || (result.status !== undefined && result.status !== 'ok')) {
          problem = 'Rule change unconfirmed.'
        }
      } else {
        const result = await apiPost('/api/rules/regenerate')
        if (result?.status !== 'ok') problem = 'Rule regeneration unconfirmed.'
      }
    } catch (e) {
      writeError = e ?? new Error()
    }
    if (disposed) return
    // Refresh once even when the write response was lost. Never repeat the write.
    const latest = await loadRules()
    if (disposed) return
    if (writeError) problem = requestMessage(writeError, change ? 'Rule change unconfirmed.' : 'Rule regeneration unconfirmed.')
    if (latest === null) {
      issue = (problem || (change ? 'Rule change accepted.' : 'Rules regenerated.')) + ' ' + issue
    } else if (problem) {
      issue = problem + ' Showing the latest reported rules.'
    } else if (change && !latest.some(row => row.id === change.id && row.enabled === change.enabled)) {
      issue = 'Rule change unconfirmed. The latest list doesn’t match that change.'
    }
    saving = false
  }
</script>

<section class="widget">
  <h2 class="widget-title">
    Learned Rules
    <button class="rules-regen-btn" type="button" disabled={loading || saving || !rules} on:click={() => save(null)}>Regenerate</button>
  </h2>
  {#if issue}
    <p class="rules-empty" role="alert">{issue}</p>
    {#if !rules}<button type="button" class="rule-toggle" on:click={() => loadRules()}>Check again</button>{/if}
  {/if}
  {#if loading}
    <p class="rules-empty">Loading…</p>
  {:else if rules?.rules?.length}
    <div class="rules-list">
      {#each rules.rules as rule (rule.id)}
        <div class="rule-row">
          <span class="rule-time">{DAY_NAMES[rule.day_of_week]} {rule.hour.toString().padStart(2, '0')}:00</span>
          <span class="rule-mode" style="color: {modeColor(rule.predicted_mode)}">{modeLabel(rule.predicted_mode)}</span>
          <span class="rule-conf">{rule.confidence}%</span>
          <button
            class="rule-toggle"
            class:enabled={rule.enabled}
            type="button"
            disabled={saving}
            aria-pressed={rule.enabled}
            aria-label={modeLabel(rule.predicted_mode) + ' on ' + DAY_NAMES[rule.day_of_week] + ' at ' + rule.hour + ':00'}
            on:click={() => save({ id: rule.id, enabled: !rule.enabled })}
          >{rule.enabled ? 'On' : 'Off'}</button>
        </div>
      {/each}
    </div>
  {:else if rules}
    <p class="rules-empty">
      No rules yet. HomeHub looks for routines that repeat at the same time each week.
    </p>
  {/if}
</section>

<style>
  .rules-list {
    display: flex;
    flex-direction: column;
    gap: 6px;
    max-height: 400px;
    overflow-y: auto;
  }
  .rule-row {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    padding: 6px 0;
    border-bottom: 1px solid var(--border, rgba(255, 255, 255, 0.06));
  }
  .rule-row:last-child { border-bottom: none; }
  .rule-time {
    color: var(--text-secondary);
    width: 70px;
    flex-shrink: 0;
  }
  .rule-mode {
    flex: 1;
    font-weight: 600;
  }
  .rule-conf {
    color: var(--text-muted);
    font-size: 12px;
    width: 36px;
    text-align: right;
  }
  .rule-toggle {
    padding: 2px 10px;
    border-radius: 10px;
    border: 1px solid var(--border, rgba(255, 255, 255, 0.1));
    background: transparent;
    color: var(--text-muted);
    font-size: 11px;
    cursor: pointer;
    transition: all 0.2s;
  }
  .rule-toggle.enabled {
    border-color: var(--accent, #4a6cf7);
    color: var(--accent, #4a6cf7);
  }
  .rule-toggle:hover {
    background: rgba(255, 255, 255, 0.06);
  }
  .rules-regen-btn {
    float: right;
    min-height: 40px;
    padding: 6px 10px;
    border-radius: 8px;
    border: 1px solid var(--border, rgba(255, 255, 255, 0.1));
    background: transparent;
    color: var(--text-muted);
    font-size: 10px;
    cursor: pointer;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }
  .rules-regen-btn:hover {
    background: rgba(255, 255, 255, 0.06);
    color: var(--text-secondary);
  }
  .rules-empty {
    color: var(--text-muted);
    font-size: 13px;
    margin: 8px 0 0;
  }
</style>
