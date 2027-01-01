<script>
  import { onMount } from 'svelte'
  import { requestFailure } from '$lib/requestErrors.js'
  import { ownerLoginTransport } from '$lib/quietAtlas/brightnessSuggestionReview.js'
  import { ownerLockChannelName, ownerLockEvent } from '$lib/quietAtlas/ownerLockEvents.js'
  import LiteBrightness from './LiteBrightness.svelte'
  import LiteRoomTrial from './LiteRoomTrial.svelte'
  import LiteDiagnostics from './LiteDiagnostics.svelte'
  import LiteZoneEditor from './LiteZoneEditor.svelte'
  import { polygonError } from '$lib/liteGeometry.js'
  import SettingGroup from './SettingGroup.svelte'
  import SettingRow from './SettingRow.svelte'
  import SettingButton from './SettingButton.svelte'

  /** @typedef {{slot:number, x_mm:number, y_mm:number}} Target */
  /** @typedef {{slot:number, state:string, x_mm:number|null, y_mm:number|null, age_ms:number|null, updated_axis:string}} Track */
  /** @typedef {{tracks:Track[], occupied:boolean|null, assumed:boolean|null, lux:number|null, lastLux:number|null, luxAge:number|null, firmware:string|null, zones:(boolean|null)[], configured:(boolean|null)[], targets:Target[]}} Snapshot */
  /** @type {Snapshot|null} */
  let sample = null
  let diagnostics = false
  /** @type {Target[]} */
  let trail = []

  function endTrace() {
    diagnostics = false
    trail = []
  }

  function held(view) {
    return view.tracks.filter(t => t.state === 'active' && t.x_mm !== null &&
      !view.targets.some(point => point.slot === t.slot))
  }

  /** @type {LiteBrightness | null} */
  let brightness = null
  let trial = false
  let live = false
  let note = ''
  let locked = false
  let timer = 0
  /** @type {AbortController|null} */
  let request = null
  const denied = 'Use HomeHub on your home network and unlock owner controls in More.'

  const slots = ['zone_1', 'zone_2', 'zone_3', 'zone_4', 'entry_1', 'entry_2']
  /** @type {{revision:string, outlines:Record<string,number[][]|null>}|null} */
  let layout = null
  /** @type {AbortController|null} */
  let editRequest = null
  let editMessage = ''
  let blocked = false

  function closeEditor() {
    editRequest?.abort()
    editRequest = null
    editMessage = ''
    blocked = false
    layout = null
  }

  function validLayout(data) {
    return typeof data?.revision === 'string' && /^[a-f0-9]{64}$/.test(data.revision) &&
      slots.every(key => {
        const shape = data.outlines?.[key]
        return shape === null || (Array.isArray(shape) && (!shape.length || !polygonError(shape)))
      })
  }

  /** @param {{slot:string, points:number[][], revision:string, confirmed:true}|null} body */
  async function edit(body = null) {
    if (editRequest || blocked || !sample || !live || locked || document.hidden) return
    const writing = !!body
    const controller = new AbortController()
    editRequest = controller
    editMessage = writing ? 'Checking the sensor and applying one outline…' : 'Reading zone outlines…'
    let problem = 'Lost the connection to HomeHub.'
    const limit = window.setTimeout(() => controller.abort(), 14000)
    try {
      const response = await fetch('/api/owner/presence-lite/' + (writing ? 'zone' : 'layout'), {
        mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        signal: controller.signal,
        ...(writing ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
      })
      if (editRequest !== controller) return
      if ([401, 403, 404].includes(response.status)) return stop(denied)
      if (!response.ok) {
        problem = requestFailure(writing ? 'POST' : 'GET', '/api/owner/presence-lite', response.status).detail
        throw new Error()
      }
      problem = 'The sensor reply was invalid.'
      const data = await response.json()
      if (editRequest !== controller || controller.signal.aborted || document.hidden) throw new Error()
      if (data?.status === 'unavailable') {
        problem = 'Keep the viewer open. Check Room trial and finish any active trial before editing.'
        throw new Error()
      }
      if (!writing) {
        if (!validLayout(data)) throw new Error()
        endTrace()
        layout = data
        editMessage = ''
      } else if (data.status === 'confirmed') {
        closeEditor()
        editMessage = 'Sensor confirmed the outline. Reopen the editor to read the current layout.'
      } else if (data.status === 'invalid') {
        editMessage = 'The sensor cannot use that shape. Adjust the corners and review again.'
      } else if (data.status === 'stale') {
        blocked = true
        editMessage = 'The layout changed. Close and reopen the editor before making another edit.'
      } else {
        if (data.status === 'unconfirmed') problem = 'HomeHub couldn’t verify the saved outline.'
        throw new Error()
      }
    } catch {
      if (editRequest !== controller) return
      if (controller.signal.aborted) problem = 'The request timed out.'
      blocked = writing
      editMessage = writing
        ? 'Change unconfirmed. ' + problem + ' Close and reopen the editor to check the sensor before trying again.'
        : 'Could not read the layout. ' + problem
    } finally {
      window.clearTimeout(limit)
      if (editRequest === controller) editRequest = null
    }
  }

  function applyOutline(slot, points) {
    if (!layout || !slots.includes(slot) || !layout.outlines[slot] || polygonError(points)) return
    void edit({ slot, points, revision: layout.revision, confirmed: true })
  }

  function stop(message = '') {
    if (message === denied) {
      trial = false
      brightness?.clear()
    }
    closeEditor()
    endTrace()
    live = false
    sample = null
    note = message
    window.clearTimeout(timer)
    request?.abort()
    request = null
  }

  function brightnessAccess(allowed) {
    if (!allowed) stop(denied)
    else if (note === denied) note = ''
  }

  function lock() {
    brightness?.clear()
    trial = false
    locked = true
    stop()
  }

  onMount(() => {
    const hide = () => { trial = false; brightness?.clear(); stop() }
    const visibility = () => { if (document.hidden || document.visibilityState !== 'visible') hide() }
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
    const tracks = data.tracks ?? []
    if (!Array.isArray(tracks) || tracks.length > 3 ||
        new Set(tracks.map(t => t?.slot)).size !== tracks.length ||
        !tracks.every(t => [1, 2, 3].includes(t?.slot) &&
          ['active', 'inactive', 'unknown'].includes(t.state) &&
          ['both', 'x', 'y', 'none'].includes(t.updated_axis) &&
          ((t.x_mm === null && t.y_mm === null && t.age_ms === null) ||
            (t.state === 'active' && data.assumed !== true &&
             Number.isInteger(t.age_ms) && t.age_ms >= 0 && t.age_ms <= 60000 &&
             Number.isInteger(t.x_mm) && Math.abs(t.x_mm) <= 6000 &&
             Number.isInteger(t.y_mm) && t.y_mm >= 0 && t.y_mm <= 6000)))) {
      throw new Error('Invalid radar status')
    }
    return {
      tracks, targets,
      occupied: flag(data.occupied),
      assumed: flag(data.assumed),
      zones: Array.from({ length: 4 }, (_, i) => flag(data.zones?.[i])),
      configured: Array.from({ length: 4 }, (_, i) => flag(data.zone_configured?.[i])),
      lux: Number.isFinite(data.lux) && data.lux >= 0 && data.lux <= 100000 ? data.lux : null,
      lastLux: data.lux === null && Number.isFinite(data.last_lux) && data.last_lux >= 0 && data.last_lux <= 100000
        ? data.last_lux : null,
      luxAge: Number.isSafeInteger(data.lux_age_s) && data.lux_age_s >= 0 ? data.lux_age_s : null,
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
    const expired = () => stop('Radar timed out. Check the connection and reopen View sensor.')
    let problem = 'Radar lost its connection to HomeHub. Reopen View sensor when connected.'
    timer = window.setTimeout(expired, limit)
    try {
      const response = await fetch('/api/owner/presence-lite', {
        mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: controller.signal,
      })
      if (request !== controller) return
      if ([401, 403, 404].includes(response.status)) return stop(denied)
      if (!response.ok) return stop('Radar · ' + requestFailure('GET', '/api/owner/presence-lite', response.status).detail)
      problem = 'Invalid radar reading. Reopen View sensor for a fresh reading.'
      const data = await response.json()
      if (request !== controller) return
      if (document.visibilityState !== 'visible' || performance.now() - start >= limit) return expired()
      window.clearTimeout(timer)
      request = null
      if (data.status === 'disabled') return stop('This sensor hasn’t been connected to HomeHub yet.')
      if (data.status === 'paused') return stop('Sensor viewing is paused in the current house state.')
      if (data.status === 'offline') return stop('Sensor offline. Check its power and Wi-Fi.')
      if (data.status === 'waiting') {
        closeEditor()
        endTrace()
        sample = null
        note = 'Waiting for readings…'
      } else if (data.status === 'ok') {
        sample = parse(data)
        note = ''
      } else return stop(problem)
      timer = window.setTimeout(read, Math.max(100, 500 - (performance.now() - start)))
    } catch {
      if (!controller.signal.aborted) stop(problem)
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
  {#if !locked}
    <LiteBrightness bind:this={brightness} access={brightnessAccess} />
  {/if}
  <SettingRow label="Live radar" hint="Check placement and light levels. Zone changes require confirmation.">
    <SettingButton variant={live ? 'ghost' : 'accent'} on:click={toggle}>
      {live ? 'Stop viewing' : 'View sensor'}
    </SettingButton>
  </SettingRow>
  {#if note}<p class="note" role="status">{note}</p>{/if}
  {#if sample}
    <section class="scope" aria-label="Live sensor readings">
      <div class="summary">
        <div><span>Room</span><strong>{sample.assumed ? 'Assumed present' : occupancy(sample.occupied)}</strong></div>
        <div>
          {#if sample.lux === null && sample.lastLux !== null && sample.luxAge !== null}
            <span>Last reported</span>
            <strong>{sample.lastLux.toLocaleString(undefined, { maximumFractionDigits: 1 })} lx</strong>
            <span>{sample.luxAge} s old at check</span>
          {:else}
            <span>Illuminance</span>
            <strong>{sample.lux === null ? 'Unknown' : sample.lux.toLocaleString(undefined, { maximumFractionDigits: 1 }) + ' lx'}</strong>
          {/if}
        </div>
      </div>
      {#if layout}
        <LiteZoneEditor targets={sample.targets} outlines={layout.outlines} canApply={!blocked}
          busy={!!editRequest} message={editMessage} onApply={applyOutline} onClose={closeEditor} />
      {:else}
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
          {#if diagnostics}
            {#each trail as point, i}
              <circle class="trail" cx={point.x_mm / 20} cy={-point.y_mm / 20}
                r="5" fill="#85dfd0" opacity={0.25 + 0.7 * (i + 1) / trail.length}/>
            {/each}
          {/if}
          {#each held(sample) as point (point.slot)}
            <g transform={`translate(${point.x_mm / 20} ${-point.y_mm / 20})`}>
              <circle r="19" fill="#102421" stroke="#ffcc7d" stroke-width="3" stroke-dasharray="6 4"/>
              <text y="8">{point.slot}</text>
            </g>
          {/each}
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
        {/each}
        {#each held(sample) as point}
          <div>Slot {point.slot} · Last known · {lateral(point.x_mm)} · {(point.y_mm / 1000).toFixed(2)} m ahead</div>
        {/each}
        {#if !sample.targets.length && !held(sample).length}<div>No positions reported</div>{/if}
      </div>
      {#if sample.tracks.length}
        <SettingButton on:click={() => diagnostics ? endTrace() : diagnostics = true}>
          {diagnostics ? 'Close diagnostics' : 'Show diagnostics'}
        </SettingButton>
        {#if diagnostics}<LiteDiagnostics {sample} bind:trail />{/if}
      {/if}
      {#if sample.firmware === '1.6.0'}
        <div class="edit">
          <SettingButton disabled={!!editRequest} on:click={() => edit()}>Edit zones</SettingButton>
          {#if editMessage}<p role="status">{editMessage}</p>{/if}
        </div>
      {/if}
      {/if}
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
      <p>Room and zone labels show the last reported state. Solid dots have both coordinates updated within three seconds. Dashed rings show the last known position of an active slot. Numbers are tracking slots and can switch.
      </p>
      <p>
        {#if sample.firmware}Firmware {sample.firmware} · {/if}
        Assumed presence {sample.assumed === null ? 'not reported' : sample.assumed ? 'active' : 'inactive'}.
      </p>
    </section>
  {/if}
  {#if trial}
    <LiteRoomTrial {live} configured={sample?.configured ?? []} firmware={sample?.firmware ?? null} close={() => trial = false} deny={() => stop(denied)} />
  {:else if !locked}
    <SettingRow label="Couch and kitchen" hint="Check or stop a background trial.">
      <SettingButton on:click={() => {
        if (ownerLoginTransport(window.location)) trial = true
        else note = 'Open your configured HTTPS HomeHub address to check the trial.'
      }}>Room trial</SettingButton>
    </SettingRow>
  {/if}
</SettingGroup>

<style>
  .edit { display:flex; flex-wrap:wrap; align-items:center; gap:12px; margin:12px 0; }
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
