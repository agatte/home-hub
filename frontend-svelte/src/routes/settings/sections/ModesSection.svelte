<script>
  import { onDestroy, onMount } from 'svelte'
  import { Palette } from 'lucide-svelte'
  import { apiGet, apiPost, apiPut, apiDelete } from '$lib/api.js'
  import { accessRefusal, dismissRequestToast, readFailureNotices, requestDetail } from '$lib/requestErrors.js'
  import { hueLifetime, sceneListPath } from '$lib/quietAtlas/controlDraft.js'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import SettingRow from '$lib/components/settings/SettingRow.svelte'
  import SettingButton from '$lib/components/settings/SettingButton.svelte'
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
    { key: 'social',   label: 'Social',    icon: '🎉', accent: 'rgba(244, 114, 182, 0.22)', hasBrightness: true,  hasVolume: true, hasSceneOverride: false },
    { key: 'gameday',  label: 'Game Day',  icon: '🏈', accent: 'rgba(52, 211, 153, 0.18)',  hasBrightness: false, hasVolume: true, hasSceneOverride: false },
  ]

  const VOLUME_SLIDER_MAX = 60
  const PERIODS = [
    { key: 'day',     label: 'Day' },
    { key: 'evening', label: 'Evening' },
    { key: 'night',   label: 'Night' },
  ]

  /** @type {Record<string, number> | null} */
  let modeBrightness = null
  /** @type {Record<string, {day: number, evening: number, night: number, fade_duration_s: number}> | null} */
  let modeVolume = null
  /** @type {any[] | null} */
  let modeSceneOverrides = null
  /** @type {any[]} */
  let allScenes = []
  let hueRead = { started: 0, hue_valid_for_ms: 0 }
  /** @type {Record<string, string>} */
  let loadFailures = {}
  // Keep the mode list stable during saves. Rebuilding the accordion props
  // can close an expanded panel while its values are being refreshed.
  $: hasOldSocialChoice = modeSceneOverrides?.some(row => row.mode === 'social')
  let mounted = true
  /** @type {string | null} */
  let saving = null
  let brightnessError = ''
  let volumeError = ''
  let sceneError = ''
  let libraryNote = ''

  const brightnessPath = '/api/automation/mode-brightness'
  const liveBrightnessPath = brightnessPath + '?require_live=true'
  const volumePath = '/api/automation/mode-volume'
  const overridesPath = '/api/automation/mode-scenes'

  async function readOverrides() {
    const data = await apiGet(overridesPath, { cache: 'no-store' })
    if (!Array.isArray(data?.overrides) || (data.status !== undefined && data.status !== 'ok')) throw new Error()
    const slots = new Set()
    for (const row of data.overrides) {
      const slot = row?.mode + '/' + row?.time_period
      // The API still stores older Social choices, even though the engine skips them.
      if (!MODES.some(m => (m.hasSceneOverride || m.key === 'social') && m.key === row?.mode) ||
          !PERIODS.some(p => p.key === row.time_period) || slots.has(slot) ||
          typeof row.scene_id !== 'string' || !row.scene_id.trim() ||
          !['bridge', 'preset', 'custom'].includes(row.scene_source) ||
          typeof row.scene_name !== 'string') throw new Error()
      slots.add(slot)
    }
    return data.overrides
  }

  // The picker keys rows by id. Keep source and ID together there, and send
  // the original ID to the override API. Only these two sources can run.
  function sceneChoices(data, hueReady) {
    if (!Array.isArray(data?.scenes) || (data.status !== undefined && data.status !== 'ok')) throw new Error()
    const keys = new Set()
    return data.scenes.flatMap(scene => {
      if (scene?.source === 'custom' || (scene?.source === 'bridge' && !hueReady)) return []
      const name = scene?.display_name || scene?.name
      const id = scene?.source + ':' + scene?.id
      if (!['bridge', 'preset'].includes(scene?.source) || typeof scene.id !== 'string' || !scene.id.trim() ||
          typeof name !== 'string' || !name.trim() || keys.has(id)) throw new Error()
      keys.add(id)
      return [{ id, sceneId: scene.id, source: scene.source, name }]
    })
  }

  async function loadScenes(refreshHue) {
    const started = Date.now()
    const data = await apiGet(sceneListPath(refreshHue), { cache: 'no-store' })
    if (!mounted) return
    const hueReady = hueLifetime(data, started, Date.now()) > 0
    allScenes = sceneChoices(data, hueReady)
    hueRead = { started, hue_valid_for_ms: data.hue_valid_for_ms }
    libraryNote = ''
    if (!hueReady && (data.hue_valid_for_ms !== undefined || data.scenes.some(s => s?.source === 'bridge'))) {
      libraryNote = 'Hue scenes were unavailable. Reload to check the bridge.'
    } else if (!allScenes.length) {
      libraryNote = 'No presets or Hue scenes were returned. Reload to check the scene list.'
    }
  }

  onDestroy(() => { mounted = false })

  onMount(async () => {
    try { modeBrightness = checkedBrightness(await apiGet(liveBrightnessPath)) } catch (error) {
      loadFailures['Brightness settings'] = requestDetail(error, 'Reload before editing.')
    }
    if (!mounted) return
    try { modeVolume = checkedVolume(await apiGet(volumePath)) } catch (error) {
      loadFailures['Volume settings'] = requestDetail(error, 'Reload before editing.')
    }
    if (!mounted) return
    try {
      modeSceneOverrides = await readOverrides()
    } catch (error) {
      loadFailures['Saved scene choices'] = requestDetail(error, 'Reload before editing.')
    }
    if (!mounted) return
    try {
      await loadScenes(false)
    } catch (error) {
      loadFailures['Scene list'] = requestDetail(error, 'Reload to choose another scene.')
    }
  })

  /** @param {string} mode */
  function summaryFor(mode, modeBrightness, modeVolume) {
    /** @type {string[]} */
    const parts = []
    if (modeBrightness && modeBrightness[mode] != null) {
      const target = mode === 'social' ? 'Gradient' : 'bri'
      parts.push(`${Math.round(modeBrightness[mode] * 100)}% ${target}`)
    }
    if (modeVolume && modeVolume[mode]) {
      const v = modeVolume[mode]
      parts.push(`vol ${v.day}/${v.evening}/${v.night}`)
    }
    return parts.join(' · ')
  }

  function checkedBrightness(values) {
    for (const mode of MODES) {
      if (!mode.hasBrightness) continue
      const value = values?.[mode.key]
      if (!Number.isFinite(value) || value < 0.3 || value > 1.5) {
        throw new Error('Invalid brightness settings')
      }
    }
    return values
  }

  function checkedVolume(values) {
    for (const mode of MODES) {
      if (!mode.hasVolume) continue
      const curve = values?.[mode.key]
      const levelsValid = PERIODS.every(({ key }) => {
        const level = curve?.[key]
        return Number.isInteger(level) && level >= 0 && level <= 100
      })
      const fade = curve?.fade_duration_s
      if (!levelsValid || !Number.isInteger(fade) || fade < 1 || fade > 30) {
        throw new Error('Invalid volume settings')
      }
    }
    return values
  }

  /** @param {string} mode @param {number} pct */
  async function saveModeBrightness(mode, pct) {
    if (!modeBrightness || saving) return
    const value = pct / 100
    saving = 'Saving ' + mode + ' brightness'
    brightnessError = ''
    try {
      const response = await apiPost(brightnessPath, { [mode]: value })
      if (response?.status !== 'ok' || response.config?.[mode] !== value) {
        throw new Error('Unconfirmed')
      }
      modeBrightness = checkedBrightness(response.config)
    } catch (error) {
      if (!mounted) return
      saving = 'Checking ' + mode + ' brightness'
      brightnessError = accessRefusal(error)
      try {
        modeBrightness = checkedBrightness(await apiGet(liveBrightnessPath))
        if (!mounted) return
        brightnessError = 'Brightness save unconfirmed. Showing the latest reported values. ' + requestDetail(error, '')
      } catch (readError) {
        if (!mounted) return dismissRequestToast(readError)
        modeBrightness = null
        brightnessError = [requestDetail(error, ''), 'Could not verify brightness.', requestDetail(readError, 'Reload before editing.')].filter(Boolean).join(' ')
      }
    } finally { saving = null }
  }

  /** @param {string} mode @param {string} key @param {number} value */
  async function saveModeVolume(mode, key, value) {
    if (!modeVolume?.[mode] || saving) return
    saving = 'Saving ' + mode + ' ' + (key === 'fade_duration_s' ? 'fade duration' : key + ' volume')
    volumeError = ''
    try {
      const response = await apiPost(volumePath, { [mode]: { [key]: value } })
      if (response?.status !== 'ok' || response.config?.[mode]?.[key] !== value) {
        throw new Error('Unconfirmed')
      }
      modeVolume = checkedVolume(response.config)
    } catch (error) {
      if (!mounted) return
      saving = 'Checking ' + mode + ' volume'
      volumeError = accessRefusal(error)
      try {
        modeVolume = checkedVolume(await apiGet(volumePath))
        if (!mounted) return
        volumeError = 'Volume save unconfirmed. Showing the latest reported values. ' + requestDetail(error, '')
      } catch (readError) {
        if (!mounted) return dismissRequestToast(readError)
        modeVolume = null
        volumeError = [requestDetail(error, ''), 'Could not verify volume.', requestDetail(readError, 'Reload before editing.')].filter(Boolean).join(' ')
      }
    } finally { saving = null }
  }

  /** @param {any[]} overrides @param {string} mode @param {string} period */
  function getOverride(overrides, mode, period) {
    const saved = overrides.find(o => o.mode === mode && o.time_period === period)
    return saved ? {
      id: saved.scene_source + ':' + saved.scene_id,
      source: saved.scene_source,
      name: saved.scene_name.trim() || 'Saved scene',
    } : null
  }

  /** @param {string} mode @param {string} period @param {any} scene */
  async function saveScene(mode, period, scene) {
    if (saving || !modeSceneOverrides || (!scene && !getOverride(modeSceneOverrides, mode, period))) return
    if (scene && !MODES.some(m => m.key === mode && m.hasSceneOverride)) return
    saving = 'Saving ' + mode + ' ' + period + ' scene'
    sceneError = ''
    // A stored ID is not proof that Hue still offers the scene. Recheck
    // expired bridge choices once, before issuing any write.
    if (scene?.source === 'bridge' && !hueLifetime(hueRead, hueRead.started, Date.now())) {
      try {
        await loadScenes(true)
      } catch (error) {
        if (!mounted) return dismissRequestToast(error)
        allScenes = allScenes.filter(choice => choice.source !== 'bridge')
        sceneError = 'Hue scene not saved. ' + requestDetail(error, 'Reload to check the bridge.')
        saving = null
        return
      }
      if (!mounted) return
      const latest = allScenes.find(choice => choice.source === 'bridge' && choice.sceneId === scene.sceneId)
      if (!latest || !hueLifetime(hueRead, hueRead.started, Date.now())) {
        sceneError = 'Hue scene not saved. The bridge could not confirm it. Choose another scene or reload.'
        saving = null
        return
      }
      scene = latest
    }
    const path = `${overridesPath}/${mode}/${period}`
    let writeError = null
    try {
      const result = scene ? await apiPut(path, {
        scene_id: scene.sceneId, scene_source: scene.source, scene_name: scene.name,
      }) : await apiDelete(path)
      if (result?.status !== 'ok') throw new Error()
    } catch (error) {
      writeError = error ?? new Error()
    }
    if (!mounted) return
    saving = 'Checking ' + mode + ' ' + period + ' scene'
    sceneError = accessRefusal(writeError)
    const problem = () => writeError ? requestDetail(writeError, 'HomeHub did not confirm the request.') : ''
    try {
      const latest = await readOverrides()
      if (!mounted) return
      modeSceneOverrides = latest
      const saved = getOverride(latest, mode, period)
      if (writeError || saved?.id !== scene?.id) {
        sceneError = 'Scene change unconfirmed. Showing the latest saved choices. ' + problem()
      }
    } catch (error) {
      if (!mounted) return dismissRequestToast(error)
      modeSceneOverrides = null
      sceneError = ['Scene change unconfirmed.', problem(),
        requestDetail(error, 'Reload to check saved choices before editing.')].filter(Boolean).join(' ')
    } finally { saving = null }
  }
