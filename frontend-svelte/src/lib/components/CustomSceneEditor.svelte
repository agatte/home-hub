<script>
  import { onMount } from 'svelte'
  import { get } from 'svelte/store'
  import { apiGet, apiPost, apiPut, apiDelete } from '$lib/api.js'
  import { requestDetail } from '$lib/requestErrors.js'
  import { lights } from '$lib/stores/lights.js'
  import { hueToHsl, ctToColor } from '$lib/utils/lightColor.js'
  import { SCENE_CATEGORIES } from '$lib/theme.js'
  import { draftColorMode, withDraftColor, scenePreviewRows } from '$lib/quietAtlas/scenePreview.js'
  import QuietAtlasScenePreview from './QuietAtlasScenePreview.svelte'
  import { Camera, Save, Trash2, X } from 'lucide-svelte'

  /** @type {number | null} numeric db id when editing, null when creating */
  export let editingId = null
  /** @type {() => void} */
  export let onSave = () => {}
  /** @type {() => void} */
  export let onCancel = () => {}
  // The redesigned library saves drafts without making live per-light writes.
  // Saved scenes can use the server's timed Try It operation.
  export let libraryOnly = false
  export let available = true
  export let saving = false
  let mounted = false
  let generation = 0
  let previewing = false
  /** @type {number | null | undefined} Undefined until the requested draft has loaded. */
  let loadedId

  let name = ''
  let category = 'custom'
  /** @type {string | null} */
  let effect = null
  /** @type {Record<string, {on: boolean, bri?: number, hue?: number, sat?: number, ct?: number}>} */
  let lightStates = {}
  /** @type {Array<{name: string, display_name: string}>} */
  let availableEffects = []
  let error = ''
  let effectError = ''
  let previewError = ''
  let previousError = ''

  const CATEGORY_OPTIONS = Object.entries(SCENE_CATEGORIES).map(([id, meta]) => ({
    id, label: meta.label,
  }))

  function captureCurrent() {
    if (!locked) lightStates = currentStates()
  }

  function currentStates() {
    const live = get(lights)
    /** @type {typeof lightStates} */
    const snapshot = {}
    for (const [id, l] of Object.entries(live)) {
      if (libraryOnly && (l.reachable !== true || typeof l.on !== 'boolean' || !/^[1-6]$/.test(id))) continue
      if (l.colormode === 'ct' && l.ct) {
        snapshot[id] = { on: l.on, bri: l.bri, ct: l.ct }
      } else {
        snapshot[id] = { on: l.on, bri: l.bri, hue: l.hue, sat: l.sat }
      }
    }
    return snapshot
  }

  /** @param {string} id @param {{ct:number}|{hue:number,sat:number}} color */
  function changeDraftColor(id, color) {
    if (!libraryOnly || locked || !/^[1-6]$/.test(id) || lightStates[id]?.on !== true) return
    lightStates = { ...lightStates, [id]: withDraftColor(lightStates[id], color) }
  }

  /** @param {string} id @param {string} mode */
  function chooseColorMode(id, mode) {
    if (mode === 'color') changeDraftColor(id, { hue: 8000, sat: 140 })
    else if (mode === 'temperature') changeDraftColor(id, { ct: 350 })
  }

  function previewColor(state) {
    if (!state?.on) return 'var(--text-muted)'
    if (libraryOnly) {
      return scenePreviewRows({ '1': state }).find(row => row.id === '1')?.color ?? 'var(--text-muted)'
    }
    if (state.ct) return ctToColor(state.ct)
    if (state.hue != null && state.sat != null) {
      return hueToHsl(state.hue, state.sat, state.bri ?? 200)
    }
    return 'var(--text-muted)'
  }

  function lightName(id) {
    return get(lights)[id]?.name ?? `Light ${id}`
  }

  onMount(() => {
    mounted = true
    void loadEffects()
    return () => { mounted = false; generation++ }
  })

  // Classic can select a different scene without remounting the editor.
  // A generation also covers a switch away and back to the same ID.
  $: if (mounted) void loadScene(editingId)
  $: loaded = loadedId === editingId
  $: locked = saving || previewing || !available || !loaded

  async function loadEffects() {
    try {
      const data = await apiGet('/api/scenes/effects')
      if (data?.available === true && Array.isArray(data.effects)) availableEffects = data.effects
      else effectError = 'Effect choices unavailable. Check the Hue bridge before choosing an effect.'
    } catch (failure) {
      effectError = 'Effect choices unavailable. ' + requestDetail(failure, 'Check the Hue bridge.')
    }
  }

  /** @param {number | null} id */
  async function loadScene(id) {
    const ticket = ++generation
    loadedId = undefined
    error = ''
    previewError = ''
    name = ''
    category = 'custom'
    effect = null
    lightStates = {}
    if (id === null) {
      if (available) lightStates = currentStates()
      loadedId = null
      return
    }
    try {
      const resp = await apiGet('/api/scenes/custom')
      if (ticket !== generation) return
      if (!Array.isArray(resp?.scenes)) throw new Error()
      const scene = resp.scenes.find((s) => s?.id === id)
      if (scene) {
        name = scene.name
        category = scene.category || 'custom'
        effect = scene.effect || null
        lightStates = scene.light_states || {}
        loadedId = id
      } else error = 'Scene no longer exists'
    } catch (failure) {
      const reason = requestDetail(failure, 'Refresh the library and reopen the scene.')
      if (ticket === generation) error = 'Saved scene unavailable. ' + reason
    }
  }

  async function preview() {
    if (libraryOnly || !available || saving || previewing || loadedId !== editingId) return
    const ticket = generation
    previewing = true
    previewError = ''
    // Classic sends one request per light. Stop before the next write if
    // the owner selected a different draft while a request was pending.
    const targets = Object.entries(lightStates)
    let unconfirmed = 0
    let reason = ''
    for (const [id, state] of targets) {
      if (ticket !== generation) break
      try {
        const result = await apiPut(`/api/lights/${id}`, { ...state, transitiontime: 4 })
        if (result?.status !== 'ok' || result.light_id !== id) unconfirmed++
      } catch (failure) {
        unconfirmed++
        if (!mounted) break
        const detail = requestDetail(failure, '')
        if (!reason) reason = detail
      }
    }
    previewing = false
    if (ticket !== generation) {
      if (mounted) previousError = 'The previous scene preview may have changed some lights. Check your lights.' + (reason ? ' ' + reason : '')
    } else if (unconfirmed) {
      previewError = `Preview unconfirmed for ${unconfirmed} of ${targets.length} lights. ` +
        (reason || 'Check your lights before trying again.')
    }
  }

  async function save() {
    if (!available || saving || previewing || loadedId !== editingId) return
    if (!name.trim()) {
      error = 'Name is required'
      return
    }
    if (Object.keys(lightStates).length === 0) {
      error = 'No light states captured — click Capture Current'
      return
    }

    const id = loadedId
    const ticket = generation
    saving = true
    error = ''
    const body = {
      name: name.trim(),
      light_states: lightStates,
      category,
      effect: effect || null,
    }

    try {
      if (id != null) {
        const result = await apiPut(`/api/scenes/custom/${id}`, body)
        if (result?.status !== 'ok' || result.id !== id) throw new Error()
      } else {
        const result = await apiPost('/api/scenes/custom', body)
        if (result?.status !== 'ok' || !Number.isSafeInteger(result.id) || result.id < 1 || result.name !== body.name) throw new Error()
      }
    } catch (e) {
      if (!mounted) return
      const reason = requestDetail(e, 'Refresh the library before saving again.')
      if (ticket === generation) error = 'Save unconfirmed. ' + reason
      else previousError = 'Previous scene save unconfirmed. ' + reason
      return
    } finally { saving = false }
    if (ticket === generation) onSave()
  }

  async function remove() {
    if (loadedId == null || loadedId !== editingId || !available || saving || previewing) return
    if (!confirm(`Delete scene "${name}"?`)) return
    const ticket = generation
    saving = true
    try {
      const result = await apiDelete(`/api/scenes/custom/${loadedId}`)
      if (result?.status !== 'ok') throw new Error()
    } catch (e) {
      if (!mounted) return
      const reason = requestDetail(e, 'Refresh the library before deleting again.')
      if (ticket === generation) error = 'Delete unconfirmed. ' + reason
      else previousError = 'Previous scene deletion unconfirmed. ' + reason
      return
    } finally { saving = false }
    if (ticket === generation) onSave()
  }
