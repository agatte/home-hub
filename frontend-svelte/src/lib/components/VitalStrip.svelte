<script>
  import { onMount, onDestroy } from 'svelte'
  import { apiGet } from '$lib/api.js'
  import { buildVitalChips, latestVitalRefresh, vitalStatus } from '$lib/vitals.js'
  import { Activity, HardDrive, MemoryStick, Radio, Shield, Thermometer, Wifi } from 'lucide-svelte'

  const POLL_MS = 30_000
  const icons = { radio: Radio, activity: Activity, shield: Shield, thermometer: Thermometer, memory: MemoryStick, disk: HardDrive, wifi: Wifi }
  const requests = latestVitalRefresh()

  /** @type {any} */
  let vitals = null
  let collapsed = true
  /** @type {ReturnType<typeof setInterval> | null} */
  let timer = null

  function refresh() {
    return requests.refresh(() => apiGet('/api/vitals'), value => { vitals = value })
  }

  onMount(() => {
    refresh()
    timer = setInterval(refresh, POLL_MS)
  })

  onDestroy(() => {
    if (timer) clearInterval(timer)
    requests.invalidate()
  })

  /** @param {string | undefined} status */
  function dotColor(status) {
    if (status === 'error') return '#e25c5c'
    if (status === 'warn') return '#e0a64a'
    if (status === 'ok') return '#4dc28a'
    return 'rgba(255,255,255,0.35)'
  }

  $: overall = vitalStatus(vitals?.status)
  $: chips = buildVitalChips(vitals?.metrics)
</script>

<div class="vital-strip" class:vital-strip-error={overall === 'error'} class:vital-strip-warn={overall === 'warn'}>
  <button
    type="button"
    class="vital-overall"
    class:vital-overall-collapsed={collapsed}
    on:click={() => (collapsed = !collapsed)}
    aria-label="Toggle vitals strip"
    title="Click to expand vitals"
  >
    <span class="vital-overall-dot" style="background: {dotColor(overall)}"></span>
  </button>

  {#if !collapsed}
    <div class="vital-chips">
      {#each chips as chip (chip.key)}
        <span class="vital-chip" title="{chip.label}: {chip.value} ({chip.status})">
          <span class="vital-chip-dot" style="background: {dotColor(chip.status)}"></span>
          <svelte:component this={icons[chip.icon]} size={11} strokeWidth={2.2} />
          <span class="vital-chip-label">{chip.label}</span>
          <span class="vital-chip-value">{chip.value}</span>
        </span>
      {/each}
    </div>
  {/if}
</div>

<style>
  .vital-strip {
    position: fixed;
    bottom: 0;
    left: 0;
    right: 0;
    height: 22px;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 0 10px;
    background: rgba(8, 8, 14, 0.72);
    border-top: 1px solid rgba(255, 255, 255, 0.06);
    backdrop-filter: blur(8px);
    z-index: 80;
    font-family: var(--font-body);
    font-size: 10.5px;
    color: rgba(255, 255, 255, 0.7);
    transition: background 0.3s, border-color 0.3s;
  }

  .vital-strip-warn {
    background: rgba(40, 28, 12, 0.78);
    border-top-color: rgba(224, 166, 74, 0.4);
  }

  .vital-strip-error {
    background: rgba(40, 12, 12, 0.85);
    border-top-color: rgba(226, 92, 92, 0.55);
  }

  .vital-overall {
    background: transparent;
    border: none;
    padding: 0;
    cursor: pointer;
    display: flex;
    align-items: center;
    flex-shrink: 0;
  }

  .vital-overall-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    box-shadow: 0 0 6px currentColor;
  }

  .vital-overall-collapsed:hover .vital-overall-dot {
    transform: scale(1.2);
  }

  .vital-chips {
    display: flex;
    align-items: center;
    gap: 12px;
    overflow-x: auto;
    flex: 1;
    -ms-overflow-style: none;
    scrollbar-width: none;
  }

  .vital-chips::-webkit-scrollbar { display: none; }

  .vital-chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    white-space: nowrap;
    flex-shrink: 0;
  }

  .vital-chip-dot {
    width: 5px;
    height: 5px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .vital-chip-label {
    color: rgba(255, 255, 255, 0.45);
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }

  .vital-chip-value {
    color: rgba(255, 255, 255, 0.85);
    font-weight: 500;
    font-variant-numeric: tabular-nums;
  }

  /* Mobile: overall-only stays out of the way; expanded chips scroll. */
  @media (max-width: 600px) {
    .vital-strip {
      font-size: 10px;
      gap: 6px;
    }

    .vital-chips {
      gap: 8px;
    }

    .vital-chip-label {
      display: none;
    }
  }
</style>
