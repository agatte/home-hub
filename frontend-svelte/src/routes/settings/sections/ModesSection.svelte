<script>
  import { onMount } from 'svelte'
  import { Palette } from 'lucide-svelte'
  import { apiGet, apiPut, apiDelete } from '$lib/api.js'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import SettingGroup from '$lib/components/settings/SettingGroup.svelte'
  import ModeAccordion from '$lib/components/settings/ModeAccordion.svelte'
  import PeriodSliders from '$lib/components/settings/PeriodSliders.svelte'
  import ScenePickerPopover from '$lib/components/settings/ScenePickerPopover.svelte'
  import Slider from '$lib/components/Slider.svelte'

  /** @typedef {{key: string, label: string, icon: string, accent: string, hasBrightness: boolean, hasVolume: boolean, hasSceneOverride: boolean}} ModeDef */

  /** @type {ModeDef[]} */
  const MODES = [
    { key: 'gaming',   label: 'Gaming',    icon: '🎮', accent: 'rgba(74, 108, 247, 0.22)',  hasBrightness: true,  hasVolume: true, hasSceneOverride: true  },
    { key: 'working',  label: 'Working',   icon: '💻', accent: 'rgba(74, 108, 247, 0.18)',  hasBrightness: true,  hasVolume: true, hasSceneOverride: true  },
    { key: 'watching', label: 'Watching',  icon: '🎬', accent: 'rgba(190, 165, 235, 0.20)', hasBrightness: true,  hasVolume: true,  hasSceneOverride: true  },
    { key: 'relax',    label: 'Relax',     icon: '🛋️', accent: 'rgba(251, 191, 36, 0.18)',  hasBrightness: true,  hasVolume: true, hasSceneOverride: true  },
    { key: 'cooking',  label: 'Cooking',   icon: '🍳', accent: 'rgba(248, 113, 113, 0.18)', hasBrightness: true,  hasVolume: true, hasSceneOverride: true  },
    { key: 'social',   label: 'Social',    icon: '🎉', accent: 'rgba(244, 114, 182, 0.22)', hasBrightness: true,  hasVolume: true, hasSceneOverride: true  },
    { key: 'gameday',  label: 'Game Day',  icon: '🏈', accent: 'rgba(52, 211, 153, 0.18)',  hasBrightness: false, hasVolume: true, hasSceneOverride: false },
  ]

  const PERIODS = [
    { key: 'day',     label: 'Day' },
    { key: 'evening', label: 'Evening' },
    { key: 'night',   label: 'Night' },
  ]

  /** @type {Record<string, number> | null} */
  let modeBrightness = null
  /** @type {Record<string, {day: number, evening: number, night: number, fade_duration_s: number}> | null} */
  let modeVolume = null
  /** @type {any[]} */
  let modeSceneOverrides = []
  /** @type {any[]} */
  let allScenes = []
  /** @type {string | null} */
  let saving = null
  let saveError = ''

  onMount(async () => {
    try { modeBrightness = await readBrightness() } catch {
      saveError = 'Brightness settings unavailable. Reload before editing.'
    }
    try { modeVolume = await apiGet('/api/automation/mode-volume') } catch {}
    try {
      const data = /** @type {any} */ (await apiGet('/api/automation/mode-scenes'))
      modeSceneOverrides = data.overrides || []
    } catch {}
    try {
      const data = /** @type {any} */ (await apiGet('/api/scenes'))
      allScenes = data.scenes || []
    } catch {}
  })

  /** @param {string} mode */
  function summaryFor(mode, modeBrightness, modeVolume) {
    /** @type {string[]} */
    const parts = []
    if (modeBrightness && modeBrightness[mode] != null) {
      parts.push(`${Math.round(modeBrightness[mode] * 100)}% bri`)
    }
    if (modeVolume && modeVolume[mode]) {
      const v = modeVolume[mode]
      parts.push(`vol ${v.day}/${v.evening}/${v.night}`)
    }
    return parts.join(' · ')
  }

  async function readBrightness() {
    const values = await apiGet('/api/automation/mode-brightness')
    // Missing multipliers would be reset to defaults by the server.
    if (!MODES.every(mode => !mode.hasBrightness || Number.isFinite(values?.[mode.key]))) {
      throw new Error('Incomplete brightness settings')
    }
    return values
  }

  /** @param {string} mode @param {number} pct */
  async function saveModeBrightness(mode, pct) {
    if (!modeBrightness || saving) return
    const next = { ...modeBrightness, [mode]: pct / 100 }
    saving = mode + ' brightness'
    saveError = ''
    try {
      const response = await apiPut('/api/automation/mode-brightness', next)
      if (response?.status !== 'ok') throw new Error('Unconfirmed')
      modeBrightness = next
    } catch {
      try {
        modeBrightness = await readBrightness()
        saveError = 'Brightness save unconfirmed. Showing the latest reported values.'
      } catch {
        modeBrightness = null
        saveError = 'Could not verify brightness. Reload before editing.'
      }
    } finally { saving = null }
  }

  /** @param {string} mode @param {string} key @param {number} value */
  async function saveModeVolume(mode, key, value) {
    if (!modeVolume?.[mode] || saving) return
    const current = modeVolume[mode]
    if (![current.day, current.evening, current.night, current.fade_duration_s].every(Number.isInteger)) {
      saveError = 'Incomplete volume settings. Reload before editing.'
      return
    }
    const curve = { ...modeVolume[mode], [key]: value }
    saving = mode + ' ' + (key === 'fade_duration_s' ? 'fade duration' : key + ' volume')
    saveError = ''
    try {
      const response = await apiPut('/api/automation/mode-volume', { [mode]: curve })
      if (response?.status !== 'ok') throw new Error('Unconfirmed')
      modeVolume = { ...modeVolume, [mode]: curve }
    } catch {
      try {
        modeVolume = await apiGet('/api/automation/mode-volume')
        if (!modeVolume?.[mode]) throw new Error('Volume unavailable')
        saveError = 'Volume save unconfirmed. Showing the latest reported values.'
      } catch {
        modeVolume = null
        saveError = 'Could not verify volume. Reload before editing.'
      }
    } finally { saving = null }
  }

  /** @param {any[]} overrides @param {string} mode @param {string} period */
  function getOverride(overrides, mode, period) {
    const saved = overrides.find(o => o.mode === mode && o.time_period === period)
    return saved ? { id: saved.scene_id, source: saved.scene_source, name: saved.scene_name } : null
  }

  /** @param {string} mode @param {string} period @param {any} scene */
  async function setScene(mode, period, scene) {
    if (saving) return
    saving = mode + ' ' + period + ' scene'
    saveError = ''
    try {
      await apiPut(`/api/automation/mode-scenes/${mode}/${period}`, {
        scene_id: scene.id,
        scene_source: scene.source,
        scene_name: scene.display_name || scene.name,
      })
      const data = /** @type {any} */ (await apiGet('/api/automation/mode-scenes'))
      modeSceneOverrides = data.overrides || []
    } catch { saveError = 'Scene change unconfirmed. Reload to check the saved override.' }
    finally { saving = null }
  }

  /** @param {string} mode @param {string} period */
  async function clearScene(mode, period) {
    if (saving) return
    saving = mode + ' ' + period + ' scene'
    saveError = ''
    try {
      await apiDelete(`/api/automation/mode-scenes/${mode}/${period}`)
      const data = /** @type {any} */ (await apiGet('/api/automation/mode-scenes'))
      modeSceneOverrides = data.overrides || []
    } catch { saveError = 'Scene change unconfirmed. Reload to check the saved override.' }
    finally { saving = null }
  }
