<script>
  import { onMount } from 'svelte'
  import { ownerLoginTransport } from '$lib/quietAtlas/brightnessSuggestionReview.js'
  import SettingRow from './SettingRow.svelte'
  import SettingButton from './SettingButton.svelte'

  /** @type {(allowed:boolean) => void} */
  export let access

  const phases = {
    off: 'Off', not_configured: 'Sensor not set up', paused: 'Paused', connecting: 'Connecting',
    offline: 'Offline', waiting: 'Waiting for a reading', settling: 'Settling', ready: 'Ready', stale: 'Stale reading',
  }
  const bands = { dark: 'Dark', balanced: 'Balanced', bright: 'Bright' }
  /** @type {{enabled:boolean, status:keyof typeof phases, lux:number|null, age_s:number|null, band:keyof typeof bands|null, eligible:boolean, preference_confirmed?:boolean}|null} */
  let report = null
  /** @type {boolean | null} */
  let choice = null
  /** @type {AbortController | null} */
  let request = null
  let timer = 0
  let checked = ''
  let notice = ''
  let saving = false

  function visible() {
    return !document.hidden && document.visibilityState === 'visible'
  }

  function valid(data) {
    return typeof data?.status === 'string' && Object.hasOwn(phases, data.status)
      && data.enabled === (data.status !== 'off') && typeof data.eligible === 'boolean'
      && (data.preference_confirmed === undefined || typeof data.preference_confirmed === 'boolean')
      && (data.lux === null || (Number.isFinite(data.lux) && data.lux >= 0 && data.lux <= 100000))
      && (data.age_s === null || (Number.isSafeInteger(data.age_s) && data.age_s >= 0))
      && (data.band === null || (typeof data.band === 'string' && Object.hasOwn(bands, data.band)))
      && (data.status !== 'ready' || (data.band && data.lux !== null && data.age_s !== null))
  }

  // The viewer, editor and trial share this privacy boundary. A late response
  // from a hidden or locked page cannot restore the reading or confirmation.
  export function clear() {
    window.clearTimeout(timer)
    request?.abort()
    request = null
    saving = false
    choice = null
    report = null
    checked = ''
    notice = ''
  }

  /** @param {boolean|null} [enabled] */
  async function check(enabled = null, recheck = false) {
    if (request || !visible()) return
    if (enabled !== null && (!report || choice !== enabled)) return
    clear()
    if (!ownerLoginTransport(window.location)) {
      notice = 'Open your configured HTTPS HomeHub address to check Lite brightness.'
      return
    }
    const controller = new AbortController()
    request = controller
    saving = enabled !== null
    const failed = () => {
      if (request !== controller) return
      clear()
      if (!visible()) return
      // A single read can reconcile a lost receipt. Never repeat the POST.
      if (enabled !== null) void check(null, true)
      else notice = (recheck ? 'Change unconfirmed. ' : '') + 'Lite brightness is unknown. Refresh to check again.'
    }
    timer = window.setTimeout(failed, 8000)
    try {
      const response = await fetch('/api/owner/presence-lite/brightness', {
        mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: controller.signal,
        ...(saving ? { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ enabled, confirmed: true }) } : {}),
      })
      if (request !== controller) return
      if ([401, 403, 404].includes(response.status)) return access(false)
      if (!response.ok) return failed()
      const data = await response.json()
      if (request !== controller) return
      if (!visible()) return clear()
      if (!valid(data) || (saving && (data.enabled !== enabled || data.preference_confirmed === false))) return failed()
      window.clearTimeout(timer)
      request = null
      saving = false
      checked = new Date().toLocaleTimeString()
      report = data
      access(true)
      if (data.preference_confirmed === false) notice = 'Change unconfirmed. The previous setting may return after a restart.'
      else if (recheck) notice = 'Change unconfirmed. Showing the latest check.'
    } catch {
      failed()
    }
  }

  onMount(() => {
    void check()
    return clear
  })
</script>

<section aria-label="Lite brightness">
  <SettingRow label="Lite brightness" stacked
    hint="When Latitude confirms you’re on the couch, automatic Relax can use Lite for the living room lamp and both kitchen pendants. Lights stay within 10% of the scene’s usual brightness, subject to lamp limits. No camera calibration needed.">
    <div class="details">
      <div aria-live="polite">
        {#if notice}<p>{notice}</p>{/if}
        {#if report}
          <strong>{report.enabled ? 'On · ' : ''}{report.status === 'waiting' && report.lux !== null
            ? 'Waiting for a change' : phases[report.status]}</strong> · Checked at {checked}
          {#if report.lux !== null && report.age_s !== null && ['waiting', 'settling', 'ready', 'stale'].includes(report.status)}
            <p>Last reported {report.lux.toLocaleString(undefined, { maximumFractionDigits: 1 })} lx · {report.age_s} s old at check</p>
          {/if}
          {#if report.status === 'ready' && report.band}
            <p>{bands[report.band]} · {report.band === 'balanced' ? 'No adjustment needed.'
              : !report.eligible ? 'No adjustment available at this check.'
              : report.band === 'dark' ? 'Relax could brighten the lights.' : 'Relax could dim the lights.'}</p>
          {/if}
        {/if}
      </div>
      {#if choice !== null}
        <p>{choice
          ? 'Use light levels in the background while you’re home and awake? Lite won’t determine presence or save radar history.'
          : 'Stop using Lite for brightness? Camera settings and the radar viewer stay independent.'}</p>
        <div class="actions">
          <SettingButton variant="accent" on:click={() => check(choice)}>Confirm {choice ? 'on' : 'off'}</SettingButton>
          <SettingButton on:click={() => choice = null}>Cancel</SettingButton>
        </div>
      {:else}
        <div class="actions">
          {#if report}
            <SettingButton on:click={() => choice = !report?.enabled}>Turn {report.enabled ? 'off' : 'on'}</SettingButton>
            {#if report.preference_confirmed === false && !report.enabled}
              <SettingButton on:click={() => choice = false}>Save off</SettingButton>
            {/if}
          {/if}
          <SettingButton disabled={!!request} on:click={() => check()}>
            {request ? saving ? 'Saving…' : 'Checking brightness…' : 'Refresh brightness'}
          </SettingButton>
        </div>
      {/if}
    </div>
  </SettingRow>
</section>

<style>
  section { border-bottom: 1px solid var(--border); }
  .details { min-width: 0; color: var(--text-secondary); font-size: 13px; line-height: 1.5; overflow-wrap: anywhere; }
  strong { color: var(--text-primary); }
  p { margin: 3px 0; }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
</style>
