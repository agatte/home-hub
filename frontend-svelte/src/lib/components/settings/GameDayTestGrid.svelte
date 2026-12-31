<script>
  import { onDestroy } from 'svelte'
  import { requestMessage } from '$lib/requestErrors.js'
  import { modeLabel } from '$lib/theme.js'
  import { apiPost } from '$lib/api.js'
  import { connected } from '$lib/stores/connection.js'
  import { automation } from '$lib/stores/automation.js'
  import SettingButton from './SettingButton.svelte'

  /** @typedef {{event: string, label: string, icon: string, hint: string, accent: string}} TestEvent */

  /** @type {TestEvent[]} */
  const EVENTS = [
    { event: 'pregame',         label: 'Pregame T-60',  icon: '🏟️', hint: 'Pre-kickoff ramp',                    accent: 'rgba(74, 108, 247, 0.22)' },
    { event: 'kickoff',         label: 'Kickoff',       icon: '🦵', hint: 'Game start transition',               accent: 'rgba(74, 108, 247, 0.22)' },
    { event: 'touchdown',       label: 'Touchdown',     icon: '🏈', hint: '6 points + extra-point setup',        accent: 'rgba(34, 211, 145, 0.28)' },
    { event: 'extra_point_good',label: 'Extra Point',   icon: '✅', hint: 'PAT good',                            accent: 'rgba(34, 211, 145, 0.20)' },
    { event: 'two_point_conv',  label: '2-pt Conv',     icon: '🎯', hint: 'Two-point conversion',                accent: 'rgba(34, 211, 145, 0.20)' },
    { event: 'field_goal',      label: 'Field Goal',    icon: '🥅', hint: '3 points',                            accent: 'rgba(74, 108, 247, 0.22)' },
    { event: 'safety',          label: 'Safety',        icon: '🛡️', hint: '2 points (defense)',                  accent: 'rgba(34, 211, 145, 0.20)' },
    { event: 'defensive_td',    label: 'Defensive TD',  icon: '⚡', hint: 'Pick-six / fumble return',            accent: 'rgba(251, 191, 36, 0.22)' },
    { event: 'return_td',       label: 'Return TD',     icon: '↩️', hint: 'Punt / kickoff / blocked kick return', accent: 'rgba(251, 191, 36, 0.22)' },
    { event: 'momentum',        label: 'Momentum',      icon: '📈', hint: 'WPA swing on non-scoring play',       accent: 'rgba(140, 100, 200, 0.22)' },
    { event: 'end_of_game_win', label: 'Final · WIN',   icon: '🏆', hint: 'Closing sequence (win)',              accent: 'rgba(34, 211, 145, 0.32)' },
    { event: 'end_of_game_loss',label: 'Final · LOSS',  icon: '💔', hint: 'Closing sequence (loss)',             accent: 'rgba(248, 113, 113, 0.22)' },
  ]

  /** @type {Record<string, {time: string, detail: string}>} */
  let attempts = {}
  /** @type {string | null} */
  let firing = null
  let disposed = false
  onDestroy(() => { disposed = true })

  $: currentMode = $connected && $automation?.house_state ? $automation.mode : ''
  $: gamedayActive = currentMode === 'gameday'
  $: currentLabel = currentMode === 'idle' ? 'General' : currentMode === 'pregameday'
    ? 'Pregame' : modeLabel(currentMode) || 'unknown'

  /** @param {string} event @param {any} response */
  function describeTest(event, response) {
    if (event === 'pregame' && response?.status === 'blocked') {
      return 'HomeHub didn’t allow the switch to Pregame. Check the current mode and any active holds.'
    }
    const uncertain = 'Test unconfirmed. Check the room and current mode before trying again.'
    if (response?.status !== 'ok') return uncertain
    if (event === 'pregame') {
      return response.mode === 'pregameday' && response.hold_seconds === 30 ? '' : uncertain
    }
    if (response.event !== event) return uncertain
    if (event === 'end_of_game_win' || event === 'end_of_game_loss') {
      return response.fired?.outcome === event.slice('end_of_game_'.length) ? '' : uncertain
    }
    return response.fired?.play_type === event ? '' : uncertain
  }

  /** @param {string} event */
  async function fire(event) {
    if (firing) return
    firing = event
    let detail
    try {
      const path = '/api/gameday/test/' + event
      const body = event === 'pregame' ? { opponent: 'Test opponent' } : {}
      detail = describeTest(event, await apiPost(path, body))
    } catch (e) {
      if (disposed) return
      detail = requestMessage(e, 'Test unconfirmed. Check the room before trying again.')
    }
    const time = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
    attempts = { ...attempts, [event]: { time, detail } }
    firing = null
  }
