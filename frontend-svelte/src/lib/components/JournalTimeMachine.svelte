<script>
  import { onMount } from 'svelte'
  import JournalDeskLighting from './JournalDeskLighting.svelte'
  import { History, ChevronDown, SkipBack, SkipForward } from 'lucide-svelte'
  import { ownerLockChannelName, ownerLockEvent } from '$lib/quietAtlas/ownerLockEvents.js'
  import { JOURNAL_FEEDS, journalLocalDate, journalMomentTime } from '$lib/quietAtlas/journalMoments.js'
  import { exactTime, inspectMoment, privateHistory, timeline, timelineBounds, timelineScale } from '$lib/quietAtlas/journalTimeMachine.js'

  /** @type {string} */
  export let date
  /** @type {import('$lib/quietAtlas/journalMoments.js').JournalReport[]} */
  export let feeds
  /** @type {number} */
  export let momentsReadAt

  const names = { activity: 'Mode log', checkpoints: 'House State', lights: 'Lighting', scenes: 'Scene', sonos: 'Music' }
  let bounds = timelineBounds(date, momentsReadAt)
  let open = false
  let status = ''
  /** @type {AbortController | null} */
  let request = null
  /** @type {ReturnType<typeof privateHistory>} */
  let extra = null
  /** @type {import('$lib/quietAtlas/journalMoments.js').JournalInstant | null} */
  let selection = null
  /** @type {number | null} */
  let center = null

  $: history = timeline(feeds, extra, bounds)
  $: scale = timelineScale(history.stops, bounds, center)
  $: cursor = selection ?? history.stops.at(-1) ?? bounds.last
  $: moment = inspectMoment(history.items, cursor)
  $: count = moment.selected.flat().length
  $: label = count === 0 && cursor === bounds.last
    ? bounds.complete ? 'End of day' : journalMomentTime(cursor.at)
    : exactTime(cursor)
  $: minute = cursor.at === bounds.last.at ? bounds.minutes : Math.floor((cursor.at - bounds.start) / 60_000)
  $: warnings = feeds.flatMap(feed => {
    const name = JOURNAL_FEEDS.find(entry => entry.kind === feed.kind)?.label
    if (feed.coverage === 'unavailable') return [name + ' unavailable']
    if (feed.coverage === 'partial' || feed.recorded > feed.items.length) return [name + ' incomplete']
    return []
  }).concat(extra?.warnings ?? [])
  $: missing = Object.entries(names)
    .filter(([kind]) => ![...moment.selected, ...moment.earlier].some(group => group[0].kind === kind))
    .map(([kind, name]) => kind === 'checkpoints' ? 'House State, Activity and overrides' : name)

  /** @param {number} value */
  function seek(value) {
    selection = value >= bounds.minutes ? bounds.last : { at: bounds.start + value * 60_000, subMillisecondMicros: 0 }
  }

  /** @param {import('$lib/quietAtlas/journalMoments.js').JournalInstant | undefined} instant */
  function step(instant) {
    if (!instant) return
    selection = instant
    if (center !== null && (instant.at < scale.start || instant.at > scale.end)) {
      center = Math.floor((instant.at - bounds.start) / 60_000)
    }
  }

  function zoom() {
    selection = cursor
    center = center === null ? minute : null
  }

  function clear() {
    center = null
    request?.abort()
    request = null
    extra = null
    selection = null
    status = ''
  }

  function lock() {
    clear()
    if (open) status = 'Private history hidden. Reopen Time Machine to check access.'
  }

  async function toggle() {
    clear()
    open = !open
    if (!open) return
    bounds = timelineBounds(date, Date.now())
    const controller = new AbortController()
    request = controller
    status = 'Reading checkpoints and scenes…'
    const timer = setTimeout(() => controller.abort(), 8000)
    try {
      const response = await fetch('/api/journal/history/' + date, {
        method: 'GET', credentials: 'same-origin', mode: 'same-origin', cache: 'no-store',
        redirect: 'error', signal: controller.signal,
      })
      if (request !== controller) return
      if (response.status === 403) {
        status = 'Unlock owner controls in More for checkpoints and scenes.'
        return
      }
      if (!response.ok) throw Error()
      const data = await response.json()
      if (request !== controller) return
      if (controller.signal.aborted || document.visibilityState === 'hidden') throw Error()
      extra = privateHistory(data, date)
      if (!extra) throw Error()
      // A read can return records that arrived after the panel was opened.
      bounds = timelineBounds(date, Date.now())
      status = ''
    } catch {
      if (request === controller) status = 'Checkpoints and scenes unavailable. Reopen to retry.'
    } finally {
      clearTimeout(timer)
      if (request === controller) request = null
    }
  }

  onMount(() => {
    /** @type {BroadcastChannel | undefined} */
    let channel
    try {
      channel = new BroadcastChannel(ownerLockChannelName)
      channel.addEventListener('message', event => { if (event.data === 'locked') lock() })
    } catch { /* Hidden pages also discard private observations. */ }
    function visibility() {
      if (document.visibilityState !== 'visible') lock()
    }
    window.addEventListener(ownerLockEvent, lock)
    window.addEventListener('pagehide', lock)
    document.addEventListener('visibilitychange', visibility)
    return () => {
      clear()
      channel?.close()
      window.removeEventListener(ownerLockEvent, lock)
      window.removeEventListener('pagehide', lock)
      document.removeEventListener('visibilitychange', visibility)
    }
  })
