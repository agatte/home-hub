<script>
  import { onMount } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { activateScene } from '$lib/stores/init.js'
  import { SCENE_CATEGORIES } from '$lib/theme.js'
  import { Plus, Pencil, Timer } from 'lucide-svelte'
  import CustomSceneEditor from './CustomSceneEditor.svelte'

  /** @type {(lightStates: Record<string, any>) => void} */
  export let onPreview = () => {}
  /** @type {() => void} */
  export let onPreviewEnd = () => {}
  /** @type {(sceneId: string, sceneName: string) => void} */
  export let onTryIt = () => {}
  /** Whether a trial is currently active (disables Try It buttons) */
  export let tryItActive = false

  /** @type {Array<{id: string, name: string, display_name: string, category: string, effect?: string, source: string, lights?: Record<string, any>}>} */
  let scenes = []
  /** @type {Array<{name: string, display_name: string, description?: string}>} */
  let effects = []
  /** @type {Array<{id: string, name: string, ids: string[]}>} */
  let bridgeScenes = []
  let scenesLoading = true
  let scenesError = false
  let effectsLoading = true
  let effectsError = false

  let activeTab = 'all'
  let activatingId = ''
  /** @type {string | null} */
  let activeEffect = null

  let editorOpen = false
  let editorPending = false
  /** @type {number | null} */
  let editingId = null

  const TABS = [
    { id: 'all', label: 'All' },
    { id: 'functional', label: 'Functional' },
    { id: 'cozy', label: 'Cozy' },
    { id: 'moody', label: 'Moody' },
    { id: 'vibrant', label: 'Vibrant' },
    { id: 'nature', label: 'Nature' },
    { id: 'entertainment', label: 'Entertainment' },
    { id: 'social', label: 'Social' },
    { id: 'effects', label: 'Effects' },
    { id: 'bridge', label: 'Hue Scenes' },
  ]

  export async function loadScenes() {
    scenesLoading = true
    scenesError = false
    try {
      const resp = await apiGet('/api/scenes')
      if (!Array.isArray(resp?.scenes)) throw new Error('Invalid scene list')
      const all = resp.scenes
      scenes = all.filter((s) => s.source === 'preset' || s.source === 'custom')

      // Deduplicate bridge scenes by name
      /** @type {Map<string, { id: string, name: string, ids: string[] }>} */
      const grouped = new Map()
      for (const s of all.filter((s) => s.source === 'bridge')) {
        const existing = grouped.get(s.name)
        if (!existing) {
          grouped.set(s.name, { ...s, ids: [s.id] })
        } else {
          existing.ids.push(s.id)
        }
      }
      bridgeScenes = Array.from(grouped.values())
    } catch {
      scenesError = true
    } finally {
      scenesLoading = false
    }
  }

  export async function loadEffects() {
    effectsLoading = true
    effectsError = false
    try {
      const data = await apiGet('/api/scenes/effects')
      if (!Array.isArray(data?.effects)) throw new Error('Invalid effect list')
      effects = data.effects
    } catch {
      effectsError = true
    } finally {
      effectsLoading = false
    }
  }

  onMount(() => {
    loadScenes()
    loadEffects()
  })

  function openNewEditor() {
    if (editorPending) return
    editingId = null
    editorOpen = true
  }

  function openEditEditor(scene) {
    if (editorPending) return
    // Custom scene IDs are "custom_{db_id}" — extract numeric id
    const match = /^custom_(\d+)$/.exec(scene.id)
    if (!match) return
    editingId = parseInt(match[1], 10)
    editorOpen = true
  }

  async function handleEditorSave() {
    editorOpen = false
    editingId = null
    await loadScenes()
  }

  function handleEditorCancel() {
    editorOpen = false
    editingId = null
  }

  $: filtered = (() => {
    if (activeTab === 'all') return scenes
    if (activeTab === 'effects' || activeTab === 'bridge') return []
    return scenes.filter((s) => s.category === activeTab)
  })()

  async function activate(sceneId) {
    activatingId = sceneId
    try {
      await apiPost(`/api/scenes/${sceneId}/activate`, {})
    } catch {
      /* ignore */
    }
    setTimeout(() => { activatingId = '' }, 600)
  }

  function activateBridge(scene) {
    scene.ids.forEach((id) => activateScene(id))
  }

  async function toggleEffect(effectName) {
    const endpoint = effectName === activeEffect ? 'stop' : effectName
    try {
      await apiPost(`/api/scenes/effects/${endpoint}`)
      activeEffect = effectName === activeEffect ? null : effectName
    } catch {
      /* ignore */
    }
  }
</script>

