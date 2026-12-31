<script>
  import { onDestroy } from 'svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { requestDetail } from '$lib/requestErrors.js'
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
    let sent = false
    try {
      // Re-read the inventory before every explicit apply. No URL query,
      // draft slider, mount, or browse operation can activate a scene.
      const started = Date.now()
      const hue = intended.source === 'bridge'
      const result = await apiGet(sceneListPath(hue))
      if (!active || !connected || document.visibilityState !== 'visible' || scene !== intended) {
        if (active) feedback = 'Scene not sent. Return to the scene and check the selection again.'
        return
      }
      const current = reviewSceneDraft(intended.id, result?.scenes, { connected, loading: false, error: '' })
      const staleHue = hue && !hueLifetime(result, started, Date.now())
      if (!current || current.activationKey !== intended.activationKey || staleHue) {
        if (hue) onHueLost()
        feedback = staleHue
          ? 'Hue scene list expired or unavailable. Refresh Hue scenes before applying.'
          : 'Scene changed or is unavailable. Refresh the library before applying.'
        return
      }
      sent = true
      const response = await apiPost(`/api/scenes/${encodeURIComponent(intended.id)}/activate`, {})
      if (!active) return
      const accepted = response?.status === 'ok' && response.scene === intended.id && response.source === intended.source
      feedback = accepted ? '' : 'Couldn’t confirm the scene change. Check your lights before trying again.'
      if (accepted) onApplied()
    } catch (error) {
      if (active && scene === intended && intended.source === 'bridge') onHueLost()
      if (active) feedback = sent
        ? 'Scene could not be confirmed. ' + requestDetail(error, 'Check your lights before trying again.')
        : 'Scene not sent. ' + requestDetail(error, 'Refresh the library to check this scene.')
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
