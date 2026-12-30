<script>
  import { polygonError, containsPoint, onEdge } from '$lib/liteGeometry.js'

  /** @typedef {number[][]} Outline */
  /** @type {{slot:number,x_mm:number,y_mm:number}[]} */
  export let targets = []
  /** @type {Record<string, Outline|null>} */
  export let outlines = {}
  export let canApply = false
  export let busy = false
  export let message = ''
  /** @type {(slot:string,points:Outline) => void} */
  export let onApply = () => {}
  export let onClose = () => {}

  const slots = [
    ['zone_1', 'Zone 1 · Couch'], ['zone_2', 'Zone 2 · Kitchen'],
    ['zone_3', 'Zone 3 · Walkway'], ['zone_4', 'Zone 4'],
    ['entry_1', 'Entry 1'], ['entry_2', 'Entry 2'],
  ]
  let slot = 'zone_1'
  let selected = -1
  let cursor = [0, 3000]
  let review = false
  let baseline = ''
  /** @type {Outline[]} */
  let edits = []
  /** @type {HTMLButtonElement} */
  let chart
  $: label = slots.find(([key]) => key === slot)?.[1] ?? ''
  $: saved = outlines?.[slot] ?? null
  $: current = JSON.stringify(saved)
  $: points = edits.at(-1) ?? saved ?? []
  $: changed = edits.length > 0 && JSON.stringify(points) !== current
  $: conflict = changed && baseline !== current
  $: error = points.length ? polygonError(points) : 'Mark at least three corners.'
  $: allowed = canApply && !busy && changed && saved !== null && !error && !conflict
  $: if (!allowed) review = false
  $: frozen = busy || review || conflict
  $: full = selected === -1 && points.length >= 20

  function reset() {
    review = false
    selected = -1
    edits = []
    cursor = [0, 3000]
  }

  function selectCorner(index) {
    selected = index
    if (index !== -1) cursor = points[index]
  }

  function edit(next) {
    if (frozen) return
    if (!edits.length) baseline = current
    edits = [...edits.slice(-31), next]
    selected = -1
  }

  function place(event) {
    if (frozen || full) return
    if (event.detail) {
      const box = chart.getBoundingClientRect()
      const x = (event.clientX - box.left) / box.width * 12800 - 6400
      const y = 6400 - (event.clientY - box.top) / box.height * 6800
      if (Math.abs(x) > 6000 || y < 0 || y > 6000) return
      cursor = [Math.round(x / 100) * 100, Math.round(y / 100) * 100]
    }
    commitCorner()
  }

  function mark(slotNumber) {
    if (frozen || full || document.hidden) return
    const t = targets.find(target => target.slot === slotNumber)
    if (!t || !Number.isInteger(t.x_mm) || Math.abs(t.x_mm) > 6000 ||
        !Number.isInteger(t.y_mm) || t.y_mm < 0 || t.y_mm > 6000) return
    cursor = [t.x_mm, t.y_mm]
    commitCorner()
  }

  function commitCorner() {
    const next = points.slice()
    next[selected === -1 ? next.length : selected] = cursor
    edit(next)
  }

  function nudge(event) {
    if (frozen || full || !['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) return
    event.preventDefault()
    const step = event.shiftKey ? 10 : 100
    const dx = event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0
    const dy = event.key === 'ArrowDown' ? -step : event.key === 'ArrowUp' ? step : 0
    cursor = [Math.max(-6000, Math.min(6000, cursor[0] + dx)), Math.max(0, Math.min(6000, cursor[1] + dy))]
  }

  function confirm() {
    if (!review || !allowed) return
    review = false
    onApply(slot, points.map(point => [...point]))
  }

  /** @param {Outline} shape */
  const path = shape => shape.map(([x,y]) => x + ',' + (-y)).join(' ')
  const meters = n => Number((n / 1000).toFixed(3))
</script>

<section aria-label="Zone editor">
  <header>
    <h3>Zone editor</h3>
    <button type="button" on:click={onClose} disabled={busy}>Close</button>
  </header>
  <label>Sensor slot
    <select value={slot} disabled={busy || review || changed} on:change={event => { reset(); slot = event.currentTarget.value }}>
      {#each slots as [key, name]}<option value={key}>{name}</option>{/each}
    </select>
  </label>
  <p>Room names are suggestions. The dashed line shows this slot. Faint outlines mark other slots.</p>
  <button class="chart" type="button" bind:this={chart} disabled={frozen || full}
    aria-label="Place corner on radar" aria-describedby={review ? undefined : "lite-map-help"}
    on:click={place} on:keydown={nudge}>
    <svg viewBox="-6400 -6400 12800 6800" aria-hidden="true">
      <g fill="none" stroke="#335a53" stroke-width="16">
        {#each Array(13) as _, i}
          <path d={`M${(i-6)*1000} 0v-6000`}/>
        {/each}
        {#each Array(7) as _, i}
          <path d={`M-6000 ${-i*1000}h12000`}/>
        {/each}
        {#each [2000,4000,6000] as r}
          <path d={`M${-r} 0a${r} ${r} 0 0 1 ${2*r} 0`} stroke="#62918a" stroke-width="28"/>
        {/each}
      </g>
      <path d="M0 -6000V0" stroke="#a4c6be" stroke-width="24"/>
      <path d="M0 -240L200 120H-200Z" fill="#f4f3e9"/>
      {#each slots as [key]}
        {@const other = outlines?.[key]}
        {#if key !== slot && other?.length}
          <polygon points={path(other)} fill="#b2d8f00c" stroke="#9bbcca" stroke-width="32" opacity=".55"/>
        {/if}
      {/each}
      {#if saved?.length}
        <polygon points={path(saved)} stroke="#e6f0ee" stroke-width="52" stroke-dasharray="140 100" fill="none"/>
      {/if}
      {#if edits.length}
        <polygon points={path(points)} stroke={error ? '#ffb999' : '#8fedd3'} stroke-width="55"
          fill={error ? 'none' : '#6de9c537'} stroke-linejoin="round"/>
      {/if}
      {#each points as [x,y], i}
        <circle cx={x} cy={-y} r="155" stroke="#0d2421" stroke-width="45" fill={selected === i ? 'white' : '#8fedd3'}/>
      {/each}
      {#each targets as t (t.slot)}
        <g transform={`translate(${t.x_mm} ${-t.y_mm})`}>
          <circle r="320" fill="#ffcc7d" stroke="#102421" stroke-width="40"/>
          <text text-anchor="middle" y="155" fill="#102421" font-size="450" font-weight="bold">{t.slot}</text>
        </g>
      {/each}
      <g class="cursor" transform={`translate(${cursor[0]} ${-cursor[1]})`} stroke="white" stroke-width="42">
        <circle r="285" fill="none"/>
        <path d="M-400 0H400 M0 -400V400"/>
      </g>
    </svg>
  </button>
  <div class="scale"><span>−6 m left</span><span>Sensor · 1 m grid</span><span>+6 m right</span></div>
  {#if slot.startsWith('entry_')}
    <p>Saving an entry outline doesn’t enable Assumed Presence.</p>
  {/if}
  <div class="targets">
    {#if targets.length}<p>Geometric preview only. Sensor occupancy may differ.</p>{/if}
    {#each targets as t (t.slot)}
      <div class="target">
        <span><b>{t.slot}</b> {error ? 'Unclassified' : onEdge(points, t.x_mm, t.y_mm) ? 'On edge' : containsPoint(points, t.x_mm, t.y_mm) ? 'Inside' : 'Outside'}
          <small>X {meters(t.x_mm)} m · Y {meters(t.y_mm)} m</small>
        </span>
        {#if !review}
          <button type="button" disabled={frozen || full} aria-label={'Use target ' + t.slot + ' as corner'}
            on:click={() => mark(t.slot)}>{selected === -1 ? 'Mark corner' : 'Move corner'}</button>
        {/if}
      </div>
    {:else}
      <span>No live positions</span>
    {/each}
  </div>
  {#if review}
    <strong>Apply {points.length} corners to {label}?</strong>
    <p>This replaces the saved outline for this slot on the sensor. Other slots stay unchanged.</p>
    <p class="coordinates">X, Y in metres · {points.map(([x,y]) => '(' + meters(x) + ', ' + meters(y) + ')').join('  ')}</p>
    <div class="actions">
      <button type="button" on:click={() => review = false}>Back</button>
      <button type="button" class="primary" disabled={!allowed} on:click={confirm}>Confirm on sensor</button>
    </div>
  {:else}
    <label>Next tap
      <select value={selected} disabled={frozen} on:change={event => selectCorner(+event.currentTarget.value)}>
        <option value={-1}>Add corner · {points.length}/20</option>
        {#each points as [x,y], i}
          <option value={i}>Move {i+1} · {meters(x)}, {meters(y)} m</option>
        {/each}
      </select>
    </label>
    <p id="lite-map-help">Tap corners in order or stand at each corner and mark the matching dot. Tracking numbers can switch. With the map focused, use arrows for 10 cm steps, Shift for 1 cm, then Enter.</p>
    <p class="position" aria-live="polite">Cursor · X {meters(cursor[0])} m · Y {meters(cursor[1])} m ahead</p>
    {#if conflict}
      <p role="alert">The saved outline changed. Reset the draft to use the latest version.</p>
    {:else if saved === null}
      <p>Saved outline unavailable. Preview only.</p>
    {:else if !canApply && !busy}
      <p>Preview only. Applying outlines is unavailable.</p>
    {:else if error && edits.length}
      <p role="status">{error}</p>
    {/if}
    {#if changed}<p>Reset the draft to switch slots. Closing discards unsaved changes.</p>{/if}
    <div class="actions">
      {#if saved?.length}
        <button type="button" disabled={frozen || !points.length} on:click={() => edit([])}>Redraw</button>
      {/if}
      <button type="button" disabled={frozen || !edits.length} on:click={() => { edits = edits.slice(0,-1); selected = -1 }}>Undo</button>
      <button type="button" disabled={busy || !edits.length} on:click={reset}>Reset draft</button>
      {#if selected !== -1}
        <button type="button" disabled={frozen || points.length <= 3} on:click={() => edit(points.filter((_,i) => i !== selected))}>Remove corner</button>
      {/if}
      <button type="button" class="primary" disabled={!allowed} on:click={() => review = true}>{busy ? 'Applying…' : 'Review'}</button>
    </div>
  {/if}
  {#if message}<p role="status">{message}</p>{/if}
</section>

<style>
  section { display:grid; gap:12px; padding:clamp(10px,2vw,20px); border-radius:16px; background:#102421; color:#eff7f2; font-size:14px; font-variant-numeric:tabular-nums; min-width:0; }
  header,label,.scale,.targets,.actions { display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; }
  h3,p { margin:0; }
  h3 { font-size:18px; }
  p,.scale { font-size:13px; line-height:1.45; color:#b8cfc9; }
  button,select { color:inherit; background:#1a3632; border:1px solid #51746b; padding:8px 12px; min-height:44px; border-radius:10px; font:inherit; cursor:pointer; }
  select { min-width:0; max-width:100%; color-scheme:dark; font-size:16px; }
  :disabled { opacity:.58; cursor:default; }
  :focus-visible { outline:3px solid #ffcc7d; outline-offset:2px; }
  .chart { display:block; padding:0; border:0; width:100%; max-width:650px; margin:auto; touch-action:manipulation; cursor:crosshair; background:radial-gradient(ellipse at bottom,#214740,transparent 80%); }
  .chart:disabled { opacity:1; cursor:default; }
  svg { display:block; width:100%; }
  .cursor { display:none; }
  .chart:focus-visible .cursor { display:block; }
  .scale { font-size:12px; margin:-9px auto 0; width:100%; max-width:650px; }
  .targets,.actions { justify-content:flex-start; }
  .targets { color:#ffdc9f; display:grid; grid-template-columns:minmax(0,1fr); }
  .target { display:flex; flex-wrap:wrap; justify-content:space-between; gap:6px; align-items:center; }
  .target small { display:block; margin-top:3px; font-size:13px; color:#d9e8e5; }
  b { display:inline-block; background:#ffcc7d; color:#102421; text-align:center; border-radius:50%; width:22px; line-height:22px; }
  .coordinates,.position { overflow-wrap:anywhere; font-variant-numeric:tabular-nums; color:#ddf3ed; }
  .primary { margin-left:auto; background:#9fe1cd; color:#113630; border-color:transparent; font-weight:600; }
  [role=alert] { color:#ffb999; }
</style>
