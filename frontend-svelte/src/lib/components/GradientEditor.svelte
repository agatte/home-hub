<script>
  import { ArrowLeftRight, Minus, Plus, Pipette } from 'lucide-svelte'
  import { stopLimit, palettePaint, usableColor } from '$lib/quietAtlas/gradientLights.js'
  import { changeHueFixture, hueFixtures } from '$lib/stores/hueFixtures.js'

  /** @type {import('$lib/quietAtlas/gradientLights.js').HueFixture} */
  export let lamp
  export let close = () => {}

  const presets = [
    { label: 'Warm', colors: ['#FF9348', '#FFC67A', '#FFE1AF'] },
    { label: 'Dusk', colors: ['#A84448', '#7A4684', '#47438C'] },
    { label: 'Relax', colors: ['#F69A67', '#DE6887', '#884F98'] },
  ]
  const modeNames = {
    interpolated_palette: 'Smooth',
    interpolated_palette_mirrored: 'Mirrored',
    segmented_palette: 'Bands',
    random_pixelated: 'Pixelated',
  }
  const limit = stopLimit(lamp)
  const modes = lamp.modes.filter(mode => Object.hasOwn(modeNames, mode))
  let mode = modes.includes(lamp.mode ?? '') ? lamp.mode :
    modes.includes('interpolated_palette') ? 'interpolated_palette' : modes[0]
  const shortPalette = colors => limit === 2 ? [colors[0], colors[2]] : [...colors]
  let gradient = lamp.points.length >= 2 || !lamp.color
  let points = lamp.points.length >= 2 && lamp.points.length <= limit
    ? [...lamp.points] : shortPalette(presets[0].colors)
  let solid = lamp.color ?? points[0]
  let index = 0
  let hex = gradient ? points[0] : solid

  $: valid = usableColor(hex)
  $: colors = gradient ? points : [solid]
  $: validDraft = valid && colors.every(usableColor)
  $: selection = gradient ? 'Color ' + (index + 1) : 'Solid color'

  function select(next) {
    index = next
    hex = gradient ? points[index] : solid
  }

  function edit(value) {
    hex = value.trim().toUpperCase()
    if (!usableColor(hex)) return
    if (gradient) points[index] = hex
    else solid = hex
  }

  function add() {
    if (points.length >= limit) return
    points = [...points, points[index]]
    select(points.length - 1)
  }
  function remove() {
    if (points.length <= 2) return
    points = points.filter((_, i) => i !== index)
    select(Math.min(index, points.length - 1))
  }
  function reverse() {
    points = [...points].reverse()
    select(points.length - 1 - index)
  }

  function apply() {
    if (!validDraft || $hueFixtures.pending) return
    const action = gradient ? { points, ...(mode ? { mode } : {}) } : { color: solid }
    void changeHueFixture(lamp, action)
  }
</script>

