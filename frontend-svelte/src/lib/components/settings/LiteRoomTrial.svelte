<script>
  import { onDestroy } from 'svelte'
  import SettingButton from './SettingButton.svelte'

  /** @type {(boolean|null)[]} */
  export let configured = []
  /** @type {() => void} */
  export let deny
  /** @type {() => void} */
  export let close

  const labels = {
    unknown: 'Unknown', couch: 'Couch', kitchen: 'Kitchen',
    hold_couch: 'Unknown · last seen at couch', hold_kitchen: 'Unknown · last seen in kitchen',
  }
  let couch = ''
  let kitchen = ''
  $: zones = configured.flatMap((enabled, i) => enabled === true ? ['zone_' + (i + 1)] : [])
  $: if (!zones.includes(couch)) couch = ''
  $: if (!zones.includes(kitchen)) kitchen = ''
  $: valid = zones.includes(couch) && zones.includes(kitchen) && couch !== kitchen

  /** @type {{room:keyof typeof labels,remaining_s:number,couch_s:number,kitchen_s:number,unknown_s:number}|null} */
  let result = null
  let state = 'checking'
  let sending = false
  let timer = 0
  /** @type {AbortController|null} */
  let request = null

  function cancel() {
    window.clearTimeout(timer)
    request?.abort()
    request = null
  }

  function duration(seconds) {
    return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0')
  }

  async function check(action = '') {
    if (sending || document.hidden || (action === 'start' && (!valid || state !== 'idle'))) return
    cancel()
    const controller = new AbortController()
    request = controller
    sending = !!action
    const body = action === 'start' ? { action, couch, kitchen } : { action }
    timer = window.setTimeout(() => controller.abort(), action === 'start' ? 14000 : 4000)
    try {
      const response = await fetch('/api/owner/presence-lite/shadow', {
        mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        signal: controller.signal,
        ...(action ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
      })
      if (request !== controller) return
      if ([401, 403, 404].includes(response.status)) return deny()
      if (!response.ok) throw new Error()
      const data = await response.json()
      if (request !== controller || controller.signal.aborted || document.hidden) throw new Error()
      if (data?.status === 'running' && typeof data.room === 'string' && Object.hasOwn(labels, data.room) &&
          [data.remaining_s, data.couch_s, data.kitchen_s, data.unknown_s].every(
            n => Number.isInteger(n) && n >= 0 && n <= 900)) {
        result = data
      } else if (data?.status === 'idle' || data?.status === 'unavailable') {
        result = null
      } else throw new Error()
      state = data.status
    } catch {
      if (request !== controller) return
      result = null
      state = 'unconfirmed'
    } finally {
      if (request === controller) {
        cancel()
        sending = false
        if (result) timer = window.setTimeout(() => check(), 1000)
      }
    }
  }

  onDestroy(cancel)
  void check()
</script>

<section aria-label="Couch and kitchen trial">
  <strong>Couch and kitchen · 15 minutes</strong>
  <p>HomeHub reads the sensor even after you close the viewer. No lights change and no history is saved.
    Totals clear when you stop, time runs out, the sensor disconnects, the mode changes or your owner session ends.</p>
  {#if result}
    <strong>{labels[result.room]} · {duration(result.remaining_s)} left</strong>
    <div class="times">
      <span>Couch {duration(result.couch_s)}</span>
      <span>Kitchen {duration(result.kitchen_s)}</span>
      <span>Unknown {duration(result.unknown_s)}</span>
    </div>
    <p>Last known positions count as unknown. Return to Room trial to check or stop.</p>
  {:else if state === 'idle'}
    {#if zones.length < 2}
      <p>No trial running. Open View sensor and configure two zones with Edit zones.</p>
    {:else}
      <div class="zones">
        <label>Couch
          <select bind:value={couch} disabled={sending}>
            <option value="">Choose zone</option>
            {#each zones as zone}<option value={zone} disabled={zone === kitchen}>Zone {zone.slice(-1)}</option>{/each}
          </select>
        </label>
        <label>Kitchen
          <select bind:value={kitchen} disabled={sending}>
            <option value="">Choose zone</option>
            {#each zones as zone}<option value={zone} disabled={zone === couch}>Zone {zone.slice(-1)}</option>{/each}
          </select>
        </label>
      </div>
      <SettingButton variant="accent" disabled={!valid || sending} on:click={() => check('start')}>Start 15-minute trial</SettingButton>
    {/if}
  {:else if state === 'checking'}
    <p>Checking trial…</p>
  {:else}
    <p>Trial status unavailable. Check again before starting another trial.</p>
    <SettingButton disabled={sending} on:click={() => check()}>Check again</SettingButton>
  {/if}
  {#if result || state === 'unconfirmed' || state === 'unavailable'}
    <SettingButton disabled={sending} on:click={() => check('stop')}>Stop trial</SettingButton>
  {/if}
  <SettingButton disabled={sending} on:click={close}>Close panel</SettingButton>
</section>

<style>
  section { margin: 8px 0; padding: 14px; background: #102421; border-radius: 14px; color: #f4f3e9; font-size: 14px; font-variant-numeric: tabular-nums; }
  p { line-height: 1.5; font-size: 13px; color: #afc9c3; }
  .times, .zones { display: flex; flex-wrap: wrap; gap: 12px; margin: 12px 0; }
  label { flex: 1; }
  select { display: block; width: 100%; border: 1px solid #69918b; border-radius: 8px; padding: 10px 6px; margin-top: 4px; background: #102421; color: inherit; font-size: 16px; }
</style>
