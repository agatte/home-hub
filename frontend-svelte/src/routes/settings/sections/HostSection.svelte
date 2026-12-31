<script>
  import { onDestroy, onMount } from 'svelte'
  import { Laptop, TriangleAlert } from 'lucide-svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import SettingButton from '$lib/components/settings/SettingButton.svelte'

  import { requestMessage } from '$lib/requestErrors.js'

  const DNS_WARNING =
    'Travel Mode leaves apartment DNS unchanged. Check that devices can still connect without Latitude. ' +
    'A fallback connection may skip Pi-hole filtering.'

  /** @type {any} */
  let status = null
  let loading = true
  let arming = false
  /** @type {string | null} */
  let error = null
  /** @type {string | null} */
  let armedMessage = null
  let disposed = false
  onDestroy(() => { disposed = true })

  onMount(async () => {
    try {
      const report = await apiGet('/api/host/status')
      if (!['HOME', 'TRAVEL', 'RETURNING_HOME'].includes(report?.mode) ||
          (report.mode === 'HOME' && typeof report.can_control !== 'boolean')) {
        error = 'Latitude returned an incomplete host status. Refresh before changing Travel Mode.'
        return
      }
      status = report
    } catch (e) {
      error = requestMessage(e, 'Couldn’t check Latitude. Verify your connection and refresh before changing Travel Mode.')
    } finally {
      loading = false
    }
  })

  async function enterTravel() {
    if (arming || status?.mode !== 'HOME' || status.can_control !== true) return
    const confirmed = window.confirm(
      'Take the Latitude out of the apartment?\n\n' +
      'HomeHub, the Latitude streaming detector, tunnel proxy, and kiosk will stop and stay off across reboot/login. ' +
      'Use “HomeHub Return Home” from Ubuntu when the Latitude is back.\n\n' +
      DNS_WARNING
    )
    if (!confirmed) return

    arming = true
    error = null
    try {
      const result = await apiPost('/api/host/travel', null, { timeout: 7000 })
      if (result?.status === 'arming' && result.mode === 'TRAVEL') {
        armedMessage = 'Travel Mode armed. HomeHub is shutting down.'
        if (result.departure?.ok !== true) {
          error = 'Away lighting is unconfirmed. Check the lights before leaving.'
        }
      } else if (!(result?.status === 'already_returning_home' && result.mode === 'RETURNING_HOME') &&
                 !(result?.status === 'already_travel' && result.mode === 'TRAVEL')) {
        throw new Error()
      }
      status = result
    } catch (e) {
      if (disposed) return
      status = null
      error = requestMessage(e, 'Travel Mode is unconfirmed.') + ' Check the Latitude kiosk before trying again. Shutdown may already be underway.'
    } finally {
      arming = false
    }
  }
</script>

<SettingsSection
  title="Host / Travel"
  description="Pause apartment services when you take Latitude with you."
  icon={Laptop}
>
  <div class="host-card">
    <div class="host-status">
      <span
        class="status-dot"
        class:home={status?.mode === 'HOME'}
        class:travel={status?.mode === 'TRAVEL'}
        class:returning={status?.mode === 'RETURNING_HOME'}
      ></span>
      <div class="status-meta">
        <span class="status-headline">
          {loading ? 'Checking host…' : `Host mode: ${status?.mode ?? 'UNKNOWN'}`}
        </span>
        <span class="status-sub">
          {status?.mode === 'TRAVEL'
            ? 'Travel Mode is active. Apartment services are paused or stopping.'
            : status?.mode === 'RETURNING_HOME'
              ? 'HomeHub is checking occupancy. The tunnel, streaming and kiosk are still paused.'
              : status?.mode === 'HOME'
                ? 'HomeHub is running as the apartment host.'
                : loading ? 'Waiting for the host to respond.' : 'Host status unavailable.'}
        </span>
      </div>
    </div>

    <div class="warning-row">
      <TriangleAlert size={17} strokeWidth={1.7} />
      <span>{DNS_WARNING}</span>
    </div>

    {#if armedMessage}
      <div class="armed-message">{armedMessage}</div>
    {:else if status?.mode === 'HOME'}
      <div class="action-row">
        <SettingButton variant="danger" loading={arming} disabled={status?.can_control !== true} on:click={enterTravel}>
          {arming ? 'Arming Travel…' : 'Enter Travel Mode'}
        </SettingButton>
      </div>
      <p class="hint">
        {#if status?.can_control !== true}
          Travel can only be armed from the Latitude kiosk itself.
        {:else}
          The button acknowledges first, then stops HomeHub and the kiosk. Return with the Ubuntu app
          <strong>HomeHub Return Home</strong> after reconnecting to the apartment Wi-Fi.
        {/if}
      </p>
    {:else if status?.mode === 'RETURNING_HOME'}
      <p class="hint">
        Return Home has not committed yet. Check <strong>HomeHub Return Home</strong> in Ubuntu.
        Apartment services stay paused until the occupancy check finishes.
      </p>
    {/if}

    {#if error}<p class="error" role="alert">{error}</p>{/if}
  </div>
</SettingsSection>

<style>
  .host-card {
    display: flex;
    flex-direction: column;
    gap: 16px;
    padding: 18px;
    border-radius: var(--radius-sm, 10px);
    background: rgba(255, 255, 255, 0.025);
    border: 1px solid var(--border);
  }
  .host-status { display: flex; align-items: center; gap: 14px; }
  .status-dot {
    width: 12px; height: 12px; border-radius: 50%; flex-shrink: 0;
    background: var(--text-secondary);
  }
  .status-dot.home {
    background: #4ade80; box-shadow: 0 0 10px rgba(74, 222, 128, 0.45);
  }
  .status-dot.travel {
    background: #f59e0b; box-shadow: 0 0 10px rgba(245, 158, 11, 0.45);
  }
  .status-dot.returning {
    background: #38bdf8; box-shadow: 0 0 10px rgba(56, 189, 248, 0.42);
  }
  .status-meta { display: flex; flex-direction: column; gap: 3px; }
  .status-headline { color: var(--text-primary); font-size: 14px; font-weight: 600; }
  .status-sub, .hint { color: var(--text-secondary); font-size: 12px; line-height: 1.5; }
  .warning-row {
    display: flex; gap: 10px; align-items: flex-start; padding: 11px 12px;
    border: 1px solid rgba(245, 158, 11, 0.28); border-radius: 9px;
    background: rgba(245, 158, 11, 0.07); color: #f6c56c; font-size: 12px; line-height: 1.45;
  }
  .warning-row :global(svg) { flex-shrink: 0; margin-top: 1px; }
  .action-row { display: flex; }
  .hint { margin: -4px 0 0; }
  .armed-message { color: #86efac; font-size: 13px; font-weight: 600; }
  .error { margin: 0; color: var(--danger); font-size: 12px; }
</style>
