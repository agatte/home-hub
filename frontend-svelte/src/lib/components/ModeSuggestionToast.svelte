<script>
  import { validModeSuggestion } from '$lib/quietAtlas/suggestionValidation.js'
  import { modeSuggestion, dismissModeSuggestion } from '$lib/stores/modeSuggestion.js'
  import { addError } from '$lib/stores/errors.js'
  import { modeColor, modeLabel } from '$lib/theme.js'

  // The root layout mounts this only outside the Quiet Atlas shell.
  /** @type {Set<number>} */
  const attempted = new Set()
  $: shown = $modeSuggestion && validModeSuggestion($modeSuggestion) &&
    !attempted.has($modeSuggestion.suggestion_id) ? $modeSuggestion : null

  /** @param {'accept'|'dismiss'} action */
  async function respond(action) {
    // A store update may arrive between rendering the button and handling its click.
    const intended = shown
    if (!intended || intended !== $modeSuggestion || attempted.has(intended.suggestion_id)) return
    const id = intended.suggestion_id
    attempted.add(id)
    dismissModeSuggestion()
    try {
      // An expired or superseded suggestion is already settled.
      const response = await fetch('/api/rules/suggestion/' + action + '/' + id, { method: 'POST' })
      if (response.status === 410) return
      const receipt = response.ok ? await response.json() : null
      if (receipt?.status === 'ok' && (action === 'dismiss' || receipt.applied_mode === intended.predicted_mode)) return
      if (action === 'accept' && receipt?.feedback === 'accepted') {
        addError('Suggestion accepted. Mode change unconfirmed.')
        return
      }
    } catch {
      // A missing receipt does not mean the command failed.
    }
    addError('Suggestion response unconfirmed. Check HomeHub before another action.')
  }
</script>

{#if shown}
  {@const color = modeColor(shown.predicted_mode)}
  {@const label = modeLabel(shown.predicted_mode)}
  <div class="music-toast music-toast-suggestion" style="--accent: {color}">
    <div class="music-toast-content">
      <span class="music-toast-icon">
        <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="10" cy="10" r="8" />
          <path d="M10 6v4l2.5 1.5" />
        </svg>
      </span>
      <span class="music-toast-text">
        Switch to <strong>{label}</strong>? <span style="opacity: 0.7">{shown.confidence}% confidence</span>
      </span>
    </div>
    {#key shown.suggestion_id}
      <div class="music-toast-actions">
        <button class="music-toast-btn music-toast-accept" on:click={() => respond('accept')}>
          <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <polyline points="4,10 8,14 16,6" />
          </svg>
          Switch
        </button>
        <button class="music-toast-btn music-toast-dismiss" aria-label="Dismiss" on:click={() => respond('dismiss')}>
          <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <line x1="5" y1="5" x2="15" y2="15" />
            <line x1="15" y1="5" x2="5" y2="15" />
          </svg>
        </button>
      </div>
    {/key}
  </div>
{/if}
