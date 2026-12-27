<script>
  export let value = 0
  export let min = 0
  export let max = 100
  /** @type {string | undefined} */
  export let label = undefined
  export let className = ''
  /** When false, onChange only fires on release (mouseup/touchend). */
  export let liveUpdate = true
  /** @type {(v: number) => void} */
  export let onChange = () => {}
  /** Always fires on release with the final value, even when liveUpdate is true.
   *  Lets the parent flush any pending throttled updates so the bulb lands on
   *  the user's final position. */
  /** @type {(v: number) => void} */
  export let onCommit = () => {}

  let displayValue = value
  $: if (!dragging) displayValue = value

  let dragging = false
  /** @type {number | null} */
  let pointerId = null
  /** @type {number | null} */
  let lastRelease = null

  /** @param {Event} e */
  function handleInput(e) {
    dragging = true
    lastRelease = null
    const target = /** @type {HTMLInputElement} */ (e.target)
    displayValue = Number(target.value)
    if (liveUpdate) onChange(displayValue)
  }

  /** @param {PointerEvent} e */
  function finishPointer(e) {
    if (pointerId !== null && pointerId !== e.pointerId) return
    pointerId = null
    if (!dragging) return
    lastRelease = displayValue
    if (e.type === 'pointercancel') {
      dragging = false
      displayValue = value
      return
    }
    commit(displayValue)
  }

  /** @param {Event} e */
  function handleChange(e) {
    const next = Number(/** @type {HTMLInputElement} */ (e.target).value)
    // Browsers can emit change either before or after pointerup.
    if (pointerId !== null || (!dragging && (next === lastRelease || next === value))) return
    commit(next)
  }

  /** @param {number} next */
  function commit(next) {
    dragging = false
    if (!liveUpdate) onChange(next)
    onCommit(next)
  }
</script>

<label class="slider-container {className}">
  {#if label}
    <span class="slider-label">{label}</span>
  {/if}
  <input
    type="range"
    {min}
    {max}
    value={displayValue}
    on:input={handleInput}
    on:change={handleChange}
    on:pointerdown={(e) => { pointerId = e.pointerId; lastRelease = null }}
    on:pointerup={finishPointer}
    on:pointercancel={finishPointer}
    class="slider-input"
  />
  <span class="slider-value">{displayValue}</span>
</label>