</script>

<div class="gameday-grid">
  <div class="mode-warning">
    <span class="mode-warning-icon">⚠</span>
    <div class="mode-warning-text">
      Pregame can switch the apartment to <strong>Pregame</strong> for 30 seconds,
      change the lights and play announcements or music.
      {#if !gamedayActive}
        {#if currentMode}
          Current mode is <strong>{currentLabel}</strong>.
        {:else}
          Current mode is unconfirmed.
        {/if}
        Full celebrations require <strong>Game Day</strong> mode.
      {/if}
    </div>
  </div>

  <div class="grid">
    {#each EVENTS as ev (ev.event)}
      <div class="fire-card" style:--card-accent={ev.accent}>
        <div class="fire-head">
          <span class="fire-icon">{ev.icon}</span>
          <div class="fire-meta">
            <span class="fire-label">{ev.label}</span>
            <span class="fire-hint">{ev.hint}</span>
          </div>
        </div>
        <div class="fire-foot">
          <span class="fire-status" class:muted={!attempts[ev.event] || firing === ev.event || !!attempts[ev.event].detail} role="status">
            {#if firing === ev.event}
              Sending…
            {:else if !attempts[ev.event]}
              No test yet
            {:else if attempts[ev.event].detail}
              Checked at {attempts[ev.event].time}
            {:else}
              Accepted · {attempts[ev.event].time}
            {/if}
          </span>
          <SettingButton
            variant="accent"
            ariaLabel={'Test ' + ev.label}
            loading={firing === ev.event}
            disabled={firing !== null && firing !== ev.event}
            on:click={() => fire(ev.event)}
          >
            {firing === ev.event ? 'Sending…' : 'Test'}
          </SettingButton>
        </div>
        {#if attempts[ev.event]?.detail && firing !== ev.event}
          <p class="fire-error" role="alert">{attempts[ev.event].detail}</p>
        {/if}
      </div>
    {/each}
  </div>

</div>

<style>
  .gameday-grid {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .mode-warning {
    display: flex;
    gap: 10px;
    padding: 10px 12px;
    border-radius: 10px;
    background: rgba(251, 191, 36, 0.08);
    border: 1px solid rgba(251, 191, 36, 0.28);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 12px;
    line-height: 1.5;
  }

  .mode-warning-icon {
    flex-shrink: 0;
    color: rgb(251, 191, 36);
    font-size: 14px;
  }

  .mode-warning strong {
    color: var(--text-primary);
    font-weight: 600;
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 10px;
  }

  .fire-card {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 12px;
    border-radius: var(--radius-sm, 10px);
    background: var(--card-accent, rgba(255, 255, 255, 0.03));
    border: 1px solid var(--border);
    transition: border-color 0.2s;
  }

  .fire-card:hover {
    border-color: var(--border-hover);
  }

  .fire-head {
    display: flex;
    align-items: flex-start;
    gap: 10px;
  }

  .fire-icon {
    font-size: 22px;
    line-height: 1;
    flex-shrink: 0;
  }

  .fire-meta {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }

  .fire-label {
    font-family: var(--font-body);
    font-size: 13px;
    font-weight: 600;
    color: var(--text-primary);
  }

  .fire-hint {
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--text-muted);
    line-height: 1.4;
  }

  .fire-foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-top: auto;
  }

  .fire-status {
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--success);
  }

  .fire-status.muted {
    color: var(--text-muted);
  }

  .fire-error {
    overflow-wrap: anywhere;
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--danger);
    margin: 0;
  }
</style>
