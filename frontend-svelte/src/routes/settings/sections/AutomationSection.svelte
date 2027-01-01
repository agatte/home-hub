<script>
  import { onMount, onDestroy } from 'svelte'
  import { Sliders } from 'lucide-svelte'
  import { automation } from '$lib/stores/automation.js'
  import { addError } from '$lib/stores/errors.js'
  import { camera as cameraStore } from '$lib/stores/camera.js'
  import { apiGet, apiPost } from '$lib/api.js'
  import { cameraChangeReason, dismissRequestToast, requestDetail, requestMessage } from '$lib/requestErrors.js'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import PresenceLite from '$lib/components/settings/PresenceLite.svelte'
  import SettingGroup from '$lib/components/settings/SettingGroup.svelte'
  import SettingRow from '$lib/components/settings/SettingRow.svelte'
  import SettingToggle from '$lib/components/settings/SettingToggle.svelte'
  import SettingButton from '$lib/components/settings/SettingButton.svelte'

  /** @type {{enabled: boolean, override_timeout_hours: number, gaming_effect: string | null} | null} */
  let autoConfig = null
  let savingAuto = ''
  let autoError = ''
  const switches = /** @type {const} */ ([
    {
      key: 'personality_enabled',
      label: 'Desktop presence and facial estimates',
      hint: 'Turning this on can resume desktop presence and facial estimates on either camera, depending on your saved choices.',
    },
    {
      key: 'desktop_presence_enabled',
      label: 'Desktop presence',
      hint: 'Check for Desk and Bed. This leaves facial estimates unchanged.',
    },
    {
      key: 'desktop_emotion_enabled',
      label: 'Desktop facial estimates',
      hint: 'Use the desktop webcam for experimental facial estimates. This leaves presence detection unchanged.',
    },
  ])
  /** @typedef {typeof switches[number]['key']} Switch */
  /** @type {Record<Switch, boolean> | null} */
  let personality = null
  /** @type {{ok:boolean,message:string}|null} */
  let calibrateResult = null
  /** @type {string | null} */
  let saving = null

  let savingPreference = ''
  let preferenceError = ''
  let disposed = false
  let visible = true
  let viewRevision = 0
  onDestroy(() => { disposed = true; clearCouchCheck() })

  /** @param {any} report @returns {Record<Switch, boolean>} */
  function checkedPreferences(report) {
    if (!switches.every(({ key }) => typeof report?.[key] === 'boolean')) {
      throw new Error('Incomplete sensing preferences')
    }
    return report
  }

  async function loadPreferences() {
    const revision = viewRevision
    try {
      const report = checkedPreferences(await apiGet('/api/personality/settings', { cache: 'no-store' }))
      if (!disposed && revision === viewRevision) personality = report
    } catch (error) {
      if (disposed || revision !== viewRevision) return dismissRequestToast(error)
      personality = null
      preferenceError = requestMessage(error, 'Sensing preferences unavailable. Reload to check them.')
    }
  }

  onMount(() => {
    visible = !document.hidden && document.visibilityState === 'visible'
    if (visible) void loadCameraStatus()
    void loadAutoConfig()
    void loadPreferences()
  })

  /** @param {any} report */
  function checkedAutoConfig(report) {
    const { enabled, override_timeout_hours, gaming_effect } = report
    if (typeof enabled !== 'boolean' || !Number.isInteger(override_timeout_hours)
      || (gaming_effect !== null && typeof gaming_effect !== 'string')) {
      throw new Error('Incomplete engine settings')
    }
    return { enabled, override_timeout_hours, gaming_effect }
  }

  async function loadAutoConfig() {
    const revision = viewRevision
    try {
      const report = checkedAutoConfig(await apiGet('/api/automation/config?require_live=true', { cache: 'no-store' }))
      if (!disposed && revision === viewRevision) autoConfig = report
    } catch (error) {
      if (disposed || revision !== viewRevision) return dismissRequestToast(error)
      autoConfig = null
      autoError = requestMessage(error, 'Engine settings unavailable. Reload to check them.')
    }
  }

  /** @param {{enabled: boolean} | {override_timeout_hours: number}} updates */
  async function saveAutoConfig(updates) {
    if (!autoConfig || savingAuto) return
    let revision = viewRevision
    savingAuto = 'enabled' in updates ? 'enabled' : 'timeout'
    autoError = ''
    try {
      const result = await apiPost('/api/automation/config', updates)
      if (result?.status !== 'ok') throw new Error('Save unconfirmed')
      const saved = checkedAutoConfig(result.config)
      if ('enabled' in updates ? saved.enabled !== updates.enabled
        : saved.override_timeout_hours !== updates.override_timeout_hours) {
        throw new Error('Change not confirmed')
      }
      if (revision === viewRevision) autoConfig = saved
    } catch (error) {
      if (!disposed) {
        do {
          revision = viewRevision
          await loadAutoConfig()
        } while (!disposed && revision !== viewRevision)
        if (disposed) return
        const detail = requestDetail(error, '')
        if (autoConfig) autoError = 'Could not confirm the change. Showing the latest engine settings.'
        if (detail && !autoError.includes(detail)) autoError += ' ' + detail
      }
    } finally {
      savingAuto = ''
      if (!disposed && revision !== viewRevision) void loadAutoConfig()
    }
  }

  // The shared telemetry can include an earlier startup read. Only a fresh
  // status report can confirm the preference and whether the service is running.
  /** @type {{ configured: boolean | null, enabled: boolean, checkedAt:string, paused:boolean, calibrating:boolean, brightness:number|null, baseline:number|null, calibrated:boolean, startup:string, calibrationNote:string, sources:ReturnType<typeof cameraCheck>[] } | null} */
  let cameraReport = null
  let cameraReading = false
  let cameraRevision = 0
  let cameraError = ''
  let cameraReadError = ''

  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let couchExpiry
  let couchUntil = 0
  let observationRevision = 0
  let vetoRevision = 0
  // A newer socket observation must survive an older status reply. Preserve
  // even a transient veto if the next frame becomes positive again.
  const unsubscribe = cameraStore.subscribe(value => {
    observationRevision++
    if (!value?.enabled || value.paused || value.calibrating || value.zone !== 'couch'
        || value.last_detection !== 'present') {
      vetoRevision++
      clearCouchCheck()
    }
  })
  onDestroy(unsubscribe)
  onDestroy(automation.subscribe(state => {
    if (state.house_state === 'sleeping') {
      vetoRevision++
      clearCouchCheck()
    }
  }))
  function clearCouchCheck() {
    clearTimeout(couchExpiry)
    couchUntil = 0
  }

  async function loadCameraStatus() {
    clearCouchCheck()
    const startedAt = Date.now()
    const beforeObservation = observationRevision
    const beforeVeto = vetoRevision
    const revision = ++cameraRevision
    cameraReading = true
    cameraReadError = ''
    try {
      const report = await apiGet('/api/camera/status', { cache: 'no-store' })
      if (disposed || revision !== cameraRevision) return
      if (report?.status !== 'ok' || typeof report.enabled !== 'boolean') {
        throw new Error('Camera status unavailable')
      }
      const latitude = cameraCheck(report, 'latitude')
      cameraReport = {
        enabled: report.enabled,
        checkedAt: new Date().toLocaleTimeString(),
        sources: [latitude, cameraCheck(report, 'desktop')],
        startup: startupNote(report),
        calibrationNote: calibrationNote(report.brightness_reason),
        paused: report.paused === true || report.reporting?.latitude === 'paused',
        calibrating: report.calibrating === true,
        brightness: report.brightness_fresh === true && validScore(report.ema_lux) ? report.ema_lux : null,
        baseline: validScore(report.baseline_lux) && report.baseline_lux > 0 ? report.baseline_lux : null,
        calibrated: report.calibrated === true,
        configured: typeof report.configured === 'boolean' ? report.configured : null,
      }
      // Only this fresh check can enable calibration. A later socket frame
      // can veto it, but cannot renew the last checked evidence.
      if (latitude.label === 'Couch' && !document.hidden && beforeVeto === vetoRevision
          && !cameraReport.paused && !cameraReport.calibrating && $automation.house_state !== 'sleeping') {
        const until = startedAt + (8 - report.presence.sources.latitude.age_s) * 1000
        const remaining = until - Date.now()
        if (remaining > 0) {
          couchUntil = until
          couchExpiry = setTimeout(clearCouchCheck, remaining)
        }
      }
      if (beforeObservation === observationRevision) $cameraStore = report
      return cameraReport
    } catch (error) {
      if (!disposed && revision === cameraRevision) {
        cameraReport = null
        cameraReadError = requestMessage(error, 'Camera status unavailable. Refresh detection to check it.')
      } else dismissRequestToast(error)
    } finally {
      if (revision === cameraRevision) cameraReading = false
    }
  }

  function refreshOnReturn() {
    clearCouchCheck()
    visible = !document.hidden && document.visibilityState === 'visible'
    if (!visible) {
      calibrateResult = null
      return
    }
    // A save response may predate a change from another device. In-flight
    // saves do their own fresh read after receiving that response.
    viewRevision++
    personality = null
    autoConfig = null
    preferenceError = ''
    autoError = ''
    if (!saving) void loadCameraStatus()
    if (!savingAuto) void loadAutoConfig()
    if (!savingPreference) void loadPreferences()
  }

  async function checkAfterCameraChange() {
    // Returning to this tab during verification invalidates the old snapshot.
    // Finish that read first so a superseded reply cannot issue a shutdown warning.
    let revision, report
    do {
      revision = viewRevision
      report = await loadCameraStatus()
    } while (!disposed && revision !== viewRevision)
    return report
  }

  /** @param {boolean} enabled */
  async function toggleCamera(enabled) {
    if (saving || cameraReading || !cameraReport) return
    if (enabled && (cameraReport.configured !== false || cameraReport.enabled)) return
    saving = 'camera'
    cameraError = ''
    calibrateResult = null
    let accepted = false
    let reason = 'Could not confirm the camera change.'
    let failure
    let serviceRefusal = false
    try {
      const result = await apiPost('/api/camera/enable', { enabled })
      accepted = result?.status === 'ok'
      if (!accepted) {
        reason = cameraChangeReason(result?.code)
        serviceRefusal = result?.status === 'error'
        cameraError = reason
      }
    } catch (error) {
      failure = error
    }
    const report = disposed ? null : await checkAfterCameraChange()
    if (disposed) {
      // HTTP 200 service refusals have no transport notification of their own.
      if (serviceRefusal) addError(reason)
      return
    }
    if (!accepted || !report || report.configured !== enabled || report.enabled !== enabled) {
      cameraError = requestMessage(failure, reason)
      if (!report || report.configured !== false || report.enabled) {
        cameraError += ' Sensing may continue or resume after a restart.'
      }
    }
    saving = null
  }

  /** @param {Switch} key @param {boolean} value */
  async function savePreference(key, value) {
    if (!personality || savingPreference) return
    let revision = viewRevision
    savingPreference = key
    preferenceError = ''
    try {
      const result = checkedPreferences(await apiPost('/api/personality/settings', { [key]: value }))
      if (result[key] !== value) throw new Error('Preference not confirmed')
      if (revision === viewRevision) personality = result
    } catch (error) {
      if (!disposed) {
        do {
          revision = viewRevision
          await loadPreferences()
        } while (!disposed && revision !== viewRevision)
        if (disposed) return
        const detail = requestDetail(error, '')
        if (personality) preferenceError = 'Could not confirm the change. Showing the latest stored preferences.'
        if (detail && !preferenceError.includes(detail)) preferenceError += ' ' + detail
        if (!value && personality?.[key] !== false) {
          preferenceError += ' Sensing may continue or resume after a restart.'
        }
      }
    } finally {
      savingPreference = ''
      if (!disposed && revision !== viewRevision) void loadPreferences()
    }
  }

  async function calibrateLux() {
    if (saving || cameraReading || !cameraReport?.enabled || !couchConfirmed || Date.now() >= couchUntil) return
    saving = 'calibrate'
    calibrateResult = null
    try {
      const result = await apiPost('/api/camera/calibrate', {}, { timeout: 45000 })
      if (result?.status !== 'ok' || !Number.isFinite(result.exposure_value)
          || !validScore(result.measured_lux) || result.measured_lux <= 0) {
        throw new Error('Missing camera receipt')
      }
      calibrateResult = { ok: true, message: 'Saved camera baseline ' + Math.round(result.measured_lux) + ' out of 255.' }
    } catch (error) {
      if (disposed) return
      calibrateResult = { ok: false, message: requestMessage(error, 'HomeHub couldn’t confirm calibration. Check the baseline before trying again.') }
    }
    if (!disposed) await checkAfterCameraChange()
    saving = null
  }

  /** @param {number} n */
  function stepHours(n) {
    if (!autoConfig) return
    const next = Math.min(12, Math.max(1, autoConfig.override_timeout_hours + n))
    saveAutoConfig({ override_timeout_hours: next })
  }

  // Startup describes this backend boot only. Starting the service later
  // doesn't establish current detection. Show that separately for each source.
  const startupReasons = {
    camera_paused: 'Sleep held the Latitude camera at startup.',
    camera_unavailable: 'The Latitude camera was unavailable at startup.',
    camera_dependency_unavailable: 'Camera software was unavailable at startup.',
    camera_model_unavailable: 'A camera detection model was unavailable at startup.',
    camera_start_failed: 'The Latitude camera couldn’t start when HomeHub opened.',
    camera_pending: 'Camera access was still pending at startup.',
    camera_shutdown_unconfirmed: 'Camera release was unconfirmed at startup. Check the camera light.',
  }

  function startupNote(report) {
    const reason = report.startup_reason
    if (typeof reason !== 'string' || !Object.hasOwn(startupReasons, reason)) return ''
    return startupReasons[reason] + (report.startup_recovered === true ? ' The service started later.' : '')
  }

  function calibrationNote(reason) {
    const reasons = {
      not_calibrated: 'No saved camera calibration.',
      baseline_invalid: 'The saved brightness baseline is invalid.',
      exposure_incompatible: 'The saved calibration uses different exposure units than this camera.',
      exposure_unverified: 'The camera couldn’t verify the saved exposure.',
      setting_unavailable: 'HomeHub couldn’t read the saved calibration.',
    }
    return typeof reason === 'string' && Object.hasOwn(reasons, reason) ? reasons[reason] : 'Uncalibrated.'
  }

  // Use the explicit status response for the snapshot. Later Latitude socket
  // frames do not contain new desktop evidence or update a source's age.
  /** @param {any} report @param {'latitude'|'desktop'} source */
  function cameraCheck(report, source) {
    const latitude = source === 'latitude'
    const name = latitude ? 'Latitude' : 'Desktop'
    const state = report.reporting?.[source]
    if (latitude && report.shutdown_unconfirmed === true) return { name, label: 'Stop unconfirmed', fresh: false }
    if (state === 'paused' || (latitude && report.paused)) return { name, label: 'Paused', fresh: false }
    if (latitude && !report.enabled && report.configured === false) return { name, label: 'Off', fresh: false }
    if (state === 'stale') return { name, label: 'Stale report', fresh: false }
    const current = state === 'current'
    if ((latitude && !report.enabled) || (report.reporting !== undefined && !current)) {
      return { name, label: 'Unavailable', fresh: false }
    }
    const info = report.presence?.sources?.[source]
    // Older servers expose only the longer-lived room flag. Always require
    // a bounded age before displaying a room or enabling calibration.
    if ((!current && info?.fresh !== true) || !Number.isFinite(info?.age_s) || info.age_s < 0 || info.age_s > 8) {
      return { name, label: current ? 'Current report' : 'No recent report', fresh: current }
    }
    let label = 'Unknown'
    if (!latitude && info.detection_source === 'pose' && info.zone === 'bed') label = 'Bed'
    if (info.face_present === false && !info.zone) label = 'No person detected'
    if (info.face_present === true) {
      if (!info.zone) label = 'Person, room unknown'
      else if (latitude && info.zone === 'couch' && report.zone === 'couch' && report.last_detection === 'present') label = 'Couch'
      else if (!latitude && info.zone === 'desk') label = 'Desk'
      else if (!latitude && info.zone === 'bed') label = 'Bed'
    }
    if (current && label === 'Unknown') return { name, label: 'Room unconfirmed', fresh: false, current }
    return { name, label, fresh: label !== 'Unknown', current }
  }

  $: paused = $automation.house_state === 'sleeping' || !!(cameraReport?.paused || $cameraStore?.paused)
  $: cameraBusy = paused || !!(cameraReport?.calibrating || $cameraStore?.calibrating)
  $: if (cameraBusy) clearCouchCheck()
  $: couchConfirmed = couchUntil > 0 && !cameraBusy
  /** @param {unknown} value */
  function validScore(value) {
    return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 255
  }
