<script>
  import { onMount } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { routineReport, routineScheduleLabel, routineEnabledLabel, routineNextLabel } from './routinePresentation.js'

  /** @type {any[]} */
  let routines = []
  let testing = false
  let reportPhase = 'loading'

  onMount(() => {
    let disposed = false
    async function load() {
      try {
        const data = routineReport(await apiGet('/api/routines'))
        if (disposed) return
        routines = data.routines
        reportPhase = data.phase
      } catch {
        if (disposed) return
        routines = []
        reportPhase = 'unavailable'
      }
    }
    void load()
    return () => { disposed = true }
  })

  $: morningRoutine = routines.find((r) => r.name === 'morning_routine')

  async function testMorning() {
    testing = true
    try {
      await apiPost('/api/routines/morning/test')
    } catch {
      /* ignore */
    }
    testing = false
  }

  async function toggleMorning() {
    try {
      const data = await apiPost('/api/routines/morning/toggle')
      routines = routines.map((r) =>
        r.name === 'morning_routine' ? { ...r, enabled: data.enabled } : r
      )
    } catch {
      /* ignore */
    }
  }
</script>

{#if morningRoutine}
  <div class="routine-card">
    <div class="routine-header">
      <div class="routine-info">
        <span class="routine-icon">☀️</span>
        <div>
          <span class="routine-name">Morning Routine</span>
          <span class="routine-time">{routineScheduleLabel(morningRoutine)}</span>
        </div>
      </div>
      <div class="routine-actions">
        <button
          class="routine-toggle"
          class:routine-enabled={morningRoutine.enabled === true}
          on:click={toggleMorning}
        >
          {routineEnabledLabel(morningRoutine.enabled)}
        </button>
        <button class="routine-test-btn" on:click={testMorning} disabled={testing}>
          {testing ? 'Running...' : 'Test'}
        </button>
      </div>
    </div>
    {#if morningRoutine.enabled === true}
      <div class="routine-next">
        Reported next run: {routineNextLabel(morningRoutine.next_run)}
      </div>
    {/if}
  </div>
{:else}
  <p role="status">{reportPhase === 'loading' ? 'Loading routine report...' : reportPhase === 'missing' ? 'Morning routine not reported.' : 'Routine report unavailable.'}</p>
{/if}
