<script>
  import { LampDesk, RefreshCw } from 'lucide-svelte'
  import { hueFixtures, refreshHueFixtures, changeHueFixture } from '$lib/stores/hueFixtures.js'
  import { stopLimit } from '$lib/quietAtlas/gradientLights.js'

  /** @type {'bedroom'|'control'|'settings'} */
  export let place = 'control'

  $: settings = place === 'settings'
  $: lamp = $hueFixtures.lamp
  $: target = settings ? lamp ?? $hueFixtures.recovery : null
  $: ready = $hueFixtures.phase === 'ready'
  $: candidates = $hueFixtures.fixtures.filter(f => !f.role && f.eligible && stopLimit(f) >= 2)
    .sort((a,b) => Number(b.name === 'Bedroom Gradient') - Number(a.name === 'Bedroom Gradient'))
  $: unsupported = $hueFixtures.fixtures.filter(f => !f.role && !candidates.includes(f))
  $: feedback = $hueFixtures.note
  let confirming = ''
  $: if (target?.token !== confirming || $hueFixtures.pending) confirming = ''
  function displayName(fixture, inventory) {
    return inventory.some(other => other !== fixture && other.name === fixture.name)
      ? fixture.name + ' · Hue light ' + fixture.id : fixture.name
  }
</script>

{#if $hueFixtures.phase === 'denied'}
  {#if settings || place === 'control'}
    <p class="notice" role="status">Hue discovery requires owner access at home. Check More to unlock.</p>
  {/if}
{:else if place === 'control' && lamp && !$hueFixtures.missing && feedback}
  <p class="notice" role="status">{feedback} <a href="/quiet-atlas/lighting/bedroom">Open Bedroom controls →</a></p>
{:else if $hueFixtures.phase !== 'inactive' && (settings || $hueFixtures.missing || (!lamp && (candidates.length || feedback || (place === 'control' && unsupported.length))))}
  <section class="discovery" aria-label="Hue discovery" aria-busy={$hueFixtures.pending}>
    <div class="heading">
      <LampDesk size={22} strokeWidth={1.6} aria-hidden="true" />
      <div>
        <h3>{settings ? 'Hue lights' : $hueFixtures.missing ? 'Bedroom Gradient is missing' : candidates.length ? 'Gradient lighting' : 'Hue lights'}</h3>
        {#if ready && settings}<small>Verified HTTPS to Hue Bridge</small>{/if}
      </div>
      <button type="button" aria-label="Refresh Hue devices" disabled={$hueFixtures.pending || $hueFixtures.phase === 'checking'} on:click={() => refreshHueFixtures()}>
        <RefreshCw size={17} aria-hidden="true" />
      </button>
    </div>
    {#if ready || target}
      {#if lamp || target}
        {#if $hueFixtures.missing}
          <p>The linked lamp didn’t appear on the bridge. Check its connection or unlink it before choosing a replacement.</p>
        {/if}
        {#if target}
          <div class="device">
            <div>
              <strong>Bedroom Gradient</strong>
              {#if lamp}
                <small>{lamp.name === 'Bedroom Gradient' ? '' : lamp.name + ' · '}{!lamp.reachable ? 'Unavailable' : !lamp.eligible ? 'Gradient unsupported' : lamp.on === null ? 'Power unknown' : lamp.on ? 'On' : 'Off'}</small>
              {:else}
                <small>Linked in HomeHub · Bridge unavailable</small>
              {/if}
            </div>
            {#if !confirming}
              <button type="button" disabled={$hueFixtures.pending} on:click={() => confirming = target.token}>Unlink</button>
            {/if}
          </div>
          {#if confirming}
            <p>Remove this lamp from Bedroom controls? HomeHub will stop managing it. Unlinking leaves the Hue pairing and light settings alone.</p>
            <div class="actions">
              <button type="button" on:click={() => confirming = ''}>Cancel</button>
              <button class="primary" type="button" on:click={() => changeHueFixture(target, { enabled: false })}>Confirm unlink</button>
            </div>
          {:else if ready && !$hueFixtures.missing}
            <a href="/quiet-atlas/lighting/bedroom">Open Bedroom controls →</a>
          {/if}
        {:else}
          <a href="/quiet-atlas/settings?section=overview">Manage Hue lights →</a>
        {/if}
      {:else if candidates.length}
        <p>Choose the lamp on the projector cabinet. Linking adds Bedroom controls without changing the light.</p>
      {:else if !$hueFixtures.fixtures.length}
        <p>No new lights found. Lights paired in Hue will appear here automatically.</p>
      {/if}
      {#if settings || !lamp}
        {#each candidates as f (f.token)}
          <div class="device">
            <div>
              <strong>{displayName(f, $hueFixtures.fixtures)}</strong>
              <small>{!f.reachable ? 'Offline' : 'Gradient · up to ' + stopLimit(f) + ' colors'}{f.reachable && f.on !== null ? f.on ? ' · On' : ' · Off' : ''}</small>
            </div>
            {#if !lamp}
              <button type="button" class="primary" disabled={!f.reachable || $hueFixtures.pending}
                aria-label={'Add ' + displayName(f, $hueFixtures.fixtures) + ' to Bedroom'} on:click={() => changeHueFixture(f, { enabled: true })}>Add to Bedroom</button>
            {/if}
          </div>
        {/each}
      {/if}
      {#if settings || place === 'control'}
        {#each unsupported as f (f.token)}
          <div class="device"><strong>{f.name}</strong><small>{!f.reachable ? 'Offline' : lamp && f.max_points >= 2 ? 'Not linked' : 'No supported gradient controls'}</small></div>
        {/each}
      {/if}
    {/if}
    {#if feedback}<p role="status">{feedback}</p>
    {:else if $hueFixtures.phase === 'checking'}<p role="status">Checking paired lights…</p>{/if}
  </section>
{/if}

<style>
  .notice, .discovery { color:var(--hh-muted); font: 14px/1.5 var(--hh-font); margin:12px 0; overflow-wrap:anywhere; }
  .discovery { padding:clamp(12px,2vw,18px); border:1px solid var(--hh-line); background:var(--hh-card-background); border-radius:var(--hh-radius-card); }
  .heading, .device, .actions { display:flex; align-items:center; gap:8px 12px; }
  .heading { color:var(--hh-accent); }
  .heading div { flex:1; }
  .device, .actions { flex-wrap:wrap; justify-content:space-between; }
  .device { padding-top:10px; border-top:1px solid var(--hh-line); margin-top:10px; }
  div { min-width:0; }
  h3, strong { color:var(--hh-ink); font: 650 16px/1.35 var(--hh-font); margin:0; }
  small { display:block; color:var(--hh-muted); font-size:13px; }
  button, a { min-height:44px; display:inline-flex; justify-content:center; align-items:center; color:var(--hh-accent); font:600 14px var(--hh-font); cursor:pointer; }
  button { min-width:44px; padding:8px 12px; background:var(--hh-control); border:1px solid var(--hh-line); border-radius:12px; }
  button.primary { background:var(--hh-accent); color:var(--hh-canvas); }
  button:disabled { opacity:.56; cursor:default; }
  button:focus-visible, a:focus-visible { outline:2px solid var(--hh-focus); outline-offset:3px; }
  p { margin:8px 0; }
</style>
