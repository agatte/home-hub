<script>
  import { onDestroy } from 'svelte'
  import { Power } from 'lucide-svelte'
  import { apiPost } from '$lib/api.js'
  import { requestDetail } from '$lib/requestErrors.js'
  import { LIGHTING_GROUPS } from '$lib/quietAtlas/lightingModel.js'
  import { connected, deviceStatus } from '$lib/stores/connection.js'
  import { ambientContext } from '$lib/quietAtlas/ambient.js'

  const configured = LIGHTING_GROUPS.flatMap(group => group.lightIds)

  // The bulk endpoint accounts for every configured lamp exactly once. Only
  // one extra (the enrolled Gradient) can be dispatched. Other bridge IDs can
  // be listed as unavailable.
  /** @param {any} result */
  function coversLights(result) {
    const buckets = ['updated', 'blocked', 'unavailable', 'uncertain'].map(key => result?.[key])
    if (!buckets.every(Array.isArray)) return false
    const ids = buckets.flat()
    const seen = new Set(ids)
    return ids.every(id => typeof id === 'string' && /^[1-9][0-9]{0,9}$/.test(id))
      && seen.size === ids.length && configured.every(id => seen.has(id))
      && ids.filter(id => !configured.includes(id) && !result.unavailable.includes(id)).length <= 1
  }

  let armed = false
  /** @type {string | null} */
  let armedState = null
  let pending = false
  let feedback = ''
  let active = true
  onDestroy(() => { active = false })
  $: available = $connected && $deviceStatus.hue === true && $deviceStatus.light_command_results === true &&
    ['home','winding_down'].includes($ambientContext?.house_state ?? '')
  $: if (armed && (!available || armedState !== $ambientContext?.house_state)) cancel()
  function cancel() { armed = false; armedState = null }
  function arm() {
    if (!available || pending) return
    armed = true
    armedState = $ambientContext?.house_state ?? null
    feedback = ''
  }
  async function confirmOff() {
    if (!available || pending || !armed || armedState !== $ambientContext?.house_state) { cancel(); return }
    cancel()
    pending = true
    feedback = 'Turning lights off…'
    try {
      // Existing guarded endpoint; server owns per-fixture authorization.
      const result = await apiPost('/api/lights/all', { on: false }, { timeout: 20000 })
      if (!active) return
      const valid = coversLights(result)
      if (valid && result.status === 'ok' && result.updated.length > 0 && !result.blocked.length && !result.unavailable.length && !result.uncertain.length) {
        feedback = ''
      } else if (valid && result.status === 'partial_failure' && (result.blocked.length || result.unavailable.length || result.uncertain.length)) {
        feedback = 'All Off incomplete. ' + result.updated.length + ' acknowledged, ' + result.blocked.length + ' blocked, ' +
          result.unavailable.length + ' unavailable, ' + result.uncertain.length + ' uncertain. Check your lights before another action.'
      } else {
        feedback = 'Couldn’t confirm All Off. Check your lights before trying again.'
      }
    } catch (error) {
      // Keep the request toast if there is no inline surface left.
      if (active) feedback = 'Couldn’t confirm All Off. ' + requestDetail(error, 'Check your lights before trying again.')
    } finally { if (active) pending = false }
  }
</script>

<svelte:window on:blur={cancel} />
<svelte:document on:visibilitychange={cancel} />

<section class="off-card" aria-label="All lights off" aria-busy={pending}>
  <div class="off-row">
    <div><strong>All lights</strong><p>Turn off your apartment lights.</p></div>
    <button class="off" type="button" disabled={!available || pending} on:click={arm}><Power size={19} strokeWidth={1.8} /> All Off</button>
  </div>
  {#if armed}
    <div class="confirmation" role="group" aria-label="Confirm All Off">
      <p>Turn off all lights? Some lights may need to stay on.</p>
      <div class="actions"><button type="button" on:click={cancel}>Cancel</button><button type="button" class="off" disabled={!available || pending} on:click={confirmOff}>Confirm All Off</button></div>
    </div>
  {/if}
  {#if !available}
    <p class="feedback" role="status">
      {#if !$connected}Reconnect to HomeHub to use All Off.
      {:else if !$deviceStatus.hue}All Off needs a Hue connection. Check the bridge.
      {:else if !$deviceStatus.light_command_results}All Off is unavailable until HomeHub can report light command results.
      {:else if !$ambientContext}All Off is waiting for the current house state.
      {:else}All Off is available when you’re Home or Winding Down.{/if}
    </p>
  {/if}
  {#if feedback}<p class="feedback" role="status">{feedback}</p>{/if}
</section>

<style>
  .off-card {margin:0 0 18px;padding:14px;border:1px solid var(--hh-line);border-radius:var(--hh-radius-card);background:var(--hh-card-background);color:var(--hh-ink);min-width:0;}
  .off-row {display:flex;align-items:center;justify-content:space-between;gap:12px;}
  .off-row>div {min-width:0;}
  strong {font-size:14px;}
  p {font-size:12px;line-height:1.5;margin:4px 0 0;color:var(--hh-muted);}
  button {display:inline-flex;align-items:center;justify-content:center;gap:7px;flex-shrink:0;min-height:44px;padding:8px 13px;border:1px solid var(--hh-line);border-radius:var(--hh-radius-control);background:var(--hh-control);color:var(--hh-ink);font:inherit;font-size:13px;font-weight:650;cursor:pointer;}
  button.off {border-color:rgba(214,137,131,.55);color:var(--hh-ink);}
  button:disabled {opacity:.55;cursor:not-allowed;}
  button:focus-visible {outline:3px solid var(--hh-focus);outline-offset:2px;}
  .confirmation {border-top:1px solid var(--hh-line);margin-top:12px;padding-top:10px;}
  .actions {display:flex;justify-content:flex-end;flex-wrap:wrap;gap:8px;margin-top:10px;}
  .feedback {margin-top:10px;}
</style>