</script>

<SettingsSection
  title="Modes"
  description="Brightness, volume, and scene mapping — one card per mode. Tap to expand."
  icon={Palette}
>
  {#if saving}<p role="status">Saving {saving}…</p>{/if}
  {#if saveError}<p role="alert">{saveError}</p>{/if}
  <fieldset class="mode-stack" disabled={saving !== null} aria-label="Mode settings">
    {#each MODES as mode (mode.key)}
      <ModeAccordion
        mode={mode.key}
        label={mode.label}
        icon={mode.icon}
        accent={mode.accent}
        summary={summaryFor(mode.key, modeBrightness, modeVolume)}
        expanded={mode.key === 'gaming'}
      >
        {#if mode.hasBrightness && modeBrightness}
          <SettingGroup title="Brightness multiplier" hint="Range 30–150% of the per-light baseline. >100% boosts the curve.">
            <div class="brightness-row">
              <span class="brightness-value">{Math.round((modeBrightness[mode.key] ?? 1.0) * 100)}%</span>
              <Slider
                value={Math.round((modeBrightness[mode.key] ?? 1.0) * 100)}
                liveUpdate={false}
                min={30}
                max={150}
                onChange={(v) => saveModeBrightness(mode.key, v)}
              />
            </div>
          </SettingGroup>
        {/if}

        {#if mode.hasVolume && modeVolume && modeVolume[mode.key]}
          <SettingGroup title="Sonos volume by period" hint="Smooth fade on mode change. Sleeping is forced to 0; DND suppresses fade.">
            <PeriodSliders
              periods={PERIODS}
              values={modeVolume[mode.key]}
              onChange={(key, v) => saveModeVolume(mode.key, key, v)}
            />
            <div class="fade-row">
              <span class="fade-label">Fade duration</span>
              <input
                type="number"
                class="fade-input"
                min="1"
                max="30"
                value={modeVolume[mode.key].fade_duration_s}
                on:change={(e) => {
                  const v = Number(/** @type {HTMLInputElement} */ (e.currentTarget).value)
                  if (Number.isFinite(v)) saveModeVolume(mode.key, 'fade_duration_s', v)
                }}
                aria-label="{mode.label} fade duration seconds"
              />
              <span class="fade-unit">seconds</span>
            </div>
          </SettingGroup>
        {/if}


        {#if mode.hasSceneOverride}
          <SettingGroup title="Scene override by period" hint="Map a Hue scene to this mode at each time of day. Overrides default automation lighting.">
            <div class="scene-row">
              {#each PERIODS as period (period.key)}
                <div class="scene-col">
                  <span class="scene-col-label">{period.label}</span>
                  <ScenePickerPopover
                    scenes={allScenes}
                    selected={getOverride(modeSceneOverrides, mode.key, period.key)}
                    onPick={(s) => setScene(mode.key, period.key, s)}
                    onClear={() => clearScene(mode.key, period.key)}
                  />
                </div>
              {/each}
            </div>
          </SettingGroup>
        {/if}
      </ModeAccordion>
    {/each}
  </fieldset>
</SettingsSection>

<style>
  .mode-stack {
    margin: 0;
    padding: 0;
    border: 0;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .brightness-row {
    display: grid;
    grid-template-columns: 48px 1fr;
    gap: 12px;
    align-items: center;
  }

  .brightness-value {
    font-family: var(--font-body);
    font-size: 13px;
    font-weight: 600;
    color: var(--text-primary);
    font-variant-numeric: tabular-nums;
  }

  .fade-row {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-top: 4px;
    padding-top: 12px;
    border-top: 1px solid var(--border);
  }

  .fade-label {
    flex: 1;
    font-family: var(--font-body);
    font-size: 12px;
    color: var(--text-muted);
  }

  .fade-input {
    width: 64px;
    padding: 6px 10px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--bg-secondary);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 13px;
    text-align: center;
    outline: none;
    color-scheme: dark;
  }

  .fade-input:focus {
    border-color: var(--accent);
  }

  .fade-input:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }

  .fade-unit {
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--text-muted);
  }


  .scene-row {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
  }

  .scene-col {
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-width: 0;
  }

  .scene-col-label {
    font-family: var(--font-body);
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--text-muted);
  }

  @media (max-width: 540px) {
    .scene-row {
      grid-template-columns: 1fr;
    }
  }
</style>
