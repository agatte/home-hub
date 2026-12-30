<script>
  import { onMount } from 'svelte'
  import { ownerLoginTransport } from '$lib/quietAtlas/brightnessSuggestionReview.js'
  import { ownerLockChannelName, ownerLockEvent } from '$lib/quietAtlas/ownerLockEvents.js'
  import SettingGroup from './SettingGroup.svelte'
  import SettingRow from './SettingRow.svelte'
  import SettingButton from './SettingButton.svelte'

  /** @typedef {{slot:number, x_mm:number, y_mm:number}} Target */
  /** @typedef {{occupied:boolean|null, assumed:boolean|null, lux:number|null, firmware:string|null, zones:(boolean|null)[], configured:(boolean|null)[], targets:Target[]}} Snapshot */
  /** @type {Snapshot|null} */
  let sample = null
  let live = false
  let note = ''
  let locked = false
  let timer = 0
  /** @type {AbortController|null} */
  let request = null
  const denied = 'Use HomeHub on your home network and unlock owner controls in More.'

  function stop(message = '') {
    live = false
    sample = null
    note = message
    window.clearTimeout(timer)
    request?.abort()
    request = null
  }

  function lock() {
    locked = true
    stop()
  }

  onMount(() => {
    const hide = () => stop()
    const visibility = () => { if (document.hidden) stop() }
    let channel
    try {
      channel = new BroadcastChannel(ownerLockChannelName)
      channel.onmessage = event => { if (event.data === 'locked') lock() }
    } catch { /* The server checks the owner session for every read. */ }
    window.addEventListener(ownerLockEvent, lock)
    window.addEventListener('pagehide', hide)
    window.addEventListener('offline', hide)
    document.addEventListener('visibilitychange', visibility)
    return () => {
      stop()
      channel?.close()
      window.removeEventListener(ownerLockEvent, lock)
      window.removeEventListener('pagehide', hide)
      window.removeEventListener('offline', hide)
      document.removeEventListener('visibilitychange', visibility)
    }
  })

  function flag(value) {
    return typeof value === 'boolean' ? value : null
  }

  function parse(data) {
    const targets = data.targets
    if (!Array.isArray(targets) || targets.length > 3 ||
        new Set(targets.map(t => t?.slot)).size !== targets.length ||
        !targets.every(t => [1, 2, 3].includes(t?.slot) &&
          Number.isFinite(t.x_mm) && Math.abs(t.x_mm) <= 6000 &&
          Number.isFinite(t.y_mm) && t.y_mm >= 0 && t.y_mm <= 6000)) {
      throw new Error('Invalid radar coordinates')
    }
    return {
      targets,
      occupied: flag(data.occupied),
      assumed: flag(data.assumed),
      zones: Array.from({ length: 4 }, (_, i) => flag(data.zones?.[i])),
      configured: Array.from({ length: 4 }, (_, i) => flag(data.zone_configured?.[i])),
      lux: Number.isFinite(data.lux) && data.lux >= 0 ? data.lux : null,
      firmware: typeof data.firmware === 'string' ? data.firmware : null,
    }
  }

  async function read() {
    if (document.visibilityState !== 'visible') return stop()
    if (locked) return stop(denied)
    if (!ownerLoginTransport(window.location)) return stop('Open your configured HTTPS HomeHub address to view the sensor.')
    const controller = new AbortController()
    request = controller
    live = true
    const start = performance.now()
    const limit = sample ? 2000 : 5000
    const expired = () => stop('No fresh reading. Check the connection and try again.')
    timer = window.setTimeout(expired, limit)
    try {
      const response = await fetch('/api/owner/presence-lite', {
        mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: controller.signal,
      })
      if (request !== controller) return
      if ([401, 403, 404].includes(response.status)) return stop(denied)
      if (!response.ok) return expired()
      const data = await response.json()
      if (request !== controller) return
      if (document.visibilityState !== 'visible' || performance.now() - start >= limit) return expired()
      window.clearTimeout(timer)
      request = null
      if (data.status === 'disabled') return stop('This sensor hasn’t been connected to HomeHub yet.')
      if (data.status === 'paused') return stop('Sensor viewing is paused in the current house state.')
      if (data.status === 'offline') return stop('Sensor offline. Check its power and Wi-Fi.')
      if (data.status === 'waiting') {
        sample = null
        note = 'Waiting for readings…'
      } else if (data.status === 'ok') {
        sample = parse(data)
        note = ''
      } else return expired()
      timer = window.setTimeout(read, Math.max(100, 500 - (performance.now() - start)))
    } catch {
      if (!controller.signal.aborted) expired()
    }
  }

  function toggle() {
    if (live) return stop()
    note = 'Connecting…'
    void read()
  }

  function occupancy(value) {
    return value === true ? 'Occupied' : value === false ? 'Clear' : 'Unknown'
  }

  function lateral(x) {
    return x === 0 ? 'Centered' : (Math.abs(x) / 1000).toFixed(2) + ' m ' + (x < 0 ? 'left' : 'right')
  }
