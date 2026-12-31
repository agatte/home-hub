<script>
  import { createEventDispatcher, onMount, tick } from 'svelte'
  import { ApartmentMotionPlayer } from '$lib/quietAtlas/apartmentMotionPlayer.js'
  import { MOTION_URL, MotionAccessError, motionFetch, validCatalog } from '$lib/quietAtlas/apartmentMotionAssets.js'
  import { ownerLockChannelName, ownerLockEvent } from '$lib/quietAtlas/ownerLockEvents.js'

  export let ready = false
  export let previewing = false
  const dispatch = createEventDispatcher()
  let room, canvas, fireCanvas, exit
  let player = null

  export async function startPreview() {
    if (!ready || !player || previewing) return
    previewing = true
    player.beginPreview()
    await tick()
    room.scrollIntoView({ block: 'start' })
    exit?.focus({ preventScroll: true })
  }

  function stopPreview() {
    if (!previewing) return
    previewing = false
    player?.stopPreview()
    dispatch('previewend')
  }

  onMount(() => {
    const smaller = matchMedia('(max-width: 700px)')
    const reduced = matchMedia('(prefers-reduced-motion: reduce)')
    const surface = room.closest('main')
    if (!surface) return
    let closed = false
    let session = 0
    let request = null
    let poll = null
    let version = ''
    let channel = null
    let eligible = true
    let retries = 0

    function clear() {
      session += 1
      request?.abort()
      request = null
      clearTimeout(poll)
      poll = null
      player?.close()
      player = null
      version = ''
      ready = false
      previewing = false
    }

    function lock() {
      eligible = false
      clear()
    }

    function lost(error) {
      clear()
      if (error instanceof MotionAccessError) {
        eligible = false
        return
      }
      if (closed || !eligible || document.visibilityState !== 'visible') return
      const delay = Math.min(30000, 1000 * (2 ** Math.min(retries++, 5)))
      poll = setTimeout(refresh, delay)
    }

    async function refresh() {
      if (closed || !eligible || request || document.visibilityState !== 'visible') return
      const controller = new AbortController()
      request = controller
      const revision = session
      const timer = setTimeout(() => controller.abort(), 4000)
      try {
        const status = await (await motionFetch(MOTION_URL, controller.signal)).json()
        if (closed || revision !== session) return
        if (controller.signal.aborted) throw new Error('Apartment status timed out')
        if (!/^[0-9a-f]{64}$/.test(status?.version) || !Number.isSafeInteger(status?.now)) {
          throw new Error('Invalid motion status')
        }
        if (version !== status.version || !player) {
          player?.close()
          player = null
          previewing = false
          ready = false
          const path = MOTION_URL + '/' + status.version
          const catalog = await (await motionFetch(path + '/catalog', controller.signal)).json()
          if (closed || revision !== session) return
          if (controller.signal.aborted) throw new Error('Apartment package timed out')
          if (!validCatalog(catalog)) throw new Error('Invalid apartment catalog')
          const device = smaller.matches ? 'phone' : 'desktop'
          player = new ApartmentMotionPlayer(room, canvas, fireCanvas, surface, device, path,
            catalog[device], () => {
              if (!closed && revision === session) {
                if (!ready) retries = 0
                ready = true
              }
            }, lost)
          if (catalog.panorama === true) player.enableLighting(path)
          version = status.version
          player.setReduced(reduced.matches)
          player.schedule()
        }
        player.observe(status.power, status.now, status.scene, status.restMode)
        poll = setTimeout(refresh, 1500)
      } catch (error) {
        if (!closed && revision === session) lost(error)
      } finally {
        clearTimeout(timer)
        if (request === controller) request = null
      }
    }

    function recheck() {
      clear()
      eligible = true
      retries = 0
      refresh()
    }

    function visibility() {
      if (document.visibilityState === 'visible') recheck()
      else clear()
    }

    function reduction() {
      player?.setReduced(reduced.matches)
    }

    try {
      channel = new BroadcastChannel(ownerLockChannelName)
      channel.addEventListener('message', event => { if (event.data === 'locked') lock() })
    } catch { /* The next guarded read revalidates browsers without BroadcastChannel. */ }

    window.addEventListener(ownerLockEvent, lock)
    window.addEventListener('pagehide', clear)
    window.addEventListener('pageshow', recheck)
    window.addEventListener('online', recheck)
    window.addEventListener('offline', clear)
    document.addEventListener('visibilitychange', visibility)
    smaller.addEventListener('change', recheck)
    reduced.addEventListener('change', reduction)
    refresh()

    return () => {
      closed = true
      clear()
      channel?.close()
      window.removeEventListener(ownerLockEvent, lock)
      window.removeEventListener('pagehide', clear)
      window.removeEventListener('pageshow', recheck)
      window.removeEventListener('online', recheck)
      window.removeEventListener('offline', clear)
      document.removeEventListener('visibilitychange', visibility)
      smaller.removeEventListener('change', recheck)
      reduced.removeEventListener('change', reduction)
    }
  })