</script>

<div class="scene-editor">
  <div class="editor-header">
    <span class="editor-title">{editingId != null ? 'Edit scene' : 'New scene'}</span>
    <button class="icon-btn" on:click={onCancel} disabled={saving || previewing} aria-label="Cancel">
      <X size={14} strokeWidth={2} />
    </button>
  </div>

  <div class="editor-row">
    <input
      class="editor-input name-input"
      type="text"
      placeholder="Scene name"
      bind:value={name}
      maxlength="100"
      aria-label="Scene name"
      disabled={locked}
    />
  </div>

  <div class="editor-row editor-row-split">
    <label class="field">
      <span class="field-label">Category</span>
      <select class="editor-select" bind:value={category} disabled={locked}>
        {#each CATEGORY_OPTIONS as opt}
          <option value={opt.id}>{opt.label}</option>
        {/each}
      </select>
    </label>

    <label class="field">
      <span class="field-label">Effect</span>
      <select class="editor-select" bind:value={effect} disabled={locked}>
        <option value={null}>None</option>
        {#if effect && !availableEffects.some(e => e.name === effect)}
          <option value={effect}>Saved effect (unavailable)</option>
        {/if}
        {#each availableEffects as e}
          <option value={e.name}>{e.display_name}</option>
        {/each}
      </select>
    </label>
  </div>

  {#if effectError}<p class="draft-note" role="status">{effectError}</p>{/if}

  <div class="editor-capture">
    <button class="capture-btn" on:click={captureCurrent} disabled={locked} title="Snapshot the current live light state">
      <Camera size={13} strokeWidth={1.8} />
      Capture current
    </button>
    <span class="capture-hint">{Object.keys(lightStates).length} lights captured</span>
  </div>

  {#if libraryOnly && loaded}
    <QuietAtlasScenePreview rows={scenePreviewRows(lightStates)} title="Draft apartment preview" />
    <p class="draft-note">Adjust the saved scene below without changing your lights. Save first, then use Try It for a temporary physical preview.</p>
  {/if}

  <div class="preview-dots">
    {#each Object.entries(lightStates) as [id, state]}
      <div class="preview-row">
        <span
          class="preview-dot"
          class:off={!state.on}
          style="background: {previewColor(state)}"
        ></span>
        <span class="preview-name">{lightName(id)}</span>
        {#if libraryOnly}
          <label class="draft-power"><input type="checkbox" bind:checked={state.on} disabled={locked} /> On</label>
          {#if state.on}
            <label class="draft-brightness">Brightness <input type="range" min="1" max="254" bind:value={state.bri} disabled={locked} aria-label={lightName(id) + ' brightness'} /> {state.bri == null ? 'Unspecified' : Math.round(state.bri / 254 * 100) + '%'}</label>
            {#if /^[1-6]$/.test(id)}
              <div class="draft-color">
                <label class="draft-mode">Color mode
                  <select aria-label={lightName(id) + ' color mode'} value={draftColorMode(state)} disabled={locked} on:change={e => chooseColorMode(id, e.currentTarget.value)}>
                    <option value="unspecified" disabled>Not specified</option>
                    <option value="color">Color</option>
                    <option value="temperature">White temperature</option>
                  </select>
                </label>
                {#if draftColorMode(state) === 'color'}
                  <label>Hue <input type="range" min="0" max="65535" value={state.hue} aria-label={lightName(id) + ' hue'} disabled={locked} on:input={e => changeDraftColor(id, { hue: e.currentTarget.valueAsNumber, sat: state.sat ?? 0 })} /> {Math.round((state.hue ?? 0) / 65535 * 360)}°</label>
                  <label>Saturation <input type="range" min="0" max="254" value={state.sat} aria-label={lightName(id) + ' saturation'} disabled={locked} on:input={e => changeDraftColor(id, { hue: state.hue ?? 0, sat: e.currentTarget.valueAsNumber })} /> {Math.round((state.sat ?? 0) / 254 * 100)}%</label>
                {:else if draftColorMode(state) === 'temperature'}
                  <label>White temperature <input type="range" min="153" max="500" value={state.ct} aria-label={lightName(id) + ' white temperature'} disabled={locked} on:input={e => changeDraftColor(id, { ct: e.currentTarget.valueAsNumber })} /> {Math.round(1000000 / (state.ct ?? 350))} K</label>
                {/if}
              </div>
            {/if}
          {/if}
        {:else if state.on && state.bri != null}
          <span class="preview-meta">{Math.round((state.bri / 254) * 100)}%</span>
        {/if}
      </div>
    {/each}
    {#if Object.keys(lightStates).length === 0}
      <span class="preview-empty">No lights captured yet</span>
    {/if}
  </div>

  {#if previousError}<div class="editor-error" role="alert">{previousError}</div>{/if}
  {#if previewError}<div class="editor-error" role="alert">{previewError}</div>{/if}
  {#if error}
    <div class="editor-error" role="alert">{error}</div>
  {/if}

  <div class="editor-actions">
    {#if editingId != null}
      <button class="action-btn danger-btn" on:click={remove} disabled={locked} aria-label="Delete scene">
        <Trash2 size={13} strokeWidth={1.8} />
        Delete
      </button>
    {/if}
    <div class="action-spacer"></div>
    {#if !libraryOnly}<button class="action-btn" on:click={preview} disabled={locked}>Preview</button>{/if}
    <button class="action-btn primary-btn" on:click={save} disabled={locked}>
      <Save size={13} strokeWidth={1.8} />
      {saving ? 'Saving...' : 'Save'}
    </button>
  </div>
</div>

<style>
  .draft-power,.draft-brightness{display:flex;align-items:center;gap:6px;min-height:44px;font-size:12px;flex-wrap:wrap;}
  .draft-brightness input{width:90px;max-width:100%;}
  .preview-row:has(.draft-power){flex-wrap:wrap;padding:10px 0;border-bottom:1px solid var(--border);}
  .draft-note{font-size:12px;line-height:1.5;color:var(--text-secondary);margin:0;}
  .draft-color{width:100%;min-width:0;display:grid;gap:5px;padding:0 0 4px;}
  .draft-color label{display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:12px;min-height:44px;color:var(--text-secondary);}
  .draft-color input{flex:1;min-width:72px;accent-color:#e9ca94;}
  .draft-color select{flex:1;min-width:0;min-height:44px;padding:6px 10px;border:1px solid var(--border);border-radius:8px;background:var(--hh-control,#202a26);color:var(--hh-ink,#f1eee7);font:inherit;font-size:16px;}
  .draft-color input:focus-visible,.draft-color select:focus-visible{outline:2px solid #e9ca94;outline-offset:2px;}

  .scene-editor {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 12px;
    margin-bottom: 8px;
    background: rgba(255, 255, 255, 0.03);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    animation: editorIn 0.18s ease-out;
  }

  @keyframes editorIn {
    from { opacity: 0; transform: translateY(-4px); }
    to   { opacity: 1; transform: translateY(0); }
  }

  .editor-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .editor-title {
    font-family: var(--font-body);
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.8px;
    color: var(--text-muted);
  }

  .icon-btn {
    width: 24px;
    height: 24px;
    border-radius: 6px;
    border: none;
    background: transparent;
    color: var(--text-muted);
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: color 0.15s, background 0.15s;
  }

  .icon-btn:hover {
    color: var(--text-primary);
    background: rgba(255, 255, 255, 0.06);
  }

  .editor-row {
    display: flex;
    gap: 8px;
  }

  .editor-row-split {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .field-label {
    font-family: var(--font-body);
    font-size: 10px;
    text-transform: uppercase;
    letter-spacing: 0.6px;
    color: var(--text-muted);
  }

  .editor-input,
  .editor-select {
    flex: 1;
    padding: 6px 10px;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: rgba(0, 0, 0, 0.3);
    color: var(--text-primary);
    font-family: var(--font-body);
    font-size: 12px;
    outline: none;
    transition: border-color 0.15s;
  }

  .editor-input:focus,
  .editor-select:focus {
    border-color: var(--accent);
  }

  .name-input {
    font-size: 13px;
    font-weight: 500;
  }

  .editor-capture {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .capture-btn {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 5px 10px;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: transparent;
    color: var(--text-secondary);
    font-family: var(--font-body);
    font-size: 11px;
    font-weight: 500;
    cursor: pointer;
    transition: all 0.15s;
  }

  .capture-btn:hover {
    color: var(--text-primary);
    border-color: var(--border-hover);
    background: rgba(255, 255, 255, 0.04);
  }

  .capture-hint {
    font-family: var(--font-body);
    font-size: 10px;
    color: var(--text-muted);
  }

  .preview-dots {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 6px 0;
  }

  .preview-row {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .preview-dot {
    width: 12px;
    height: 12px;
    border-radius: 50%;
    flex-shrink: 0;
    border: 1px solid rgba(255, 255, 255, 0.15);
  }

  .preview-dot.off {
    opacity: 0.3;
  }

  .preview-name {
    flex: 1;
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--text-secondary);
  }

  .preview-meta {
    font-family: var(--font-body);
    font-size: 10px;
    color: var(--text-muted);
  }

  .preview-empty {
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--text-muted);
    font-style: italic;
  }

  .editor-error {
    padding: 6px 10px;
    background: rgba(239, 68, 68, 0.08);
    border: 1px solid rgba(239, 68, 68, 0.2);
    border-radius: 6px;
    font-family: var(--font-body);
    font-size: 11px;
    color: var(--danger);
  }

  .editor-actions {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .action-spacer {
    flex: 1;
  }

  .action-btn {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 6px 12px;
    border: 1px solid var(--border);
    border-radius: 6px;
    background: transparent;
    color: var(--text-secondary);
    font-family: var(--font-body);
    font-size: 11px;
    font-weight: 500;
    cursor: pointer;
    transition: all 0.15s;
  }

  .action-btn:hover:not(:disabled) {
    color: var(--text-primary);
    border-color: var(--border-hover);
    background: rgba(255, 255, 255, 0.04);
  }

  .action-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .primary-btn {
    border-color: var(--accent);
    color: var(--accent);
  }

  .primary-btn:hover:not(:disabled) {
    background: rgba(74, 108, 247, 0.1);
  }

  .danger-btn {
    border-color: rgba(239, 68, 68, 0.4);
    color: var(--danger);
  }

  .danger-btn:hover {
    background: rgba(239, 68, 68, 0.08);
  }
</style>
