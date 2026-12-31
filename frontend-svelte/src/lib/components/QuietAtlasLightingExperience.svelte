<script>
  import { onMount } from 'svelte'
  import { goto } from '$app/navigation'
  import { apiGet } from '$lib/api.js'
  import { requestDetail } from '$lib/requestErrors.js'
  import { sceneListPath, hueLifetime } from '$lib/quietAtlas/controlDraft.js'
  import { connected } from '$lib/stores/connection.js'
  import { newReadOnlySnapshot, connectionChanged, invalidateLightRead, beginLightRead, acceptLightRead, failLightRead, readStatus } from '$lib/quietAtlas/lightSnapshot.js'
  import { buildLightingOverview, normalizeSceneList } from '$lib/quietAtlas/lightingModel.js'
  import { bedroomGradient } from '$lib/stores/hueFixtures.js'
  import QuietAtlasLightingOverview from './QuietAtlasLightingOverview.svelte'
  import { lightingDetailHref } from '$lib/quietAtlas/navigation.js'
  import QuietAtlasSceneBrowser from './QuietAtlasSceneBrowser.svelte'

  /** @type {string | null} Validated route target from the Control page. */
  export let routeIntent = null
  export let functional = false
  /** @type {string | null | undefined} */
  let handledRouteIntent = undefined

  /** @type {Array<Record<string, any>>} */
  let sceneList = []
  let scenesLoading = false
  let sceneError = ''
  /** @type {boolean} */
  let sceneBrowserOpen = false
  /** @type {string | null} */
  let focusSceneId = null
  // Scene reads must be tied to the current connected/visible generation.
  // A stale GET may finish after reconnect; it must never repopulate review state.
  let sceneGeneration = 0
  let sceneReceivedAt = 0
  let hueListStatus = ''
  /** @type {number | undefined} */
  let hueExpiry
  let isMounted = false
  let lightReadFailures = 0
  let nextAutomaticLightReadAt = 0
  // Only the opt-in review reader is quiet; other error reporting is unchanged.
  /** @type {Set<AbortController>} */
  const lightReadControllers = new Set()
  function abortPendingLightReads() {
    for (const controller of lightReadControllers) controller.abort()
    lightReadControllers.clear()
  }
  /** @param {AbortSignal} signal */
  async function quietLightRead(signal) {
    const response = await fetch('/api/lights', { signal })
    if (!response.ok) throw new Error('Light read unavailable')
    return response.json()
  }
  let snapshot = newReadOnlySnapshot()
  let nowMs = Date.now()
  $: snapshotStatus = readStatus(snapshot, nowMs)
  // Groups and snapshot provenance derive from the SAME verified API response,
  // never from the globally optimistic WebSocket light store.
  $: groups = buildLightingOverview(/** @type {any} */ (snapshot.fixtures), snapshotStatus === 'recent-read',
    functional ? $bedroomGradient : null)

  async function refreshLights() {
    if (!isMounted || !snapshot.connected || document.visibilityState !== 'visible') return
    const next = beginLightRead(snapshot)
    snapshot = next.state
    if (!next.ticket) return
    const ticket = next.ticket
    const controller = new AbortController()
    lightReadControllers.add(controller)
    const timeoutId = window.setTimeout(() => controller.abort(), 8000)
    try {
      const rows = await quietLightRead(controller.signal)
      if (isMounted && snapshot.generation === ticket.generation && snapshot.requestId === ticket.requestId) {
        nowMs = Date.now()
        snapshot = acceptLightRead(snapshot, ticket, rows, nowMs)
        // A completed but invalid response is a failed snapshot, not success.
        if (snapshot.receivedAt === nowMs) {
          lightReadFailures = 0
          nextAutomaticLightReadAt = 0
        } else {
          lightReadFailures = Math.min(3, lightReadFailures + 1)
          nextAutomaticLightReadAt = nowMs + 15000 * 2 ** lightReadFailures
        }
      }
    } catch {
      if (isMounted && snapshot.generation === ticket.generation && snapshot.requestId === ticket.requestId) {
        nowMs = Date.now()
        snapshot = failLightRead(snapshot, ticket)
        lightReadFailures = Math.min(3, lightReadFailures + 1)
        nextAutomaticLightReadAt = nowMs + 15000 * 2 ** lightReadFailures
      }
    } finally {
      window.clearTimeout(timeoutId)
      lightReadControllers.delete(controller)
    }
  }

  function invalidateScenes() {
    sceneGeneration += 1
    window.clearTimeout(hueExpiry)
    hueListStatus = ''
    sceneList = []
    sceneReceivedAt = 0
    scenesLoading = false
    sceneError = ''
  }

  /** @param {boolean} available */
  function onConnectionChanged(available) {
    if (!isMounted) return
    abortPendingLightReads()
    // Every connection boundary revokes earlier scene results and reviews.
    invalidateScenes()
    snapshot = connectionChanged(snapshot, available)
    lightReadFailures = 0
    nextAutomaticLightReadAt = 0
    nowMs = Date.now()
    if (available && document.visibilityState === 'visible') {
      void refreshLights()
      void refreshScenes()
    }
  }

  function onVisibilityChanged() {
    if (!isMounted) return
    abortPendingLightReads()
    invalidateScenes()
    snapshot = invalidateLightRead(snapshot)
    nowMs = Date.now()
    if (document.visibilityState === 'visible' && snapshot.connected) {
      void refreshLights()
      void refreshScenes()
    }
  }
  // Reconcile direct links and browser history without inventing a write-capable group.
  // Local overview sheets are still usable when there is no route target.
  $: if (routeIntent !== handledRouteIntent) {
    handledRouteIntent = routeIntent
    sceneBrowserOpen = routeIntent === 'scenes'
    focusSceneId = null
    // Legacy ?group= links redirect to a real non-modal page, without X-to-Control.
    if (routeIntent?.startsWith('group:') && typeof window !== 'undefined') {
      void goto(lightingDetailHref(routeIntent.slice(6), 'control'), { replaceState: true, noScroll: true })
    }
  }

  function dropHue(status = 'expired') {
    window.clearTimeout(hueExpiry)
    sceneList = sceneList.filter(scene => scene?.source !== 'bridge')
    hueListStatus = status
  }

  async function refreshScenes(refreshHue = false) {
    if (!isMounted || !snapshot.connected || document.visibilityState !== 'visible') return
    invalidateScenes()
    const generation = sceneGeneration
    const startedAt = Date.now()
    scenesLoading = true
    try {
      const result = await apiGet(sceneListPath(refreshHue))
      if (!Array.isArray(result?.scenes)) throw new Error('Scene response unavailable')
      if (isMounted && snapshot.connected && generation === sceneGeneration &&
          document.visibilityState === 'visible') {
        sceneReceivedAt = Date.now()
        // The server reports the remaining lifetime of its list, not a new
        // five minutes on every read. Include time spent in transit.
        const remaining = hueLifetime(result, startedAt, sceneReceivedAt)
        sceneList = result.scenes
        if (remaining > 0) {
          hueListStatus = 'ready'
          hueExpiry = window.setTimeout(() => {
            if (isMounted && generation === sceneGeneration) dropHue()
          }, remaining)
        } else {
          dropHue(result.hue_valid_for_ms > 0 ? 'expired' : 'unavailable')
        }
      }
    } catch (error) {
      const reason = requestDetail(error, 'Refresh the scene list before choosing a scene.')
      if (isMounted && generation === sceneGeneration) {
        sceneList = []
        sceneReceivedAt = 0
        sceneError = 'Scene library unavailable. ' + reason
      }
    } finally {
      if (isMounted && generation === sceneGeneration) scenesLoading = false
    }
  }

  onMount(() => {
    isMounted = true
    const unsubscribe = connected.subscribe(onConnectionChanged)
    document.addEventListener('visibilitychange', onVisibilityChanged)
    const ageTimer = window.setInterval(() => { nowMs = Date.now() }, 1000)
    // Poll for REST *read* provenance, never as a substitute for bulb telemetry.
    const refreshTimer = window.setInterval(() => {
      if (!snapshot.pending && snapshot.connected && document.visibilityState === 'visible' &&
          Date.now() >= nextAutomaticLightReadAt) void refreshLights()
    }, 15000)
    return () => {
      isMounted = false
      invalidateScenes()
      abortPendingLightReads()
      unsubscribe()
      document.removeEventListener('visibilitychange', onVisibilityChanged)
      window.clearInterval(ageTimer)
      window.clearInterval(refreshTimer)
    }
  })

  // Only the legacy scene browser uses a deep-linked dialog; lighting groups use pages.
  // No light/scene writes.
  function clearDeepLink() {
    void goto('/quiet-atlas/control', { replaceState: true, noScroll: true, keepFocus: true })
  }
  /** @param {string} id */
  function openGroup(id) { void goto(lightingDetailHref(id, 'control')) }
  function closeScenes() {
    sceneBrowserOpen = false
    if (routeIntent === 'scenes') clearDeepLink()
  }
  /** @param {string | null} [id] */
  function openScenes(id = null) { focusSceneId = id; sceneBrowserOpen = true }
  function browseScenes() {
    openScenes()
    if (sceneError || (!scenesLoading && snapshot.connected &&
        (!sceneReceivedAt || Date.now() - sceneReceivedAt > 30000))) void refreshScenes()
  }
  /** @param {string} id */
  function openSpecificScene(id) { if (normalizeSceneList(sceneList).some((s) => s.id === id)) openScenes(id) }
