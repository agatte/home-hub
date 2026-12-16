<script>
  import Room from '$lib/components/QuietAtlasRoomControls.svelte'
  import Chip from '$lib/components/NowPlayingChip.svelte'
  import Player from '$lib/components/MusicPlayerOverlay.svelte'
  import { closeMusicPlayer, musicPlayerOpen, openMusicPlayer } from '$lib/stores/musicPlayer.js'
  import { connected, lights, lastChange, reset, resetMusic, sonos } from './simulation.js'

  const rooms = { bedroom: 'Bedroom', living: 'Living room', kitchen: 'Kitchen', plant: 'Plant' }
  let room = 'bedroom'
  let music = false
  $: if (!music || !$connected) closeMusicPlayer()
  let phone = true
  let generation = 0
  $: count = Object.values($lights).filter(light => light.on).length
</script>

<header>
  <strong>HomeHub <span> / Preview</span></strong>
  <b>Simulation</b>
</header>
<main inert={$musicPlayerOpen}>
  <div class="switch" role="group" aria-label="Preview section">
    <button aria-pressed={!music} on:click={() => music = false}>Lighting</button>
    <button aria-pressed={music} on:click={() => music = true}>Music</button>
  </div>
  <nav aria-label="Preview settings">
    {#if !music}
    <label>Room
      <select bind:value={room}>
        {#each Object.entries(rooms) as [id, name]}<option value={id}>{name}</option>{/each}
      </select>
    </label>
    {/if}
    <div role="group" aria-label="Panel width">
      <button aria-pressed={phone} on:click={() => phone = true}>Phone</button>
      <button aria-pressed={!phone} on:click={() => phone = false}>Wide</button>
    </div>
    <label><input type="checkbox" bind:checked={$connected}> Online</label>
    {#if music}
      <button on:click={resetMusic}>Reset music</button>
    {:else}
      <button on:click={() => { generation++; reset() }}>Reset lights</button>
    {/if}
  </nav>
  {#if music}
  <p class="note">Silent simulation · No speakers connected</p>
  <section class="panel music" class:phone>
    {#if $connected}
      <small>{$sonos.state === 'PLAYING' ? 'Playing' : 'Paused'} · Volume {$sonos.volume}</small>
      <button class="cover" aria-label="View playback controls" on:click={openMusicPlayer}>
        <img src={$sonos.art_url} alt="" />
      </button>
      <Chip />
    {:else}
      <h1>Speaker offline</h1>
      <p>Switch Online back on to resume the preview.</p>
    {/if}
  </section>
  {#if $connected}<p class="note">Select the artwork or track to open the player.</p>{/if}
  {:else}
  <p class="note">Simulated lights only. Changes stay in this tab.</p>
  <section class="panel" class:phone>
    <small>{count} of 6 lights on</small>
    <h1>{rooms[room]}</h1>
    {#key room + generation}
      <Room {room} id="demo" compact />
    {/key}
  </section>
  <p class="note" role="status">{$lastChange ? 'Last change · ' + $lastChange : 'Try dragging a light to adjust brightness.'}</p>
  {/if}
</main>
{#if music && $connected}<Player />{/if}

<style>
  :global(body) { font: 15px/1.5 system-ui, sans-serif; background: radial-gradient(ellipse at top, #192531, #090c12 75%); min-height:100vh; }
  header, nav, label, div { display:flex; align-items:center; gap:10px; }
  .switch { justify-content:center; margin-bottom:20px; }
  .music { flex-direction:column; align-items:center; display:flex; gap:18px; text-align:center; }
  .cover { border:none; padding:0; width:min(100%, 300px); overflow:hidden; }
  .cover img { display:block; width:100%; }
  .music :global(.now-playing-chip) { position:static; }
  /* Keep the real player's production navigation out of this standalone preview. */
  :global(#preview .music-page-link) { display:none; }
  :global(#preview .music-player-backdrop) { padding-top:64px; }
  :global(#preview .music-player) { max-height:calc(100dvh - 96px); }
  header b { position:relative; z-index:2001; pointer-events:none; }
  header { justify-content:space-between; padding:18px 5%; border-bottom:1px solid #ffffff18; font-size:18px; }
  span, .note { color:#abb8ca; font-weight:400; }
  b, small { font-size:12px; letter-spacing:.1em; text-transform:uppercase; color:#f6c88c; }
  b { background:#f6c88c14; padding:5px 12px; border-radius:20px; }
  main { padding:32px 12px; }
  nav { flex-wrap:wrap; justify-content:center; gap:16px; }
  button, select { font:inherit; color:inherit; cursor:pointer; padding:9px 12px; border-radius:10px; background:#17202b; border:1px solid #ffffff30; }
  button[aria-pressed=true] { background:#d5f4ee; color:#0a3331; }
  input { width:18px; height:18px; accent-color:#9de2d6; }
  .panel { --gold:#f6c88c; --ink:#f4f1eb; --muted:#b4bfce; --line:#ffffff26; --stage:#1b2531; --deep:#10151e;
    margin:24px auto; max-width:920px; border-radius:24px; border:1px solid var(--line); padding:20px;
    background:linear-gradient(140deg,var(--stage),var(--deep)); box-shadow:0 20px 50px #0003; }
  .phone { max-width:390px; }
  h1 { margin:4px 0 20px; font-size:30px; letter-spacing:-.04em; }
  .note { text-align:center; margin:16px 0; font-size:14px; }
</style>
