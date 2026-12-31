<script>
  import { onMount, onDestroy } from 'svelte'
  import { Moon } from 'lucide-svelte'
  import { automation } from '$lib/stores/automation.js'
  import { requestDetail, requestMessage } from '$lib/requestErrors.js'
  import { enableDND, clearDND } from '$lib/stores/init.js'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import SettingButton from '$lib/components/settings/SettingButton.svelte'

  const DURATIONS = [
    { label: '1 hour',       minutes: 60  },
    { label: '2 hours',      minutes: 120 },
    { label: '4 hours',      minutes: 240 },
    { label: '6 hours',      minutes: 360 },
  ]

  let selectedMinutes = 120
  /** @type {string | null} */
  let error = null
  /** @type {string | null} */
  let saving = null
  /** @type {boolean | null} */
  let requested = null

  $: dndState = $automation.dnd
  $: expiry = dndState.enabled && dndState.expiry_utc != null ? Date.parse(dndState.expiry_utc) : null

  let tickNow = Date.now()
  let mounted = false
  /** @type {ReturnType<typeof setTimeout> | null} */
  let tickTimer = null
  onMount(() => { mounted = true })
  onDestroy(() => {
    mounted = false
    if (tickTimer) clearTimeout(tickTimer)
  })

  function countdown(until) {
    if (tickTimer) clearTimeout(tickTimer)
    tickNow = Date.now()
    if (until > tickNow) tickTimer = setTimeout(() => countdown(until), Math.min(30_000, until - tickNow))
  }

  // A local deadline ends the old claim. Wait for HomeHub to report the next state.
  $: if (mounted) countdown(expiry)
  $: enabled = expiry == null || expiry > tickNow ? dndState.enabled : null
  $: if (error && requested !== null && enabled === requested) error = null

  $: remainingLabel = (() => {
    const m = expiry == null ? dndState.minutes_remaining : Math.ceil((expiry - tickNow) / 60_000)
    if (m == null || !Number.isFinite(m) || m <= 0) return null
    return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m`
  })()

  /** @param {'enable' | 'clear'} action */
  async function change(action) {
    if (saving || enabled !== (action === 'clear') || (expiry != null && expiry <= Date.now())) return
    error = null
    requested = action === 'enable'
    saving = action
    const warning = action === 'enable'
      ? 'Do Not Disturb activation is unconfirmed.'
      : 'Clearing Do Not Disturb is unconfirmed.'
    const next = 'Check the current status before trying again.'
    const fallback = warning + ' ' + next
    try {
      const confirmed = action === 'enable' ? await enableDND(selectedMinutes) : await clearDND()
      if (!confirmed) error = fallback
    } catch (e) {
      if (!mounted) return
      if (e && typeof e === 'object' && 'status' in e && typeof e.status === 'number' && e.status >= 400 && e.status < 500) {
        error = requestMessage(e, fallback)
      } else {
        error = warning + ' ' + requestDetail(e, next)
      }
    } finally {
      saving = null
    }
  }
</script>

<SettingsSection
  title="Do Not Disturb"
  description="Pause automatic mode changes, music starts, announcements and routines for a set time."
  icon={Moon}
>
  <div class="dnd-card" class:active={enabled}>
    <div class="dnd-status">
      <span class="status-dot" class:on={enabled}></span>
      <div class="status-meta">
        {#if saving}
          <span class="status-headline" role="status">{saving === 'enable' ? 'Locking…' : 'Clearing…'}</span>
        {:else if enabled == null}
          <span class="status-headline">Status unavailable</span>
        {:else if enabled}
          <span class="status-headline">{remainingLabel ? `Active · ${remainingLabel} left` : 'Active'}</span>
          <span class="status-sub">The apartment will hold its current mode and lighting.</span>
        {:else}
          <span class="status-headline">Inactive</span>
        {/if}
      </div>
    </div>

    {#if enabled === false}
      <div class="duration-row" role="radiogroup" aria-label="DND duration">
        {#each DURATIONS as opt (opt.minutes)}
          <button
            type="button"
            class="duration-pill"
            class:selected={selectedMinutes === opt.minutes}
            role="radio" disabled={!!saving}
            aria-checked={selectedMinutes === opt.minutes}
            on:click={() => (selectedMinutes = opt.minutes)}
          >
            {opt.label}
          </button>
        {/each}
      </div>
      <div class="action-row">
        <SettingButton variant="accent" loading={saving === 'enable'} disabled={!!saving} on:click={() => change('enable')}>
          {saving === 'enable' ? 'Locking…' : 'Enable Do Not Disturb'}
        </SettingButton>
      </div>
    {:else if enabled}
      <div class="action-row">
        <SettingButton variant="ghost" loading={saving === 'clear'} disabled={!!saving} on:click={() => change('clear')}>
          {saving === 'clear' ? 'Clearing…' : 'Clear Do Not Disturb'}
        </SettingButton>
      </div>
    {/if}

    {#if error}
      <p class="error" role="alert">{error}</p>
    {/if}
  </div>
</SettingsSection>

<style>
  .dnd-card {
    display: flex;
    flex-direction: column;
    gap: 18px;
    padding: 18px;
    border-radius: var(--radius-sm, 10px);
    background: rgba(255, 255, 255, 0.025);
    border: 1px solid var(--border);
    transition: background 0.2s, border-color 0.2s;
  }

  .dnd-card.active {
    background: rgba(140, 100, 200, 0.10);
    border-color: rgba(140, 100, 200, 0.4);
  }

  .dnd-status {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .status-dot {
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: var(--text-muted);
    flex-shrink: 0;
    transition: background 0.2s, box-shadow 0.2s;
  }

  .status-dot.on {
    background: rgba(190, 165, 235, 1);
    box-shadow: 0 0 12px rgba(190, 165, 235, 0.7);
  }

  .status-meta {
    display: flex;
    flex-direction: column;
    gap: 3px;
    min-width: 0;
  }

  .status-headline {
    font-family: var(--font-display, 'Bebas Neue', sans-serif);
    font-size: 22px;
    letter-spacing: 0.04em;
    color: var(--text-primary);
  }

  .status-sub {
    font-family: var(--font-body);
    font-size: 13px;
    color: var(--text-muted);
    line-height: 1.5;
  }

  .duration-row {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }

  .duration-pill {
    padding: 8px 14px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--bg-secondary);
    color: var(--text-secondary);
    font-family: var(--font-body);
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.2s;
  }

  .duration-pill:hover {
    border-color: var(--accent);
    color: var(--accent);
  }

  .duration-pill.selected {
    background: rgba(140, 100, 200, 0.22);
    border-color: rgba(140, 100, 200, 0.55);
    color: var(--text-primary);
  }

  .action-row {
    display: flex;
    gap: 10px;
  }

  .error {
    margin: 0;
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--danger);
  }

  @media (max-width: 600px) {
    .dnd-card { box-sizing: border-box; min-width: 0; padding: 15px; gap: 16px; }
    .status-headline { font-family: var(--font-body); font-size: 22px; line-height: 1.25; letter-spacing: 0; }
    .status-sub { font-size: 14px; line-height: 1.55; }
    .duration-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
    .duration-pill { box-sizing: border-box; min-width: 0; min-height: 52px; padding: 12px 8px; font-size: 15px; line-height: 1.3; white-space: normal; }
    .duration-pill:focus-visible { outline: 3px solid #d5e7bd; outline-offset: 2px; }
    .action-row { width: 100%; min-width: 0; }
    .action-row :global(.settings-btn) { width: 100%; min-height: 52px; font-size: 15px; }
    .error { font-size: 13px; line-height: 1.55; overflow-wrap: anywhere; }
  }
</style>
