<script>
  import { onMount, onDestroy } from 'svelte'
  import { Sliders, Camera, Brain } from 'lucide-svelte'
  import { camera as cameraStore } from '$lib/stores/camera.js'
  import { apiGet, apiPost } from '$lib/api.js'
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
      label: 'Personality enabled',
      hint: 'Turning this on can resume Latitude emotion detection, desktop presence and desktop emotion detection according to your saved preferences.',
    },
    {
      key: 'desktop_presence_enabled',
      label: 'Desktop presence',
      hint: 'Use the desktop webcam for presence. This leaves emotion detection unchanged.',
    },
    {
      key: 'desktop_emotion_enabled',
      label: 'Desktop emotion detection',
      hint: 'Use the desktop webcam for experimental facial estimates. This leaves presence detection unchanged.',
    },
  ])
  /** @typedef {typeof switches[number]['key']} Switch */
  /** @type {Record<Switch, boolean> | null} */
  let personality = null
  /** @type {any} */
  let calibrateResult = null
  /** @type {string | null} */
  let saving = null

  let savingPreference = ''
  let preferenceError = ''
  let disposed = false
  onDestroy(() => { disposed = true })

  /** @param {any} report @returns {Record<Switch, boolean>} */
  function checkedPreferences(report) {
    if (!switches.every(({ key }) => typeof report?.[key] === 'boolean')) {
      throw new Error('Incomplete sensing preferences')
    }
    return report
  }

  async function loadPreferences() {
    try {
      personality = checkedPreferences(await apiGet('/api/personality/settings'))
    } catch {
      personality = null
      preferenceError = 'Sensing preferences unavailable. Reload to check them.'
    }
  }

  onMount(async () => {
    void loadCameraStatus()
    await loadAutoConfig()
    if (!disposed) await loadPreferences()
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
    try {
      autoConfig = checkedAutoConfig(await apiGet('/api/automation/config?require_live=true', { cache: 'no-store' }))
    } catch {
      autoConfig = null
      autoError = 'Engine settings unavailable. Reload to check them.'
    }
  }

  /** @param {{enabled: boolean} | {override_timeout_hours: number}} updates */
  async function saveAutoConfig(updates) {
    if (!autoConfig || savingAuto) return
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
      autoConfig = saved
    } catch {
      if (!disposed) {
        await loadAutoConfig()
        if (autoConfig) autoError = 'Could not confirm the change. Showing the latest engine settings.'
      }
    } finally {
      savingAuto = ''
    }
  }

  // The shared telemetry can include an earlier startup read. Only a fresh
  // status report can confirm the preference and whether the service is running.
  /** @type {{ configured: boolean | null, enabled: boolean } | null} */
  let cameraReport = null
  let cameraReading = false
  let cameraRevision = 0
  let cameraError = ''

  async function loadCameraStatus() {
    const revision = ++cameraRevision
    cameraReading = true
    try {
      const report = await apiGet('/api/camera/status', { cache: 'no-store' })
      if (disposed || revision !== cameraRevision) return
      if (report?.status !== 'ok' || typeof report.enabled !== 'boolean') {
        throw new Error('Camera status unavailable')
      }
      cameraReport = {
        enabled: report.enabled,
        configured: typeof report.configured === 'boolean' ? report.configured : null,
      }
      $cameraStore = report
      return cameraReport
    } catch {
      if (!disposed && revision === cameraRevision) cameraReport = null
    } finally {
      if (revision === cameraRevision) cameraReading = false
    }
  }

  function refreshCameraOnReturn() {
    if (!document.hidden && !saving) void loadCameraStatus()
  }

  /** @param {boolean} enabled */
  async function toggleCamera(enabled) {
    if (saving || cameraReading || !cameraReport) return
    if (enabled && (cameraReport.configured !== false || cameraReport.enabled)) return
    saving = 'camera'
    cameraError = ''
    let accepted = false
    try {
      const result = await apiPost('/api/camera/enable', { enabled })
      accepted = result?.status === 'ok'
    } catch {
      // The change may have reached the camera even if the reply was lost.
    }
    if (disposed) return
    const report = await loadCameraStatus()
    if (!accepted || !report || report.configured !== enabled || report.enabled !== enabled) {
      cameraError = 'Could not confirm the camera change.'
      if (!report || report.configured !== false || report.enabled) {
        cameraError += ' Sensing may continue or resume after a restart.'
      }
    }
    saving = null
  }

  /** @param {Switch} key @param {boolean} value */
  async function savePreference(key, value) {
    if (!personality || savingPreference) return
    savingPreference = key
    preferenceError = ''
    try {
      const result = checkedPreferences(await apiPost('/api/personality/settings', { [key]: value }))
      if (result[key] !== value) throw new Error('Preference not confirmed')
      personality = result
    } catch {
      if (!disposed) {
        await loadPreferences()
        if (personality) preferenceError = 'Could not confirm the change. Showing the latest stored preferences.'
        if (!value && personality?.[key] !== false) {
          preferenceError += ' Sensing may continue or resume after a restart.'
        }
      }
    } finally {
      savingPreference = ''
    }
  }

  async function calibrateLux() {
    if (saving || cameraReading || !cameraReport?.enabled || $cameraStore?.paused) return
    saving = 'calibrate'
    calibrateResult = null
    try {
      calibrateResult = await apiPost('/api/camera/calibrate', {}, { timeout: 45000 })
    } catch (err) {
      calibrateResult = { status: 'error', detail: err instanceof Error ? err.message : 'failed' }
    }
    if (!disposed) await loadCameraStatus()
    saving = null
  }

  /** @param {number} n */
  function stepHours(n) {
    if (!autoConfig) return
    const next = Math.min(12, Math.max(1, autoConfig.override_timeout_hours + n))
    saveAutoConfig({ override_timeout_hours: next })
  }

  // Fused-presence chip — replaces the old Latitude-only `last_detection` read.
  // Priority: zone-specific labels (At desk / On couch) outrank the generic
  // "Present" so the chip names *where* the user is, not just that someone is
  // somewhere. Falls back to the legacy field if the presence block is absent
  // (e.g. fusion service not initialized).
  $: detectionChip = (() => {
    const p = $cameraStore?.presence
    if (!p) {
      const ld = $cameraStore?.last_detection
      if (ld === 'present') return { label: 'Present', tone: 'ok', via: null, conf: $cameraStore?.confidence }
      if (ld === 'absent') return { label: 'Absent', tone: '', via: null, conf: null }
      return { label: 'Unknown', tone: '', via: null, conf: null }
    }
    if (p.zone === 'couch') {
      return { label: 'On couch', tone: 'ok', via: 'latitude', conf: p.sources?.latitude?.face_confidence }
    }
    if (p.at_desk_fresh) {
      const src = p.at_desk_source ?? 'desktop'
      return { label: 'At desk', tone: 'ok', via: src, conf: p.sources?.[src]?.face_confidence }
    }
    if (p.strongly_present) {
      return { label: 'Present', tone: 'ok', via: null, conf: null }
    }
    return { label: 'Absent', tone: '', via: null, conf: null }
  })()
