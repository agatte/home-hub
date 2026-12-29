import { scenePreviewRows } from './scenePreview.js'
import { LIGHTING_GROUPS, normalizeSceneList, brightnessPercent } from './lightingModel.js'

// Drafts explain existing HomeHub command contracts; this module grants no
// write permission and performs no network or device actions.
const KNOWN_FIXTURES = new Set(LIGHTING_GROUPS.flatMap((group) => group.lightIds))

/** @param {ReturnType<import('./lightingModel.js').describeFixture>} fixture
 * @param {string} snapshotStatus */
export function canDraftBrightness(fixture, snapshotStatus) {
  return snapshotStatus === 'recent-read' &&
    !!fixture && KNOWN_FIXTURES.has(fixture.id) && fixture.known === true &&
    fixture.reachable === true && fixture.on === true &&
    typeof fixture.brightness === 'number' && Number.isInteger(fixture.brightness) &&
    fixture.brightness >= 1 && fixture.brightness <= 100
}

/** A proposed value, not a valid write authorization or telemetry attestation.
 * @param {ReturnType<import('./lightingModel.js').describeFixture>} fixture
 * @param {string} snapshotStatus
 * @param {unknown} proposedPercent */
export function reviewBrightnessDraft(fixture, snapshotStatus, proposedPercent) {
  if (!canDraftBrightness(fixture, snapshotStatus) ||
      typeof proposedPercent !== 'number' || !Number.isInteger(proposedPercent) ||
      proposedPercent < 1 || proposedPercent > 100 ||
      proposedPercent === fixture.brightness) return null
  return {
    fixtureId: fixture.id,
    name: fixture.name,
    fromPercent: fixture.brightness,
    toPercent: proposedPercent,
    // Existing PUT takes Hue's 1..254 bri domain, not 0..100 percentage.
    proposedBri: Math.max(1, Math.min(254, Math.round(proposedPercent * 254 / 100))),
    scope: 'single-fixture',
  }
}

/**
 * Stable receipt-visible identity for a proposed brightness adjustment.
 * This is only a local review invalidation key; it is never a write lease or
 * a claim about Hue telemetry freshness, physical ownership, or permission.
 * @param {ReturnType<import('./lightingModel.js').describeFixture> | undefined} fixture
 * @param {unknown} raw
 * @returns {string | null}
 */
export function fixtureDraftEvidence(fixture, raw) {
  if (!fixture || !canDraftBrightness(fixture, 'recent-read') ||
      !raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const state = /** @type {Record<string, any>} */ (raw)
  if (state.light_id !== fixture.id) return null
  return JSON.stringify([
    fixture.id, fixture.name, state.light_id, state.reachable, state.on, state.bri,
    state.ct ?? null, state.hue ?? null, state.sat ?? null,
    state.colormode ?? null, state.effect ?? null, state.alert ?? null,
  ])
}

/** The scene list includes configured targets for curated and custom scenes,
 * but these are *declarations*, never current bulb state or execution authority.
 * Malformed/partial data must be labelled unknown, not silently omitted.
 * @param {unknown} raw
 * @returns {Array<{id:string,label:string,power:string,brightness:string}> | null} */
export function declaredSceneTargets(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const states = /** @type {Record<string, any>} */ (raw).lights
  if (!states || typeof states !== 'object' || Array.isArray(states)) return null
  const ids = Object.keys(states)
  if (!ids.length || ids.length > 32 || ids.some((id) => !/^[1-9][0-9]{0,3}$/.test(id))) return null
  const rows = []
  for (const id of ids.sort((a, b) => Number(a) - Number(b))) {
    const state = states[id]
    if (!state || typeof state !== 'object' || Array.isArray(state) ||
        typeof state.on !== 'boolean') return null
    const percent = state.on && state.bri != null ? brightnessPercent(state.bri) : null
    if (state.on && state.bri != null && percent == null) return null
    rows.push({
      id,
      label: KNOWN_FIXTURES.has(id) ? `L${id}` : `Unmapped light ${id}`,
      power: state.on ? 'On' : 'Off',
      brightness: state.on ? (percent == null ? 'unspecified' : `${percent}%`) : 'not applicable',
    })
  }
  return rows
}

/** @param {boolean} refreshHue */
export function sceneListPath(refreshHue) {
  return refreshHue ? '/api/scenes?refresh_hue=true' : '/api/scenes'
}

/** @param {{hue_valid_for_ms?:number}} result @param {number} started @param {number} now */
export function hueLifetime(result, started, now) {
  const ms = result?.hue_valid_for_ms
  const elapsed = now - started
  return typeof ms === 'number' && Number.isInteger(ms) && ms <= 300000 && elapsed >= 0 && elapsed < ms
    ? ms - elapsed : 0
}

/** Scene listing metadata is not proof of actual device effects, readiness or permission.
 * @param {string | null} sceneId
 * @param {unknown} sceneList
 * @param {{connected:boolean,loading:boolean,error:string}} status */
export function reviewSceneDraft(sceneId, sceneList, status) {
  if (typeof sceneId !== 'string' || !status?.connected ||
      status.loading || status.error) return null
  const scene = normalizeSceneList(sceneList).find((item) => item.id === sceneId)
  if (!scene) return null
  const matches = Array.isArray(sceneList) ? sceneList.filter(item => item?.id === scene.id) : []
  if (matches.length !== 1) return null
  const raw = matches[0]
  const { id, source, name, display_name, group_id, effect, lights } = raw
  // Preserve exact declared values, including fields omitted by the rounded preview.
  const activationKey = JSON.stringify({ id, source, name, display_name, group_id, effect, lights },
    (_, value) => value && typeof value === 'object' && !Array.isArray(value)
      ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]]))
      : value)
  const declaredTargets = scene.source === 'bridge' ? null : declaredSceneTargets(raw)
  return {
    id: scene.id, name: scene.name, source: scene.source, declaredTargets, activationKey,
    previewRows: declaredTargets ? scenePreviewRows(raw?.lights) : null,
    description: scene.source === 'bridge'
      ? 'A Hue bridge scene can affect multiple lights; its exact fixture manifest is not available from this list.'
      : declaredTargets
        ? `This ${scene.source === 'custom' ? 'custom scene' : 'HomeHub preset'} declares ${declaredTargets.length} fixture targets. Protected-light and effect handling may change the actual outcome.`
        : `This ${scene.source === 'custom' ? 'custom scene' : 'HomeHub preset'} did not provide a valid per-light declaration. Actual effect targets remain unknown.`,
  }
}