</script>

<svelte:document on:visibilitychange={refreshOnReturn} />

<SettingsSection
  title="Automation"
  description="Choose how HomeHub detects activity and when it can change modes."
  icon={Sliders}
>
  {#if autoError}<p role="alert">{autoError}</p>{/if}
  {#if autoConfig}
    <SettingGroup title="Engine">
      <SettingRow label="Autonomous mode detection" hint="Let HomeHub change modes using activity and presence signals.">
        <SettingToggle
          label="Autonomous mode detection"
          checked={autoConfig.enabled}
          disabled={!!savingAuto}
          saving={savingAuto === 'enabled' ? '…' : undefined}
          onChange={(v) => saveAutoConfig({ enabled: v })}
        />
      </SettingRow>
      <SettingRow label="Manual override timeout" hint="How long to keep a mode you choose. Manual Sleep stays on until you wake HomeHub or choose another mode.">
        <div class="stepper">
          <SettingButton variant="ghost" ariaLabel="Decrease manual override timeout" disabled={!!savingAuto || autoConfig.override_timeout_hours <= 1} on:click={() => stepHours(-1)}>−</SettingButton>
          <span class="stepper-val" aria-live="polite">{savingAuto === 'timeout' ? '…' : autoConfig.override_timeout_hours + 'h'}</span>
          <SettingButton variant="ghost" ariaLabel="Increase manual override timeout" disabled={!!savingAuto || autoConfig.override_timeout_hours >= 12} on:click={() => stepHours(1)}>+</SettingButton>
        </div>
      </SettingRow>
    </SettingGroup>
  {/if}

  <PresenceLite />

  <SettingGroup title="Cameras" hint="The desktop camera can tell when you're at the desk or on the bed. Bed location alone never means you're asleep.">
    <SettingRow
      label="Latitude camera"
      hint="Checks for people in the living room and estimates brightness from the image."
    >
      {#if cameraReading && !saving}
        <SettingButton disabled ariaLabel="Latitude camera">Checking…</SettingButton>
      {:else if cameraReport?.enabled && cameraReport.configured !== true}
        <SettingButton disabled={!!saving} on:click={() => toggleCamera(false)}>Stop Latitude camera</SettingButton>
      {:else if cameraReport && cameraReport.configured !== null}
        <SettingToggle
          label="Latitude camera"
          checked={cameraReport.configured}
          disabled={!!saving || cameraReading}
          saving={saving === 'camera' ? '…' : undefined}
          onChange={toggleCamera}
        />
      {:else}
        <SettingButton disabled ariaLabel="Latitude camera">Unknown</SettingButton>
      {/if}
    </SettingRow>
    {#if cameraError}<p role="alert">{cameraError}</p>{/if}
    {#if visible && !cameraReading}
      <p class="muted-hint" role="status">
        {#if !cameraReport}
          {cameraReadError}
        {:else}
          Saved preference: {cameraReport.configured === null ? 'unknown' : cameraReport.configured ? 'on' : 'off'}.
          Camera service: {cameraReport.enabled ? 'enabled' : 'disabled'}.
          {#if cameraReport.configured && !cameraReport.enabled}The camera may start later.{/if}
          {#if !cameraReport.enabled}Check the camera light to verify capture stopped.{/if}
        {/if}
      </p>
      {#if cameraReport?.startup}<p class="muted-hint">{cameraReport.startup}</p>{/if}
    {/if}

    <SettingRow
      label="Camera detection"
      hint={visible && cameraReport && !cameraReading ? 'Last checked at ' + cameraReport.checkedAt + '. Current means a report in the previous eight seconds.' : 'Get a fresh report from HomeHub.'}
    >
      <SettingButton disabled={!!saving || cameraReading} on:click={loadCameraStatus}>Refresh detection</SettingButton>
    </SettingRow>
    {#if visible && cameraReport && !cameraReading}
      <div class="source-list" role="status">
        {#each cameraReport.sources as info}
          <span class="source-chip" class:stale={!info.fresh} class:located={['Couch', 'Desk', 'Bed'].includes(info.label)}>{info.name} · {info.label}{info.current ? ' · Current' : ''}</span>
        {/each}
      </div>
    {/if}

    {#if visible && cameraReport?.enabled}
      <SettingRow
        label="Camera brightness at last check"
        hint={cameraReading ? 'Checking the camera…'
          : paused ? 'Camera paused during Sleep.'
          : cameraReport.calibrated && cameraReport.baseline !== null
            ? 'Camera baseline ' + Math.round(cameraReport.baseline) + ' out of 255. The Lite measures lux separately.'
            : cameraReport.calibrationNote + ' Camera brightness won’t adjust the lights. Detection and Lite brightness work without calibration.'}
      >
        <span class="value-chip mono">
          {!cameraReading && !cameraBusy && cameraReport.brightness !== null ? Math.round(cameraReport.brightness) + ' / 255' : 'Unavailable'}
        </span>
      </SettingRow>

      <SettingRow
        label="Calibrate camera brightness"
        hint={paused ? 'Wait until HomeHub is awake.'
          : cameraBusy || saving === 'calibrate' ? 'Measuring brightness. Keep the lighting steady.'
            : couchConfirmed ? 'Latitude reported Couch. Use your usual room light and keep it steady for up to 45 seconds.'
              : 'Sit on the couch for about 20 seconds, then refresh detection. Latitude must confirm Couch. The Lite cannot confirm it for the camera.'}
      >
        <SettingButton
          variant="accent"
          loading={saving === 'calibrate'}
          disabled={!!saving || cameraReading || !couchConfirmed}
          on:click={calibrateLux}
        >
          {saving === 'calibrate' ? 'Sampling…' : 'Calibrate'}
        </SettingButton>
      </SettingRow>
    {/if}
    {#if visible && calibrateResult && (!calibrateResult.ok || (cameraReport && !cameraReading))}
      <p class="muted-hint" role={calibrateResult.ok ? 'status' : 'alert'}>{calibrateResult.message}</p>
    {/if}
  </SettingGroup>

  <SettingGroup title="Desktop camera and optional estimates" hint="These are saved choices. Both desktop features need the first switch on. The desktop checks for changes about every 30 seconds.">
    {#if personality}
      {#each switches as item (item.key)}
        <SettingRow label={item.label} hint={item.hint}>
          <SettingToggle
            label={item.label}
            checked={personality[item.key]}
            saving={savingPreference === item.key ? '…' : undefined}
            disabled={!!savingPreference}
            onChange={(v) => savePreference(item.key, v)}
          />
        </SettingRow>
      {/each}
      <p class="muted-hint">Turn off both desktop features to release the desktop webcam. Manage Latitude facial estimates in Personalization.</p>
    {/if}
    {#if preferenceError}<p role="alert">{preferenceError}</p>{/if}
  </SettingGroup>
</SettingsSection>

<style>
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
    min-width: 38px;
    text-align: center;
    font-variant-numeric: tabular-nums;
  }

  .source-list {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
    justify-content: flex-end;
  }

  .source-chip {
    display: inline-flex;
    padding: 3px 8px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid var(--border);
    color: var(--text-secondary);
    font-family: var(--font-body);
    font-size: 11px;
    font-weight: 500;
  }

  .source-chip.located {
    background: rgba(52, 211, 153, 0.14);
    border-color: rgba(52, 211, 153, 0.32);
    color: var(--success);
  }

  .source-chip.stale {
    background: rgba(251, 191, 36, 0.12);
    border-color: rgba(251, 191, 36, 0.36);
    color: rgb(251, 191, 36);
  }

  .value-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
    border-radius: 8px;
    background: rgba(255, 255, 255, 0.04);
    border: 1px solid var(--border);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 12px;
    font-weight: 600;
  }

  .value-chip.mono {
    font-family: ui-monospace, Menlo, Consolas, monospace;
  }

  .muted-hint {
    margin: 0 4px;
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-muted);
  }

  @media (max-width: 600px) {
    .stepper { box-sizing: border-box; display: grid; grid-template-columns: 52px minmax(0, 1fr) 52px; gap: 9px; align-items: center; width: 100%; min-width: 0; }
    .stepper :global(.settings-btn) { box-sizing: border-box; width: 100%; min-height: 52px; padding: 9px; font-size: 19px; }
    .stepper-val { min-width: 0; font-size: 17px; text-align: center; }
    .source-list { box-sizing: border-box; justify-content: flex-start; width: 100%; min-width: 0; gap: 8px; }
    .source-chip { display: inline-flex; align-items: center; min-height: 32px; max-width: 100%; padding: 6px 10px; font-size: 12px; line-height: 1.3; overflow-wrap: anywhere; }
    .value-chip { box-sizing: border-box; max-width: 100%; flex-wrap: wrap; padding: 8px 11px; font-size: 13px; line-height: 1.45; overflow-wrap: anywhere; }
    .muted-hint { margin: 2px 0; font-size: 13px; line-height: 1.5; }
  }
</style>
