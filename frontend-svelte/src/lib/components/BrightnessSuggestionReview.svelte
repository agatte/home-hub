<script>
  import { createEventDispatcher, onMount } from 'svelte'
  import { ambientContext } from '$lib/quietAtlas/ambient.js'
  import { brightnessOwnerPrompt, readBrightnessReview, respondToBrightnessReview } from '$lib/quietAtlas/brightnessSuggestionReview.js'
  import { connected } from '$lib/stores/connection.js'
  import { brightnessSuggestionResolution } from '$lib/stores/brightnessSuggestion.js'

  /** @type {number|null} */
  export let id
  export let canAccept = true
  export let canDismiss = true
  const dispatch = createEventDispatcher()

  const statusMessages = {
    invalid: 'This suggestion ID or its lighting details are invalid.',
    missing: 'No suggestion found for this ID.',
    wrong_kind: 'This ID belongs to a different kind of suggestion.',
    expired: 'This suggestion has expired.',
    context_changed: 'The lighting context has changed since this suggestion was offered.',
    resolved: 'This suggestion has already been resolved.',
    unavailable: 'Suggestion details could not be loaded.',
    locked: brightnessOwnerPrompt,
  }

  let active = false
  let loading = false
  let pending = false
  let attempted = false
  let receipt = ''
  let sequence = 0
  /** @type {{state: keyof typeof statusMessages|'loading'|'pending', details: ReturnType<typeof import('$lib/quietAtlas/brightnessSuggestionReview.js').brightnessReviewDetails>}} */
  let review = { state: 'loading', details: null }

  onMount(() => {
    active = true
    return () => { active = false }
  })
  $: activity = $ambientContext?.activity
  $: resolution = $brightnessSuggestionResolution?.id === id ? $brightnessSuggestionResolution : null
  $: if (active) refresh($connected, activity, resolution)

  /** @param {boolean} [_connected] @param {string|null} [_activity] @param {{id:number}|null} [_resolution] */
  async function refresh(_connected, _activity, _resolution) {
    if (id === null) {
      review = { state: 'invalid', details: null }
      return
    }
    if (pending) return
    const version = ++sequence
    loading = true
    const next = await readBrightnessReview(id)
    if (active && version === sequence) {
      review = next
      loading = false
    }
  }

  /** @param {'accept'|'dismiss'} action */
  async function respond(action) {
    if (id === null || loading || pending || attempted || review.state !== 'pending' ||
        (action === 'accept' ? !canAccept : !canDismiss)) return
    pending = true
    attempted = true
    receipt = action === 'accept' ? 'Saving brightness preference…' : 'Dismissing suggestion…'
    const response = await respondToBrightnessReview(id, action)
    if (!active) return
    pending = false
    receipt = response.message
    if (response.locked) {
      attempted = false
      review = { state: 'locked', details: null }
      receipt = ''
    } else {
      await refresh()
      if (active) dispatch('response')
    }
  }
</script>

<article id="brightness-review" aria-label="Brightness suggestion review" aria-busy={loading || pending}>
  <strong>{id === null ? 'Brightness suggestion' : 'Brightness suggestion #' + id}</strong>
  {#if review.details}
    <p class="context">{review.details.context}</p>
    <ul>
      {#each review.details.targets as target}
        <li>{target.fixture} · {target.percent}%</li>
      {/each}
    </ul>
  {/if}
  {#if review.state === 'loading'}
    <p role="status">Loading suggestion…</p>
  {:else if review.state === 'pending' && !attempted}
    <p>Save this brightness for this lighting context and request an immediate adjustment. Existing lighting protections apply.</p>
    {#if !canAccept}<p>Acceptance is available when guarded lighting is connected and HomeHub reports Home or Winding Down.</p>{/if}
    <div class="actions">
      <button type="button" disabled={loading || !canDismiss} on:click={() => respond('dismiss')}>Dismiss</button>
      <button type="button" class="primary" disabled={loading || !canAccept} on:click={() => respond('accept')}>Save preference</button>
    </div>
  {:else if review.state !== 'pending'}
    <p role="status">{statusMessages[review.state]}</p>
    {#if ['unavailable', 'context_changed'].includes(review.state)}
      <button type="button" disabled={loading || pending} on:click={() => refresh()}>Check suggestion</button>
    {/if}
  {/if}
  {#if receipt}<p role="status">{receipt}</p>{/if}
</article>

<style>
  article {display:grid;gap:9px;margin:0 0 16px;padding:14px;border:1px solid var(--hh-line);border-radius:var(--hh-radius-card);background:var(--hh-card-background);color:var(--hh-ink);min-width:0;overflow-wrap:anywhere;}
  strong {font-size:16px;}
  p, ul {margin:0;color:var(--hh-muted);font-size:13px;line-height:1.5;}
  .context {text-transform:capitalize;}
  ul {padding-inline-start:20px;}
  .actions {display:flex;flex-wrap:wrap;gap:8px;}
  button {min-height:44px;justify-self:start;padding:8px 12px;border:1px solid var(--hh-line);border-radius:var(--hh-radius-control);background:var(--hh-control);color:var(--hh-ink);font:inherit;font-size:13px;cursor:pointer;}
  button.primary {background:var(--hh-accent);color:var(--hh-panel-deep);}
  button:disabled {opacity:.55;cursor:not-allowed;}
  button:focus-visible {outline:3px solid var(--hh-focus);outline-offset:2px;}
</style>
