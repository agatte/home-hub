<script>
  import { onDestroy } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { reviewSceneDraft, sceneListPath, hueLifetime } from '$lib/quietAtlas/controlDraft.js'

  /** @type {ReturnType<typeof reviewSceneDraft>} */
  export let scene = null
  export let onHueLost = () => {}
  export let connected = false
  export let pending = false
  export let onApplied = () => {}
  let feedback = ''
  let active = true
  onDestroy(() => { active = false })

  async function apply() {
    if (!connected || !scene || pending) return
    const intended = scene
    pending = true
    feedback = 'Checking scene…'
    try {
      // Re-read the inventory before every explicit apply. No URL query,
      // draft slider, mount, or browse operation can activate a scene.
      const started = Date.now()
      const hue = intended.source === 'bridge'
      const result = await apiGet(sceneListPath(hue))
      if (!active || !connected || document.visibilityState !== 'visible' || scene !== intended) {
        if (active) feedback = 'Scene was not applied.'
        return
      }
      const current = reviewSceneDraft(intended.id, result?.scenes, { connected, loading: false, error: '' })
      if (!current || current.activationKey !== intended.activationKey ||
          (hue && !hueLifetime(result, started, Date.now()))) {
        if (hue) onHueLost()
        feedback = 'Scene changed or is unavailable. Refresh the library before applying.'
        return
      }
      const response = await apiPost(`/api/scenes/${encodeURIComponent(intended.id)}/activate`, {})
      if (!active) return
      feedback = response?.status === 'ok'
        ? ''
        : 'Couldn’t confirm the scene change. Check your lights before trying again.'
      if (response?.status === 'ok') onApplied()
    } catch {
      if (active && scene === intended && intended.source === 'bridge') onHueLost()
      if (active) feedback = 'Scene could not be confirmed. Check your lights before trying again.'
    } finally {
      pending = false
    }
  }
</script>

{#if scene || pending || feedback}<div class="scene-apply">
  <button type="button" disabled={!connected || !scene || pending} on:click={apply}>
    {pending ? 'Applying…' : 'Apply scene'}
  </button>
  {#if feedback}<p role="status" aria-live="polite">{feedback}</p>{/if}
</div>{/if}

<style>
  .scene-apply {display:grid;gap:9px;margin:12px 0;}
  button {min-height:48px;border:1px solid #e9ca94;border-radius:12px;background:#e9ca94;color:#15231b;font:inherit;font-weight:700;cursor:pointer;padding:10px 16px;}
  button:disabled {opacity:.5;cursor:not-allowed;}
  button:focus-visible {outline:3px solid #d7ebbf;outline-offset:3px;}
  p {font-size:13px;line-height:1.5;margin:0;}
</style>