<fieldset disabled={$hueFixtures.pending}>
  <legend>Color preview</legend>
  <div class="switch" role="group" aria-label="Color type">
    <button type="button" aria-pressed={gradient} on:click={() => { gradient = true; select(index) }}>Gradient</button>
    <button type="button" aria-pressed={!gradient} on:click={() => { gradient = false; select(index) }}>Solid</button>
  </div>
  <div class="preview" class:single={!gradient} style:background={palettePaint(colors, gradient ? mode : null)}>
    {#if gradient}
      {#each points as color, i}
        <button type="button" class="stop" style:--stop={color} aria-pressed={i === index}
          aria-label={'Edit color ' + (i + 1) + ', ' + color} on:click={() => select(i)}>
          <span>{i + 1}</span>
        </button>
      {/each}
    {/if}
  </div>
  {#if gradient}
    <div class="operations">
      <div class="count" role="group" aria-label="Gradient colors">
        <button type="button" aria-label="Remove selected color" disabled={points.length <= 2} on:click={remove}><Minus size={17}/></button>
        <span>{points.length} / {limit}</span>
        <button type="button" aria-label="Add color" disabled={points.length >= limit} on:click={add}><Plus size={17}/></button>
      </div>
      <button class="reverse" type="button" on:click={reverse}><ArrowLeftRight size={16}/>Reverse</button>
    </div>
  {/if}
  <div class="precise">
    <span>{selection}</span>
    <label class="picker" style:--swatch={gradient ? points[index] : solid}>
      <Pipette size={17} aria-hidden="true" />
      <input type="color" aria-label={'Pick ' + selection.toLowerCase()} value={gradient ? points[index] : solid}
        on:input={event => edit(event.currentTarget.value)} />
    </label>
    <input type="text" class="hex" aria-label={selection + ' hex'} aria-invalid={!valid} value={hex}
      maxlength="7" spellcheck="false" autocomplete="off" on:input={event => edit(event.currentTarget.value)} />
  </div>
  {#if !valid}
    <p role="alert">{hex === '#000000' ? 'Choose a color or use Off for darkness.' : 'Enter # and six hex digits, like #FFC67A.'}</p>
  {/if}
  {#if gradient}
    {#if modes.length}
      <label class="mode">Blend
        <select bind:value={mode}>
          {#each modes as option}<option value={option}>{modeNames[option]}</option>{/each}
        </select>
      </label>
    {/if}
    <div class="presets" role="group" aria-label="Palette ideas">
      {#each presets as preset}
        <button type="button" on:click={() => { points = shortPalette(preset.colors); select(0) }}>
          <span style:background={palettePaint(shortPalette(preset.colors))}></span>{preset.label}
        </button>
      {/each}
    </div>
  {/if}
  <p>Colors are approximate. {lamp.on ? 'Brightness stays the same.' : 'Applying colors keeps the lamp off.'}</p>
  <div class="actions">
    <button type="button" on:click={close}>Cancel</button>
    <button type="button" class="apply" disabled={!validDraft} on:click={apply}>Apply {gradient ? 'gradient' : 'color'}</button>
  </div>
</fieldset>

<style>
  fieldset { min-width:0; padding:0; margin:14px 0 0; border:none; color:var(--hh-ink); font:14px/1.4 var(--hh-font); }
  legend { padding:0 0 10px; font-weight:650; font-size:16px; }
  button, input, select, .picker { min-height:44px; min-width:0; border:1px solid var(--hh-line); border-radius:11px; color:var(--hh-ink); background:var(--hh-control); padding:7px 10px; font:600 14px var(--hh-font); cursor:pointer; }
  button, .picker { display:inline-flex; align-items:center; justify-content:center; gap:6px; }
  button:disabled { opacity:.45; cursor:default; }
  button:focus-visible, input:focus-visible, .picker:focus-within, select:focus-visible { outline:3px solid var(--hh-focus); outline-offset:2px; }
  .switch, .operations, .count, .mode, .precise, .presets, .actions { display:flex; align-items:center; gap:8px; }
  .switch, .actions, .presets { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); }
  .switch button[aria-pressed="true"] { background:color-mix(in srgb, var(--hh-accent) 16%,var(--hh-control)); color:var(--hh-accent); border-color:var(--hh-accent); }
  .preview { min-height:68px; display:flex; align-items:center; justify-content:space-between; margin:12px 0 6px; border-radius:15px; box-shadow:inset 0 0 0 1px #ffffff25; }
  .single { min-height:54px; }
  .stop { flex:auto; background:none; border:none; padding:0; min-height:60px; }
  .stop span { display:grid; place-items:center; box-sizing:border-box; width:30px; height:30px; border-radius:50%; color:white; font-size:13px; font-variant-numeric:tabular-nums; background:#111a19a6; border:1px solid #ffffff99; }
  .stop[aria-pressed="true"] span { background:#101816; box-shadow:0 0 0 2px var(--stop),0 0 0 5px white,0 3px 14px #10171780; border-color:transparent; }
  .stop:focus-visible { outline:3px solid #111a19; outline-offset:-4px; }
  .operations, .mode, .precise { flex-wrap:wrap; justify-content:space-between; margin:10px 0; }
  .count { font-size:13px; font-variant-numeric:tabular-nums; gap:6px; }
  .count button { min-width:44px; }
  .precise span, .mode, p { color:var(--hh-muted); }
  .precise span { flex:1; min-width:50px; }
  .picker { flex:0 0 46px; position:relative; background:linear-gradient(#16181e77,#16181e77),var(--swatch); color:white; overflow:hidden; }
  .picker input { position:absolute; inset:0; opacity:0; width:100%; height:100%; padding:0; }
  .hex { width:102px; font:500 16px ui-monospace,monospace; text-transform:uppercase; cursor:text; }
  select { flex:0 1 156px; max-width:100%; font-size:16px; }
  .presets { margin-top:12px; grid-template-columns:repeat(3,minmax(0,1fr)); }
  .presets button { flex-direction:column; gap:5px; padding:7px 5px; font-size:13px; }
  .presets span { height:8px; border-radius:4px; width:100%; }
  p { font-size:13px; line-height:1.5; margin:12px 0; }
  p[role="alert"] { color:var(--hh-accent); }
  .actions { grid-template-columns:minmax(0,.75fr) minmax(0,1.35fr); }
  .apply { background:var(--hh-accent); color:var(--hh-canvas); }
</style>
