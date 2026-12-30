<script>
  import { onMount } from 'svelte'
  import { Play, ArrowRight, Pause, SkipForward } from 'lucide-svelte'
  import { guestActionMessage } from '$lib/stores/guest.js'
  import GuestFilm from '$lib/components/GuestFilm.svelte'

  const seenKey = 'homehub.guest.welcome.v1'
  const art = '/guest/welcome/'
  const notes = [
    'Make yourself at home. Check the bar menu for drinks.',
    'Bathroom is past the kitchen on the left.',
    'Lights and music change with the room — that’s normal.',
    'Cheers — let’s get fucked up.',
  ]
  const choices = ['sunset', 'aurora', 'neon']
  let returning = false
  let checked = false
  let unavailable = false
  let busy = false
  let message = ''
  let cooling = false
  let film = false
  let sceneNames = new Map()
  /** @type {import('$lib/stores/guest.js').GuestSonos | null} */
  let sonos = null
  let generation = 0
  let visibilityVersion = 0
  /** @type {ReturnType<typeof setTimeout>} */
  let cooldown
  $: playing = sonos?.state === 'PLAYING'
  $: connected = ['PLAYING', 'PAUSED_PLAYBACK', 'PAUSED', 'STOPPED'].includes(sonos?.state ?? '')
  $: track = (playing || sonos?.state?.startsWith('PAUSED')) && (sonos?.track || sonos?.artist)

  function forgetView() {
    generation++
    sonos = null
    sceneNames = new Map()
    busy = film = false
    message = ''
  }

  async function request(path, options = {}) {
    const response = await fetch('/api/guest/' + path, { cache: 'no-store', ...options })
    if (!response.ok) throw response
    return response.json()
  }

  async function loadScenes(epoch) {
    try {
      const { scenes } = await request('scenes')
      if (epoch === generation) sceneNames = new Map(scenes.map(s => [s.name, s.display_name]))
    } catch (error) {
      if (epoch === generation && error instanceof Response && [401, 403].includes(error.status)) {
        forgetView()
        unavailable = true
      }
    }
  }

  onMount(() => {
    let alive = true
    /** @type {ReturnType<typeof setTimeout>} */
    let timer
    async function check() {
      const epoch = generation
      const version = visibilityVersion
      const controller = new AbortController()
      const timeout = setTimeout(() => controller.abort(), 5000)
      try {
        const state = await request('state', { signal: controller.signal })
        if (!alive || epoch !== generation) return
        if (state?.status !== 'ok' || typeof state.sonos?.state !== 'string') throw new Error()
        if (!checked) {
          checked = true
          try {
            returning = localStorage.getItem(seenKey) === '1'
            if (!returning) localStorage.setItem(seenKey, '1')
          } catch { /* Storage is optional. Keep the welcome accessible. */ }
        }
        if (!sonos && returning) void loadScenes(epoch)
        sonos = state.sonos
        unavailable = false
      } catch {
        if (alive && epoch === generation) {
          forgetView()
          unavailable = true
        }
      } finally {
        clearTimeout(timeout)
        if (alive && !document.hidden && version === visibilityVersion) timer = setTimeout(check, 2000)
      }
    }
    function visibility() {
      visibilityVersion++
      clearTimeout(timer)
      forgetView()
      if (!document.hidden) void check()
    }
    document.addEventListener('visibilitychange', visibility)
    if (!document.hidden) void check()
    return () => {
      alive = false
      forgetView()
      clearTimeout(timer)
      clearTimeout(cooldown)
      document.removeEventListener('visibilitychange', visibility)
    }
  })

  async function apply(action, scene = false) {
    if (!sonos || busy || (scene && (cooling || !choices.includes(action) || !sceneNames.has(action)))) return
    const epoch = generation
    busy = true
    message = ''
    try {
      const result = await request((scene ? 'scene/' : 'sonos/') + action, { method: 'POST' })
      if (generation !== epoch) return
      if (scene) {
        if (result?.status !== 'ok' && result?.status !== 'partial') throw new Error()
        message = guestActionMessage('Lights set to ' + sceneNames.get(action), result)
        cooling = true
        cooldown = setTimeout(() => cooling = false, (result.cooldown_seconds ?? 15) * 1000)
        try {
          if (result.hold_applied === false) sessionStorage.removeItem('guest-vibe-tuning-v1')
          else sessionStorage.setItem('guest-vibe-tuning-v1', JSON.stringify({ activeScene: action }))
        } catch { /* Optional tuning view. */ }
      }
    } catch (error) {
      if (generation !== epoch) return
      if (error instanceof Response && [401, 403].includes(error.status)) {
        forgetView()
        unavailable = true
      } else {
        message = error instanceof Response && error.status === 429 ? 'Give it a moment before trying again.' : 'Couldn’t confirm that change.'
      }
    } finally {
      if (generation === epoch) busy = false
    }
  }
</script>

<svelte:head><title>Guest guide — HomeHub</title></svelte:head>

