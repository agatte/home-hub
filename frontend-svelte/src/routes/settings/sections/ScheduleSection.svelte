<script>
  import { onDestroy, onMount } from 'svelte'
  import { Calendar } from 'lucide-svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { accessRefusal, dismissRequestToast, readFailureNotices, requestDetail } from '$lib/requestErrors.js'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import SettingGroup from '$lib/components/settings/SettingGroup.svelte'
  import SettingRow from '$lib/components/settings/SettingRow.svelte'
  import SettingToggle from '$lib/components/settings/SettingToggle.svelte'
  import SettingButton from '$lib/components/settings/SettingButton.svelte'
  import Slider from '$lib/components/Slider.svelte'
  import { routineReport } from '$lib/components/routinePresentation.js'

  const RAMP_OPTIONS = [30, 60, 90, 120]

  /** @type {any} */
  let scheduleConfig = null
  /** @type {'weekday' | 'weekend'} */
  let scheduleDay = 'weekday'
  /** @type {any} */
  let routineConfig = null
  /** @type {string | null} */
  let saving = null

  /** @type {Record<string, string>} */
  let loadFailures = {}
  let mounted = true
  let scheduleMessage = ''
  let scheduleWarnings = { weekday: '', weekend: '' }
  let routineMessage = ''
  const VALID_TIME = /^(?:[01]\d|2[0-3]):[0-5]\d$/
  $: currentSchedule = scheduleConfig?.[scheduleDay]
  $: rampMinutes = currentSchedule?.ramp_duration_minutes
  $: shorterRamp = RAMP_OPTIONS.filter(minutes => minutes < rampMinutes).at(-1)
  $: longerRamp = RAMP_OPTIONS.find(minutes => minutes > rampMinutes)

  const integerIn = (value, min, max) => Number.isInteger(value) && value >= min && value <= max
  const matches = (config, updates) => Object.entries(updates).every(([key, value]) => config?.[key] === value)

  function validSchedule(config) {
    return ['weekday', 'weekend'].every(key => {
      const day = config?.[key]
      if (!day || !integerIn(day.wake_brightness, 1, 254) || !integerIn(day.ramp_duration_minutes, 10, 240)) return false
      const { wake_hour: wake, ramp_start_hour: ramp, evening_start_hour: evening,
        winddown_start_hour: winddown, late_night_start_hour: late } = day
      return [wake, ramp, evening, winddown, late].every(hour => integerIn(hour, 0, 23))
        && wake <= ramp && ramp < evening && evening < winddown && winddown <= late
    })
  }

  function validMorning(config) {
    return typeof config?.enabled === 'boolean' && integerIn(config.hour, 0, 23)
      && integerIn(config.minute, 0, 59) && integerIn(config.volume, 0, 100)
  }

  async function readSchedule() {
    const schedule = await apiGet('/api/automation/schedule?require_live=true', { cache: 'no-store' })
    if (!validSchedule(schedule) || (schedule.status !== undefined && schedule.status !== 'ok')) throw new Error()
    return schedule
  }

  async function readMorning() {
    const report = await apiGet('/api/routines')
    if (report?.status !== undefined && report.status !== 'ok') throw new Error()
    const data = routineReport(report)
    const morning = data.routines.find(r => r.name === 'morning_routine')
    if (typeof morning?.time !== 'string' || !VALID_TIME.test(morning.time)) throw new Error()
    const [hour, minute] = morning.time.split(':').map(Number)
    const config = { hour, minute, enabled: morning.enabled, volume: morning.volume }
    if (!validMorning(config)) throw new Error()
    return config
  }

  onDestroy(() => { mounted = false })

  onMount(async () => {
    try {
      scheduleConfig = await readSchedule()
    } catch (error) {
      loadFailures['Light schedule'] = requestDetail(error, 'Reload to check the weekday and weekend schedules.')
    }
    if (!mounted) return
    try {
      routineConfig = await readMorning()
    } catch (error) {
      loadFailures['Morning routine'] = requestDetail(error, 'Reload to check the routine before editing.')
    }
  })

  /** @param {Record<string, number>} updates */
  async function saveScheduleConfig(updates) {
    if (!currentSchedule || saving) return
    const day = { ...currentSchedule, ...updates }
    if (day.ramp_start_hour < day.wake_hour) {
      scheduleMessage = 'Ramp start must be at or after wake-up.'
      return
    }
    if (day.ramp_start_hour >= day.evening_start_hour) {
      scheduleMessage = 'Ramp start must be before evening.'
      return
    }
    if (day.evening_start_hour >= day.winddown_start_hour || day.winddown_start_hour > day.late_night_start_hour) {
      scheduleMessage = 'Wind-down must follow evening and start by ' + pad(day.late_night_start_hour) + ':00.'
      return
    }
    saving = 'schedule'
    scheduleWarnings[scheduleDay] = ''
    scheduleMessage = 'Saving light schedule…'
    try {
      const result = await apiPost('/api/automation/schedule/' + scheduleDay, updates)
      if (result?.status !== 'ok' || !validSchedule(result.config) || !matches(result.config[scheduleDay], updates)) throw new Error()
      scheduleConfig = result.config
      scheduleMessage = 'Light schedule saved.'
    } catch (error) {
      if (!mounted) return
      scheduleMessage = 'Checking the light schedule…'
      scheduleWarnings[scheduleDay] = accessRefusal(error)
      // A lost reply may follow a committed edit. Read both days without
      // resubmitting, and keep the warning with the day that was edited.
      try {
        scheduleConfig = await readSchedule()
        if (!mounted) return
        scheduleWarnings[scheduleDay] = 'Light schedule save unconfirmed. Showing the latest reported times. ' + requestDetail(error, '')
      } catch (readError) {
        if (!mounted) return dismissRequestToast(readError)
        scheduleConfig = null
        scheduleWarnings[scheduleDay] = ['Light schedule save unconfirmed.', requestDetail(error, ''), 'Current times unavailable.',
          requestDetail(readError, 'Reload before editing.')].filter(Boolean).join(' ')
      }
      scheduleMessage = ''
    } finally {
      saving = null
    }
  }

  /** @param {Record<string, number | boolean>} updates */
  async function saveRoutineConfig(updates) {
    if (!routineConfig || saving) return
    saving = 'routine'
    routineMessage = 'Saving morning routine…'
    try {
      const result = await apiPost('/api/routines/morning/config', updates)
      if (result?.status !== 'ok' || !validMorning(result.config) || !matches(result.config, updates)) throw new Error()
      const { routine, config } = result
      if (routine !== undefined && (routine?.name !== 'morning_routine' || routine.enabled !== config.enabled ||
          routine.time !== pad(config.hour) + ':' + pad(config.minute))) throw new Error()
      routineConfig = result.config
      routineMessage = 'Morning routine saved.'
    } catch (error) {
      if (!mounted) return
      routineMessage = [accessRefusal(error), 'Checking the morning routine…'].filter(Boolean).join(' ')
      try {
        routineConfig = await readMorning()
        if (!mounted) return
        routineMessage = 'Morning routine save unconfirmed. Showing the latest reported settings. ' + requestDetail(error, '')
      } catch (readError) {
        if (!mounted) return dismissRequestToast(readError)
        routineConfig = null
        routineMessage = ['Morning routine save unconfirmed.', requestDetail(error, ''), 'Current settings unavailable.',
          requestDetail(readError, 'Reload before editing.')].filter(Boolean).join(' ')
      }
    } finally {
      saving = null
    }
  }

  /** @param {Event} e @param {string} key */
  function onTimeHourChange(e, key) {
    const target = /** @type {HTMLInputElement} */ (e.target)
    const time = target.value
    target.value = pad(currentSchedule[key]) + ':00'
    if (!VALID_TIME.test(time) || !time.endsWith(':00')) {
      scheduleMessage = 'Choose a whole hour for lighting.'
      return
    }
    saveScheduleConfig({ [key]: Number(time.slice(0, 2)) })
  }

  /** @param {Event} e */
  function onMorningTimeChange(e) {
    const target = /** @type {HTMLInputElement} */ (e.target)
    const time = target.value
    target.value = pad(routineConfig.hour) + ':' + pad(routineConfig.minute)
    if (!VALID_TIME.test(time)) {
      routineMessage = 'Choose a complete morning routine time.'
      return
    }
    const [hour, minute] = time.split(':').map(Number)
    saveRoutineConfig({ hour, minute })
  }

  /** @param {number} n */
  const pad = (n) => String(n).padStart(2, '0')

  /** @param {'weekday' | 'weekend'} day */
  function selectDay(day) {
    if (saving || day === scheduleDay) return
    scheduleDay = day
    scheduleMessage = ''
  }

  function stepRamp(/** @type {number | undefined} */ minutes) {
    if (minutes !== undefined) saveScheduleConfig({ ramp_duration_minutes: minutes })
  }