</script>

<SettingGroup title="Everything Presence Lite">
  <SettingRow label="Live radar" hint="Check placement and light levels. Viewing only.">
    <SettingButton variant={live ? 'ghost' : 'accent'} on:click={toggle}>
      {live ? 'Stop viewing' : 'View sensor'}
    </SettingButton>
  </SettingRow>
  {#if note}<p class="note" role="status">{note}</p>{/if}
  {#if sample}
    <section class="scope" aria-label="Live sensor readings">
      <div class="summary">
        <div><span>Room</span><strong>{sample.assumed ? 'Assumed present' : occupancy(sample.occupied)}</strong></div>
        <div><span>Illuminance</span><strong>{sample.lux === null ? 'Unknown' : sample.lux.toLocaleString(undefined, { maximumFractionDigits: 1 }) + ' lx'}</strong></div>
      </div>
      <svg viewBox="-330 -330 660 392" aria-hidden="true">
        <g class="grid">
          {#each [100, 200, 300] as r}
            <path d={`M ${-r} 0 A ${r} ${r} 0 0 1 ${r} 0`} />
          {/each}
          <path d="M-300 0H300 M0 0V-300" />
          <path stroke-dasharray="5 7" d="M-212 -212L0 0 212 -212" />
        </g>
        {#each [2, 4, 6] as distance}
          <text x="10" y={-50 * distance + 23}>{distance} m</text>
        {/each}
        <g text-anchor="middle">
          <text x="-230" y="39">Left −X</text>
          <text x="230" y="39">Right +X</text>
          <text x="0" y="39">Sensor</text>
          <path fill="#c3dbd7" d="M0 -12L11 7 0 4 -11 7Z"/>
          {#each sample.targets as target (target.slot)}
            <g transform={`translate(${target.x_mm / 20} ${-target.y_mm / 20})`}>
              <circle r="27" fill="#ffcc7d" opacity=".22"/>
              <circle r="18" fill="#ffcc7d" stroke="#102421" stroke-width="2"/>
              <text class="slot" y="8">{target.slot}</text>
            </g>
          {/each}
        </g>
      </svg>
      <div class="targets">
        {#each sample.targets as target (target.slot)}
          <div><b>{target.slot}</b> {lateral(target.x_mm)} · {(target.y_mm / 1000).toFixed(2)} m ahead</div>
        {:else}
          <div>No positions reported</div>
        {/each}
      </div>
      <div class="zones">
        {#each sample.zones as active, i}
          {@const configured = sample.configured[i]}
          <div class:active={configured !== false && active === true}>
            <span>Zone {i + 1}</span>{configured === false ? 'Not set' : occupancy(active)}
            {#if configured === null}<span>Setup unknown</span>{/if}
          </div>
        {/each}
      </div>
      {#if sample.assumed}
        <p>The sensor is holding occupancy. A zone may show the last known location even when tracking stops.</p>
      {/if}
      <p>Room and zone labels show the last reported state. Dots leave the map after three seconds without a fresh position. Numbers are tracking slots and can switch.
      </p>
      <p>
        {#if sample.firmware}Firmware {sample.firmware} · {/if}
        Assumed presence {sample.assumed === null ? 'not reported' : sample.assumed ? 'active' : 'inactive'}.
      </p>
    </section>
  {/if}
</SettingGroup>

<style>
  .note { margin: 4px 0; font-size: 13px; color: var(--text-muted); }
  .scope {
    padding: clamp(12px, 2vw, 20px);
    background: #102421;
    border-radius: var(--radius, 16px);
    color: #f4f3e9;
    font-size: 14px;
    font-variant-numeric: tabular-nums;
    overflow-wrap: anywhere;
  }
  .summary, .zones { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
  .summary div:last-child { text-align: right; }
  strong { font-size: clamp(16px, 2vw, 22px); }
  span { display: block; color: #afc9c3; font-size: 12px; margin-bottom: 3px; }
  svg { width: 100%; max-width: 580px; display: block; margin: 8px auto; background: radial-gradient(ellipse at bottom, #20423d, transparent 72%); }
  .grid { fill: none; stroke: #69918b; stroke-width: 1.6; }
  text { fill: #c3dbd7; font-size: 24px; }
  .slot { fill: #102421; font-weight: bold; }
  .targets { display: grid; gap: 4px; margin: 12px 0; }
  b { display: inline-block; background: #ffcc7d; color: #102421; text-align: center; border-radius: 50%; width: 22px; line-height: 22px; margin-right: 4px; }
  .zones div { border: 1px solid #49716b; border-radius: 10px; padding: 8px; }
  .zones div span:last-child { margin: 3px 0 0; }
  .zones .active { background: #245146; border-color: #86d8bc; }
  .scope p { margin: 12px 0 0; font-size: 12px; line-height: 1.5; color: #afc9c3; }
  @media (min-width: 800px) { .zones { grid-template-columns: repeat(4, 1fr); } }
</style>
