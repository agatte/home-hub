<script>
  import { Power, ChevronDown } from 'lucide-svelte'
  import { changeHueFixture, hueFixtures, refreshHueFixtures } from '$lib/stores/hueFixtures.js'
  import { canAdjust, palettePaint, validLevel } from '$lib/quietAtlas/gradientLights.js'
  import GradientEditor from './GradientEditor.svelte'

  /** @type {import('$lib/quietAtlas/gradientLights.js').HueFixture} */
  export let lamp

  let editor = ''
  let colorsChanged = false
  let preview = null
  let pointer = null
  let keyboard = false
  let initial = ''
  let colorButton
  let percent = null
  $: pending = $hueFixtures.pending
  $: ready = canAdjust(lamp)
  $: disabled = pending || !ready
  $: colors = lamp.points.length > 1 ? lamp.points : lamp.color ? [lamp.color] : []
  $: paint = lamp.on && lamp.reachable ? palettePaint(colors, lamp.mode) : ''
  $: observation = JSON.stringify([lamp.token, lamp.on, lamp.brightness, lamp.manual])
  $: if (disabled || (initial && initial !== observation)) cancel()
  $: colorReport = JSON.stringify([lamp.color, lamp.points, lamp.mode, lamp.modes, lamp.max_points])
  $: if (editor && (!ready || editor !== colorReport)) {
    editor = ''
    colorsChanged = !$hueFixtures.note
  }
  $: level = preview ?? lamp.brightness

  function cancel() {
    pointer = null
    preview = null
    percent = null
    keyboard = false
    initial = ''
  }

  function dim(value) {
    const allowed = !disabled && initial === observation && validLevel(value)
    cancel()
    if (allowed) void changeHueFixture(lamp, { brightness: value })
  }

  function begin(event) {
    if (disabled || pointer !== null || event.button !== 0) return
    cancel()
    initial = observation
    pointer = event.pointerId
    event.currentTarget.setPointerCapture?.(pointer)
  }

  function key(event) {
    if (disabled || pointer !== null || keyboard ||
        !['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','PageUp','PageDown','Home','End'].includes(event.key)) return
    initial = observation
    keyboard = true
  }

  function close() {
    editor = ''
    colorButton?.focus()
  }
</script>