</script>

<div class="qa-experience">
  {#if !functional}<div class="review-banner" role="note"><strong>Quiet Atlas · development review</strong> — This experimental route reads light and scene information but cannot turn on lights, change brightness, apply scenes, or alter automation.</div>{/if}
  <QuietAtlasLightingOverview {functional} {groups} {snapshotStatus} snapshotFixtures={snapshot.fixtures} onRefreshLights={refreshLights} {sceneList} sceneLoading={scenesLoading} {sceneError} {sceneBrowserOpen}
    onOpenGroup={openGroup} onBrowseScenes={browseScenes} onOpenScene={openSpecificScene} />
</div>
{#if sceneBrowserOpen}
  <QuietAtlasSceneBrowser {functional} onApplied={refreshLights} {sceneList} {hueListStatus} loading={scenesLoading} error={sceneError} connected={$connected}
    selectedSceneId={focusSceneId} onRetry={() => refreshScenes()} onRefreshHue={() => refreshScenes(true)}
    onHueLost={() => dropHue()} onClose={closeScenes} />
{/if}

<style>
  .qa-experience { max-width: 1100px; margin: 0 auto; padding: 20px clamp(14px, 4vw, 34px) 36px; box-sizing: border-box; }
  .review-banner { border: 1px solid #7b6742; color: #efdfb7; background: #312a1b; border-radius: 13px; padding: 13px 16px; font-size: 13px; line-height: 1.55; margin: 0 0 19px; }
  @media (max-width: 760px) {
    .qa-experience { padding: 10px clamp(12px, 4vw, 20px) 30px; }
    .review-banner { padding: 9px 11px; font-size: 11.5px; line-height: 1.4; margin-bottom: 12px; }
  }
</style>