</script>

<svelte:document on:visibilitychange={refreshCameraOnReturn} />

<SettingsSection
  title="Automation"
  description="Master controls for autonomous behavior — what's allowed to drive the apartment without you."
  icon={Sliders}
>
  {#if autoError}<p role="alert">{autoError}</p>{/if}
  {#if autoConfig}
    <SettingGroup title="Engine">
      <SettingRow label="Autonomous mode detection" hint="Auto-flip between gaming / working / watching / relax based on process + camera + audio signals">
        <SettingToggle
          label="Autonomous mode detection"
          checked={autoConfig.enabled}
          disabled={!!savingAuto}
          saving={savingAuto === 'enabled' ? '…' : undefined}
          onChange={(v) => saveAutoConfig({ enabled: v })}
        />
      </SettingRow>
      <SettingRow label="Manual override timeout" hint="How long a manual mode choice sticks before auto-detection resumes">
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
      hint="The living room camera checks for people, identifies the couch area and measures ambient light."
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
    {#if !cameraReading}
      <p class="muted-hint" role="status">
        {#if !cameraReport}
          Camera status unavailable. Reload to check it.
        {:else}
          Saved preference: {cameraReport.configured === null ? 'unknown' : cameraReport.configured ? 'on' : 'off'}.
          Camera service: {cameraReport.enabled ? 'enabled' : 'disabled'}.
          {#if cameraReport.configured && !cameraReport.enabled}The camera may start later.{/if}
        {/if}
      </p>
    {/if}

    {#if cameraReport?.enabled && $cameraStore?.enabled}
      {#if $cameraStore.presence?.sources}
        <SettingRow label="Presence sources" hint="PresenceFusion lane freshness">
          <div class="source-list">
            {#each Object.entries($cameraStore.presence.sources) as [name, info]}
              <span class="source-chip" class:stale={!info.fresh}>
                {name} · {info.age_s?.toFixed(0) ?? '?'}s
              </span>
            {/each}
          </div>
        </SettingRow>
      {/if}

      <SettingRow label="Detection" hint="PresenceFusion verdict across both cameras — On couch from Latitude, At desk from desktop webcam.">
        <span class="value-chip" class:ok={detectionChip.tone === 'ok'}>
          {detectionChip.label}
          {#if detectionChip.via}
            <span class="value-sub">via {detectionChip.via}</span>
          {/if}
          {#if (detectionChip.conf ?? 0) > 0}
            <span class="value-sub">{((detectionChip.conf ?? 0) * 100).toFixed(0)}%</span>
          {/if}
        </span>
      </SettingRow>

      <SettingRow
        label="Ambient lux"
        hint={(() => {
          if ($cameraStore.calibrated && $cameraStore.baseline_lux != null) {
            return `lux ${($cameraStore.ema_lux ?? $cameraStore.ambient_lux ?? 0).toFixed(0)} / baseline ${$cameraStore.baseline_lux.toFixed(0)} → ×${($cameraStore.current_multiplier ?? 1).toFixed(2)}`
          }
          if ($cameraStore.calibrated) return 'Calibrated (pre-baseline) — recalibrate to anchor curve'
          return 'Uncalibrated — ambient light adjustment is inactive'
        })()}
      >
        <span class="value-chip mono">
          {$cameraStore.ema_lux?.toFixed(0) ?? $cameraStore.ambient_lux?.toFixed(0) ?? '--'} / 255
        </span>
      </SettingRow>

      <SettingRow
        label="Calibrate ambient light"
        hint={(() => {
          if (calibrateResult?.status === 'ok') {
            return `Calibrated: exposure ${calibrateResult.exposure_value?.toFixed(2)}, lux ~${calibrateResult.measured_lux?.toFixed(0)}`
          }
          if (calibrateResult?.status === 'error') return `Failed: ${calibrateResult.detail}`
          return 'Sit on the couch for about 20 seconds in comfortable room light. Then tap Calibrate and keep the lighting steady for up to 45 seconds.'
        })()}
      >
        <SettingButton
          variant="accent"
          loading={saving === 'calibrate'}
          disabled={!!saving || cameraReading || !!$cameraStore.paused}
          on:click={calibrateLux}
        >
          {saving === 'calibrate' ? 'Sampling…' : 'Calibrate'}
        </SettingButton>
      </SettingRow>

      {#if $cameraStore.paused}
        <p class="muted-hint">Camera paused during sleeping mode.</p>
      {/if}
    {/if}
  </SettingGroup>

  <SettingGroup title="Personality layer" hint="Stored preferences only. Both desktop features require Personality. The desktop agent checks for changes about every 30 seconds.">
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
      <p class="muted-hint">Turn off both desktop features to release the webcam. Manage Latitude emotion detection in Personalization.</p>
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
    background: rgba(52, 211, 153, 0.14);
    border: 1px solid rgba(52, 211, 153, 0.32);
    color: var(--success);
    font-family: var(--font-body);
    font-size: 11px;
    font-weight: 500;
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

  .value-chip.ok {
    background: rgba(52, 211, 153, 0.12);
    border-color: rgba(52, 211, 153, 0.30);
    color: var(--success);
  }

  .value-chip.mono {
    font-family: ui-monospace, Menlo, Consolas, monospace;
  }

  .value-sub {
    color: var(--text-muted);
    font-weight: 500;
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
    .value-sub { overflow-wrap: anywhere; }
    .muted-hint { margin: 2px 0; font-size: 13px; line-height: 1.5; }
  }
</style>