<div class="scene-browser">
  <div class="scene-tabs-row">
    <div class="scene-tabs">
      {#each TABS as tab}
        <button
          class="scene-tab"
          class:active={activeTab === tab.id}
          on:click={() => activeTab = tab.id}
        >
          {tab.label}
        </button>
      {/each}
    </div>
    <button class="new-scene-btn" on:click={openNewEditor} disabled={editorPending} title="Create custom scene">
      <Plus size={13} strokeWidth={2} />
      <span>New</span>
    </button>
  </div>

  {#if editorOpen}
    <CustomSceneEditor
      {editingId}
      bind:saving={editorPending}
      onSave={handleEditorSave}
      onCancel={handleEditorCancel}
    />
  {/if}

  <!-- Curated + Custom scenes -->
  {#if activeTab !== 'effects'}
    {#if scenesLoading}
      <div class="scene-empty" role="status">Loading scenes…</div>
    {:else if scenesError}
      <div class="scene-empty" role="alert">
        Could not load scenes. Previously loaded scenes may be outdated.
        <button class="new-scene-btn" on:click={loadScenes}>Retry scenes</button>
      </div>
    {/if}
  {/if}

  {#if activeTab !== 'effects' && activeTab !== 'bridge'}
    <div class="scene-grid">
      {#each filtered as scene (scene.id)}
        {@const catMeta = SCENE_CATEGORIES[scene.category] || SCENE_CATEGORIES.custom}
        <div
          class="scene-wrap"
          role="group"
          aria-label={scene.display_name}
          on:mouseenter={() => { if (scene.lights) onPreview(scene.lights) }}
          on:mouseleave={() => onPreviewEnd()}
        >
          <button
            class="scene-item"
            class:activating={activatingId === scene.id}
            on:click={() => activate(scene.id)}
            title={scene.display_name}
          >
            <span class="scene-name">{scene.display_name}</span>
            <span class="scene-source">{scene.source === 'custom' ? 'HomeHub custom' : 'HomeHub preset'}</span>
            {#if scene.effect}
              <span class="scene-effect-badge" style="color: {catMeta.color}">{scene.effect}</span>
            {/if}
          </button>
          <button
            class="scene-try-btn"
            class:try-disabled={tryItActive}
            on:click|stopPropagation={() => { if (!tryItActive) onTryIt(scene.id, scene.display_name) }}
            aria-label="Try for 30 seconds"
            title="Try for 30s"
          >
            <Timer size={11} strokeWidth={2} />
          </button>
          {#if scene.source === 'custom'}
            <button
              class="scene-edit-btn"
              disabled={editorPending}
              on:click|stopPropagation={() => openEditEditor(scene)}
              aria-label="Edit scene"
              title="Edit"
            >
              <Pencil size={11} strokeWidth={2} />
            </button>
          {/if}
        </div>
      {/each}
      {#if !scenesLoading && !scenesError && filtered.length === 0}
        <span class="scene-empty">No scenes returned for this category</span>
      {/if}
    </div>
  {/if}

  <!-- Effects tab -->
  {#if activeTab === 'effects'}
    {#if effectsLoading}
      <div class="scene-empty" role="status">Loading effects…</div>
    {:else if effectsError}
      <div class="scene-empty" role="alert">
        Could not load effects.
        <button class="new-scene-btn" on:click={loadEffects}>Retry effects</button>
      </div>
    {/if}
    <div class="scene-grid">
      {#each effects as effect}
        <button
          class="scene-item"
          class:scene-item-active={activeEffect === effect.name}
          on:click={() => toggleEffect(effect.name)}
          title={effect.description ?? ''}
        >
          <span class="scene-name">{effect.display_name}</span>
        </button>
      {/each}
      {#if !effectsLoading && !effectsError && effects.length === 0}
        <span class="scene-empty">No effects returned</span>
      {/if}
    </div>
  {/if}

  <!-- Bridge scenes tab -->
  {#if activeTab === 'bridge'}
    <p class="scene-empty">Hue bridge scenes may be cached. Freshness and bridge reachability are unknown.</p>
    <div class="scene-grid">
      {#each bridgeScenes as scene}
        <div class="scene-wrap">
          <button
            class="scene-item"
            on:click={() => activateBridge(scene)}
          >
            <span class="scene-name">{scene.name}</span>
            <span class="scene-source">Hue bridge</span>
          </button>
          <button
            class="scene-try-btn"
            class:try-disabled={tryItActive}
            on:click|stopPropagation={() => { if (!tryItActive) onTryIt(scene.ids[0], scene.name) }}
            aria-label="Try for 30 seconds"
            title="Try for 30s"
          >
            <Timer size={11} strokeWidth={2} />
          </button>
        </div>
      {/each}
      {#if !scenesLoading && !scenesError && bridgeScenes.length === 0}
        <span class="scene-empty">No Hue bridge scenes returned</span>
      {/if}
    </div>
  {/if}
</div>

<style>
  .scene-browser {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .scene-tabs-row {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .new-scene-btn {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 4px 10px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: transparent;
    color: var(--text-secondary);
    font-family: var(--font-body);
    font-size: 11px;
    font-weight: 500;
    cursor: pointer;
    flex-shrink: 0;
    transition: color 0.15s, border-color 0.15s, background 0.15s;
  }

  .new-scene-btn:disabled, .scene-wrap:hover .scene-edit-btn:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  .new-scene-btn:enabled:hover {
    color: var(--accent);
    border-color: var(--accent);
    background: rgba(74, 108, 247, 0.08);
  }

  .scene-tabs {
    display: flex;
    gap: 4px;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: none;
    flex: 1;
    min-width: 0;
  }

  .scene-tabs::-webkit-scrollbar {
    display: none;
  }

  .scene-tab {
    padding: 4px 10px;
    border: none;
    border-radius: 999px;
    background: transparent;
    color: var(--text-muted);
    font-family: var(--font-body);
    font-size: 11px;
    font-weight: 500;
    white-space: nowrap;
    cursor: pointer;
    transition: color 0.15s, background 0.15s;
  }

  .scene-tab:hover {
    color: var(--text-secondary);
  }

  .scene-tab.active {
    color: var(--text-primary);
    background: rgba(255, 255, 255, 0.08);
  }

  .scene-grid {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }

  .scene-wrap {
    position: relative;
    display: inline-flex;
  }

  .scene-wrap:hover .scene-edit-btn {
    opacity: 1;
  }

  .scene-try-btn {
    position: absolute;
    bottom: -4px;
    right: -4px;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    border: 1px solid var(--border);
    background: rgba(10, 10, 15, 0.9);
    color: var(--text-muted);
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    opacity: 0;
    transition: opacity 0.15s, color 0.15s, border-color 0.15s;
    padding: 0;
  }

  .scene-wrap:hover .scene-try-btn {
    opacity: 1;
  }

  .scene-try-btn:hover {
    color: rgba(120, 220, 160, 0.9);
    border-color: rgba(120, 220, 160, 0.4);
  }

  .scene-try-btn.try-disabled {
    pointer-events: none;
    opacity: 0.3;
  }

  .scene-edit-btn {
    position: absolute;
    top: -4px;
    right: -4px;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    border: 1px solid var(--border);
    background: rgba(10, 10, 15, 0.9);
    color: var(--text-secondary);
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    opacity: 0;
    transition: opacity 0.15s, color 0.15s, border-color 0.15s;
    padding: 0;
  }

  .scene-edit-btn:enabled:hover {
    color: var(--accent);
    border-color: var(--accent);
  }

  .scene-item {
    padding: 6px 12px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: transparent;
    color: var(--text-secondary);
    font-family: var(--font-body);
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    display: flex;
    align-items: center;
    gap: 6px;
    transition: all 0.2s;
    white-space: nowrap;
  }

  .scene-item:hover {
    border-color: var(--border-hover);
    color: var(--text-primary);
    background: rgba(255, 255, 255, 0.03);
  }

  .scene-item.activating {
    border-color: var(--accent);
    color: var(--accent);
    background: rgba(74, 108, 247, 0.08);
  }

  .scene-item-active {
    border-color: var(--success);
    color: var(--success);
    background: rgba(52, 211, 153, 0.08);
  }

  .scene-name {
    font-size: 12px;
  }

  .scene-effect-badge {
    font-size: 9px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    opacity: 0.7;
  }

  .scene-source {
    font-size: 10px;
    color: var(--text-muted);
  }

  .scene-empty {
    margin: 0;
    font-size: 12px;
    color: var(--text-muted);
    padding: 4px 0;
  }
  /* Keep real scene actions visible and finger-sized without changing handlers. */
  @media (max-width: 760px) {
    .scene-tabs-row { min-width: 0; }
    .scene-tab,
    .new-scene-btn { min-height: 44px; font-size: 14px; }
    .scene-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
    .scene-wrap { display: flex; align-items: stretch; gap: 6px; width: 100%; min-width: 0; }
    .scene-item {
      flex: 1 1 auto;
      min-width: 0;
      min-height: 48px;
      white-space: normal;
      flex-wrap: wrap;
      overflow-wrap: anywhere;
      font-size: 14px;
    }
    .scene-name { font-size: 14px; }
    .scene-source { font-size: 12px; }
    .scene-try-btn,
    .scene-edit-btn {
      position: static;
      flex: 0 0 44px;
      width: 44px;
      height: 44px;
      opacity: 1;
      border-radius: 12px;
      align-self: center;
    }
    .scene-tab:focus-visible,
    .new-scene-btn:focus-visible,
    .scene-item:focus-visible,
    .scene-try-btn:focus-visible,
    .scene-edit-btn:focus-visible {
      outline: 2px solid var(--accent);
      outline-offset: 2px;
    }
  }
</style>