</script>

{#if previewing && ready}
  <div class="bedroom-preview">
    <span>Illustrative bedroom preview</span>
    <button bind:this={exit} type="button" on:click={stopPreview}>Exit preview</button>
  </div>
{/if}
<figure class="apartment-motion" bind:this={room} hidden={!ready} role="img" aria-label="Illustrated bedroom following activity">
  <canvas class="apartment-room" bind:this={canvas} aria-hidden="true"></canvas>
  <div class="projector-stage" aria-hidden="true">
    <canvas class="projector-burn" bind:this={fireCanvas} width="768" height="432" hidden></canvas>
  </div>
</figure>

<style>
  .apartment-motion {
    position:relative;
    isolation:isolate;
    --bleed:clamp(19px,4vw,64px);
    width:calc(100% + 2 * var(--bleed));
    margin:-88px calc(-1 * var(--bleed)) 0;
    aspect-ratio:1.98;
    border-radius:0;
    pointer-events:none;
    mask-image:linear-gradient(to bottom,rgba(0,0,0,.2),black 21%,black 73%,transparent 100%);
    scroll-margin-top:100px;
  }
  .apartment-motion[hidden],.projector-burn[hidden] {display:none}
  .apartment-motion::before {
    content:"";
    position:absolute;
    inset:-76px -14px -78px;
    z-index:0;
    pointer-events:none;
    background:
      radial-gradient(ellipse 38% 43% at var(--apartment-spill, 50%) 54%,rgb(var(--apartment-warm, 120 123 103) / .4),rgb(var(--apartment-warm, 120 123 103) / .18) 56%,transparent 100%),
      radial-gradient(ellipse 23% 41% at 69% 51%,rgb(var(--apartment-cool, 103 129 127) / .19),transparent 100%);
    mask-image:radial-gradient(ellipse 70% 62% at 50% 52%,black 48%,transparent 100%);
  }
  :global(.apartment-motion[data-scene="rest"])::before {opacity:.55}
  .apartment-room {position:absolute;inset:0;z-index:2;width:100%;height:100%;display:block;object-fit:cover;object-position:center;border-radius:inherit}
  .projector-stage {position:absolute;inset:0;z-index:3;overflow:hidden;pointer-events:none;border-radius:inherit}
  .projector-burn {position:absolute;top:0;left:0;width:768px;height:432px;max-width:none;transform-origin:0 0}
  .bedroom-preview {display:flex;justify-content:space-between;align-items:center;gap:10px;margin:0 0 5px;color:var(--muted);font-size:13px;}
  .bedroom-preview button {min-height:44px;padding:5px 12px;font:inherit;color:var(--ink);background:var(--stage);border:1px solid var(--line);border-radius:8px;cursor:pointer}
  .bedroom-preview button:focus-visible {outline:2px solid var(--gold);outline-offset:2px}
  @media(max-width:700px) {
    .apartment-motion {--bleed:13px;margin-top:-64px;aspect-ratio:1.78;scroll-margin-top:180px;}
    .apartment-motion::before {inset:-55px -7px -60px}
  }
  .bedroom-preview {position:relative;z-index:2;background:var(--bg)}
  .bedroom-preview + .apartment-motion {margin-top:0}
</style>