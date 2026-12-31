<script>
  import { roomColorBackground } from '$lib/quietAtlas/homeRoomLightSummary.js'
  import { connected, deviceStatus } from '$lib/stores/connection.js'
  import { automation, houseStateLabel, activityLabel, automationSourceLabel } from '$lib/stores/automation.js'
  import { selectQuickScenes } from '$lib/quietAtlas/lightingModel.js'
  import { sceneBackgroundForId } from '$lib/quietAtlas/sceneCards.js'
  import HueDiscovery from './HueDiscovery.svelte'
  import { bedroomGradient, refreshHueFixtures } from '$lib/stores/hueFixtures.js'

  /** @type {Array<Record<string, any>>} */
  export let sceneList = []
  export let functional = false
  /** @type {ReturnType<import('$lib/quietAtlas/lightingModel.js').buildLightingOverview>} */
  export let groups = []
  /** The same accepted REST snapshot used to construct the room status labels. */
  /** @type {Record<string, import('$lib/quietAtlas/lightingModel.js').Fixture>} */
  export let snapshotFixtures = {}
  /** @type {'disconnected'|'unverified'|'recent-read'|'stale-read'} */
  export let snapshotStatus = 'unverified'
  /** @type {() => void} */
  export let onRefreshLights = () => {}
  /** @type {string[]} Explicitly selected IDs; no favorites are persisted here. */
  export let favoriteSceneIds = []
  /** @type {boolean} */
  export let sceneLoading = false
  /** @type {string} */
  export let sceneError = ''
  export let sceneBrowserOpen = false
  /** @type {(id: string) => void} Parent owns safe navigation/sheet. */
  export let onOpenGroup = () => {}
  /** @type {() => void} Parent owns scene browser navigation. */
  export let onBrowseScenes = () => {}
  /** @type {(sceneId: string) => void} Parent owns existing authorized actuation. */
  export let onOpenScene = () => {}

  $: gradient = functional && $bedroomGradient !== 'unverified' ? $bedroomGradient : null
  $: showRoomColor = $connected && $deviceStatus.hue && snapshotStatus === 'recent-read'
  $: roomBackgrounds = Object.fromEntries(groups.map(group => [group.id,
    group.id === 'bedroom' && gradient
      ? roomColorBackground(group.fixtureIds, { ...snapshotFixtures, [gradient.light_id]: gradient }, showRoomColor)
      : roomColorBackground(group.fixtureIds, snapshotFixtures, showRoomColor && group.status !== 'unknown')]))
  $: quickScenes = selectQuickScenes(sceneList, favoriteSceneIds)
  $: house = houseStateLabel($automation.house_state) || 'State unavailable'
  $: activity = activityLabel($automation.activity)
  $: owner = $connected ? automationSourceLabel($automation) : 'Source unverified'
  $: dnd = $automation.dnd?.enabled === true

  const stateText = { stale: 'Connection lost', on: 'On', off: 'Off', mixed: 'Mixed', partial: 'Partially available', offline: 'Offline', unknown: 'Unavailable' }
</script>

