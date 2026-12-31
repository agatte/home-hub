<script>
  import { onDestroy } from 'svelte'
  import { requestFailure } from '$lib/requestErrors.js'
  import SettingButton from './SettingButton.svelte'

  /** @type {(boolean|null)[]} */
  export let configured = []
  /** @type {string|null} */
  export let firmware = null
  export let live = false
  /** @type {() => void} */
  export let deny
  /** @type {() => void} */
  export let close

  const labels = {
    unknown: 'Unknown', couch: 'Couch', kitchen: 'Kitchen',
    hold_couch: 'Unknown · last seen at couch', hold_kitchen: 'Unknown · last seen in kitchen',
  }
  const cameraLabels = { unknown: 'Unknown', conflict: 'Conflict', couch: 'Couch', bed: 'Bed', desk: 'Desk' }
  const combinedLabels = {
    ...labels, ...cameraLabels, hold_bed: 'Unknown · last seen in bed', hold_desk: 'Unknown · last seen at desk',
  }
  const modes = {
    idle: 'No activity', working: 'Working', gaming: 'Gaming', watching: 'Watching',
    relax: 'Relax', social: 'Social', cooking: 'Cooking',
  }
  const lightBands = { unknown: 'Unknown', low: 'Low', mid: 'Mid', bright: 'Bright' }
  let combined = false
  let couch = ''
  let kitchen = ''
  $: zones = firmware === '1.6.0'
    ? configured.flatMap((enabled, i) => enabled === true ? ['zone_' + (i + 1)] : [])
    : []
  // An unsent comparison choice belongs to this view and its available zones.
  $: {
    if (zones.length < 2 || (couch && !zones.includes(couch)) || (kitchen && !zones.includes(kitchen))) {
      combined = false
    }
    if (!zones.includes(couch)) couch = ''
    if (!zones.includes(kitchen)) kitchen = ''
  }
  $: valid = zones.includes(couch) && zones.includes(kitchen) && couch !== kitchen

  /** @typedef {{room:keyof typeof combinedLabels,camera:keyof typeof cameraLabels,mode:keyof typeof modes,light:keyof typeof lightBands,confirmed_s:number,conflict_s:number,unknown_s:number}} Comparison */
  /** @type {{room:keyof typeof labels,remaining_s:number,couch_s:number,kitchen_s:number,unknown_s:number,comparison?:Comparison}|null} */
  let result = null
  let state = 'checking'
  let notice = ''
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

  function seconds(n) {
    return Number.isInteger(n) && n >= 0 && n <= 900
  }

  function known(options, value) {
    return typeof value === 'string' && Object.hasOwn(options, value)
  }

  function validComparison(value) {
    return value !== null && typeof value === 'object' && !Array.isArray(value) &&
      Object.keys(value).length === 7 &&
      known(combinedLabels, value.room) && known(cameraLabels, value.camera) &&
      known(modes, value.mode) && known(lightBands, value.light) &&
      [value.confirmed_s, value.conflict_s, value.unknown_s].every(seconds)
  }

  async function check(action = '') {
    if (sending || document.hidden || (action === 'start' && (!valid || state !== 'idle'))) return
    cancel()
    const controller = new AbortController()
    request = controller
    sending = !!action
    let problem = 'Lost the connection to HomeHub.'
    const compare = action === 'start' && combined
    const body = action === 'start' ? { action, couch, kitchen, ...(compare ? { combined: true } : {}) } : { action }
    if (action === 'start') {
      combined = false
      state = 'starting'
    }
    timer = window.setTimeout(() => controller.abort(), action === 'start' ? 14000 : 4000)
    try {
      const response = await fetch('/api/owner/presence-lite/shadow', {
        mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        signal: controller.signal,
        ...(action ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
      })
      if (request !== controller) return
      if ([401, 403, 404].includes(response.status)) return deny()
      if (!response.ok) {
        problem = requestFailure(action ? 'POST' : 'GET', '/api/owner/presence-lite/shadow', response.status).detail
        throw new Error()
      }
      problem = 'HomeHub sent an invalid trial reply.'
      const data = await response.json()
      if (request !== controller || controller.signal.aborted || document.hidden) throw new Error()
      if (data?.status === 'unavailable') {
        problem = 'HomeHub couldn’t confirm the trial for this session.'
        throw new Error()
      }
      if (action === 'stop' && data?.status !== 'idle') throw new Error()
      if (action === 'start' && (data?.status !== 'running' || (!compare && Object.hasOwn(data, 'comparison')))) {
        throw new Error()
      }
      if (data?.status === 'running' && known(labels, data.room) &&
          [data.remaining_s, data.couch_s, data.kitchen_s, data.unknown_s].every(seconds) &&
          (!Object.hasOwn(data, 'comparison') || validComparison(data.comparison))) {
        result = data
      } else if (data?.status === 'idle') {
        result = null
      } else throw new Error()
      state = data.status
      notice = ''
    } catch {
      if (request !== controller) return
      if (controller.signal.aborted) problem = 'The request timed out.'
      result = null
      const label = action === 'start' ? 'Start unconfirmed' : action === 'stop' ? 'Stop unconfirmed' : 'Trial status unavailable'
      notice = label + '. ' + problem + (action === 'start'
        ? ' Check again. If idle, use View sensor and verify both zones before retrying.'
        : ' Check again before starting another trial.')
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
  <p>The trial continues with the viewer closed. Results stay in memory for up to 15 minutes.
    They clear when you stop, the sensor disconnects, the mode changes or your session ends.
    No history is saved and no lights change.</p>
  {#if result}
    {#if result.comparison}
      <strong>Combined comparison · {duration(result.remaining_s)} left</strong>
      <div class="source"><span>Radar</span><strong>{labels[result.room]}</strong></div>
    {:else}
      <strong>Radar only · {labels[result.room]} · {duration(result.remaining_s)} left</strong>
    {/if}
    <div class="times">
      <span>Couch {duration(result.couch_s)}</span>
      <span>Kitchen {duration(result.kitchen_s)}</span>
      <span>Unknown {duration(result.unknown_s)}</span>
    </div>
    {#if result.comparison}
      {@const report = result.comparison}
      <div class="source"><span>Camera</span><strong>{cameraLabels[report.camera]}</strong></div>
      <div class="source"><span>Combined</span><strong>{combinedLabels[report.room]}</strong></div>
      <div class="times">
        <span>Confirmed {duration(report.confirmed_s)}</span>
        <span>Conflict {duration(report.conflict_s)}</span>
        <span>Unknown {duration(report.unknown_s)}</span>
      </div>
      <p>Current mode · {modes[report.mode]}. Mode gives context only.</p>
      <p>Experimental light band · {lightBands[report.light]}. Low ≤20 lx, bright ≥180 lx, mid in between.
        Two readings less than 10 seconds apart must agree. This includes lamp light and cannot establish daylight.</p>
    {/if}
    <p>Last seen counts as unknown. Return to Room trial to check or stop.</p>
  {:else if state === 'idle'}
    {#if zones.length < 2}
      <p>No trial running in this session.
        {#if !live}
          Open View sensor to check your zones.
        {:else if !configured.length}
          Waiting for the first sensor reading.
        {:else if !firmware}
          Waiting for the sensor’s firmware version.
        {:else if firmware !== '1.6.0'}
          This trial needs sensor firmware 1.6.0.
        {:else if configured.includes(null)}
          Zone setup is still unknown. Wait for a fresh reading.
        {:else}
          Use Edit zones to set up two separate zones.
        {/if}
      </p>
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
      <label class="opt-in"><input type="checkbox" bind:checked={combined} disabled={sending} /> Combined comparison</label>
      <p>Compare radar, camera and combined room estimates. Show current mode and experimental light bands.</p>
      <SettingButton variant="accent" disabled={!valid || sending} on:click={() => check('start')}>Start 15-minute trial</SettingButton>
    {/if}
  {:else if state === 'starting'}
    <p role="status">Starting trial…</p>
  {:else if state === 'checking'}
    <p>Checking trial…</p>
  {:else}
    <p role="alert">{notice}</p>
    <SettingButton disabled={sending} on:click={() => check()}>Check again</SettingButton>
  {/if}
  {#if result || state === 'unconfirmed'}
    <SettingButton disabled={sending} on:click={() => check('stop')}>Stop trial</SettingButton>
  {/if}
  <SettingButton disabled={sending} on:click={close}>Close panel</SettingButton>
</section>

<style>
  section { margin: 8px 0; padding: 14px; background: #102421; border-radius: 14px; color: #f4f3e9; font-size: 14px; font-variant-numeric: tabular-nums; }
  p { line-height: 1.5; font-size: 13px; color: #afc9c3; }
  .times, .zones { display: flex; flex-wrap: wrap; gap: 12px; margin: 12px 0; }
  label { flex: 1; }
  .opt-in { display: flex; gap: 8px; align-items: center; min-height: 44px; cursor: pointer; }
  .opt-in input { width: 20px; height: 20px; margin: 0; accent-color: #a6e5d4; }
  .opt-in + p { margin-top: 0; }
  .source { display: grid; grid-template-columns: 5.5em 1fr; gap: 6px; margin-top: 10px; }
  .source span { color: #afc9c3; }
  .times span { white-space: nowrap; }
  select { display: block; width: 100%; border: 1px solid #69918b; border-radius: 8px; padding: 10px 6px; margin-top: 4px; background: #102421; color: inherit; font-size: 16px; }
</style>
