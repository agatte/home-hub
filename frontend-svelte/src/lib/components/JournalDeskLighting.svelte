<script>
  import { onDestroy } from 'svelte'
  import { ChevronDown } from 'lucide-svelte'
  import { deskReading, deskTime } from '$lib/quietAtlas/journalDesk.js'

  /** @type {string} */
  export let date
  /** @type {import('$lib/quietAtlas/journalMoments.js').JournalInstant} */
  export let cursor
  /** @type {() => void} */
  export let onDenied

  let open = false
  let status = ''
  /** @type {ReturnType<typeof deskReading>} */
  let reading = null
  /** @type {AbortController | null} */
  let request = null

  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let settle

  $: instant = deskTime(cursor)
  $: moved(instant)

  function clear() {
    clearTimeout(settle)
    request?.abort()
    request = null
    reading = null
    status = ''
  }

  // Keep the disclosure open within a day, but never carry a reading forward.
  // Lock, close and date changes unmount this component.
  onDestroy(clear)

  /** @param {string} at */
  function moved(at) {
    clear()
    if (!open) return
    status = 'Reading Desk history…'
    settle = setTimeout(() => read(at), 200)
  }

  function toggle() {
    clear()
    open = !open
    if (open) void read(instant)
  }

  /** @param {string} at */
  async function read(at) {
    const controller = new AbortController()
    request = controller
    status = 'Reading Desk history…'
    const timer = setTimeout(() => controller.abort(), 8000)
    try {
      const response = await fetch('/api/journal/history/' + date + '/desk?at=' + at, {
        method: 'GET', credentials: 'same-origin', mode: 'same-origin', cache: 'no-store',
        redirect: 'error', signal: controller.signal,
      })
      if (request !== controller) return
      if (response.status === 403 || response.status === 401) {
        onDenied()
        return
      }
      if (!response.ok) throw Error()
      const data = await response.json()
      if (request !== controller) return
      if (controller.signal.aborted || document.visibilityState !== 'visible') throw Error()
      reading = deskReading(data, cursor)
      status = reading ? '' : 'Gap · No Desk sample on this day within 12 seconds before or at selection.'
    } catch {
      if (request === controller) status = 'Desk history unavailable. Reopen to retry.'
    } finally {
      clearTimeout(timer)
      if (request === controller) request = null
    }
  }
</script>

<section aria-labelledby="desk-lighting">
  <h3>
    <button type="button" id="desk-lighting" aria-expanded={open} aria-controls="desk-reading" on:click={toggle}>
      Desk lighting
      <span>At selection</span>
      <ChevronDown size={18} aria-hidden="true"/>
    </button>
  </h3>
  <div id="desk-reading" hidden={!open}>
    <p role="status">{reading ? reading.time + ' · ' + reading.offset : status}</p>
    {#if reading}
      <div class="grid">
        <div>Room<strong>{reading.room}</strong></div>
        <div>Desk<strong>{reading.desk}</strong></div>
      </div>
      <p>Desktop · {reading.desktop}</p>
      <div class="lamps grid">
        {#each reading.lamps as lamp}
          <div>{lamp.name}<strong>{lamp.level}</strong>{lamp.detail}</div>
        {/each}
      </div>
      <p>Hue · {reading.hue}{reading.observed ? ' · ' + reading.observed : ''}</p>
      <div class="grid">
        {#each reading.palettes as palette}
          <div>
            <strong>{palette.name}</strong>
            {#if palette.colors.length}
              <div class="colors" aria-hidden="true">
                {#each palette.colors as color}<i style:background-color={color}></i>{/each}
              </div>
              <div class="codes">{palette.colors.join(' ')}</div>
            {:else}
              {palette.empty}
            {/if}
          </div>
        {/each}
      </div>
      <p>Screen · {reading.frame}</p>
      {#if reading.decision}
        <p>{reading.activity}<strong>{reading.decision}</strong></p>
      {/if}
      <small>Colors run from top to bottom, shown left to right. Hue colors are approximate.
        A frame decision doesn’t confirm a lamp change.</small>
    {/if}
  </div>
</section>

<style>
  section { min-width:0; background:var(--hh-panel-deep); border:1px solid var(--hh-line); border-radius:14px }
  h3,p { margin:0 }
  button { display:flex; align-items:center; gap:8px; width:100%; min-height:48px; padding:10px 14px; border:0;
    border-radius:14px; color:var(--hh-ink); background:transparent; cursor:pointer; font:600 15px var(--hh-font) }
  button span { margin-left:auto; color:var(--hh-muted); font:400 12px var(--hh-font) }
  button:hover { background:var(--hh-control-hover) }
  button:focus-visible { outline:3px solid var(--hh-focus); outline-offset:2px }
  button[aria-expanded=true] :global(svg) { transform:rotate(180deg) }
  #desk-reading:not([hidden]) { display:grid; gap:10px; padding:0 14px 14px }
  [role=status] { color:var(--hh-accent); font-variant-numeric:tabular-nums }
  strong { display:block; font-size:14px; color:var(--hh-ink) }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,225px),1fr)); gap:10px }
  .lamps { grid-template-columns:repeat(auto-fit,minmax(min(100%,120px),1fr)); border-top:1px solid var(--hh-line); padding-top:10px }
  .colors { display:flex; height:24px; margin:6px 0; border-radius:6px; overflow:hidden; border:1px solid var(--hh-line) }
  i { flex:1 }
  small,.codes { font-size:12px }
  .codes { font-family:monospace }
</style>