<section id="control" class="quiet-atlas" aria-label="Home and lighting overview">
  <div class="context">
    <div class="eyebrow">HOMEHUB · {$connected ? 'CONNECTED' : 'NOT CONNECTED'}</div>
    <h1>{house}</h1>
    {#if activity}<p class="activity">{activity}</p>{/if}
    <p class="provenance">{owner}{dnd ? ' · Do Not Disturb' : ''}</p>
    {#if snapshotStatus === 'disconnected'}
      <p class="connection-warning" role="status">Disconnected. Showing the last known light status; controls are unavailable.</p>
    {:else if snapshotStatus === 'unverified'}
      <p class="connection-warning" role="status">Waiting for updated light status.</p>
    {:else if snapshotStatus === 'stale-read'}
      <p class="connection-warning" role="status">Light status may be out of date. Refresh to check.</p>
    {:else if !functional}
      <p class="snapshot-note" role="status">Preview only. Lighting controls are unavailable.</p>
    {/if}
  </div>

  <button type="button" class="mobile-presets-shortcut" on:click={onBrowseScenes}>
    <span><strong>Browse presets</strong><small>{functional ? 'Choose and apply a scene' : 'Review scenes · no activation'}</small></span>
    <span aria-hidden="true">↗</span>
  </button>

  <div class="section-heading">
    <div>
      <div class="eyebrow">YOUR APARTMENT</div>
      <h2>Lighting</h2>
    </div>
    <button type="button" class="refresh-lights" on:click={() => { onRefreshLights(); if (functional) refreshHueFixtures() }} aria-label="Refresh light status">Refresh status</button>
  </div>

  {#if functional}<HueDiscovery />{/if}
  <div class="groups">
    {#each groups as group (group.id)}
      <button
        type="button"
        class="group"
        class:room-colored={!!roomBackgrounds[group.id]}
        style:background={roomBackgrounds[group.id] || null}
        on:click={() => onOpenGroup(group.id)}
        aria-label={`Open ${group.label} lighting controls: ${stateText[group.status]}`}
      >
        <span class="group-top"><span class="group-name">{group.label}</span><span class="chevron" aria-hidden="true">↗</span></span>
        {#if group.id === 'bedroom' && gradient}<small>Bedroom Gradient</small>{/if}
        <span class="group-status" class:available={group.status === 'on'}>
          <span class="status-dot" aria-hidden="true"></span>
          {stateText[group.status]}
          {#if snapshotStatus === 'recent-read' && group.status !== 'unknown' && group.status !== 'offline' && group.status !== 'partial'}
            <span class="count">· {group.onCount}/{group.total} on</span>
          {/if}
        </span>
      </button>
    {/each}
  </div>

  <div class="section-heading presets-heading">
    <div>
      <div class="eyebrow">SET THE ATMOSPHERE</div>
      <h2>{favoriteSceneIds.length ? 'Favorite scenes' : 'Quick scenes'}</h2>
    </div>
    <button type="button" class="browse" on:click={onBrowseScenes}>All presets ↗</button>
  </div>
  {#if sceneLoading}
    <p class="empty" role="status">Loading scene names…</p>
  {:else if sceneError}
    {#if !sceneBrowserOpen}<p class="empty" role="alert">{sceneError} Use All presets to retry.</p>{/if}
  {:else if quickScenes.length}
    <div class="scene-row">
      {#each quickScenes as scene (scene.id)}
        <button type="button" class="scene" style:background={sceneBackgroundForId(sceneList, scene.id) || null} on:click={() => onOpenScene(scene.id)}>
          <span>{scene.name}</span><span class="scene-kind">{scene.source === 'custom' ? 'Custom' : scene.source === 'bridge' ? 'Hue scene' : 'Curated'}</span>
        </button>
      {/each}
    </div>
  {:else}
    <p class="empty">No quick scenes are available. Open All presets to browse available scenes.</p>
  {/if}
</section>

<style>
  .quiet-atlas { color: var(--hh-ink, #f1eee7); font-family: var(--hh-font, system-ui); width: 100%; max-width: 100%; }
  .mobile-presets-shortcut { display:none; }
  #control { scroll-margin-top: 20px; }
  .context { background: radial-gradient(ellipse at 88% 10%, rgba(173,146,101,.13), transparent 54%), var(--hh-panel-deep, #141c19); border: 1px solid var(--hh-line, #425449); border-radius: 24px; padding: 26px 24px; }
  .eyebrow { color: #9fb3a1; font-size: 11px; font-weight: 700; letter-spacing: .14em; }
  h1, h2, p { margin: 0; }
  h1 { font-family: Georgia, serif; font-weight: 400; font-size: clamp(34px, 7vw, 54px); line-height: 1.1; margin-top: 14px; }
  .activity { margin-top: 7px; color: #e3c6a3; font-size: 18px; }
  .provenance { color: #b8c6bb; font-size: 13px; margin-top: 16px; }
  .connection-warning { color: #f0d3a0; border-top: 1px solid #776241; margin-top: 16px; padding-top: 12px; font-size: 12px; line-height: 1.5; }
  .snapshot-note { color: #b7d0b4; margin-top: 16px; font-size: 12px; }
  .refresh-lights { flex: 0 0 auto; font-size: 12px; min-height: 44px; padding: 8px 11px; color: #c9e2c0; background: #203328; border: 1px solid #647d68; border-radius: 10px; }
  .section-heading { display: flex; align-items: flex-end; justify-content: space-between; gap: 10px; margin: 28px 0 14px; }
  h2 { font-family: Georgia, serif; font-size: 29px; font-weight: 400; margin-top: 5px; }
  .groups { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  button { cursor: pointer; font: inherit; }
  button:focus-visible { outline: 3px solid #d2ebbe; outline-offset: 3px; }
  .group { min-width: 0; min-height: 111px; border: 1px solid #425449; border-radius: 18px; padding: 18px; color: #f0f2e9; text-align: left; background: var(--hh-card-background, linear-gradient(145deg,#1c2522,#141c19)); display: flex; flex-direction: column; justify-content: space-between; transition: border-color .15s ease, background .15s ease; }
  .group.room-colored {border-color:rgba(238,241,245,.28);}
  .group.room-colored .group-status,.group.room-colored .count,.group.room-colored .chevron {color:#e5e7eb;}
  .group:hover { border-color: #9dbb9d; }
  .group-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
  .group-name { font-weight: 600; font-size: 16px; overflow-wrap: anywhere; }
  .chevron { color: #b8c6bb; }
  .group-status { font-size: 12px; color: #d4c19f; display: flex; gap: 5px; align-items: center; flex-wrap: wrap; }
  .group-status.available { color: #c6e1b7; }
  .status-dot { height: 6px; width: 6px; border-radius: 100%; background: currentColor; }
  .count { color: #afc2b7; }
  .presets-heading { margin-top: 30px; }
  .browse { background: transparent; color: var(--hh-accent, #e4c99e); border: none; text-decoration: underline; padding: 10px 0; min-height: 44px; font-size: 13px; }
  .scene-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .scene { color: #edece4; text-align: left; background: var(--hh-card-background, #1c2522); border: 1px solid var(--hh-line, #425449); border-radius: var(--hh-radius-card, 14px); min-height: 76px; padding: 14px 15px; display: flex; flex-direction: column; gap: 8px; justify-content: space-between; }
  .scene-kind { font-size: 11px; color: #e1e2dd; }
  .empty { border: 1px dashed #526057; border-radius: 12px; color: #bac9ba; font-size: 13px; padding: 18px; }
  @media(min-width: 900px) { .groups { grid-template-columns: repeat(4, minmax(0, 1fr)); } .scene-row { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  @media(max-width: 350px) { .context { padding: 16px 14px; } .group { padding: 12px; } .group-name { font-size: 14px; } }
  @media(max-width: 760px) {
    .context { padding: 16px 16px; border-radius: 20px; }
    h1 { margin-top: 8px; font-size: clamp(32px, 8vw, 42px); }
    .activity { margin-top: 5px; font-size: 16px; }
    .provenance { margin-top: 9px; }
    .connection-warning { margin-top: 10px; padding-top: 8px; }
    .snapshot-note { margin-top: 8px; }
    .section-heading { margin: 18px 0 8px; }
    .presets-heading { margin-top: 18px; }
    .group { min-height: 94px; padding: 14px; }
    .group-name { font-size: 15px; }
  }
  /* A phone-native Control layout: room selection first, full-width tappable rows.
     These are read-only detail destinations, not broadcast light switches. */
  @media(max-width:700px) {
    .quiet-atlas { min-width:0; }
    .context { padding:14px 15px; border-radius:16px; }
    .mobile-presets-shortcut { box-sizing:border-box; display:flex; align-items:center; justify-content:space-between; gap:12px; width:100%; min-height:64px; text-align:left; padding:12px 16px; margin:14px 0 3px; border:1px solid #6a775d; border-radius:14px; background:var(--hh-card-background,#1c2522); color:var(--hh-accent,#e4c99e); }
    .mobile-presets-shortcut>span:first-child { display:flex; flex-direction:column; gap:5px; min-width:0; }
    .mobile-presets-shortcut strong { font-size:16px; }
    .mobile-presets-shortcut small { color:#d1cfb8; font-size:12px; }
    .mobile-presets-shortcut>span:last-child { font-size:22px; }
    .context h1 { font-size:26px; margin-top:7px; }
    .context .activity { font-size:14px; }
    .context .provenance { font-size:12px; line-height:1.5; }
    .section-heading { align-items:center; margin:19px 0 11px; }
    .section-heading h2 { font-size:27px; line-height:1.18; }
    .groups,.scene-row { grid-template-columns:minmax(0,1fr); gap:9px; }
    .group { box-sizing:border-box; min-height:76px; padding:12px 16px; border-radius:14px; gap:9px; }
    .group-name { font-size:16px; line-height:1.25; }
    .group-status { font-size:13px; line-height:1.3; }
    .count { font-size:12px; }
    .scene { box-sizing:border-box; min-height:68px; padding:12px 16px; display:flex; flex-direction:row; align-items:center; gap:12px; overflow-wrap:anywhere; }
    .scene>span:first-child { font-size:15px; min-width:0; }
    .scene-kind { font-size:12px; flex:0 0 auto; }
    .browse,.refresh-lights { min-height:44px; }
    .empty,.snapshot-note,.connection-warning { line-height:1.55; }
  }
  @media(prefers-reduced-motion: reduce) { .group { transition: none; } }
</style>
