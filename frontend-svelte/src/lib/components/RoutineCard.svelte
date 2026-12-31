<script>
  import { onMount } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { requestDetail } from '$lib/requestErrors.js'
  import { routineReport, routineScheduleLabel, routineEnabledLabel, routineNextLabel } from './routinePresentation.js'

  /** @type {any[]} */
  let routines = []
  let testing = false
  let toggling = false
  let feedback = ''
  let reportPhase = 'loading'
  let reportIssue = ''

  let disposed = false

  async function load() {
    try {
      const data = routineReport(await apiGet('/api/routines'))
      if (disposed) return
      routines = data.routines
      reportPhase = data.phase
    } catch (error) {
      reportIssue = requestDetail(error, '')
      if (disposed) return
      routines = []
      reportPhase = 'unavailable'
    }
  }

  onMount(() => {
    void load()
    return () => { disposed = true }
  })

  $: morningRoutine = routines.find((r) => r.name === 'morning_routine')

  async function testMorning() {
    if (testing || toggling) return
    testing = true
    feedback = ''
    try {
      const result = await apiPost('/api/routines/morning/test')
      feedback = result?.status === 'ok' ? 'Morning routine completed.'
        : result?.status === 'partial_failure' ? 'The routine did not fully complete. Check the speaker and lights.'
          : 'Could not confirm the test. Check the speaker and lights before trying again.'
    } catch (error) {
      if (disposed) return
      feedback = 'Could not confirm the test. ' + requestDetail(error, 'Check the speaker and lights before trying again.')
    } finally {
      testing = false
    }
  }

  async function toggleMorning() {
    if (testing || toggling) return
    const enabled = !morningRoutine.enabled
    toggling = true
    feedback = ''
    try {
      const data = await apiPost('/api/routines/morning/config', { enabled })
      if (data?.status !== 'ok' || data.routine?.name !== 'morning_routine' ||
          data.routine.enabled !== enabled) throw new Error()
      routines = [data.routine]
      feedback = enabled ? 'Morning routine and sunrise enabled.' : 'Morning routine and sunrise disabled.'
    } catch (error) {
      if (disposed) return
      feedback = 'Checking the morning routine…'
      await load()
      if (disposed) return
      feedback = 'Change unconfirmed. ' + requestDetail(error, 'Check the reported schedule before trying again.')
    } finally {
      toggling = false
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
          disabled={testing || toggling || typeof morningRoutine.enabled !== 'boolean'}
          on:click={toggleMorning}
        >
          {toggling ? 'Saving…' : routineEnabledLabel(morningRoutine.enabled)}
        </button>
        <button class="routine-test-btn" on:click={testMorning} disabled={testing || toggling}>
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
  <p role="status">{reportPhase === 'loading' ? 'Loading routine report...' : reportPhase === 'missing' ? 'Morning routine not reported.' : 'Routine report unavailable.'} {reportIssue}</p>
{/if}
{#if feedback}<p role="status">{feedback}</p>{/if}