</script>

<section aria-labelledby="time-machine">
  <h2>
    <button id="time-machine" aria-expanded={open} aria-controls="time-history" type="button" on:click={toggle}>
      <History size={21} aria-hidden="true"/> Time Machine
      <span class="chevron" class:open><ChevronDown size={20} aria-hidden="true"/></span>
    </button>
  </h2>
  <div id="time-history" hidden={!open}>
    {#if open}
      <div class="strip">
        <div class="navigator">
          <button type="button" aria-label="Previous recorded instant" disabled={!moment.previous}
            on:click={() => step(moment.previous)}><SkipBack size={18} aria-hidden="true"/></button>
          <div class="selection" role="status" aria-atomic="true">
            <strong>{label}</strong>
            {count ? count === 1 ? '1 record' : count + ' records' : 'No record at this instant'}
          </div>
          <button type="button" aria-label="Next recorded instant" disabled={!moment.next}
            on:click={() => step(moment.next)}><SkipForward size={18} aria-hidden="true"/></button>
        </div>
        <div class="track">
          <div class="ticks" aria-hidden="true">
            {#each scale.marks as position}
              <i style:left={position + '%'}></i>
            {/each}
          </div>
          <input type="range" min={scale.min} max={scale.max} step="1" value={minute}
            aria-label="Time on {date} in Indianapolis" aria-valuetext={label}
            aria-describedby="time-hint" on:input={event => seek(event.currentTarget.valueAsNumber)}/>
        </div>
        <div class="scale" aria-hidden="true">
          <span>{journalMomentTime(scale.start)}</span><span>{journalMomentTime(scale.end)}</span>
        </div>
        <div class="hint">
          <p id="time-hint">Slide by minute or step between records. Gaps leave the state unknown.</p>
          {#if bounds.minutes > 60}
            <button type="button" on:click={zoom}>{center === null ? 'Zoom to hour' : 'Full day'}</button>
          {/if}
        </div>
      </div>
      {#if status}<p class="notice" role="status">{status}</p>{/if}
      {#if warnings.length}<p class="notice">{warnings.join(' · ')}</p>{/if}
      {#if extra}
        <JournalDeskLighting {date} {cursor} onDenied={lock}/>
      {/if}
      {#if count > 1}<p>Same timestamp. Order and cause are unknown.</p>{/if}

      {#each [moment.selected, moment.earlier] as groups, index}
        {#if groups.length}
          <h3>{index === 0 ? 'At this instant' : 'Earlier records'}</h3>
          {#if index === 1}<p>Last entry for each subject on this date. It may have changed since.</p>{/if}
          <div class="records" class:earlier={index === 1}>
            {#each groups as group}
              <div class="record">
                <div class="heading"><strong>{names[group[0].kind]}</strong><time>{exactTime(group[0])}</time></div>
                {#if index === 1 && group.length > 1}<p>Same time · no confirmed order</p>{/if}
                <div class="facts">
                  {#each group as item}
                    <div class="fact">
                      <strong>{item.title}</strong>
                      {#if item.detail}<span>{item.detail}</span>{/if}
                      {#if item.flags}<span>{item.flags}</span>{/if}
                      {#if item.settings}
                        {#each item.settings as setting}
                          <span>{setting.label} · {setting.before ?? 'unknown'} → {setting.after ?? 'unknown'}
                            {#if setting.before !== null && setting.before === setting.after} (unchanged){/if}
                          </span>
                        {:else}
                          <span>No settings recorded</span>
                        {/each}
                      {/if}
                      <small>{item.kind === 'lights' ? 'Trigger' : item.kind === 'checkpoints' ? 'Checkpoint source' : 'Source'} · {item.kind === 'activity' && item.source === 'Manual' ? 'Manual tag' : item.source}</small>
                    </div>
                  {/each}
                </div>
                {#if group[0].kind === 'lights'}<p class="power">Power unknown · brightness alone can’t confirm On or Off.</p>{/if}
              </div>
            {/each}
          </div>
        {/if}
      {/each}
      {#if missing.length}<p>No evidence shown up to this time for {missing.join(', ')}.</p>{/if}
      <p>Mode, light and music history was requested on {journalLocalDate(momentsReadAt)} at {journalMomentTime(momentsReadAt)}.
        Use Refresh in Moments of the day for newer records.</p>
      <p>Records can be incomplete. Mode logs can differ from effective Activity. Manual override flags can include automation.
        A request or scene can’t confirm device state.</p>
    {/if}
  </div>
</section>

<style>
  section { min-width:0; border:1px solid var(--hh-line); border-radius:var(--hh-radius-panel); background:var(--hh-card-background); overflow-wrap:anywhere }
  h2,h3,p { margin:0 }
  button { display:flex; align-items:center; justify-content:center; min-height:46px; min-width:46px; color:var(--hh-ink); background:var(--hh-control); border:1px solid var(--hh-line); border-radius:12px; cursor:pointer }
  button:disabled { opacity:.45; cursor:default }
  button:hover:enabled { background:var(--hh-control-hover) }
  button:focus-visible,input:focus-visible { outline:3px solid var(--hh-focus); outline-offset:2px }
  h2 button { width:100%; border:0; border-radius:var(--hh-radius-panel); background:transparent; padding:16px clamp(16px,3vw,28px); gap:12px; font:400 clamp(23px,3vw,30px)/1.2 var(--hh-display); letter-spacing:-.02em }
  h2 button :global(svg) { color:var(--hh-accent) }
  .chevron { display:flex; margin-left:auto }
  .open { transform:rotate(180deg) }
  #time-history:not([hidden]) { display:grid; grid-template-columns:minmax(0,1fr); gap:12px; padding:0 clamp(14px,3vw,28px) 20px; font-size:13px; line-height:1.5; color:var(--hh-muted) }
  .strip { padding:12px 0; border-block:1px solid var(--hh-line) }
  .navigator,.heading,.scale { display:flex; align-items:center; justify-content:space-between; gap:6px }
  .selection { display:grid; text-align:center; font-size:12px }
  .selection strong { color:var(--hh-ink); font:400 clamp(19px,3.4vw,32px)/1.25 var(--hh-display); font-variant-numeric:tabular-nums }
  .track { position:relative; margin-top:5px }
  .ticks { position:absolute; inset:2px 12px auto; height:10px; pointer-events:none }
  i { position:absolute; height:100%; width:2px; background:var(--hh-accent); opacity:.8 }
  input { display:block; width:100%; min-width:0; height:46px; margin:0; accent-color:var(--hh-accent); cursor:pointer; touch-action:pan-y }
  .scale { font-size:12px; margin-top:-6px }
  .hint { display:flex; align-items:center; justify-content:space-between; gap:12px; margin-top:8px }
  .hint button { font:600 12px var(--hh-font); padding:8px 12px; flex:none }
  @media(max-width:360px) { .hint { flex-wrap:wrap } }
  .notice { color:#f4ceaf }
  h3 { color:var(--hh-ink); font-size:15px }
  h3 + p { margin-top:-8px }
  .records { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr)); gap:10px }
  .record { padding:14px; border-radius:14px; background:linear-gradient(130deg,#37463b,#21332c); min-width:0 }
  .earlier .record { background:var(--hh-panel-deep); border:1px solid var(--hh-line) }
  .heading { color:var(--hh-accent); font-size:12px; flex-wrap:wrap; margin-bottom:6px }
  time { font-variant-numeric:tabular-nums }
  .facts { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,235px),1fr)); gap:12px }
  .fact { display:grid; align-content:start; gap:3px; min-width:0 }
  .power { font-size:12px; margin-top:8px; border-top:1px solid var(--hh-line); padding-top:8px }
  .fact strong { font-size:16px; color:var(--hh-ink); font-weight:600 }
  small { font-size:12px }
</style>
