<script>
  import { onDestroy } from 'svelte'

  /** @typedef {{slot:number, x_mm:number, y_mm:number}} Point */
  /** @typedef {{slot:number, state:string, age_ms:number|null, updated_axis:string}} Track */
  /** @type {{targets:Point[], tracks:Track[], occupied:boolean|null, assumed:boolean|null}} */
  export let sample
  /** @type {Point[]} */
  export let trail = []

  /** @type {(Point & {at:number})[]} */
  let history = []

  // Use the viewer's sample cadence. A repeat poll must not renew a point.
  /** @param {typeof sample} reading */
  function collect(reading) {
    const now = performance.now()
    const active = new Set(reading.tracks.filter(t => t.state === 'active').map(t => t.slot))
    history = reading.assumed ? [] : history.filter(p => active.has(p.slot) && now - p.at < 20000)
    if (!reading.assumed) {
      for (const { slot, x_mm, y_mm } of reading.targets) {
        if (!active.has(slot)) continue
        const previous = history.find(p => p.slot === slot)
        if (previous?.x_mm === x_mm && previous.y_mm === y_mm) continue
        history.unshift({ slot, x_mm, y_mm, at: now })
      }
    }
    history = history.slice(0, 120)
    return history.map(({ slot, x_mm, y_mm }) => ({ slot, x_mm, y_mm })).reverse()
  }

  /** @param {Track} track */
  function freshness(track) {
    if (track.state !== 'active') return '—'
    if (track.age_ms === null) return 'No position'
    const age = track.age_ms >= 60000 ? '60+ s' : track.age_ms < 1000 ? '<1 s' : Math.floor(track.age_ms / 1000) + ' s'
    const axes = track.updated_axis === 'both' ? 'X and Y' : track.updated_axis === 'none' ? 'Last update' : track.updated_axis.toUpperCase() + ' only'
    return axes + ' · ' + age + ' ago'
  }

  $: trail = collect(sample)
  onDestroy(() => {
    history = []
    trail = []
  })
</script>

<section aria-label="Radar diagnostics">
  <header>
    <strong>Sensor occupancy</strong>
    {sample.occupied === true ? 'Occupied' : sample.occupied === false ? 'Clear' : 'Unknown'}
  </header>
  {#each sample.tracks as track (track.slot)}
    <div>
      <span>Slot {track.slot}</span>
      <span class:active={track.state === 'active'}>{track.state}</span>
      <span>{sample.assumed ? 'On hold' : freshness(track)}</span>
    </div>
  {/each}
  <p>The sensor can report X and Y separately. Times show the latest coordinate update. An active slot can stay still.</p>
  <p>Trail shows up to 20 seconds of position changes in this view. It clears when tracking ends or you close diagnostics.</p>
</section>

<style>
  section { padding: 12px; border: 1px solid #49716b; border-radius: 10px; font-size: 13px; }
  header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px; margin-bottom: 8px; }
  div { display: grid; grid-template-columns: auto auto 1fr; gap: 10px; border-top: 1px solid #49716b; padding: 7px 0; }
  span:nth-child(2) { text-transform: capitalize; }
  span:last-child { text-align: right; }
  .active { color: #86d8bc; }
  p { margin: 6px 0 0; color: #afc9c3; font-size: 12px; line-height: 1.5; }
</style>