{#if !sonos}
  <p role="status">{unavailable ? 'Guest access unavailable. Check your connection or ask your host for a new invitation.' : 'Checking guest access…'}</p>
{:else}
  <main class="arrival" class:returning>
    <p class="label">{returning ? "Welcome back" : "Make yourself at home"}</p>
    {#if returning}
      <h1>Set the <em>mood.</em></h1>
    {:else}
      <h1>In good<br /><em>company.</em></h1>
      <button class="window" on:click={() => film = true}>
        <span><Play size={15} /> Play welcome · 15 sec</span>
      </button>
      <a class="primary" href="/guest/vibe">Skip to lights &amp; music <ArrowRight size={18} /></a>
    {/if}

    <section aria-label="Music">
      <p class="label">{playing ? 'Now playing' : 'Music'}</p>
      <div class="track">
        {#if track && sonos?.has_art}
          <img src={'/api/guest/art?track=' + encodeURIComponent(sonos.track || '')} alt="Album artwork" />
        {:else}
          <div class="sleeve"></div>
        {/if}
        <div>
          <strong>{track ? sonos?.track || 'Track information unavailable' : !connected ? 'Music status unavailable' : playing ? 'Music is playing' : 'Nothing playing right now'}</strong>
          {#if track && sonos?.artist}<p>{sonos.artist}</p>{:else if playing && !track}<p>Track information unavailable.</p>{/if}
          {#if returning && connected}
            <div class="transport">
              <button disabled={busy} aria-label={playing ? 'Pause' : 'Play'} on:click={() => apply(playing ? 'pause' : 'play')}>
                {#if playing}<Pause size={19} />{:else}<Play size={19} />{/if}
              </button>
              <button disabled={busy} aria-label="Next track" on:click={() => apply('next')}><SkipForward size={19} /></button>
            </div>
          {/if}
        </div>
      </div>
    </section>

    {#if returning}
      {#if sceneNames.size}
        <section aria-label="Lights">
          <h2>Lights</h2>
          <div class="scenes">
            {#each choices as name}
              {#if sceneNames.has(name)}
                <button disabled={busy || cooling} on:click={() => apply(name, true)}>
                  <span style:background-image={'url(' + art + name + '.svg)'}></span>{sceneNames.get(name)}
                </button>
              {/if}
            {/each}
          </div>
        </section>
      {/if}
      <p role="status">{message}</p>
      <button class="replay" on:click={() => film = true}><Play size={18} /> Play welcome · 15 sec</button>
      <a class="primary" href="/guest/vibe">All lights &amp; music <ArrowRight size={18} /></a>
    {/if}

    <section class="notes">
      <h2>House notes</h2>
      <ul>{#each notes as note}<li>{note}</li>{/each}</ul>
    </section>
    <div class="links">
      <a href="/guest/wifi">Connect to Wi-Fi</a>
      <a class="bar-link" href="/guest/bar">The bar <ArrowRight size={15} /></a>
      <a href="/guest/plants">The plants</a>
      <a href="/guest/vibe">Music &amp; atmosphere</a>
    </div>
    {#if film}<GuestFilm close={() => film = false} />{/if}
  </main>
{/if}

<style>
  :global(.guest-shell:has(main.arrival:not(.returning))) {
    --guest-canvas:#fcf0dc; --guest-ink:#3e2520; --guest-gold:#943b27; --guest-muted:#774332;
    background:var(--guest-canvas);
  }
  :global(.guest-shell:has(main.arrival.returning)) {
    --guest-canvas:#231521; --guest-ink:#ffefd9; --guest-gold:#ffc790; --guest-muted:#e8c4bc;
    background:radial-gradient(ellipse at 85% 0,#602335,transparent 52%),var(--guest-canvas);
  }
  :global(.guest-shell:has(.arrival) .guest-nav) {--guest-muted:#e7ded5;--guest-gold:#ffdaaf;background:#30222a}
  main {max-width:480px;margin:auto;color:var(--guest-ink);display:grid;gap:18px}
  p,h1,h2,ul {margin:0}
  h1,h2,strong {font-family:Georgia,serif;font-weight:400}
  h1 {font-size:clamp(52px,14vw,76px);line-height:.92;letter-spacing:-.055em;margin:-6px 0 4px}
  h1 em,.label {color:var(--guest-gold)}
  .returning h1 {font-style:italic;font-size:clamp(38px,12vw,68px)}
  .label {font-size:11px;letter-spacing:.15em;text-transform:uppercase;font-weight:750}
  button,a,.window span {min-height:44px;display:flex;align-items:center;justify-content:center;gap:8px;
    color:inherit;font:inherit;font-size:14px;font-weight:650;border:0;text-decoration:none;cursor:pointer;background:none}
  button:disabled {opacity:.6;cursor:default}
  .window {width:100%;padding:14px;aspect-ratio:360/230;background:#903c29 url('/guest/welcome/table.svg') center/cover;
    align-items:end;justify-content:start;border-radius:50% 50% 18px 18px / 32% 32% 18px 18px}
  .window span,.transport button {border-radius:40px;background:#fff2da;color:#472224;padding:0 16px}
  .primary {border-radius:14px;color:var(--guest-canvas);background:var(--guest-gold);min-height:52px}
  .track {display:flex;gap:18px;align-items:center;margin-top:10px;overflow-wrap:anywhere}
  .track p {margin-top:5px;color:var(--guest-muted);font-size:14px}
  strong {font-size:22px;line-height:1.1}
  img,.sleeve {width:23%;aspect-ratio:1;object-fit:cover;border-radius:8px;flex:none}
  .sleeve {background:#903c29 url('/guest/welcome/record.svg') left center/cover}
  .returning :is(img,.sleeve) {width:38%}
  .transport {display:flex;gap:10px;margin-top:10px}
  .transport button {width:44px;padding:0}
  .scenes {display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-top:10px}
  .scenes button,.replay,.notes {border:1px solid #ac856464;border-radius:14px;background:#ffffff0d}
  .scenes button {flex-direction:column;padding:6px 6px 12px;font-size:13px}
  .scenes span {width:100%;aspect-ratio:2;background:linear-gradient(30deg,#874144,#dd9063) center/cover;border-radius:9px}
  .notes {padding:18px;line-height:1.6}
  ul {padding-left:18px;font-size:14px}
  .links {display:grid;grid-template-columns:1fr 1fr}
  .links .bar-link {color:var(--guest-gold);font-weight:750}
  .links a {text-decoration:underline;text-underline-offset:4px}
  [role=status]:empty {display:none}
</style>