</script>

<SettingsSection
  title="Modes"
  description="Adjust brightness, volume and lighting scenes by mode."
  icon={Palette}
>
  {#each readFailureNotices(loadFailures) as problem}
    <p role="alert">{problem}</p>
  {/each}
  {#if saving}<p role="status">{saving}…</p>{/if}
  {#if brightnessError}<p role="alert">{brightnessError}</p>{/if}
  {#if volumeError}<p role="alert">{volumeError}</p>{/if}
  {#if sceneError}<p role="alert">{sceneError}</p>{/if}
  {#if libraryNote}<p role="status">{libraryNote}</p>{/if}
  <fieldset class="mode-stack" disabled={saving !== null} aria-label="Mode settings">
    {#each MODES as mode (mode.key)}
      {#if (mode.hasBrightness && modeBrightness) || (mode.hasVolume && modeVolume) ||
           (mode.hasSceneOverride && modeSceneOverrides) || (mode.key === 'social' && hasOldSocialChoice)}
        <ModeAccordion
          mode={mode.key}
          label={mode.label}
          icon={mode.icon}
          accent={mode.accent}
          summary={summaryFor(mode.key, modeBrightness, modeVolume)}
          expanded={mode.key === 'gaming'}
        >
          {#if mode.hasBrightness && modeBrightness}
            <SettingGroup
              title={mode.key === 'social' ? 'Bedroom Gradient brightness' : 'Brightness multiplier'}
              hint={mode.key === 'social'
                ? 'Adjusts the bedroom Gradient when available. The main Social palette stays fixed. Below 100%, this also limits Alexa and guest brightness steps.'
                : 'Range 30–150% of the per-light baseline. >100% boosts the curve.'}
            >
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
            {@const levels = modeVolume[mode.key]}
            {@const high = PERIODS.filter(p => levels[p.key] > VOLUME_SLIDER_MAX).map(p => p.label + ' ' + levels[p.key])}
            <SettingGroup title="Sonos volume by period" hint="Volume fades when the mode changes. Sleep sets it to 0. Do Not Disturb suppresses the fade.">
              {#if high.length}
                <small>{high.join(', ')} {high.length === 1 ? 'is' : 'are'} above the slider limit of {VOLUME_SLIDER_MAX}. Adjusting a listed slider lowers the saved volume.</small>
              {/if}
              <PeriodSliders
                periods={PERIODS}
                max={VOLUME_SLIDER_MAX}
                values={levels}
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
                    if (!modeVolume) return
                    const input = /** @type {HTMLInputElement} */ (e.currentTarget)
                    const value = input.valueAsNumber
                    input.valueAsNumber = modeVolume[mode.key].fade_duration_s
                    if (Number.isFinite(value)) saveModeVolume(mode.key, 'fade_duration_s', value)
                  }}
                  aria-label="{mode.label} fade duration seconds"
                />
                <span class="fade-unit">seconds</span>
              </div>
            </SettingGroup>
          {/if}


          {#if mode.key === 'social' && modeSceneOverrides}
            <SettingGroup title="Social lighting" hint="Social uses its own lighting palette. Saved scenes for each period have no effect.">
              {#each PERIODS as period (period.key)}
                {@const selected = getOverride(modeSceneOverrides, mode.key, period.key)}
                {#if selected}
                  <SettingRow label={period.label} hint={selected.name}>
                    <SettingButton
                      ariaLabel="Remove Social {period.label} scene"
                      on:click={() => saveScene(mode.key, period.key, null)}
                    >Remove</SettingButton>
                  </SettingRow>
                {/if}
              {/each}
            </SettingGroup>
          {:else if mode.hasSceneOverride && modeSceneOverrides}
            <SettingGroup title="Scene override by period" hint="Choose a preset or Hue scene for each period. Default clears the saved choice.">
              <div class="scene-row">
                {#each PERIODS as period (period.key)}
                  {@const selected = getOverride(modeSceneOverrides, mode.key, period.key)}
                  <div class="scene-col">
                    <span class="scene-col-label">{period.label}</span>
                    {#if selected || allScenes.length}
                      <ScenePickerPopover
                        scenes={allScenes}
                        {selected}
                        onPick={(s) => saveScene(mode.key, period.key, s)}
                        onClear={() => saveScene(mode.key, period.key, null)}
                      />
                    {:else}
                      <span>Default</span>
                    {/if}
                    {#if selected?.source === 'custom'}
                      <small>Modes cannot apply custom scenes. Choose a preset or Hue scene, or select Default to clear this choice.</small>
                    {/if}
                  </div>
                {/each}
              </div>
            </SettingGroup>
          {/if}
        </ModeAccordion>
      {/if}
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