<section class="lamp" aria-label="Bedroom Gradient" aria-busy={pending}>
  <div class="heading">
    <div>
      <h5>Bedroom Gradient</h5>
      <p>Projector cabinet · {lamp.reachable ? lamp.on === null ? 'Power unknown' : lamp.on ? 'On' : 'Off' : 'Offline'}</p>
    </div>
    {#if ready}
      <!-- A changed power report retires the pressed button, including its click handler. -->
      {#key lamp.on}
        <button class="power" type="button" aria-label={lamp.on ? 'Turn off Bedroom Gradient' : 'Turn on Bedroom Gradient'}
          class:lit={lamp.on} disabled={disabled} on:click={() => changeHueFixture(lamp, { on: !lamp.on })}>
          <Power size={17} aria-hidden="true" />{lamp.on ? 'Off' : 'On'}
        </button>
      {/key}
    {:else}
      <button type="button" disabled={pending} on:click={() => refreshHueFixtures()}>Refresh</button>
    {/if}
  </div>

  {#if ready}
    <div class="brightness">
      <input aria-label="Bedroom Gradient brightness" type="range" min="1" max="100" step="1"
        value={level ?? 1} disabled={disabled || lamp.brightness === null}
        aria-valuetext={level === null ? 'Unknown' : level + '%'}
        style:--level={(level ?? 0) + '%'}
        on:pointerdown={begin}
        on:pointerup={e => { if (e.pointerId === pointer) dim(preview) }}
        on:pointercancel={cancel}
        on:lostpointercapture={() => { if (pointer !== null) cancel() }}
        on:keydown={key} on:keyup={() => { if (keyboard) dim(preview) }} on:blur={cancel}
        on:input={e => {
          if (initial) preview = e.currentTarget.valueAsNumber
        }} />
      <div class="level">
        <input type="number" aria-label="Bedroom Gradient percent" inputmode="numeric" min="1" max="100" step="1"
          placeholder="–" value={percent ?? level} disabled={disabled}
          on:input={e => { initial = observation; percent = e.currentTarget.value }}
          on:keydown={e => { if (e.key === 'Enter') dim(Number(percent)) }} />
        <span>%</span>
      </div>
      {#if percent !== null}
        <button type="button" disabled={disabled || !validLevel(Number(percent))} on:click={() => dim(Number(percent))}>Set</button>
      {/if}
    </div>
    {#if preview !== null}<p role="status">Preview · release to set {preview}%</p>
    {:else if lamp.brightness === null}<p>Brightness unknown. Enter a value from 1 to 100%.</p>
    {:else if !lamp.on}<p>Dimming keeps the lamp off.</p>{/if}

    <button class="colors" type="button" bind:this={colorButton} disabled={disabled}
      aria-expanded={!!editor} on:click={() => { colorsChanged = false; editor = editor ? '' : colorReport }}>
      <span class="stripe" style:background={paint || null}></span>
      <span>Colors</span>
      <small>{!lamp.on ? 'Edit' : lamp.points.length > 1 ? lamp.points.length + ' colors' : lamp.color ? 'Solid' : 'Unknown'}</small>
      <ChevronDown size={17} aria-hidden="true" />
    </button>
    {#if editor}
      <GradientEditor {lamp} {close} />
    {:else if colorsChanged}
      <p role="status">Colors changed in Hue. Reopen Colors to edit the latest report.</p>
    {/if}
    {#if lamp.manual}
      <div class="resume">
        <small>Manual control</small>
        <button type="button" disabled={disabled} on:click={() => changeHueFixture(lamp, { resume: true })}>Resume Auto</button>
      </div>
    {/if}
  {:else}
    <p role="status">{!lamp.reachable ? 'Check the lamp connection.' : !lamp.eligible ? 'Hue no longer reports gradient support.' : 'Waiting for a verified power reading.'}</p>
  {/if}
  {#if $hueFixtures.note}<p class="feedback" role="status">{$hueFixtures.note}</p>{/if}
</section>

<style>
  .lamp { min-width:0; margin:10px 0; padding:clamp(12px,2vw,18px); background:var(--hh-card-background); border:1px solid var(--hh-line); border-radius:15px; font:14px/1.4 var(--hh-font); color:var(--hh-ink); }
  .heading, .brightness, .resume { display:flex; align-items:center; gap:10px; flex-wrap:wrap; justify-content:space-between; }
  .heading div { flex:1 1 130px; }
  h5 { font:650 16px/1.3 var(--hh-font); margin:0; }
  p, small { margin:3px 0; color:var(--hh-muted); font-size:13px; line-height:1.45; }
  .feedback { margin-top:10px; color:var(--hh-accent); }
  button, .level { display:inline-flex; align-items:center; justify-content:center; gap:6px; min-height:44px; color:var(--hh-ink); background:var(--hh-control); border:1px solid var(--hh-line); border-radius:11px; font:600 14px var(--hh-font); padding:7px 10px; cursor:pointer; }
  button:focus-visible, input:focus-visible { outline:3px solid var(--hh-focus); outline-offset:2px; }
  button:disabled, input:disabled { opacity:.6; cursor:default; }
  .power.lit { color:var(--hh-accent); border-color:color-mix(in srgb,var(--hh-accent) 44%,transparent); }
  .brightness { margin-top:12px; gap:7px; }
  .level { gap:0; padding:0 8px 0 0; border-radius:10px; cursor:text; }
  .level input { min-width:0; width:48px; height:44px; padding:0 4px; color:inherit; background:transparent; text-align:right; font:500 16px var(--hh-font); border:none; appearance:textfield; }
  .level input::-webkit-inner-spin-button { appearance:none; }
  .level span { font-size:13px; color:var(--hh-muted); }
  input[type=range] { flex:1 1 90px; min-width:0; width:100%; height:44px; margin:0; padding:0; appearance:none; background:none; accent-color:var(--hh-accent); cursor:pointer; touch-action:pan-y; }
  input[type=range]::-webkit-slider-runnable-track { height:10px; border-radius:8px; background:linear-gradient(to right,var(--hh-accent) var(--level),var(--hh-line) var(--level)); }
  input[type=range]::-webkit-slider-thumb { appearance:none; margin-top:-7px; width:24px; height:24px; background:var(--hh-ink); border-radius:50%; box-shadow:0 1px 6px #0005; }
  input[type=range]::-moz-range-track { height:10px; border-radius:8px; background:var(--hh-line); }
  input[type=range]::-moz-range-progress { height:10px; border-radius:8px; background:var(--hh-accent); }
  input[type=range]::-moz-range-thumb { width:24px; height:24px; background:var(--hh-ink); border:none; border-radius:50%; }
  .colors { width:100%; margin-top:10px; gap:8px; min-height:48px; }
  .stripe { flex:1; height:22px; border-radius:7px; background:var(--hh-line); }
  .colors small { font-weight:400; }
  .resume { margin-top:10px; padding-top:8px; border-top:1px solid var(--hh-line); }
  .resume button { color:var(--hh-accent); }
  @media(max-width:380px) { .colors small { display:none; } }
</style>