</script>

<SettingsSection
  title="Schedule"
  description="When lighting cycles transition through the day, and what wakes you up. Indiana DST handled."
  icon={Calendar}
>
  {#each readFailureNotices(loadFailures) as problem}
    <p role="alert">{problem}</p>
  {/each}
  {#if scheduleConfig && currentSchedule}
    <div class="day-tabs" role="tablist">
      <button
        role="tab"
        class="day-tab"
        disabled={!!saving}
        class:active={scheduleDay === 'weekday'}
        aria-selected={scheduleDay === 'weekday'}
        on:click={() => selectDay('weekday')}
      >Weekdays</button>
      <button
        role="tab"
        class="day-tab"
        disabled={!!saving}
        class:active={scheduleDay === 'weekend'}
        aria-selected={scheduleDay === 'weekend'}
        on:click={() => selectDay('weekend')}
      >Weekends</button>
    </div>

    <SettingGroup title="Light schedule" hint="Lighting times use whole hours. To move wake-up past the ramp, change ramp start first.">
      <SettingRow label="Wake-up" hint="End of late-night lighting">
        <input
          type="time"
          class="time-input"
          value={`${pad(currentSchedule.wake_hour)}:00`}
          step="3600"
          disabled={!!saving}
          on:change={(e) => onTimeHourChange(e, 'wake_hour')}
          aria-label="{scheduleDay} wake-up time"
        />
      </SettingRow>

      <SettingRow label="Ramp start" hint="Brightening begins at or after wake-up">
        <input
          type="time"
          class="time-input"
          value={pad(currentSchedule.ramp_start_hour) + ':00'}
          step="3600"
          disabled={!!saving}
          on:change={(e) => onTimeHourChange(e, 'ramp_start_hour')}
          aria-label="{scheduleDay} ramp start time"
        />
      </SettingRow>

      <SettingRow label="Morning ramp" hint="How long to brighten from dim warm to full">
        <div class="stepper">
          <SettingButton variant="ghost" title="Shorten morning ramp"
            disabled={!!saving || shorterRamp === undefined} on:click={() => stepRamp(shorterRamp)}>−</SettingButton>
          <span class="stepper-val">{rampMinutes}m</span>
          <SettingButton variant="ghost" title="Lengthen morning ramp"
            disabled={!!saving || longerRamp === undefined} on:click={() => stepRamp(longerRamp)}>+</SettingButton>
        </div>
      </SettingRow>

      <SettingRow label="Evening" hint="Warm evening lighting begins">
        <input
          type="time"
          class="time-input"
          value={`${pad(currentSchedule.evening_start_hour)}:00`}
          step="3600"
          disabled={!!saving}
          on:change={(e) => onTimeHourChange(e, 'evening_start_hour')}
          aria-label="{scheduleDay} evening start time"
        />
      </SettingRow>

      <SettingRow label="Wind-down" hint="Dim, low-stimulation lighting before sleep">
        <input
          type="time"
          class="time-input"
          value={`${pad(currentSchedule.winddown_start_hour)}:00`}
          step="3600"
          disabled={!!saving}
          on:change={(e) => onTimeHourChange(e, 'winddown_start_hour')}
          aria-label="{scheduleDay} wind-down start time"
        />
      </SettingRow>
    </SettingGroup>
  {/if}

  {#if scheduleMessage}<p role="status">{scheduleMessage}</p>{/if}
  {#if scheduleWarnings[scheduleDay]}<p role="alert">{scheduleWarnings[scheduleDay]}</p>{/if}

  {#if routineConfig}
    <SettingGroup title="Morning routine" hint="Weekday briefing on Sonos. The bedroom sunrise starts 30 minutes earlier.">
      <SettingRow label="Enabled" hint="Play the morning briefing at the scheduled time">
        <SettingToggle
          label="Morning routine enabled"
          disabled={!!saving}
          checked={!!routineConfig.enabled}
          onChange={(v) => saveRoutineConfig({ enabled: v })}
        />
      </SettingRow>
      <SettingRow label="Time">
        <input
          type="time"
          class="time-input"
          value={`${pad(routineConfig.hour)}:${pad(routineConfig.minute)}`}
          disabled={!!saving}
          on:change={onMorningTimeChange}
          aria-label="Morning routine time"
        />
      </SettingRow>
      <SettingRow label="Volume" hint="{routineConfig.volume}%" stacked>
        <fieldset disabled={!!saving} aria-label="Morning volume">
          <Slider
            label="Briefing volume"
            value={routineConfig.volume}
            min={0}
            max={100}
            liveUpdate={false}
            onChange={(v) => saveRoutineConfig({ volume: v })}
          />
        </fieldset>
      </SettingRow>
    </SettingGroup>
  {/if}
  {#if routineMessage}<p role="status">{routineMessage}</p>{/if}
</SettingsSection>

<style>
  fieldset { margin: 0; border: 0; padding: 0; min-width: 0; width: 100%; }
  .day-tabs {
    display: inline-flex;
    padding: 4px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: rgba(255, 255, 255, 0.03);
    align-self: flex-start;
  }

  .day-tab {
    padding: 6px 18px;
    border-radius: 999px;
    border: 0;
    background: transparent;
    color: var(--text-muted);
    font-family: var(--font-body);
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.04em;
    cursor: pointer;
    transition: all 0.18s;
  }

  .day-tab:hover {
    color: var(--text-primary);
  }

  .day-tab.active {
    background: rgba(140, 100, 200, 0.22);
    color: var(--text-primary);
  }

  .time-input {
    padding: 6px 12px;
    border-radius: var(--radius-sm, 10px);
    border: 1px solid var(--border);
    background: var(--bg-secondary);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 13px;
    font-weight: 500;
    outline: none;
    color-scheme: dark;
    min-width: 110px;
  }

  .time-input:focus {
    border-color: var(--accent);
  }

  .stepper {
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }

  .stepper-val {
    font-family: var(--font-body);
    font-size: 14px;
    font-weight: 600;
    color: var(--text-primary);
    min-width: 44px;
    text-align: center;
    font-variant-numeric: tabular-nums;
  }

  @media (max-width: 600px) {
    .day-tabs { box-sizing: border-box; align-self: stretch; width: 100%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .day-tab { min-width: 0; min-height: 48px; padding: 10px 12px; font-size: 15px; }
    .day-tab:focus-visible { outline: 3px solid #d5e7bd; outline-offset: 2px; }
    .time-input { box-sizing: border-box; width: 100%; min-width: 0; min-height: 48px; padding: 11px 13px; font-size: 16px; }
    .time-input:focus-visible { outline: 3px solid #d5e7bd; outline-offset: 2px; }
    .stepper { width: 100%; min-width: 0; display: grid; grid-template-columns: 52px minmax(0, 1fr) 52px; gap: 9px; align-items: center; }
    .stepper :global(.settings-btn) { box-sizing: border-box; width: 100%; min-height: 48px; padding: 8px; font-size: 19px; }
    .stepper-val { min-width: 0; font-size: 17px; }
  }
</style>
